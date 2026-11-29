// POST /api/lesson/activity 透传（不走 next.config.ts 的 rewrites）：学习资料"让小灯现做一份"要调模型，
// 可能超过 rewrites 代理的默认超时（约 30 s）。这里用 fetch 原样转发，不含业务逻辑。

const BACKEND = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

export const dynamic = "force-dynamic";
export const maxDuration = 300;

export async function POST(req: Request) {
  const upstream = await fetch(`${BACKEND}/api/lesson/activity`, {
    method: "POST",
    // 登录态在 cookie 里（wm_session），透传时必须带上
    headers: { "Content-Type": "application/json", cookie: req.headers.get("cookie") ?? "" },
    body: await req.text(),
    signal: req.signal,
  });
  return new Response(upstream.body, {
    status: upstream.status,
    headers: { "Content-Type": upstream.headers.get("content-type") ?? "application/json" },
  });
}
