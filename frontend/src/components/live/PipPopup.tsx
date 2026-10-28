"use client";

// /teacher/live/pip：浏览器不支持 Document PiP 时 window.open 出来的小弹窗（360×120）。只有迷你条，没有课堂控制台
// （控制台要和主窗口共用一棵 React 树，普通弹窗做不到）。
// 自己每 2 s 拉课堂状态；小灯最新一句从主窗口经 BroadcastChannel 拿；"主窗口"让主窗口回到前台。
// "发题"：有备好的题就直接 open 下一道（60 s），不切窗口；没有备好的题时不再假装能出题（以前等于"放大"），
// 只在弹窗里提示"这个浏览器开不了浮窗控制台，请回主窗口发题"——要不要切回主窗口由老师自己点"主窗口"。

import { useCallback, useEffect, useState } from "react";
import { liveApi, liveErrorText, type LiveOut, type LiveResults } from "@/lib/api-live";
import { LIVE_CHANNEL, nextDraft, PipBar, useQuestionLine, type LiveChannelMsg } from "./PipHost";

const NO_CONSOLE_HINT = "备好的题发完了。这个浏览器开不了浮窗控制台，请回主窗口发题（点“主窗口”）。";

export function PipPopup({ liveId }: { liveId: string | null }) {
  const [live, setLive] = useState<LiveOut | null>(null);
  const [results, setResults] = useState<LiveResults | null>(null);
  const [lastLine, setLastLine] = useState("");
  const [hint, setHint] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [chan, setChan] = useState<BroadcastChannel | null>(null);

  const load = useCallback(async () => {
    if (!liveId) return;
    try {
      const l = await liveApi.get(liveId);
      setLive(l);
      setErr(null);
      if (l.question?.status === "open") {
        try {
          setResults(await liveApi.results(l.id, l.question.id));
        } catch {
          /* ignore */
        }
      }
    } catch (e) {
      setErr(liveErrorText(e));
    }
  }, [liveId]);

  useEffect(() => {
    void load();
    const t = window.setInterval(load, 2000);
    return () => window.clearInterval(t);
  }, [load]);

  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = new BroadcastChannel(LIVE_CHANNEL);
    ch.onmessage = (e: MessageEvent<LiveChannelMsg>) => {
      if (e.data?.type === "snapshot" && e.data.liveId === liveId) setLastLine(e.data.lastLine);
    };
    if (liveId) ch.postMessage({ type: "hello", liveId } satisfies LiveChannelMsg);
    setChan(ch);
    return () => ch.close();
  }, [liveId]);

  // 提示 8 s 后收起
  useEffect(() => {
    if (!hint) return;
    const t = window.setTimeout(() => setHint(null), 8000);
    return () => window.clearTimeout(t);
  }, [hint]);

  const focusMain = useCallback(() => {
    try {
      window.opener?.focus();
    } catch {
      /* ignore */
    }
    chan?.postMessage({ type: "focus" } satisfies LiveChannelMsg);
  }, [chan]);

  const qOpen = live?.question?.status === "open";
  const qLine = useQuestionLine(live, qOpen ? (results?.answered ?? live?.question?.answered ?? null) : null);
  const draft = nextDraft(live);

  const issue = async () => {
    if (!live || qOpen) return;
    if (!draft) {
      setHint(NO_CONSOLE_HINT);
      return;
    }
    try {
      await liveApi.openQuestion(live.id, draft.id, 60);
      setHint(null);
      await load();
    } catch (e) {
      setErr(liveErrorText(e));
    }
  };

  return (
    <div style={{ position: "fixed", inset: 0, zIndex: 50 }}>
      <PipBar
        title={live?.title || (err ? err : "课堂")}
        online={live?.online ?? null}
        questionLine={liveId ? qLine : { text: "没有课堂", urgent: false }}
        lastLine={hint ?? (err && live ? err : lastLine)}
        actions={[
          {
            label: draft ? "发下一道备好的题" : "发题",
            primary: true,
            disabled: !live || qOpen,
            title: qOpen ? "这道题还没收卷" : draft ? `60 秒：${draft.stem}` : undefined,
            onClick: () => void issue(),
          },
          { label: "主窗口", onClick: focusMain, end: true, title: "回到课堂主窗口" },
        ]}
      />
    </div>
  );
}
