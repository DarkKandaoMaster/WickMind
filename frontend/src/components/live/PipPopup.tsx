"use client";

// /teacher/live/pip：浏览器不支持 Document PiP 时 window.open 出来的小弹窗（360×120）。
// 自己每 2 s 拉课堂状态；小灯最新一句从主窗口经 BroadcastChannel 拿；"放大"让主窗口回到前台，"发题"直接 open 下一道备好的题（60 s）。

import { useCallback, useEffect, useState } from "react";
import { liveApi, liveErrorText, type LiveOut, type LiveResults } from "@/lib/api-live";
import { LIVE_CHANNEL, nextDraft, PipBar, useQuestionLine, type LiveChannelMsg } from "./PipHost";

export function PipPopup({ liveId }: { liveId: string | null }) {
  const [live, setLive] = useState<LiveOut | null>(null);
  const [results, setResults] = useState<LiveResults | null>(null);
  const [lastLine, setLastLine] = useState("");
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
    if (!live) return;
    if (qOpen) return focusMain();
    if (!draft) {
      chan?.postMessage({ type: "drawer" } satisfies LiveChannelMsg);
      focusMain();
      return;
    }
    try {
      await liveApi.openQuestion(live.id, draft.id, 60);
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
        lastLine={lastLine}
        issueLabel={qOpen ? "看统计" : draft ? "发题" : "出题"}
        issueDisabled={!live}
        onIssue={() => void issue()}
        onFocus={focusMain}
      />
    </div>
  );
}
