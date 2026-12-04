"""轻量检索：中文按单字 + 二元组切分，BM25 排序。

不依赖任何模型或第三方库，可完全离线运行；后续可替换为向量检索，接口保持不变。
"""

import math
import re
from typing import Dict, List, Set, Tuple

from .corpus import CHUNKS

K1 = 1.5
B = 0.75

# 绝对置信度阈值：top_score 低于此值说明没有可靠命中，直接拒答。
# 证据规则已把绝大多数库外误报压到 0 分，此阈值作为兜底；校准依据：
# 46 条语料下库内短句最低 ~3.0（借书/征兵），库外误报最高 0，取 2.8 留间隔。
ABS_THRESHOLD = 2.8

# 口语化同义词组：组内任一成员出现在问题中，就把整组注入查询，
# 解决 "网费多少/洗澡/补办饭卡" 这类只说别名、不说正式名称时的漏召回。
SYNONYM_GROUPS: List[List[str]] = [
    ["奖学金", "奖助学金", "奖励金额", "评定"],
    ["助学金", "家庭经济困难", "困难补助", "补助"],
    ["作弊", "违纪", "处分"],
    ["挂科", "不及格", "退学警示"],
    ["保研", "推免", "推荐免试"],
    ["转专业"],
    ["休学", "复学"],
    ["借书", "借阅"],
    ["培养目标"],
    ["校园卡", "饭卡", "一卡通", "校园码"],
    ["校园网", "网费", "宽带", "上网", "wifi"],
    ["医保", "看病", "报销", "校医院", "转诊"],
    ["食堂", "饭堂"],  # 只保留场所名；"吃饭/就餐"是动作，会把"校园卡可用于食堂就餐"这类无关文档拉上来
    ["成绩单", "在读证明", "学籍证明"],
    ["体测", "体质测试", "体能测试"],
    ["征兵", "入伍", "当兵", "参军"],
    ["心理咨询", "心理健康", "心理"],
    ["热水", "澡堂", "洗澡", "淋浴"],
    ["重修", "补考"],
    ["就业", "三方协议", "签约"],
    ["请假", "销假"],
    ["入党", "党员", "发展对象", "积极分子"],
    ["社团", "招新", "协会"],
    ["失物", "招领", "丢失", "快递"],
    # 补全剩余主题，确保单字主题查询（如"宿舍""图书馆"）能通过 topic_hit。
    # 注意：故意不加"计算机"组——裸"计算机"太模糊；"计算机二级"靠
    # 「计算机+二级」≥2 个内容词命中 c37，避免被满是"计算机"的培养方案(c03)抢占。
    ["图书馆"],  # 只留场所名；"自习/阅览"是行为，注入会把含"自习区"的开放时间文档拉到借阅规则前面
    ["宿舍", "寝室", "住宿", "调宿", "换宿舍"],
    ["学费", "缴费", "住宿费", "缓缴"],
    ["选课", "抢课", "退课"],
    ["学生证", "校徽"],
    ["实验室", "实验", "科研"],
    ["户口", "户籍", "迁移"],
    ["四六级", "英语四级", "英语六级", "四级", "六级", "CET"],
    ["普通话"],
    # 注意：计算机等级考试与普通话同写在 c37 一个 chunk 里，但二者不是同义。
    # 若放一组，问"普通话"会注入"计算机/NCRE"，把计算机那句引文顶上来。分开后，
    # "计算机二级"仍靠「计算机+二级」≥2 个内容词命中 c37，不依赖本组。
    ["计算机等级考试", "NCRE"],
    # —— 新增主题（c47 起）——
    ["校历", "开学", "放假", "寒暑假", "教学周", "五一", "国庆", "假期"],
    ["校车", "班车"],
    ["体育馆", "体育场", "田径场", "游泳池", "游泳馆", "篮球场", "羽毛球场", "网球场"],
    ["第二课堂", "二课", "素质拓展", "素拓"],
    ["创新创业", "大创", "挑战杯", "互联网+", "学科竞赛"],
    ["学士学位", "学位证", "答辩"],
    ["交换生", "国际交流", "出国交换", "访学"],
    ["复学", "退学"],
    ["空闲教室", "自习室", "自习空间", "通宵自习"],
    ["防诈骗", "诈骗", "电诈", "反诈"],
    ["水电", "电费", "水费", "欠费"],
    ["文印", "打印店", "打印", "复印"],
    ["门诊", "急诊", "挂号"],
    ["招聘会", "宣讲会", "双选会", "校园招聘"],
    ["教师资格证", "教资", "职业资格"],
    ["停车", "机动车", "私家车", "入校"],
    ["助学贷款", "生源地贷款", "勤工助学", "勤工俭学"],
    ["学生会", "班委", "团支书", "学生组织"],
    ["志愿服务", "志愿时长", "义工"],
    ["电子资源", "数据库", "知网", "文献检索"],
    ["查重", "学术不端", "抄袭"],
    ["评优", "三好学生", "优秀学生", "评奖评优"],
    ["申诉", "投诉", "权益"],
    ["校园邮箱", "学校邮箱", "统一身份认证", "密码找回"],
    ["讲座", "报告会"],
    ["访客", "来访", "进校"],
    ["军训", "入学教育"],
    ["缓考", "免修", "免听"],
    ["辅修", "双学位"],
    ["毕业", "毕业证", "结业"],
    ["离校", "档案", "报到证"],
]

# 通用问句/动作词 + 校园文档"家具词"：区分度低，降权且不计入证据命中数。
# 避免 "想当兵怎么报名" 被含"报名"的四六级文档抢占，也避免 "学校男女比例"
# 靠"学校""比例"这类在很多文档里都出现的词凑出 2 个命中而误答。
GENERIC_WORDS = [
    "怎么", "如何", "什么", "多少", "几点", "哪里", "哪个", "哪些",
    "报名", "办理", "申请", "流程", "条件", "要求", "规定", "时间",
    "费用", "钱", "吗", "呢", "为何", "为啥", "可以", "能",
    "学校", "学生", "校园", "比例", "相关", "工作", "管理", "办法", "细则",
    "实施", "制度", "通知", "公告", "关于", "进行", "通过",
]


def tokenize(text: str) -> List[str]:
    """英文按词、中文按二元组切分。

    只用二元组（而非单字）计分：单字区分度太低，"食堂几点开门" 这类
    库外问题会因"点/开/门"等字凑出无关引用。
    """
    text = text.lower()
    tokens: List[str] = re.findall(r"[a-z0-9]+", text)
    for seg in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(seg) == 1:
            tokens.append(seg)
        else:
            tokens.extend(seg[i : i + 2] for i in range(len(seg) - 1))
    return tokens


def expand(question: str) -> List[str]:
    tokens = tokenize(question)
    for group in SYNONYM_GROUPS:
        if any(term in question for term in group):
            for term in group:
                tokens.extend(tokenize(term))
    return tokens


# 预计算：通用词切出的 token 集合（降权用）
_GENERIC_TOKENS: Set[str] = set()
for _w in GENERIC_WORDS:
    _GENERIC_TOKENS.update(tokenize(_w))


def expand_weighted(question: str) -> Dict[str, float]:
    """返回 {token: 权重}：用户原话 1.0、注入同义词 0.5、通用词封顶 0.4。

    避免注入词或通用动作词喧宾夺主：
    - "体测不及格"：注入的"退学警示"不该压过原话"体测"；
    - "想当兵怎么报名"：通用词"报名"不该压过主题词"当兵/征兵"。
    """
    literal = set(tokenize(question))
    weights: Dict[str, float] = {}
    for t in expand(question):
        w = 1.0 if t in literal else 0.5
        if t in _GENERIC_TOKENS:
            w = min(w, 0.4)
        weights[t] = max(weights.get(t, 0.0), w)
    return weights


# 标题与章节加权计入：标题 ×3、章节 ×3，强化"文档主题/章节"信号。
# 解决 "食堂几点开门" 被短文档抢占、"图书馆借书能借多久" 排到开放时间而非借阅规则
# 的问题——让章节名匹配查询意图的文档自然靠前。纯 BM25 内的 field boost，不引入模型。
_DOC_TOKENS: List[List[str]] = [
    tokenize(c["title"]) * 3 + tokenize(c["section"]) * 3 + tokenize(c["text"])
    for c in CHUNKS
]
_N = len(CHUNKS)
_AVGDL = sum(len(t) for t in _DOC_TOKENS) / _N
_DF: Dict[str, int] = {}
for _toks in _DOC_TOKENS:
    for _t in set(_toks):
        _DF[_t] = _DF.get(_t, 0) + 1

# 问"怎么申请/如何办理"时，流程类条款优先
_PROCESS_WORDS = ("申请", "流程", "怎么", "如何", "办理", "受理")


def _idf(term: str) -> float:
    df = _DF.get(term, 0)
    return math.log(1 + (_N - df + 0.5) / (df + 0.5))


def search(question: str, top_k: int = 3) -> List[Tuple[dict, float]]:
    q_weights = expand_weighted(question)
    if not q_weights:
        return []
    q_set = set(q_weights)
    scored: List[Tuple[dict, float]] = []
    # "申请条件是什么"问的是条件，不该按流程优先
    ask_process = any(w in question for w in _PROCESS_WORDS) and "条件" not in question
    # 问"几点开门/什么时候开放"（非"借多久"这类时长）时，标题/章节含开放时间的文档优先；
    # 问金额时，标题/章节含资费/价格/标准的文档优先。解决 "图书馆几点开门" 被
    # "图书馆电子资源" 靠标题里"图书馆"抢占、"校园网多少钱" 被"校园快递"抢占。
    ask_open = (
        any(w in question for w in ("几点", "开门", "关门", "开放", "营业", "下班",
                                    "什么时候", "何时", "几号"))
        and "多久" not in question
    )
    ask_money = any(w in question for w in _MONEY_Q)
    ask_appeal = "申诉" in question
    # 问"条件/要求"（如"毕业要满足什么条件"）时，制度类文档（标题含规定/办法/细则）优先。
    ask_rule = ("条件" in question or "要求" in question) and "不" not in question
    _OPEN_FIELD = re.compile(r"开放|营业|时间|时刻")
    _MONEY_FIELD = re.compile(r"资费|价格|费用|收费|金额|补贴|奖助|奖学|标准|报销")
    for chunk, toks in zip(CHUNKS, _DOC_TOKENS):
        # 证据规则：必须命中某个主题同义词（词级匹配，避免"推荐"撞"推荐免试"），
        # 或命中 ≥2 个非通用内容词；否则不采信。挡住 "考研政治"(靠一个"政治")、
        # "推荐一款手机"(靠一个"推荐")、"比特币价格"(靠章节名"价格") 这类误报。
        full = chunk["title"] + chunk["section"] + chunk["text"]
        topic_hit = any(
            any(t in question for t in g) and any(t in full for t in g)
            for g in SYNONYM_GROUPS
        )
        content_hits = len((q_set - _GENERIC_TOKENS) & set(toks))
        if not (topic_hit or content_hits >= 2):
            continue
        dl = len(toks)
        tf: Dict[str, int] = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        score = 0.0
        for q in q_set:
            f = tf.get(q, 0)
            if not f:
                continue
            score += (
                q_weights[q]
                * _idf(q)
                * f
                * (K1 + 1)
                / (f + K1 * (1 - B + B * dl / _AVGDL))
            )
        if ask_process and any(
            w in chunk["section"] or w in chunk["text"] for w in ("流程", "办理", "受理", "程序")
        ):
            score *= 1.3
        field = chunk["title"] + chunk["section"]
        if ask_open and _OPEN_FIELD.search(field):
            score *= 1.35
        if ask_money and _MONEY_FIELD.search(field):
            score *= 1.35
        if ask_appeal and "申诉" in field:
            score *= 1.5
        if ask_rule and re.search(r"规定|办法|细则|条件", chunk["title"]):
            score *= 1.25
        if score > 0:
            scored.append((chunk, score))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:top_k]


# —— 引文句选择：问句意图 → 答案句特征 ——————————————————————————
# BM25 能找对文档，但"食堂几点开门"要选含时段的句子、"网费多少"要选含价格的
# 句子，否则会引用到同文档里字面沾边、却答非所问的句子（如"食堂一律使用校园卡
# 结算"）。用启发式特征给句子加权，不引入任何模型。
_TIME_RE = re.compile(
    r"\d{1,2}[:：]\d{2}"  # 6:30 / 23：00
    r"|\d{1,2}\s*点"  # 8 点
    r"|(?:每\s*)?(?:周[一二三四五六日天]|工作日|节假日|寒暑假|开学[初前后]?)"
    r"|(?:早餐|午餐|晚餐|早饭|中饭|晚饭|上午|中午|下午|晚上|凌晨|半夜)"
    r"|\d{1,2}\s*月"
    r"|\d+\s*(?:天|日|周|学年|学期|小时|分钟|个月)"
)
# 金额信号分强弱：含货币单位（元/块/万）是真金额，% 可能是比例（如"排名前 10%"）。
# 问金额时强信号大幅加分、弱信号小幅加分，避免比例句把金额句挤掉。
_MONEY_STRONG_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:元|块|万|千元?)(?:/月|/学年|/学期|/科|/人)?")
_MONEY_WEAK_RE = re.compile(r"%|百分之")
_CHANNEL_RE = re.compile(
    r"教务系统|小程序|公众号|平台|自助|圈存机|打印机|教务处|学工办|后勤处|"
    r"图书馆|校医院|保卫处|武装部|团委|计算中心|信息化中心|活动中心|服务台"
)
_TIME_Q = ("几点", "时间", "何时", "开门", "开放", "关门", "下班", "营业",
           "多久", "什么时候", "哪会", "几号", "几号到", "几点到")
_MONEY_Q = ("多少", "费用", "钱", "价格", "收费", "补贴", "金额", "缴费",
            "学费", "网费", "住宿费", "报销", "补偿", "罚", "贵")
_PROC_Q = ("怎么", "如何", "怎样", "报名", "申请", "办理", "流程", "步骤",
           "手续", "在哪", "哪里", "哪儿", "去哪")


def _question_intents(question: str) -> Set[str]:
    intents: Set[str] = set()
    if any(w in question for w in _TIME_Q):
        intents.add("time")
    if any(w in question for w in _MONEY_Q):
        intents.add("money")
    if any(w in question for w in _PROC_Q):
        intents.add("proc")
    return intents


def _split_sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"[。；;\n]", text) if s.strip()]


def _best_sentence(text: str, question: str) -> str:
    """挑出与问题最相关的原文句子，保证引用句在原文中且答其所问。

    打分 = 加权字面重合（原话 1.0 / 注入同义词 0.4 / 通用词 0.2）经 sqrt 句长
    归一化（比 /(句长+2) 更温和，避免长的正确句被短句压过），再叠加意图特征：
    问时间→含时段的句子、问金额→含价格的句子、问流程→含时间或办理渠道的句子。
    与问题无任何字面重合的句子不采信；全部无重合时退回首句。
    """
    intents = _question_intents(question)
    literal = set(tokenize(question))
    injected = set(expand(question)) - literal
    sentences = _split_sentences(text)
    if not sentences:
        return text
    best = sentences[0]
    best_score = -1.0
    for s in sentences:
        toks = set(tokenize(s))
        lit = len((literal - _GENERIC_TOKENS) & toks) * 1.0
        inj = len(injected & toks) * 0.4
        gen = len((literal & _GENERIC_TOKENS) & toks) * 0.6
        base = lit + inj + gen
        if base <= 0:
            continue
        score = base / ((len(toks) ** 0.5) + 1.0)
        if "time" in intents and _TIME_RE.search(s):
            score += 1.2
        if "money" in intents:
            if _MONEY_STRONG_RE.search(s):
                score += 1.2
            elif _MONEY_WEAK_RE.search(s):
                score += 0.3
        if "proc" in intents and (_TIME_RE.search(s) or _CHANNEL_RE.search(s)):
            score += 0.8
        if score > best_score:
            best_score = score
            best = s
    return best


def answer(question: str, top_k: int = 3) -> dict:
    """检索并组织带引用标记的回答。"""
    hits = search(question, top_k=top_k)
    if not hits:
        return {
            "answer": "在现有校园知识库里没有找到足够明确的依据。建议换一种问法，或直接咨询教务处 / 学生工作处核实。",
            "sources": [],
            "found": False,
        }

    top_score = hits[0][1]
    # 绝对置信度不足：即使有弱匹配也不回答，避免幻觉
    if top_score < ABS_THRESHOLD:
        return {
            "answer": "在现有校园知识库里没有找到足够明确的依据。建议换一种问法，或直接咨询教务处 / 学生工作处核实。",
            "sources": [],
            "found": False,
        }
    clauses: List[str] = []
    sources: List[dict] = []

    for chunk, raw in hits:
        # 与最佳结果差距过大的片段不采信，避免"凑数引用"
        if raw < top_score * 0.5:
            continue
        sid = f"S{len(sources) + 1}"
        sentence = _best_sentence(chunk["text"], question)
        sources.append(
            {
                "id": sid,
                "title": chunk["title"],
                "meta": f"{chunk['meta']} · {chunk['section']}",
                "score": round(0.88 * raw / top_score, 2),
                "excerpt": chunk["text"],
            }
        )
        if not clauses:
            clauses.append(
                f"根据《{chunk['title']}》{chunk['section']}的规定：{sentence}{{{{cite:{sid}}}}}。"
            )
        else:
            clauses.append(
                f"此外，《{chunk['title']}》还提到：{sentence}{{{{cite:{sid}}}}}。"
            )

    if not clauses:
        return {
            "answer": "本次检索到的片段与问题相关度不足，暂不给出结论。建议补充更具体的关键词。",
            "sources": [],
            "found": False,
        }

    return {"answer": "".join(clauses), "sources": sources, "found": True}
