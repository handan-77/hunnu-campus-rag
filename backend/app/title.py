"""会话标题智能摘要（P1-6）。

策略分两层：
1. 同步快速路径 ``fast_title``：纯规则清洗，替代原先粗暴的 ``question[:20]``，
   零开销，落库时立即生效。
2. 异步精修路径 ``refine_title_async``：回答写库后由后台线程调用模型生成
   更准确的短标题，仅在用户尚未自定义标题时覆盖。失败静默，保留规则结果。
"""

from __future__ import annotations

import threading

from .db import connect, log, now_text
from .observability import emit

# 常见客套前缀，删掉后标题更聚焦
_PREFIXES = (
    "请问", "请帮我", "帮我", "麻烦", "我想知道", "我想问", "请问一下",
    "你好", "您好", "hi", "hello", "哈喽", "在吗",
)
# 询问后缀，去掉后通常是话题核心
_SUFFIXES = ("是什么时候", "是什么", "怎么样", "怎么办", "有哪些", "吗", "呢")
_CUT_CHARS = "，。？！,?!；;：:"
_MAX_LEN = 16

# 标记：由快速路径写入的标题，允许被异步精修覆盖
AUTO_MARK = "__auto__"


def fast_title(question: str) -> str:
    """规则版标题：去客套、按标点截断、限长。永不抛错。"""
    text = (question or "").strip()
    if not text:
        return "新对话"
    # 按标点分句，逐句清洗，取第一句有内容的
    parts = [p.strip() for p in _split_sentences(text)]
    for part in parts:
        cleaned = _clean_sentence(part)
        if cleaned:
            return cleaned[:_MAX_LEN]
    # 全部句子清洗后为空 → 回退原文截断
    return text[:_MAX_LEN] or "新对话"


def _split_sentences(text: str) -> list[str]:
    buf: list[str] = []
    start = 0
    for i, ch in enumerate(text):
        if ch in _CUT_CHARS:
            buf.append(text[start:i])
            start = i + 1
    buf.append(text[start:])
    return buf


def _clean_sentence(sentence: str) -> str:
    s = sentence.strip()
    if not s:
        return ""
    lowered = s.lower()
    # 单独成句的客套词（如「你好」「在吗」）直接跳过
    if lowered in _PREFIXES:
        return ""
    # 前缀按长度降序匹配，先剥长的（「请问一下」优先于「请问」）
    for prefix in sorted(_PREFIXES, key=len, reverse=True):
        if lowered.startswith(prefix) and len(s) > len(prefix) + 2:
            s = s[len(prefix):].strip()
            lowered = s.lower()
    if lowered in _PREFIXES:
        return ""
    # 去询问后缀（可能叠多个）
    changed = True
    while changed and s:
        changed = False
        for suffix in _SUFFIXES:
            if s.endswith(suffix) and len(s) > len(suffix) + 3:
                s = s[: -len(suffix)].strip()
                changed = True
    return s.strip()


def refine_title_async(conversation_id: str, question: str, answer: str, fallback: str) -> None:
    """后台线程用模型精修标题；用户已自定义标题时不覆盖。"""

    def worker() -> None:
        try:
            import agent_graph

            answer_snippet = (answer or "")[:300]
            prompt = (
                "给下面这段校园问答取一个标题。要求：不超过14个字；"
                "直接输出标题本身，不要引号、句号或任何解释。\n\n"
                f"问：{question}\n答：{answer_snippet}"
            )
            response = agent_graph.invoke_with_retry(agent_graph._get_model(), prompt)
            title = str(response.content).strip().strip("\"'“”「」『』")
            title = title.splitlines()[0].strip()
            for ch in _CUT_CHARS:
                title = title.split(ch)[0]
            title = title.strip()
            if not title or len(title) > 20:
                return
            stamp = now_text()
            with connect() as connection:
                row = connection.execute(
                    "select title from conversations where id = ?",
                    (conversation_id,),
                ).fetchone()
                if row is None:
                    return
                current = row["title"]
                # 只有仍是自动生成的标题（快速路径结果或默认值）才覆盖
                if current not in (fallback, "新对话", AUTO_MARK):
                    return
                connection.execute(
                    "update conversations set title = ?, updated_at = ? where id = ?",
                    (title, stamp, conversation_id),
                )
            emit("title_refined", conversation_id=conversation_id, title=title)
        except Exception as exc:  # noqa: BLE001
            emit("title_refine_failed", conversation_id=conversation_id, error=type(exc).__name__)
            log("", "标题精修失败", f"{conversation_id} · {type(exc).__name__}")

    threading.Thread(target=worker, daemon=True).start()
