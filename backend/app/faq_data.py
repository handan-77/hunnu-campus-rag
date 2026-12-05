"""服务类 FAQ 数据 + 命中匹配。

FAQ 是「服务页演示数据」，与 RAG 知识库是两套来源：知识库收录制度原文，
FAQ 收录可直接回答的办事小贴士。对于「图书馆开放时间」这类问题，知识库
里没有对应制度条目，但 FAQ 有现成答案——过去会误判为「证据不足」拒答。
这里提供确定性匹配：命中 FAQ 时直接返回其答案与服务页链接（P1-3）。
"""
from __future__ import annotations

from typing import Any

FAQ_ITEMS: list[dict[str, Any]] = [
    {
        "q": "图书馆开放时间和续借规则是什么？",
        "a": "服务页演示数据：开放时间 07:30-22:30；每册可续借 1 次，延长 30 天。",
        "href": "/services/library",
        "kind": "service",
        "keywords": ["图书馆", "开放时间", "续借", "借书", "借阅"],
    },
    {
        "q": "校园卡余额不足怎么办？",
        "a": "服务页演示数据：余额低于 ¥20 时建议充值；丢失可挂失、补办。",
        "href": "/services/campuscard",
        "kind": "service",
        "keywords": ["校园卡", "饭卡", "余额", "充值", "挂失", "补办"],
    },
    {
        "q": "宿舍水电或设施坏了怎么报修？",
        "a": "进入报修服务提交工单，提交后可在工单区跟踪进度。",
        "href": "/services/repair",
        "kind": "service",
        "keywords": ["报修", "水电", "设施", "宿舍", "维修"],
    },
    {
        "q": "快递在哪里取？",
        "a": "服务页演示数据：驿站位于二食堂旁，可在快递代收取件。",
        "href": "/services/express",
        "kind": "service",
        "keywords": ["快递", "取件", "驿站"],
    },
    {
        "q": "考试要带什么？",
        "a": "服务页演示数据：请携带学生证与校园卡，提前 15 分钟入场。",
        "href": "/services/exams",
        "kind": "service",
        "keywords": ["考试", "学生证", "入场", "携带"],
    },
    {
        "q": "怎么查询课表和考试成绩？",
        "a": "课表与成绩已在校园服务页可查；具体制度条款建议在 AI 对话中提问，由知识库给出引用来源。",
        "href": "/services/timetable",
        "kind": "service",
        "keywords": ["课表", "成绩", "查询"],
    },
    {
        "q": "奖学金评定标准在哪里查？",
        "a": "建议在 AI 对话中提问「奖学金评定标准」，回答会附可追溯的原文引用。",
        "href": "/chat",
        "kind": "guide",
        "keywords": [],
    },
    {
        "q": "户口迁移、档案转接怎么问？",
        "a": "建议补充年级、校区和年份后再提问，例如「2025级研究生户口迁移要求」。",
        "href": "/chat",
        "kind": "guide",
        "keywords": [],
    },
    {
        "q": "宿舍/食堂/校园网问题怎么问更准？",
        "a": "带上具体地点或业务名（如「二食堂」「校园网缴费」），命中率更高。",
        "href": "/chat",
        "kind": "guide",
        "keywords": [],
    },
    {
        "q": "知识库里没有答案怎么办？",
        "a": "系统会明确说明资料不足。可换关键词重试，或到导入页把自有资料加入个人知识库。",
        "href": "/import",
        "kind": "guide",
        "keywords": [],
    },
    {
        "q": "湖南师范大学的校训是什么？",
        "a": "湖南师范大学的校训是「仁爱精勤」。",
        "href": "",
        "kind": "fact",
        "keywords": ["校训", "仁爱精勤", "湖南师范大学的校训"],
    },
]


def public_items() -> list[dict[str, Any]]:
    """给 /api/faq 接口用：剥掉内部 keywords 字段，保持原有返回结构。"""
    return [
        {"q": item["q"], "a": item["a"], "href": item["href"], "kind": item["kind"]}
        for item in FAQ_ITEMS
    ]


def match_faq(question: str) -> dict[str, Any] | None:
    """确定性匹配：命中至少 2 个关键词（或 1 个长关键词）才返回。

    只匹配 kind=service / fact 的条目（有确定答案）；guide 类只是提问建议，
    不适合当答案直接返回。要求多关键词命中是为了避免「图书馆」单词
    把「图书馆电子资源怎么检索」这类知识库问题错误地导向开放时间 FAQ。
    """
    if not question:
        return None
    best: tuple[int, dict[str, Any]] | None = None
    for item in FAQ_ITEMS:
        if item.get("kind") not in ("service", "fact"):
            continue
        keys = item.get("keywords") or []
        hits = [k for k in keys if k in question]
        if not hits:
            continue
        # 长关键词（≥4 字）单个命中即可，短词需 2 个
        strong = any(len(k) >= 4 for k in hits)
        score = len(hits) + (1 if strong else 0)
        if best is None or score > best[0]:
            best = (score, item)
    if best is None:
        return None
    score, item = best
    hits = [k for k in item["keywords"] if k in question]
    strong = any(len(k) >= 4 for k in hits)
    # fact 类条目是确定性事实（如校训），关键词本身足够特异，单个命中即可返回，
    # 否则「学校的校训是什么？」只命中 2 字短词「校训」会被误判为未命中。
    # service 类仍需 2 个关键词或 1 个强词，避免「图书馆电子资源检索」误导向开放时间 FAQ。
    if item.get("kind") == "fact" and hits:
        return item
    if len(hits) >= 2 or strong:
        return item
    return None
