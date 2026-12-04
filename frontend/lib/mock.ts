/** Mock 数据：先把界面做活，后端接入后替换为真实接口。 */

export type Source = {
  id: string;
  title: string;
  meta: string;
  score: number;
  excerpt: string;
  source_url?: string; // 契约 3.2 可选字段，用于“打开原文”
};

export type Message = {
  /** 后端消息主键，用于重新生成 / 反馈 / 追问锚点 */
  id?: number;
  role: "user" | "assistant";
  text: string;
  cites?: string[]; // 引用的来源 id，如 ["S1","S2"]
  sources?: Source[];
  meta?: string; // 检索条
  thinking_steps?: string[]; // 深度思考过程步骤（意图→检索→生成→校验），不含原始思维链
  /** 用户反馈，落库后可回填 */
  feedback?: "" | "up" | "down";
  retrieval_meta?: {
    summary: string;
    query: string;
    at: string;
    source_titles: string[];
    cite_count: number;
  } | null; // 检索元数据：摘要/来源/时间/引用数，不含思维链
};

export const SOURCES: Source[] = [
  {
    id: "S1",
    title: "计算机科学与技术本科人才培养方案",
    meta: "专业介绍 · 2024 级 · 第 2 页",
    score: 0.87,
    excerpt:
      "培养目标：本专业面向计算机应用领域，培养具备良好科学素养、工程实践能力和创新意识，能在企事业单位从事计算机系统开发、应用与维护的高素质应用型人才。",
  },
  {
    id: "S2",
    title: "信息科学与工程学院专业设置说明",
    meta: "专业介绍 · 学院官网",
    score: 0.81,
    excerpt:
      "计算机科学与技术专业主要面向数据结构、操作系统、计算机网络等核心课程，强调工程实践与系统能力培养。",
  },
  {
    id: "S3",
    title: "本科人才培养方案修订指导意见",
    meta: "政策制度 · 教务处",
    score: 0.73,
    excerpt:
      "各专业应明确培养目标与毕业要求，强化工程实践与创新能力培养，注重学科前沿与终身学习能力。",
  },
];

/** 奖学金回答专用来源（与回答正文自洽，避免演示时答非所引）。 */
const SCHOLARSHIP_SOURCE: Source = {
  id: "S1",
  title: "本科生奖学金评定办法",
  meta: "奖助学金 · 学工处 · 2024 版",
  score: 0.86,
  excerpt:
    "一等奖学金评定条件：学年综合测评成绩排名在本专业前 10%，且无不及格课程、无违纪处分记录；二等奖学金排名前 25%；三等奖学金排名前 45%。具体名额与金额以当年通知为准。",
};

export const CONVERSATIONS = [
  { id: "c1", title: "计算机专业培养目标", time: "今天 14:22", count: 3, group: "今天" },
  { id: "c2", title: "奖学金申请条件", time: "今天 11:08", count: 4, group: "今天" },
  { id: "c3", title: "考试作弊处理规定", time: "昨天", count: 1, group: "昨天" },
  { id: "c4", title: "转专业流程", time: "11-12", count: 2, group: "更早" },
];

export const SEED_MESSAGES: Message[] = [
  {
    role: "user",
    text: "计算机科学与技术专业的培养目标是什么？",
  },
  {
    role: "assistant",
    text:
      '该专业培养德智体美劳全面发展，掌握计算机科学与技术的基本理论、基本知识和基本技能，具备良好的工程实践能力与创新意识，能在企事业单位从事计算机系统开发、应用与维护的高素质应用型人才{{cite:S1}}。核心要求包括：掌握数据结构、操作系统、计算机网络等专业核心知识{{cite:S1}}；具备程序设计、系统分析与工程实践能力{{cite:S2}}；了解学科前沿，具备终身学习与团队协作能力{{cite:S3}}。',
    cites: ["S1", "S2", "S3"],
    sources: SOURCES,
    meta: "已检索 16 条 · 采信 3 条 · 引用校验通过 · 用时 42ms",
  },
];

/** 根据用户问题返回 mock 回答（演示用）。 */
export function mockAnswer(question: string): Message {
  const q = question.trim();
  if (!q) {
    return {
      role: "assistant",
      text: "你可以问我校园政策、办事流程，或者导入自己的聊天记录后提问。",
      cites: [],
      sources: [],
      meta: "无需检索",
    };
  }
  if (/培养目标|计算机/.test(q)) {
    return SEED_MESSAGES[1];
  }
  if (/奖学金/.test(q)) {
    return {
      role: "assistant",
      text:
        '根据《奖学金评定办法》，一等奖学金需满足：学年综合测评排名在专业前 10%，且无不及格课程、无违纪记录{{cite:S1}}。具体名额与金额以当年学工处通知为准，建议在评定季关注学院公告。',
      cites: ["S1"],
      sources: [SCHOLARSHIP_SOURCE],
      meta: "已检索 18 条 · 采信 1 条 · 引用校验通过 · 用时 1.9s",
    };
  }
  return {
    role: "assistant",
    text: `关于「${q}」，我先按校园知识库检索了相关来源。以下结论基于现有制度文件，若与最新通知不符，以学校官方发布为准。`,
    cites: [],
    sources: [],
    meta: "已检索 6 条 · 暂无高置信来源 · 建议补充附件正文",
  };
}

/** 把带 {{cite:S1}} 标记的文本渲染为带引用 chip 的片段。 */
export function splitCites(text: string): (string | { cite: string })[] {
  const parts: (string | { cite: string })[] = [];
  const re = /\{\{cite:([^}]+)\}\}/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    parts.push({ cite: m[1] });
    last = re.lastIndex;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}
