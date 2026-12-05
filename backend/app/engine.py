"""campus_rag 检索与回答的桥接层。

v2 后端不再维护自己的 BM25，一律调用 ``campus_rag`` 的检索与拒答链路，
保证网页上跑的就是评测报告里那一套。
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time
from pathlib import Path

from .config import get_settings

CAMPUS_ROOT = Path(get_settings().campus_rag_root).resolve()

_CITE_PATTERN = re.compile(r"\[(S\d+)\]")
_CITE_MARK = re.compile(r"\{\{cite:(S\d+)\}\}")

_lock = threading.Lock()
_ready = False
_corpus_size = 0


def ensure_ready() -> None:
    """进程内只做一次：切工作目录、挂 sys.path、导入主链路。"""
    global _ready
    if _ready:
        return
    with _lock:
        if _ready:
            return
        if not CAMPUS_ROOT.is_dir():
            raise RuntimeError(f"找不到 campus_rag 目录：{CAMPUS_ROOT}")
        # retriever 里的 Chroma 路径是相对路径，必须切到主链路根目录
        os.chdir(CAMPUS_ROOT)
        if str(CAMPUS_ROOT) not in sys.path:
            sys.path.insert(0, str(CAMPUS_ROOT))
        _ready = True


def corpus_size() -> int:
    global _corpus_size
    if _corpus_size:
        return _corpus_size
    ensure_ready()
    import retriever

    _corpus_size = retriever.get_backend().collection.count()
    return _corpus_size


def warm_hybrid() -> int:
    """启动时后台预热 BM25 索引，避免首条 deep_think 提问等待建索引。"""
    ensure_ready()
    import retriever

    return retriever.warm_hybrid_index()


def _to_cite_mark(text: str) -> str:
    """主链路用 [S1]，前端引用 chip 用 {{cite:S1}}。"""
    return _CITE_PATTERN.sub(lambda m: "{{cite:" + m.group(1) + "}}", text)


def _strip_cites(text: str) -> str:
    return _CITE_MARK.sub("", text)


def _excerpt(content: str, width: int = 170) -> str:
    flat = re.sub(r"\s+", " ", content or "").strip()
    return flat if len(flat) <= width else flat[:width] + "…"


def _source_payload(source: dict, index: int, mixed: bool) -> dict:
    if source.get("source_type") == "personal":
        date = source.get("date") or ""
        meta = "个人库 · " + date if date else "个人库"
        return {
            "id": source.get("id") or f"S{index + 1}",
            "title": source.get("title") or "个人聊天记录",
            "meta": meta,
            "score": round(float(source.get("score") or 0.0), 2),
            "excerpt": _excerpt(source.get("content", "")),
            "source_url": "",
        }
    category = source.get("category") or "校园知识库"
    date = source.get("date") or "官方原文"
    meta = f"{category} · {date}"
    if source.get("content_status") == "metadata_only":
        meta += " · 仅附件入口"
    if mixed:
        meta = "校园库 · " + meta
    return {
        "id": source.get("id") or f"S{index + 1}",
        "title": source.get("title") or "校园知识库资料",
        "meta": meta,
        "score": round(float(source.get("score") or 0.0), 2),
        "excerpt": _excerpt(source.get("content", "")),
        "source_url": source.get("source_url") or "",
    }


def _state(
    question: str,
    history: list[dict] | None,
    profile: dict | None,
    deep_think: bool,
    extra_sources: list[dict] | None,
) -> dict:
    return {
        "question": question,
        "chat_history": history or [],
        "profile": profile or {},
        "retrieval_top_k": 8 if deep_think else 3,
        "thinking_steps": [],
        "missing_profile_fields": [],
        "extra_sources": extra_sources or [],
        # 契约 3.2：deep_think 走双路召回 + RRF，关闭时只走稠密召回
        "hybrid_retrieval": bool(deep_think),
    }


def _payload(result: dict, started: float, require_citation: bool, state: dict) -> dict:
    """把主链路结果转成前端契约结构。整段与流式共用，保证两种模式字段一致。"""
    sources = result.get("sources") or []
    answer = result.get("answer") or ""
    thinking_steps = [str(step) for step in (result.get("thinking_steps") or [])]

    # 关闭「无来源直接说明」时，允许模型在不引用资料的情况下作一般性回答
    if not sources and not state.get("_refuse_without_source", True):
        import agent_graph

        fallback = agent_graph.direct_answer(state)
        answer = fallback.get("answer") or answer

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    total = corpus_size() or 0

    if not require_citation:
        answer = _strip_cites(answer)

    kept = len(sources)
    personal_count = sum(1 for item in sources if item.get("source_type") == "personal")
    cite_status = result.get("citation_status", "")
    evidence = result.get("evidence_status", "")
    if kept:
        extra = f"（个人库 {personal_count} 条）" if personal_count else ""
        # 如实反映引用校验状态，避免"答非所问却显示校验通过"的误导（P0-1）
        cite_note = "引用校验通过"
        if cite_status in ("missing", "invalid"):
            cite_note = "引用校验未通过·已用原文摘录"
        meta = f"已检索 {total} 条 · 采信 {kept} 条{extra} · {cite_note} · 用时 {elapsed_ms}ms"
    elif evidence == "none" and any("主题不符" in step for step in thinking_steps):
        meta = f"已检索 {total} 条 · 主题不符已拒答 · 用时 {elapsed_ms}ms"
    else:
        meta = f"已检索 {total} 条 · 采信 0 条 · 未达采信阈值 · 用时 {elapsed_ms}ms"

    mixed = personal_count > 0
    payload_sources = [
        _source_payload(item, index, mixed) for index, item in enumerate(sources)
    ]
    cites = [item["id"] for item in payload_sources]

    return {
        "answer": _to_cite_mark(answer),
        "cites": cites,
        "sources": payload_sources,
        "meta": meta,
        "found": bool(sources),
        "latency_ms": elapsed_ms,
        "thinking_steps": thinking_steps,
    }


def _faq_result(question: str, started: float) -> dict | None:
    """P1-3：服务类 FAQ 命中时直接返回现成答案（无需检索/模型）。

    FAQ 与知识库是两套来源；「图书馆开放时间」这类问题知识库没有制度条目，
    但 FAQ 有确定答案。命中即秒回并带上服务页链接，避免误判为「证据不足」。
    """
    from .faq_data import match_faq

    item = match_faq(question)
    if not item:
        return None
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    answer = item["a"]
    if item.get("href"):
        answer += f"\n\n更多信息：[查看校园服务页]({item['href']})"
    return {
        "answer": answer,
        "cites": [],
        "sources": [],
        "meta": f"服务信息 · 来自校园服务页 · 用时 {elapsed_ms}ms",
        "found": True,
        "latency_ms": elapsed_ms,
        "thinking_steps": ["命中服务类 FAQ，直接返回服务页信息"],
        "faq_href": item.get("href", ""),
    }


def ask(
    question: str,
    *,
    history: list[dict] | None = None,
    profile: dict | None = None,
    deep_think: bool = True,
    require_citation: bool = True,
    refuse_without_source: bool = True,
    extra_sources: list[dict] | None = None,
) -> dict:
    started = time.perf_counter()
    faq = _faq_result(question, started)
    if faq is not None:
        return faq
    ensure_ready()
    import agent_graph

    state = _state(question, history, profile, deep_think, extra_sources)
    state["_refuse_without_source"] = refuse_without_source

    result = agent_graph.agent.invoke(state)
    return _payload(result, started, require_citation, state)


def _split_cite_marks(text: str) -> list[str]:
    """按 {{cite:Sn}} 切分，保证增量推送时不把占位符拆成两半。"""
    out: list[str] = []
    buffer = ""
    i = 0
    while i < len(text):
        if text.startswith("{{cite:", i):
            end = text.find("}}", i)
            if end == -1:
                # 占位符还没收全，先攒着，下一块拼接后再切
                buffer += text[i:]
                break
            if buffer:
                out.append(buffer)
                buffer = ""
            out.append(text[i : end + 2])
            i = end + 2
            continue
        buffer += text[i]
        i += 1
    if buffer:
        out.append(buffer)
    return out


def ask_stream(
    question: str,
    *,
    history: list[dict] | None = None,
    profile: dict | None = None,
    deep_think: bool = True,
    require_citation: bool = True,
    refuse_without_source: bool = True,
    extra_sources: list[dict] | None = None,
    on_stage=None,
    on_sources=None,
    on_delta=None,
) -> dict:
    """流式版本：回调里推阶段/来源/正文增量，最终返回与 ``ask`` 完全一致的 dict。

    增量推送的是 **原始文本**（[S1] 形式），前端收到完整答案后再按 cite 高亮，
    避免边流边替换造成闪烁。
    """
    started = time.perf_counter()
    # P1-3：服务类 FAQ 命中时走快速通道，仍模拟流式回调让前端体验一致
    faq = _faq_result(question, started)
    if faq is not None:
        if on_stage:
            on_stage("命中服务信息")
        if on_sources:
            on_sources([], faq["thinking_steps"])
        if on_delta:
            on_delta(faq["answer"])
        return faq

    ensure_ready()
    import agent_graph

    state = _state(question, history, profile, deep_think, extra_sources)
    state["_refuse_without_source"] = refuse_without_source

    pending = {"text": ""}

    def flush(final: bool = False) -> None:
        if on_delta is None:
            return
        buf = pending["text"]
        if final:
            if buf:
                on_delta(buf)
                pending["text"] = ""
            return
        # 保留末尾可能是半个占位符的部分，其余整段推出
        cut = len(buf)
        idx = buf.rfind("{{")
        if idx != -1 and "}}" not in buf[idx:]:
            cut = idx
        if cut > 0:
            on_delta(buf[:cut])
            pending["text"] = buf[cut:]

    def _delta(chunk: str) -> None:
        if chunk == "\u0000RESET\u0000":
            pending["text"] = ""
            if on_delta:
                on_delta(chunk)
            return
        pending["text"] += chunk
        flush()

    def _sources(sources: list[dict], thinking: list[str]) -> None:
        if on_sources:
            mixed = any(s.get("source_type") == "personal" for s in sources)
            on_sources(
                [_source_payload(item, i, mixed) for i, item in enumerate(sources)],
                thinking,
            )

    result = agent_graph.stream_answer(
        state,
        on_stage=on_stage,
        on_sources=_sources,
        on_delta=_delta,
    )
    flush(final=True)
    return _payload(result, started, require_citation, state)
