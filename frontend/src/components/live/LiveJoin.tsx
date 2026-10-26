"use client";

// 扫码进课堂（主窗口 join 视图）：大二维码 + 本班学生邀请码大字 + 网址文字。
// 二维码内容 = `${location.origin}/register?code=<学生邀请码>&next=/live`：没注册的同学扫了注册（邀请码已预填，注册即进班）后直接到课堂答题页；
// 已登录的同学打开同一个地址会被注册页直接送去 /live。邀请码取本班还能用的学生码（GET /api/teacher/classes/{id}/invites），
// 没有就 POST 生成一个。二维码用 qrcode 包在本地生成（不走 CDN）。

import { useCallback, useEffect, useState } from "react";
import QRCode from "qrcode";
import { liveApi, liveErrorText, parseServerTime, type LiveInvite } from "@/lib/api-live";
import { bigBtn } from "./LiveStats";
import { LiveMascot, MONO } from "./tokens";

function usable(i: LiveInvite): boolean {
  if (i.role !== "student" || i.disabled) return false;
  if ((i.remaining ?? i.max_uses - i.used_count) <= 0) return false;
  const exp = parseServerTime(i.expires_at);
  return exp === null || exp > Date.now() + 60_000;
}

/** 本班可用的学生邀请码：有就用，没有就生成一个 */
export function useJoinInvite(classId: string | null, enabled: boolean) {
  const [code, setCode] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!classId) return;
    setError(null);
    try {
      const list = await liveApi.classInvites(classId);
      const ok = list.filter(usable).sort((a, b) => (b.remaining ?? b.max_uses - b.used_count) - (a.remaining ?? a.max_uses - a.used_count))[0];
      setCode(ok ? ok.code : (await liveApi.createClassInvite(classId)).code);
    } catch (e) {
      setError(liveErrorText(e));
    }
  }, [classId]);

  useEffect(() => {
    if (enabled && !code) void load();
  }, [enabled, code, load]);

  return { code, error, reload: load };
}

export function joinUrl(code: string): string {
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  return `${origin}/register?code=${encodeURIComponent(code)}&next=/live`;
}

export function JoinProjection({ code, error, onRetry, onBack }: { code: string | null; error: string | null; onRetry: () => void; onBack: () => void }) {
  const [qr, setQr] = useState<string | null>(null);
  const url = code ? joinUrl(code) : null;
  const host = typeof window !== "undefined" ? window.location.host : "";

  useEffect(() => {
    if (!url) return;
    let alive = true;
    QRCode.toDataURL(url, { errorCorrectionLevel: "M", margin: 1, width: 720, color: { dark: "#16213B", light: "#FFFFFF" } })
      .then((d) => alive && setQr(d))
      .catch(() => alive && setQr(null));
    return () => {
      alive = false;
    };
  }, [url]);

  return (
    <section style={{ flex: 1, minHeight: 0, display: "flex", alignItems: "stretch", gap: 20 }}>
      <div style={{ flex: "0 1 auto", aspectRatio: "1 / 1", maxWidth: "52%", minWidth: 280, background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, padding: 24, boxSizing: "border-box", display: "flex", alignItems: "center", justifyContent: "center" }}>
        {qr ? (
          // eslint-disable-next-line @next/next/no-img-element -- data: URL 的二维码，不走图片优化
          <img src={qr} alt="扫码进课堂" style={{ width: "100%", height: "100%", objectFit: "contain", imageRendering: "pixelated" }} />
        ) : (
          <span style={{ fontSize: 18, color: "var(--ink-2)" }}>{error ? "二维码没生成出来" : "正在生成二维码…"}</span>
        )}
      </div>
      <div style={{ flex: 1, minWidth: 0, background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 8, padding: "36px 40px", display: "flex", flexDirection: "column", gap: 24 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <LiveMascot size={48} />
          <span style={{ fontSize: 40, fontWeight: 700 }}>扫码进课堂</span>
        </div>
        <ol style={{ margin: 0, paddingLeft: 28, fontSize: 22, lineHeight: 1.9, color: "var(--ink)" }}>
          <li>手机扫左边的二维码</li>
          <li>填姓名、用户名、密码（邀请码已经填好）</li>
          <li>注册完自动进入课堂，等老师发题</li>
        </ol>
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <span style={{ fontSize: 18, color: "var(--ink-2)" }}>邀请码</span>
          <span style={{ fontFamily: MONO, fontSize: 72, fontWeight: 700, letterSpacing: "0.08em", lineHeight: 1.1 }}>{code ? `${code.slice(0, 4)} ${code.slice(4)}` : "––––"}</span>
        </div>
        <div style={{ fontSize: 18, color: "var(--ink-2)", lineHeight: 1.8 }}>
          扫不了码：打开 <span style={{ fontFamily: MONO, color: "var(--ink)", fontWeight: 700 }}>{host}/register</span> 输入邀请码
          <br />
          已经注册过：直接打开 <span style={{ fontFamily: MONO, color: "var(--ink)", fontWeight: 700 }}>{host}/live</span>
        </div>
        {error && (
          <div style={{ fontSize: 14, color: "var(--bad)" }}>
            邀请码取不到：{error}
            <button type="button" onClick={onRetry} style={{ ...bigBtn, height: 32, marginLeft: 10 }}>
              再试一次
            </button>
          </div>
        )}
        <div style={{ flex: 1 }} />
        <div>
          <button type="button" onClick={onBack} style={bigBtn}>
            回到演示
          </button>
        </div>
      </div>
    </section>
  );
}
