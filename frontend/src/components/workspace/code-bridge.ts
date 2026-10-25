// 编程题 iframe ↔ 后端的代发（方案 §5.4 / §10.3）。
// 工作区 iframe 是 sandbox 无 same-origin（origin = "null"），直接 fetch 后端带不上登录 Cookie，
// 所以运行器 postMessage 请求，由父页面（workspace-panel）调 /api/code/run|submit，再把结果 postMessage 回去：
//
//   iframe → 父页面  {type: "CODE_RUN",    id, code, lang: "c"|"cpp"|"py", stdin}
//   iframe → 父页面  {type: "CODE_SUBMIT", id, code, lang}
//   父页面 → iframe  {type: "CODE_RESULT", id, kind: "run"|"submit", result}     成功（result = RunResult / JudgeResult，去掉 lesson / mastery）
//   父页面 → iframe  {type: "CODE_RESULT", id, kind, error: "中文原因"}           请求失败（网络 / 4xx / 5xx）
//
// submit 回包里的 lesson 交给 chat store（reportCodeSubmit），与练习结算覆盖本地进度同一条路。

import { api, type JudgeResult } from "@/lib/api";

/** 编程题语言：c / cpp / py（Python）；iframe 发来别的值一律按 cpp */
export type CodeLang = "c" | "cpp" | "py";

export interface CodeRequest {
  type: "CODE_RUN" | "CODE_SUBMIT";
  id: string;
  code: string;
  lang: CodeLang;
  stdin: string;
}

const MAX_CODE = 200_000;
const MAX_STDIN = 1_000_000;

/** 校验 iframe 发来的 CODE_RUN / CODE_SUBMIT；不合法返回 null（直接忽略） */
export function parseCodeRequest(data: unknown): CodeRequest | null {
  if (!data || typeof data !== "object") return null;
  const d = data as Record<string, unknown>;
  if (d.type !== "CODE_RUN" && d.type !== "CODE_SUBMIT") return null;
  if (typeof d.id !== "string" || !d.id || d.id.length > 80) return null;
  if (typeof d.code !== "string" || d.code.length > MAX_CODE) return null;
  const lang: CodeLang = d.lang === "c" || d.lang === "py" ? d.lang : "cpp";
  const stdin = typeof d.stdin === "string" ? d.stdin.slice(0, MAX_STDIN) : "";
  return { type: d.type, id: d.id, code: d.code, lang, stdin };
}

/** 后端的错误信息（"422 …"）收拾成给学生看的一句话 */
function errorText(e: unknown): string {
  const msg = e instanceof Error ? e.message : String(e);
  const m = /^(\d{3}) ([\s\S]*)$/.exec(msg);
  if (!m) return "连不上服务器，请稍后再试。";
  const [, code, detail] = m;
  if (code === "404") return detail.includes("编程题") ? "这道题在服务器上找不到了，请让小灯重新出一道。" : "找不到这个会话。";
  if (code === "401" || code === "403") return "登录状态失效了，请重新登录后再试。";
  if (code === "422") return "代码或输入太长了。";
  return `服务器出错了（${code}）。`;
}

/**
 * 处理一条代码请求并把结果回发给 iframe。
 * sessionId 为空（还没加载会话）时提交直接报错；运行不需要会话。
 */
export async function handleCodeRequest(
  req: CodeRequest,
  ctx: { target: Window; sessionId: string | null; artifactId: string; onSubmitted?: (res: JudgeResult) => void },
): Promise<void> {
  const kind = req.type === "CODE_RUN" ? "run" : "submit";
  const reply = (body: { result?: unknown; error?: string }) => {
    try {
      ctx.target.postMessage({ type: "CODE_RESULT", id: req.id, kind, ...body }, "*");
    } catch {
      /* iframe 已经换掉了 */
    }
  };
  try {
    if (kind === "run") {
      const result = await api.code.run({ code: req.code, lang: req.lang, stdin: req.stdin });
      reply({ result });
      return;
    }
    if (!ctx.sessionId) {
      reply({ error: "会话还没加载好，请稍后再提交。" });
      return;
    }
    const res = await api.code.submit({ session_id: ctx.sessionId, artifact_id: ctx.artifactId, code: req.code, lang: req.lang });
    const { lesson: _lesson, mastery: _mastery, ...result } = res;
    void _lesson;
    void _mastery;
    reply({ result });
    ctx.onSubmitted?.(res);
  } catch (e) {
    reply({ error: errorText(e) });
  }
}
