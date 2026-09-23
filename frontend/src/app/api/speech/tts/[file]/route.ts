// 朗读的 mp3 是后端边合成边发的 chunked 流；rewrites 代理会整段缓冲（和 /api/chat 的 SSE 一样），
// 所以这里也用 fetch 把流原样管道回去，浏览器 <audio> 才能像听电台一样边收边播。

const BACKEND = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

export const dynamic = "force-dynamic";

export async function GET(req: Request, { params }: { params: Promise<{ file: string }> }) {
  const { file } = await params;
  const upstream = await fetch(`${BACKEND}/api/speech/tts/${encodeURIComponent(file)}`, {
    headers: { cookie: req.headers.get("cookie") ?? "" },
    signal: req.signal,
  });
  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": upstream.headers.get("content-type") ?? "audio/mpeg",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
