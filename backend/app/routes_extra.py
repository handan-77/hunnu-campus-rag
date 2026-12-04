"""P0 扩展路由：会话管理、通知中心、校园服务数据、工单状态机、全局搜索、OAuth 开关。

原则：
- 所有数据按 user_id 严格隔离，越权一律 404/403；
- 微信/QQ 登录只做可配置开关与真实跳转/回调路径，未配置时返回明确提示，不伪造平台能力；
- 校园服务先 mock 数据 + 明确契约，页面交互真实可用。
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .db import connect, log, new_id, now_text
from .security import current_user

router = APIRouter(prefix="/api", tags=["extra"])

TICKET_FLOW = {"待处理": ["处理中", "已取消"], "处理中": ["已完成", "已取消"], "已完成": [], "已取消": []}


def _require_own_ticket(connection, ticket_id: str, user_id: str):
    row = connection.execute(
        "select * from tickets where id = ? and user_id = ?", (ticket_id, user_id)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="工单不存在")
    return row


# ---------------------------------------------------------------- 会话管理


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=60)
    pinned: bool | None = None
    archived: bool | None = None


@router.patch("/conversations/{conversation_id}")
def patch_conversation(conversation_id: str, body: ConversationPatch, user: dict = Depends(current_user)):
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if not fields:
        raise HTTPException(status_code=400, detail="没有需要更新的字段")
    with connect() as connection:
        row = connection.execute(
            "select * from conversations where id = ? and user_id = ?",
            (conversation_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="会话不存在")
        assignments = []
        values: list = []
        if "title" in fields:
            assignments.append("title = ?")
            values.append(fields["title"].strip())
        if "pinned" in fields:
            assignments.append("pinned = ?")
            values.append(1 if fields["pinned"] else 0)
        if "archived" in fields:
            assignments.append("archived = ?")
            values.append(1 if fields["archived"] else 0)
        values.append(conversation_id)
        connection.execute(
            f"update conversations set {', '.join(assignments)} where id = ?", (*values,)
        )
        updated = connection.execute(
            "select * from conversations where id = ?", (conversation_id,)
        ).fetchone()
    log(user["id"], "更新会话", conversation_id)
    return {
        "id": updated["id"],
        "title": updated["title"],
        "pinned": bool(updated["pinned"]),
        "archived": bool(updated["archived"]),
        "group": updated["updated_at"],
    }


# ---------------------------------------------------------------- 通知中心


def push_notification(user_id: str, title: str, body: str = "", kind: str = "system") -> None:
    with connect() as connection:
        connection.execute(
            "insert into notifications (id, user_id, title, body, kind, read, created_at) values (?, ?, ?, ?, ?, 0, ?)",
            (new_id("n"), user_id, title, body, kind, now_text()),
        )


class ReadIn(BaseModel):
    ids: list[str] | None = None
    all: bool = False


@router.get("/notifications")
def list_notifications(user: dict = Depends(current_user)):
    with connect() as connection:
        rows = connection.execute(
            "select * from notifications where user_id = ? order by created_at desc limit 100",
            (user["id"],),
        ).fetchall()
    items = [
        {"id": r["id"], "title": r["title"], "body": r["body"], "kind": r["kind"], "read": bool(r["read"]), "created_at": r["created_at"]}
        for r in rows
    ]
    return {"items": items, "unread": sum(1 for i in items if not i["read"])}


@router.post("/notifications/read")
def read_notifications(body: ReadIn, user: dict = Depends(current_user)):
    with connect() as connection:
        if body.all:
            connection.execute("update notifications set read = 1 where user_id = ?", (user["id"],))
        elif body.ids:
            for nid in body.ids:
                connection.execute(
                    "update notifications set read = 1 where id = ? and user_id = ?", (nid, user["id"])
                )
    return {"ok": True}


# ---------------------------------------------------------------- 校园服务 mock 数据

SERVICE_DATA: dict[str, dict] = {
    "timetable": {
        "title": "课表查询",
        "summary": "2025-2026 学年第一学期 · 第 14 教学周",
        "columns": ["节次", "周一", "周二", "周三", "周四", "周五"],
        "rows": [
            ["1-2 节", "高等数学 / 至善楼 302", "", "数据结构 / 至善楼 410", "大学英语 / 文渊楼 108", "操作系统 / 至善楼 305"],
            ["3-4 节", "", "线性代数 / 至善楼 208", "", "数据结构实验 / 实验楼 506", ""],
            ["5-6 节", "大学英语 / 文渊楼 108", "", "体育 / 田径场", "", "人工智能导论 / 至善楼 401"],
            ["7-8 节", "", "操作系统 / 至善楼 305", "", "", ""],
        ],
        "notes": ["周三 5-6 节体育课 15 周起改室内馆", "操作系统第 16 周随堂测验"],
        "actions": [],
    },
    "grades": {
        "title": "成绩查询",
        "summary": "2025-2026 学年第一学期 · 已出 6 门",
        "columns": ["课程", "学分", "成绩", "绩点", "状态"],
        "rows": [
            ["高等数学", "5", "92", "4.0", "已出"],
            ["数据结构", "4", "88", "3.7", "已出"],
            ["大学英语", "3", "85", "3.5", "已出"],
            ["线性代数", "3", "90", "4.0", "已出"],
            ["操作系统", "4", "—", "—", "待出"],
            ["体育", "1", "—", "—", "待出"],
        ],
        "gpa": "3.83 / 5.00（加权）",
        "notes": ["绩点排名：专业前 15%（ mock 数据）"],
        "actions": [],
    },
    "exams": {
        "title": "考试安排",
        "summary": "近期 3 场考试",
        "columns": ["课程", "日期", "时间", "考场", "座位号"],
        "rows": [
            ["高等数学", "01-08", "09:00-11:00", "至善楼 302", "12"],
            ["数据结构", "01-10", "14:00-16:00", "至善楼 410", "05"],
            ["大学英语", "01-12", "09:00-11:00", "文渊楼 108", "23"],
        ],
        "notes": ["请携带学生证与校园卡提前 15 分钟入场"],
        "actions": [],
    },
    "library": {
        "title": "图书馆",
        "summary": "开放时间 07:30-22:30 · 在借 2 册",
        "columns": ["书名", "应还日期", "状态", "操作"],
        "rows": [
            ["深入理解计算机系统", "12-15", "在借", "续借"],
            ["算法导论", "12-22", "在借", "续借"],
        ],
        "notes": ["每册可续借 1 次，延长 30 天", "图书馆 3 楼自习区当前有空位 42 个"],
        "actions": [{"label": "续借", "ticket_type": "图书馆", "ticket_name": "图书续借"}],
    },
    "campuscard": {
        "title": "校园卡",
        "summary": "余额 ¥86.50 · 状态正常",
        "columns": ["时间", "交易", "金额", "地点"],
        "rows": [
            ["12-02 12:03", "消费", "-12.0", "一食堂"],
            ["12-01 18:24", "消费", "-15.5", "二食堂"],
            ["12-01 08:10", "充值", "+100.0", "支付宝"],
        ],
        "notes": ["余额低于 ¥20 时建议充值"],
        "actions": [{"label": "挂失", "ticket_type": "校园卡", "ticket_name": "校园卡挂失"}, {"label": "补办", "ticket_type": "校园卡", "ticket_name": "校园卡补办"}],
    },
    "repair": {
        "title": "报修服务",
        "summary": "水电 / 网络 / 宿舍设施",
        "columns": ["工单", "类型", "提交时间", "状态"],
        "rows": [],
        "notes": ["提交后可在下方工单区跟踪进度"],
        "actions": [{"label": "新建报修", "ticket_type": "报修", "ticket_name": "宿舍设施报修", "form": True}],
    },
    "express": {
        "title": "快递代收",
        "summary": "待取 2 件 · 驿站：二食堂旁",
        "columns": ["取件码", "快递", "驿站", "截止"],
        "rows": [
            ["8-3-1002", "顺丰", "二食堂驿站", "12-04 20:00"],
            ["6-1-3001", "中通", "东门驿站", "12-05 20:00"],
        ],
        "notes": ["超时 3 天将退回网点"],
        "actions": [],
    },
    "meeting": {
        "title": "会议室预约",
        "summary": "今日 2 间空闲",
        "columns": ["会议室", "容量", "空闲时段", "状态"],
        "rows": [
            ["至善楼研讨室 A", "8 人", "14:00-17:00", "可预约"],
            ["图书馆 305 讨论间", "6 人", "09:00-12:00", "可预约"],
            ["文渊楼会议室 B", "20 人", "—", "已占满"],
        ],
        "notes": ["预约需填写事由，审批通过后短信通知"],
        "actions": [{"label": "预约", "ticket_type": "会议室", "ticket_name": "会议室预约", "form": True}],
    },
}

SERVICE_ORDER = ["timetable", "grades", "exams", "library", "campuscard", "repair", "express", "meeting"]


@router.get("/services")
def list_services(user: dict = Depends(current_user)):
    return [{"slug": slug, "title": SERVICE_DATA[slug]["title"], "summary": SERVICE_DATA[slug]["summary"]} for slug in SERVICE_ORDER]


@router.get("/services/{slug}")
def service_detail(slug: str, user: dict = Depends(current_user)):
    if slug not in SERVICE_DATA:
        raise HTTPException(status_code=404, detail="服务不存在")
    data = dict(SERVICE_DATA[slug])
    data["slug"] = slug
    return data


# ---------------------------------------------------------------- 工单状态机


class TicketIn(BaseModel):
    service_slug: str = ""
    name: str = Field(min_length=1, max_length=80)
    type: str = ""
    detail: str = ""


class TicketActionIn(BaseModel):
    action: str = Field(pattern="^(progress|cancel|renew|rebook)$")
    detail: str = ""


def _ticket_payload(row) -> dict:
    return {
        "id": row["id"],
        "service_slug": row["service_slug"],
        "name": row["name"],
        "type": row["type"],
        "detail": row["detail"],
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@router.get("/tickets")
def list_tickets(user: dict = Depends(current_user)):
    with connect() as connection:
        rows = connection.execute(
            "select * from tickets where user_id = ? order by created_at desc", (user["id"],)
        ).fetchall()
    return [_ticket_payload(r) for r in rows]


@router.post("/tickets")
def create_ticket(body: TicketIn, user: dict = Depends(current_user)):
    ticket_id = new_id("t")
    stamp = now_text()
    with connect() as connection:
        connection.execute(
            "insert into tickets (id, user_id, service_slug, name, type, detail, status, created_at, updated_at) values (?, ?, ?, ?, ?, ?, '待处理', ?, ?)",
            (ticket_id, user["id"], body.service_slug, body.name, body.type, body.detail, stamp, stamp),
        )
        row = connection.execute("select * from tickets where id = ?", (ticket_id,)).fetchone()
    push_notification(user["id"], "工单已受理", f"「{body.name}」已提交，状态：待处理", kind="ticket")
    log(user["id"], "新建工单", body.name)
    return _ticket_payload(row)


@router.post("/tickets/{ticket_id}/action")
def ticket_action(ticket_id: str, body: TicketActionIn, user: dict = Depends(current_user)):
    stamp = now_text()
    notify: tuple[str, str] | None = None  # (title, body)
    message = ""
    new_payload = None
    with connect() as connection:
        row = _require_own_ticket(connection, ticket_id, user["id"])
        action = body.action
        if action == "progress":
            if row["status"] != "待处理":
                raise HTTPException(status_code=400, detail=f"当前状态「{row['status']}」不可推进")
            new_status = "处理中"
            connection.execute("update tickets set status = ?, updated_at = ? where id = ?", (new_status, stamp, ticket_id))
            message = f"工单「{row['name']}」已进入处理中"
            notify = ("工单状态更新", message)
        elif action == "cancel":
            if "已取消" not in TICKET_FLOW.get(row["status"], []):
                raise HTTPException(status_code=400, detail=f"当前状态「{row['status']}」不可取消")
            new_status = "已取消"
            connection.execute("update tickets set status = ?, updated_at = ? where id = ?", (new_status, stamp, ticket_id))
            message = f"工单「{row['name']}」已取消"
            notify = ("工单状态更新", message)
        else:  # renew(补办) / rebook(再次预约)：生成新记录
            if row["status"] != "已完成":
                raise HTTPException(status_code=400, detail="仅已完成的工单可补办/再次预约")
            new_id_ = new_id("t")
            kind = "补办" if action == "renew" else "再次预约"
            connection.execute(
                "insert into tickets (id, user_id, service_slug, name, type, detail, status, created_at, updated_at) values (?, ?, ?, ?, ?, ?, '待处理', ?, ?)",
                (new_id_, user["id"], row["service_slug"], f"{row['name']}（{kind}）", row["type"], body.detail or row["detail"], stamp, stamp),
            )
            new_row = connection.execute("select * from tickets where id = ?", (new_id_,)).fetchone()
            new_payload = _ticket_payload(new_row)
            message = f"已为「{row['name']}」生成{kind}工单"
            notify = ("新工单已生成", f"「{row['name']}」{kind}成功，新工单：待处理")
    # 通知/日志必须在事务提交后写入，避免嵌套连接导致 database is locked
    if notify:
        push_notification(user["id"], notify[0], notify[1], kind="ticket")
        log(user["id"], "工单操作", f"{ticket_id} · {message[:40]}")
    if new_payload:
        return {"new_ticket": new_payload, "message": message}
    return {"ok": True, "message": message}


# ---------------------------------------------------------------- 全局搜索


@router.get("/search")
def global_search(q: str, user: dict = Depends(current_user)):
    q = (q or "").strip()
    if not q:
        return {"conversations": [], "docs": [], "actions": []}
    like = f"%{q}%"
    with connect() as connection:
        convs = connection.execute(
            """
            select c.id, c.title, c.updated_at, (
                select m.text from messages m where m.conversation_id = c.id order by m.id desc limit 1
            ) as snippet
            from conversations c
            where c.user_id = ? and c.archived = 0 and (c.title like ? or exists (
                select 1 from messages m where m.conversation_id = c.id and m.text like ?
            ))
            order by c.updated_at desc limit 10
            """,
            (user["id"], like, like),
        ).fetchall()
    conversations = [
        {"id": c["id"], "title": c["title"], "snippet": (c["snippet"] or "")[:60], "updated_at": c["updated_at"]}
        for c in convs
    ]
    docs = [
        {"title": d["title"], "slug": slug, "snippet": d["summary"]}
        for slug, d in SERVICE_DATA.items()
        if q in d["title"] or any(q in cell for row in d["rows"] for cell in row)
    ]
    actions = [
        {"label": label, "href": href}
        for label, href in [
            ("AI 对话", "/chat"), ("知识库", "/kb"), ("导入记录", "/import"),
            ("校园服务", "/services"), ("个人中心", "/profile"),
        ]
        if q in label
    ]
    return {"conversations": conversations, "docs": docs, "actions": actions}


# ---------------------------------------------------------------- FAQ / 兜底引导

FAQ_ITEMS: list[dict] = [
    {
        "q": "图书馆开放时间和续借规则是什么？",
        "a": "服务页演示数据：开放时间 07:30-22:30；每册可续借 1 次，延长 30 天。",
        "href": "/services/library",
        "kind": "service",
    },
    {
        "q": "校园卡余额不足怎么办？",
        "a": "服务页演示数据：余额低于 ¥20 时建议充值；丢失可挂失、补办。",
        "href": "/services/campuscard",
        "kind": "service",
    },
    {
        "q": "宿舍水电或设施坏了怎么报修？",
        "a": "进入报修服务提交工单，提交后可在工单区跟踪进度。",
        "href": "/services/repair",
        "kind": "service",
    },
    {
        "q": "快递在哪里取？",
        "a": "服务页演示数据：驿站位于二食堂旁，可在快递代收取件。",
        "href": "/services/express",
        "kind": "service",
    },
    {
        "q": "考试要带什么？",
        "a": "服务页演示数据：请携带学生证与校园卡，提前 15 分钟入场。",
        "href": "/services/exams",
        "kind": "service",
    },
    {
        "q": "怎么查询课表和考试成绩？",
        "a": "课表与成绩已在校园服务页可查；具体制度条款建议在 AI 对话中提问，由知识库给出引用来源。",
        "href": "/services/timetable",
        "kind": "service",
    },
    {
        "q": "奖学金评定标准在哪里查？",
        "a": "建议在 AI 对话中提问「奖学金评定标准」，回答会附可追溯的原文引用。",
        "href": "/chat",
        "kind": "guide",
    },
    {
        "q": "户口迁移、档案转接怎么问？",
        "a": "建议补充年级、校区和年份后再提问，例如「2025级研究生户口迁移要求」。",
        "href": "/chat",
        "kind": "guide",
    },
    {
        "q": "宿舍/食堂/校园网问题怎么问更准？",
        "a": "带上具体地点或业务名（如「二食堂」「校园网缴费」），命中率更高。",
        "href": "/chat",
        "kind": "guide",
    },
    {
        "q": "知识库里没有答案怎么办？",
        "a": "系统会明确说明资料不足。可换关键词重试，或到导入页把自有资料加入个人知识库。",
        "href": "/import",
        "kind": "guide",
    },
]


@router.get("/faq")
def list_faq(user: dict = Depends(current_user)):
    """FAQ 与兜底引导：服务类答案来自服务演示数据，guide 类只给提问建议，不编造制度事实。"""
    return FAQ_ITEMS


# ---------------------------------------------------------------- OAuth 开关

AUTH_URLS = {
    "wechat": "https://open.weixin.qq.com/connect/qrconnect?appid={client_id}&redirect_uri={redirect}&response_type=code&scope=snsapi_login&state=campus#wechat_redirect",
    "qq": "https://graph.qq.com/oauth2.0/authorize?response_type=code&client_id={client_id}&redirect_uri={redirect}&state=campus",
}
TOKEN_URLS = {
    "wechat": "https://api.weixin.qq.com/sns/oauth2/access_token?appid={client_id}&secret={client_secret}&code={code}&grant_type=authorization_code",
    "qq": "https://graph.qq.com/oauth2.0/token?grant_type=authorization_code&client_id={client_id}&client_secret={client_secret}&code={code}&redirect_uri={redirect}&fmt=json",
}
PROFILE_URLS = {
    "wechat": "https://api.weixin.qq.com/sns/userinfo?access_token={token}&openid={openid}",
    "qq": "https://graph.qq.com/user/get_user_info?access_token={token}&oauth_consumer_key={client_id}&openid={openid}",
}
PROVIDER_NAME = {"wechat": "微信", "qq": "QQ"}


def _http_json(url: str, timeout: int = 10) -> dict:
    """GET 一个返回 JSON 的 URL；失败抛 HTTPException，不伪造成功。"""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "ignore")
    except Exception as exc:  # 网络错误如实上报
        raise HTTPException(status_code=502, detail=f"连接第三方平台失败：{type(exc).__name__}") from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        # QQ 旧版接口返回 a=1&b=2 形式，这里统一转成 dict
        parsed: dict = {}
        for pair in body.split("&"):
            if "=" in pair:
                key, value = pair.split("=", 1)
                parsed[key] = value
        if parsed:
            return parsed
        raise HTTPException(status_code=502, detail="第三方平台返回了无法解析的内容")


def _oauth_row(provider: str):
    if provider not in AUTH_URLS:
        raise HTTPException(status_code=404, detail="不支持的登录方式")
    with connect() as connection:
        return connection.execute(
            "select * from oauth_config where provider = ?", (provider,)
        ).fetchone()


def _oauth_enabled_or_503(row, provider: str) -> None:
    if row is None or not row["enabled"] or not row["client_id"]:
        note = row["note"] if row else "未配置"
        raise HTTPException(
            status_code=503,
            detail=f"{PROVIDER_NAME[provider]}登录暂未开放：{note}。请使用账号密码登录。",
        )


@router.get("/oauth/config")
def oauth_config():
    with connect() as connection:
        rows = connection.execute("select * from oauth_config").fetchall()
    return [
        {
            "provider": r["provider"],
            "enabled": bool(r["enabled"]),
            "client_id": r["client_id"],
            # 是否已配置平台密钥（不暴露 secret 本身），前端据此决定能否真正走通
            "has_secret": bool(r["client_secret"]) if "client_secret" in r.keys() else False,
            "note": r["note"],
        }
        for r in rows
    ]


@router.get("/oauth/{provider}/start")
def oauth_start(provider: str, redirect_uri: str = "http://localhost:3000/login"):
    row = _oauth_row(provider)
    _oauth_enabled_or_503(row, provider)
    redirect = urllib.parse.quote(redirect_uri, safe="")
    return {"authorize_url": AUTH_URLS[provider].format(client_id=row["client_id"], redirect=redirect)}


@router.post("/oauth/{provider}/callback")
def oauth_callback(provider: str, body: dict):
    """用授权码换取用户身份并签发本系统 token。

    流程：code → access_token → openid → 用户资料 → 按 (provider, openid)
    找到或创建本地账号 → 返回 token + user。密钥缺失时如实返回 503。
    """
    from .security import issue_token, user_payload

    row = _oauth_row(provider)
    _oauth_enabled_or_503(row, provider)
    keys = row.keys()
    client_secret = row["client_secret"] if "client_secret" in keys else ""
    if not client_secret:
        raise HTTPException(
            status_code=503,
            detail="平台密钥(client_secret)未配置，无法完成授权码换取。请在后端 oauth_config 中配置后重试。",
        )
    payload = body or {}
    code = payload.get("code", "")
    redirect_uri = payload.get("redirect_uri") or "http://localhost:3000/login"
    if not code:
        raise HTTPException(status_code=400, detail="缺少授权码 code")

    token_data = _http_json(
        TOKEN_URLS[provider].format(
            client_id=row["client_id"],
            client_secret=client_secret,
            code=code,
            redirect=urllib.parse.quote(redirect_uri, safe=""),
        )
    )
    access_token = token_data.get("access_token")
    openid = token_data.get("openid")
    if not access_token:
        # 平台用 errcode/errcode 报错，原样转述
        reason = token_data.get("errmsg") or token_data.get("error_description") or token_data.get("msg") or "授权码无效或已过期"
        raise HTTPException(status_code=401, detail=f"{PROVIDER_NAME[provider]}授权失败：{reason}")
    if provider == "qq" and not openid:
        info = _http_json(f"https://graph.qq.com/oauth2.0/me?access_token={access_token}&fmt=json")
        openid = info.get("openid")
    if not openid:
        raise HTTPException(status_code=401, detail=f"{PROVIDER_NAME[provider]}未返回用户唯一标识(openid)")

    try:
        profile = _http_json(
            PROFILE_URLS[provider].format(token=access_token, openid=openid, client_id=row["client_id"])
        )
    except HTTPException:
        profile = {}
    nickname = profile.get("nickname") or profile.get("screen_name") or f"{PROVIDER_NAME[provider]}用户"
    avatar = profile.get("headimgurl") or profile.get("figureurl_qq_2") or ""

    username = f"{provider}_{openid}"
    with connect() as connection:
        user_row = connection.execute(
            "select * from users where username = ?", (username,)
        ).fetchone()
        if user_row is None:
            user_id = new_id("u")
            connection.execute(
                """
                insert into users (id, username, password_hash, name, college, grade, student_id, email, avatar, created_at)
                values (?, ?, ?, ?, '', '', '', '', ?, ?)
                """,
                (user_id, username, "!oauth-no-password", nickname, avatar, now_text()),
            )
            connection.execute("insert into preferences (user_id) values (?)", (user_id,))
            connection.execute("insert into notifications (id, user_id, title, body, kind, read, created_at) values (?, ?, ?, ?, 'system', 0, ?)",
                               (f"n_{user_id[-8:]}", user_id, "欢迎使用校园智能助手",
                                f"已通过{PROVIDER_NAME[provider]}登录创建账号。所有对话与导入数据仅本人可见。", now_text()))
            user_row = connection.execute("select * from users where id = ?", (user_id,)).fetchone()
        elif avatar and (not ("avatar" in user_row.keys()) or not user_row["avatar"]):
            connection.execute("update users set avatar = ? where id = ?", (avatar, user_row["id"]))
            user_row = connection.execute("select * from users where id = ?", (user_row["id"],)).fetchone()

    log(user_row["id"], f"{PROVIDER_NAME[provider]}登录", "")
    return {"token": issue_token(user_row["id"]), "user": user_payload(user_row)}
