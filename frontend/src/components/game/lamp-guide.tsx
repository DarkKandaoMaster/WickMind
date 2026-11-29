"use client";

// 场景里的小灯（施工-游戏 §1"小灯"）：站在左下角（地图上在右下角），旁边是字幕气泡。
// - 说话时张嘴（lib/voice.ts 的 talking），cheer 计数变了就跳两下；
// - 气泡里："按住问小灯"（按下即接通实时语音通话，components/lamp/call-overlay.tsx）+ 重听；点小灯本身也是通话；
//   不能通话（非 https 等）时点小灯改说 why_hint，并把原因写在气泡里。
// - onType：气泡里多一行输入框（"打字问小灯…"，回车 / 发送钮发出，输入法组合中不发），发出 = 打开游戏版问小灯界面（ask-screen.tsx）；
//   气泡收起时小灯旁边留一个"打字问"小胶囊（点了空着打开那个界面），任何时候都能打字问。
// - useLampCall(sessionId)：通话实例在手势里创建（iOS 只认手势里建的 AudioContext），开始前停掉小灯旁白；
//   CallSheet 把通话层套进游戏面板。

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { CallOverlay, useCallBlocked } from "@/components/lamp/call-overlay";
import { RealtimeCall } from "@/lib/realtime";
import { api } from "@/lib/api";
import { useLearning } from "@/store/learning";
import { stopVoice, useVoice } from "@/lib/voice";
import { useSpeech } from "@/lib/speech";
import { KeyboardIcon, LampFigure, MicIcon, SendIcon, SpeakerIcon } from "./icons";
import { cn } from "@/lib/utils";
import "./ask-screen.css";

let freeSession: { key: string; id: string } | null = null;

/** 地图 / 首页上的通话：没有上课会话，按当前学段开（并复用）一个自由提问会话，通话转写落在它里面 */
export async function freeCallSession(): Promise<string | null> {
  const { packId, profileId, textbookId } = useLearning.getState();
  const key = `${packId ?? ""}/${profileId ?? ""}`;
  if (freeSession?.key === key) return freeSession.id;
  try {
    const s = await api.createSession({ pack_id: packId, profile_id: profileId, textbook_id: textbookId });
    freeSession = { key, id: s.id };
    return s.id;
  } catch {
    return null;
  }
}

export function useLampCall(sessionId: string | null | (() => Promise<string | null>)) {
  const blocked = useCallBlocked();
  const [call, setCall] = useState<RealtimeCall | null>(null);
  const callRef = useRef<RealtimeCall | null>(null);
  useEffect(() => {
    callRef.current = call;
  }, [call]);
  // 离开页面挂断
  useEffect(() => () => callRef.current?.hangup(), []);

  const start = useCallback(async (): Promise<string | null> => {
    if (blocked) return blocked;
    if (callRef.current) return null;
    stopVoice();
    useSpeech.getState().stop();
    const sid = typeof sessionId === "function" ? await sessionId() : sessionId;
    if (!sid) return "小灯还没准备好，等一下再试";
    const c = new RealtimeCall(sid);
    callRef.current = c;
    setCall(c);
    void c.start();
    return null;
  }, [blocked, sessionId]);

  const close = useCallback(() => {
    callRef.current?.hangup();
    callRef.current = null;
    setCall(null);
  }, []);

  return { call, start, close, blocked };
}

export function CallSheet({ call, onClose }: { call: RealtimeCall | null; onClose: () => void }) {
  if (!call) return null;
  return (
    <div className="g-mask" onClick={(e) => e.target === e.currentTarget && call.hangup()}>
      <div className="g-call">
        <CallOverlay call={call} onClose={onClose} />
      </div>
    </div>
  );
}

interface LampGuideProps {
  teen: boolean;
  /** 站在右下角（地图） */
  right?: boolean;
  /** 字幕气泡里的话；null = 不显示气泡 */
  caption: string | null;
  onCaptionClose?: () => void;
  /** 点小灯本身 */
  onLampClick?: () => void;
  /** "按住问小灯"（缺省不显示） */
  onAsk?: () => void;
  /** 重听这句 */
  onReplay?: () => void;
  /** 变了就跳一下（做对 / 过关） */
  cheer?: number;
  /** 气泡底部的额外按钮 */
  extra?: ReactNode;
  /** 打字问小灯：带 text = 发出这句话；不带 = 空着打开问小灯界面。缺省不显示输入框 */
  onType?: (text?: string) => void;
  className?: string;
}

export function LampGuide({ teen, right, caption, onCaptionClose, onLampClick, onAsk, onReplay, cheer = 0, extra, onType, className }: LampGuideProps) {
  const talking = useVoice((s) => s.talking);
  const [hop, setHop] = useState(0);
  const first = useRef(cheer);
  useEffect(() => {
    if (cheer !== first.current) setHop((h) => h + 1);
  }, [cheer]);

  // 气泡里的输入框：字放在这里（气泡换字幕会重新挂载），正在打字时气泡不重播弹出动画、不丢焦点
  const [draft, setDraft] = useState("");
  const [focused, setFocused] = useState(false);
  const typing = focused || !!draft;
  // 气泡的 key：换字幕时重新挂载（重播弹出动画）；正在打字时先不换，免得输入框被换掉丢了焦点
  const [bubbleKey, setBubbleKey] = useState(caption);
  useEffect(() => {
    if (!typing) setBubbleKey(caption);
  }, [caption, typing]);
  const submit = () => {
    const t = draft.trim();
    if (!t || !onType) return;
    setDraft("");
    onType(t);
  };

  return (
    <div className={cn("g-lamp", right && "right", className)}>
      <button
        type="button"
        key={hop}
        className={cn("g-lamp-body", talking && "talk", hop > 0 && "cheer")}
        aria-label="小灯（点我和小灯说话）"
        title="点我和小灯说话"
        onClick={onLampClick}
      >
        <LampFigure />
      </button>
      {caption && (
        <div className="g-say" key={bubbleKey ?? ""}>
          <div className="who">
            小灯
            {onCaptionClose && (
              <button type="button" onClick={onCaptionClose} aria-label="收起小灯的话">
                收起
              </button>
            )}
          </div>
          <span role="status" aria-live="polite">
            {caption}
          </span>
          {(onAsk || onReplay || extra) && (
            <div className="acts">
              {onAsk && (
                <button
                  type="button"
                  className="g-ask"
                  onPointerDown={(e) => {
                    e.preventDefault();
                    onAsk();
                  }}
                  onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onAsk()}
                >
                  <MicIcon />
                  {teen ? "按住提问" : "按住问小灯"}
                </button>
              )}
              {onReplay && (
                <button type="button" className="g-ask ghost" onClick={onReplay} aria-label="再听一遍">
                  <SpeakerIcon />
                  再听
                </button>
              )}
              {extra}
            </div>
          )}
          {onType && (
            <div className="g-say-type">
              <input
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onFocus={() => setFocused(true)}
                onBlur={() => setFocused(false)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                    e.preventDefault();
                    submit();
                  }
                }}
                placeholder={teen ? "打字提问…" : "打字问小灯…"}
                aria-label="打字问小灯"
                enterKeyHint="send"
                maxLength={500}
              />
              <button type="button" onClick={draft.trim() ? submit : () => onType()} aria-label={draft.trim() ? "发送" : "打开问小灯"} title={draft.trim() ? "发送" : "打开问小灯"} className={cn(draft.trim() && "on")}>
                {draft.trim() ? <SendIcon /> : <KeyboardIcon />}
              </button>
            </div>
          )}
        </div>
      )}
      {!caption && onType && (
        <button type="button" className="g-type-pill" onClick={() => onType()} aria-label="打字问小灯">
          <KeyboardIcon />
          <span>{teen ? "打字提问" : "打字问"}</span>
        </button>
      )}
    </div>
  );
}
