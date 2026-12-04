/**
 * 校园智能助手 API 客户端 —— 统一出口。
 * 实现按域拆分：apiCore（请求基础）/ apiAuth / apiChat / apiMisc，
 * 业务代码继续从这里 import，保持 `import { xxx } from "@/lib/api"` 不变。
 */
export * from "./apiCore";
export * from "./apiAuth";
export * from "./apiChat";
export * from "./apiMisc";
