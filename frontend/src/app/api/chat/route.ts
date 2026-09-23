// 只有这一个接口不走 next.config.ts 的 rewrites：rewrites 代理会把 SSE 整段缓冲，
// 首字要等到全部生成完。这里用 fetch 把后端的流原样管道回去，不含任何业务逻辑。

const BACKEND = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

export const dynamic = "force-dynamic";

export async function POST(req: Request) {
  const upstream = await fetch(`${BACKEND}/api/chat`, {
    method: "POST",
    // 登录态在 cookie 里（wm_session），透传时必须带上，否则后端把请求当成未登录
    headers: { "Content-Type": "application/json", cookie: req.headers.get("cookie") ?? "" },
    body: await req.text(),
    signal: req.signal,
  });

  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": upstream.headers.get("content-type") ?? "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
