// 强制登录（阶段三 P3-1）：页面请求没有 wm_session Cookie 就 302 到 /login?next=<原路径>。
// 只看 Cookie 在不在；Cookie 失效（过期 / 被注销）由接口 401 兜底（lib/api.ts 的 401 钩子跳登录）。
// /api/*、/_next/*、字体图标等静态文件不经过这里（见下面的 matcher）；/login、/register 本身放行。

import { NextResponse, type NextRequest } from "next/server";

const SESSION_COOKIE = "wm_session";
const PUBLIC_PATHS = new Set(["/login", "/register"]);

/** 跳转用的站点根：host 取请求头（X-Forwarded-Host 优先，再 Host）。服务器上 next start 绑的是 127.0.0.1
 *  再经 frp 转出去，req.nextUrl 的 host 是 localhost:3000，直接 clone 会把用户跳到自己电脑的 localhost。
 *  Next 要求 Location 是绝对地址（相对地址会报 Invalid URL），所以手动拼。 */
function origin(req: NextRequest): string {
  const host = req.headers.get("x-forwarded-host") ?? req.headers.get("host") ?? req.nextUrl.host;
  const proto = req.headers.get("x-forwarded-proto") ?? req.nextUrl.protocol.replace(":", "");
  return `${proto}://${host}`;
}

export function middleware(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  if (PUBLIC_PATHS.has(pathname)) return NextResponse.next();
  // 旧的学习地图 /map 并进了"我的进度"
  if (pathname === "/map" || pathname === "/map/") return NextResponse.redirect(new URL("/progress", origin(req)), 302);
  if (req.cookies.get(SESSION_COOKIE)?.value) return NextResponse.next();

  const target = new URL("/login", origin(req));
  target.searchParams.set("next", pathname + search);
  return NextResponse.redirect(target, 302);
}

export const config = {
  // 排除：接口代理、Next 内部资源、带扩展名的静态文件（favicon.ico / icon.svg / fonts/*.woff2 …）
  matcher: ["/((?!api/|_next/|fonts/|favicon\\.ico|icon\\.svg|.*\\.[A-Za-z0-9]+$).*)"],
};
