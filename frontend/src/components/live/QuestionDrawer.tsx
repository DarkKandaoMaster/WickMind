"use client";

// 发题抽屉（从右侧盖住小灯栏）：三个来源 —— 备好的题（课堂里 draft 状态的题）/ 小灯出题（一句话 → generate → 预览）/ 手写；
// 选倒计时 30 / 60 / 90 秒 → open。屏幕是投给全班的，所以预览里答案默认盖住，点"看答案"才显示。

import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { answerKey, kindLabel, LETTERS, liveApi, liveErrorText, type LiveKind, type LiveOut, type LiveQuestion } from "@/lib/api-live";
import { QuestionCard } from "./QuestionCard";

export const SECONDS_CHOICES = [30, 60, 90] as const;

interface Props {
  live: LiveOut;
  /** 大屏当前演示的说明（meta.brief），出题时可附上当上下文 */
  contextBrief: string | null;
  initialTab?: Tab;
  onClose: () => void;
  onOpened: (q: LiveQuestion, seconds: number) => void;
  onChanged: () => void;
}

type Tab = "drafts" | "ai" | "manual";

const btn: CSSProperties = { height: 40, padding: "0 16px", borderRadius: 6, fontFamily: "inherit", fontSize: 14, cursor: "pointer" };
const primary: CSSProperties = { ...btn, border: 0, background: "var(--ink)", color: "#FFFFFF" };
const secondary: CSSProperties = { ...btn, border: "1px solid var(--btn-line)", background: "var(--panel)", color: "var(--ink)" };
const field: CSSProperties = {
  width: "100%",
  boxSizing: "border-box",
  padding: "8px 10px",
  borderRadius: 6,
  border: "1px solid var(--btn-line)",
  background: "var(--panel)",
  fontFamily: "inherit",
  fontSize: 14,
  color: "var(--ink)",
  lineHeight: 1.5,
};
const labelStyle: CSSProperties = { fontSize: 12, fontWeight: 500, color: "var(--ink-2)" };

export function QuestionDrawer({ live, contextBrief, initialTab, onClose, onOpened, onChanged }: Props) {
  const drafts = useMemo(() => (live.questions ?? []).filter((q) => q.status === "draft").sort((a, b) => (a.ord ?? 0) - (b.ord ?? 0)), [live.questions]);
  const [tab, setTab] = useState<Tab>(initialTab ?? (drafts.length ? "drafts" : "ai"));
  const [seconds, setSeconds] = useState<number>(60);
  const [selected, setSelected] = useState<LiveQuestion | null>(drafts[0] ?? null);
  const [generated, setGenerated] = useState<LiveQuestion | null>(null);
  const [reveal, setReveal] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // 小灯出题
  const [prompt, setPrompt] = useState("");
  const [extra, setExtra] = useState("");
  const [useBrief, setUseBrief] = useState(!!contextBrief);

  // 手写
  const [kind, setKind] = useState<LiveKind>("choice");
  const [stem, setStem] = useState("");
  const [opts, setOpts] = useState<string[]>(["", "", "", ""]);
  const [answer, setAnswer] = useState<string>("A");
  const [fillAnswer, setFillAnswer] = useState("");
  const [explanation, setExplanation] = useState("");

  useEffect(() => setReveal(false), [selected?.id, generated?.id, tab]);

  // Esc 关抽屉
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const current: LiveQuestion | null = tab === "drafts" ? selected : tab === "ai" ? generated : null;

  const manualValid =
    stem.trim().length > 0 &&
    (kind === "choice" ? opts.filter((o) => o.trim()).length >= 2 && !!opts[LETTERS.indexOf(answer)]?.trim() : kind === "truefalse" ? answer === "对" || answer === "错" : fillAnswer.trim().length > 0);

  const openQ = async (q: LiveQuestion) => {
    setBusy("open");
    setError(null);
    try {
      const opened = await liveApi.openQuestion(live.id, q.id, seconds);
      onOpened({ ...q, ...opened }, seconds);
    } catch (e) {
      setError(liveErrorText(e));
      onChanged();
    } finally {
      setBusy(null);
    }
  };

  const generate = async () => {
    setBusy("gen");
    setError(null);
    try {
      const ctx = [useBrief && contextBrief ? contextBrief : "", extra.trim()].filter(Boolean).join("\n\n");
      const q = await liveApi.generate(live.id, { prompt: prompt.trim() || undefined, context: ctx || undefined });
      setGenerated(q);
      onChanged();
    } catch (e) {
      setError(`小灯没出成：${liveErrorText(e)}`);
    } finally {
      setBusy(null);
    }
  };

  const saveManual = async (thenOpen: boolean) => {
    if (!manualValid) return;
    setBusy(thenOpen ? "open" : "save");
    setError(null);
    try {
      const cleanOpts = opts.map((o) => o.trim()).filter(Boolean);
      const ansIdx = LETTERS.indexOf(answer);
      // 选择题答案按字母提交（空选项被去掉后要重算字母）
      const keptBefore = opts.slice(0, ansIdx).filter((o) => o.trim()).length;
      const q = await liveApi.createQuestion(live.id, {
        kind,
        stem: stem.trim(),
        options: kind === "choice" ? cleanOpts : null,
        answer: kind === "choice" ? LETTERS[keptBefore] : kind === "truefalse" ? answer : fillAnswer.trim(),
        explanation: explanation.trim() || null,
        source: "teacher",
      });
      onChanged();
      if (thenOpen) {
        const opened = await liveApi.openQuestion(live.id, q.id, seconds);
        onOpened({ ...q, ...opened }, seconds);
      } else {
        setStem("");
        setOpts(["", "", "", ""]);
        setFillAnswer("");
        setExplanation("");
        setSelected(q);
        setTab("drafts");
      }
    } catch (e) {
      setError(liveErrorText(e));
    } finally {
      setBusy(null);
    }
  };

  const tabs: { id: Tab; label: string }[] = [
    { id: "drafts", label: `备好的题${drafts.length ? ` ${drafts.length}` : ""}` },
    { id: "ai", label: "小灯出题" },
    { id: "manual", label: "手写" },
  ];

  return (
    <div role="dialog" aria-label="发题" style={{ position: "absolute", top: 0, right: 0, bottom: 0, width: 480, maxWidth: "100%", zIndex: 20, background: "var(--panel)", borderLeft: "1px solid var(--line)", boxShadow: "-12px 0 32px rgba(22,33,59,.12)", display: "flex", flexDirection: "column" }}>
      <div style={{ flex: "none", height: 52, display: "flex", alignItems: "center", padding: "0 8px 0 20px", borderBottom: "1px solid var(--line-soft)" }}>
        <span style={{ fontSize: 16, fontWeight: 700 }}>发题</span>
        <button type="button" aria-label="关闭" onClick={onClose} style={{ marginLeft: "auto", width: 40, height: 40, border: 0, background: "transparent", borderRadius: 6, cursor: "pointer", display: "inline-flex", alignItems: "center", justifyContent: "center" }}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#5A6478" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>

      <nav aria-label="题目来源" style={{ flex: "none", display: "flex", gap: 2, padding: "0 20px", borderBottom: "1px solid var(--line)" }}>
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-pressed={tab === t.id}
            onClick={() => setTab(t.id)}
            style={{
              height: 42,
              padding: "0 12px",
              border: 0,
              borderBottom: `2px solid ${tab === t.id ? "var(--ink)" : "transparent"}`,
              marginBottom: -1,
              background: "transparent",
              fontFamily: "inherit",
              fontSize: 14,
              fontWeight: tab === t.id ? 500 : 400,
              color: tab === t.id ? "var(--ink)" : "var(--ink-2)",
              cursor: "pointer",
            }}
          >
            {t.label}
          </button>
        ))}
      </nav>

      <div style={{ flex: 1, minHeight: 0, overflowY: "auto", padding: 20, display: "flex", flexDirection: "column", gap: 16 }}>
        {tab === "drafts" &&
          (drafts.length === 0 ? (
            <div style={{ fontSize: 14, color: "var(--ink-2)", lineHeight: 1.8 }}>这节课还没有备好的题。可以让小灯出一道，或者手写一道。</div>
          ) : (
            <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 8 }}>
              {drafts.map((q) => (
                <li key={q.id}>
                  <button
                    type="button"
                    aria-pressed={selected?.id === q.id}
                    onClick={() => setSelected(q)}
                    style={{
                      width: "100%",
                      display: "flex",
                      alignItems: "center",
                      gap: 10,
                      minHeight: 48,
                      padding: "8px 12px",
                      borderRadius: 6,
                      border: `1px solid ${selected?.id === q.id ? "var(--ink)" : "var(--line)"}`,
                      background: selected?.id === q.id ? "var(--chip)" : "var(--panel)",
                      fontFamily: "inherit",
                      fontSize: 14,
                      color: "var(--ink)",
                      textAlign: "left",
                      cursor: "pointer",
                    }}
                  >
                    <span style={{ flex: "none", fontSize: 12, padding: "2px 8px", borderRadius: 4, background: q.source === "ai" ? "var(--amber-soft)" : "var(--chip)", color: q.source === "ai" ? "var(--amber-deep)" : "var(--ink)" }}>
                      {q.source === "ai" ? "小灯" : "老师"}
                    </span>
                    <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{q.stem}</span>
                    <span style={{ flex: "none", fontSize: 12, color: "var(--ink-2)" }}>{kindLabel(q.kind)}</span>
                  </button>
                </li>
              ))}
            </ul>
          ))}

        {tab === "ai" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <label htmlFor="gen-prompt" style={labelStyle}>
              想考什么（一句话）
            </label>
            <textarea id="gen-prompt" rows={2} value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="比如：出一道选择题，考刚讲的那个性质" style={{ ...field, resize: "vertical" }} />
            <label htmlFor="gen-extra" style={labelStyle}>
              课件这一页的文字（可选）
            </label>
            <textarea id="gen-extra" rows={3} value={extra} onChange={(e) => setExtra(e.target.value)} style={{ ...field, resize: "vertical" }} />
            {contextBrief && (
              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, color: "var(--ink)" }}>
                <input type="checkbox" checked={useBrief} onChange={(e) => setUseBrief(e.target.checked)} />
                附上大屏上这段演示的内容
              </label>
            )}
            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" onClick={generate} disabled={busy === "gen"} style={{ ...(generated ? secondary : primary), opacity: busy === "gen" ? 0.6 : 1 }}>
                {busy === "gen" ? "小灯在出题…" : generated ? "换一道" : "让小灯出一道"}
              </button>
            </div>
          </div>
        )}

        {tab === "manual" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <span style={labelStyle}>题型</span>
            <div style={{ display: "flex", gap: 8 }}>
              {(["choice", "truefalse", "fill"] as LiveKind[]).map((k) => (
                <button
                  key={k}
                  type="button"
                  aria-pressed={kind === k}
                  onClick={() => {
                    setKind(k);
                    setAnswer(k === "truefalse" ? "对" : "A");
                  }}
                  style={{ ...btn, height: 32, padding: "0 12px", fontSize: 13, border: `1px solid ${kind === k ? "var(--ink)" : "var(--btn-line)"}`, background: kind === k ? "var(--ink)" : "var(--panel)", color: kind === k ? "#FFFFFF" : "var(--ink)" }}
                >
                  {kindLabel(k)}
                </button>
              ))}
            </div>
            <label htmlFor="m-stem" style={labelStyle}>
              题干
            </label>
            <textarea id="m-stem" rows={3} value={stem} onChange={(e) => setStem(e.target.value)} style={{ ...field, resize: "vertical" }} />
            {kind === "choice" && (
              <>
                <span style={labelStyle}>选项（点字母设为正确答案）</span>
                {opts.map((o, i) => (
                  <div key={i} style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <button
                      type="button"
                      aria-label={`把 ${LETTERS[i]} 设为正确答案`}
                      aria-pressed={answer === LETTERS[i]}
                      onClick={() => setAnswer(LETTERS[i])}
                      style={{ flex: "none", width: 32, height: 32, borderRadius: 16, border: `1px solid ${answer === LETTERS[i] ? "var(--amber)" : "var(--btn-line)"}`, background: answer === LETTERS[i] ? "var(--amber)" : "var(--panel)", fontFamily: "ui-monospace, Consolas, monospace", fontWeight: 700, color: "var(--ink)", cursor: "pointer" }}
                    >
                      {LETTERS[i]}
                    </button>
                    <input aria-label={`选项 ${LETTERS[i]}`} value={o} onChange={(e) => setOpts((a) => a.map((x, j) => (j === i ? e.target.value : x)))} style={{ ...field, height: 36 }} />
                    {opts.length > 2 && (
                      <button
                        type="button"
                        aria-label={`删掉选项 ${LETTERS[i]}`}
                        onClick={() => {
                          setOpts((a) => a.filter((_, j) => j !== i));
                          setAnswer("A");
                        }}
                        style={{ flex: "none", width: 32, height: 32, border: 0, background: "transparent", color: "var(--ink-2)", cursor: "pointer", fontSize: 16 }}
                      >
                        ×
                      </button>
                    )}
                  </div>
                ))}
                {opts.length < 6 && (
                  <button type="button" onClick={() => setOpts((a) => [...a, ""])} style={{ ...secondary, height: 32, fontSize: 13, alignSelf: "flex-start" }}>
                    加一个选项
                  </button>
                )}
              </>
            )}
            {kind === "truefalse" && (
              <div style={{ display: "flex", gap: 8 }}>
                {["对", "错"].map((v) => (
                  <button key={v} type="button" aria-pressed={answer === v} onClick={() => setAnswer(v)} style={{ ...btn, height: 36, border: `1px solid ${answer === v ? "var(--amber)" : "var(--btn-line)"}`, background: answer === v ? "var(--amber-soft)" : "var(--panel)", color: "var(--ink)" }}>
                    答案：{v === "对" ? "正确" : "错误"}
                  </button>
                ))}
              </div>
            )}
            {kind === "fill" && (
              <>
                <label htmlFor="m-fill" style={labelStyle}>
                  答案
                </label>
                <input id="m-fill" value={fillAnswer} onChange={(e) => setFillAnswer(e.target.value)} style={{ ...field, height: 36 }} />
              </>
            )}
            <label htmlFor="m-exp" style={labelStyle}>
              解析（可选，收卷后学生能看到）
            </label>
            <textarea id="m-exp" rows={2} value={explanation} onChange={(e) => setExplanation(e.target.value)} style={{ ...field, resize: "vertical" }} />
            <button type="button" disabled={!manualValid || !!busy} onClick={() => saveManual(false)} style={{ ...secondary, alignSelf: "flex-start", opacity: !manualValid ? 0.5 : 1 }}>
              {busy === "save" ? "存着…" : "先存起来"}
            </button>
          </div>
        )}

        {current && (
          <section aria-label="预览" style={{ display: "flex", flexDirection: "column", gap: 12, padding: 16, borderRadius: 8, border: "1px solid var(--line)", background: "var(--bg)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span style={{ fontSize: 14, fontWeight: 700 }}>预览</span>
              <button type="button" aria-pressed={reveal} onClick={() => setReveal((r) => !r)} style={{ ...secondary, height: 28, padding: "0 10px", fontSize: 12, marginLeft: "auto" }}>
                {reveal ? "盖住答案" : "看答案"}
              </button>
            </div>
            <QuestionCard q={current} variant="preview" reveal={reveal} correctKey={answerKey(current, current.answer)} />
            {reveal && current.explanation && <div style={{ fontSize: 13, color: "var(--ink-2)", lineHeight: 1.7 }}>解析：{current.explanation}</div>}
          </section>
        )}

        {error && <div style={{ fontSize: 13, color: "var(--bad)" }}>{error}</div>}
      </div>

      <div style={{ flex: "none", padding: "14px 20px", borderTop: "1px solid var(--line-soft)", display: "flex", alignItems: "center", gap: 10 }}>
        <span style={labelStyle}>倒计时</span>
        <div role="group" aria-label="倒计时" style={{ display: "flex", border: "1px solid var(--btn-line)", borderRadius: 6, overflow: "hidden" }}>
          {SECONDS_CHOICES.map((s) => (
            <button key={s} type="button" aria-pressed={seconds === s} onClick={() => setSeconds(s)} style={{ height: 36, minWidth: 52, border: 0, borderRight: s !== 90 ? "1px solid var(--btn-line)" : 0, background: seconds === s ? "var(--ink)" : "var(--panel)", color: seconds === s ? "#FFFFFF" : "var(--ink)", fontFamily: "ui-monospace, Consolas, monospace", fontSize: 14, cursor: "pointer" }}>
              {s}s
            </button>
          ))}
        </div>
        <button
          type="button"
          disabled={!!busy || (tab === "manual" ? !manualValid : !current)}
          onClick={() => (tab === "manual" ? saveManual(true) : current && openQ(current))}
          style={{ ...primary, marginLeft: "auto", opacity: busy || (tab === "manual" ? !manualValid : !current) ? 0.5 : 1 }}
        >
          {busy === "open" ? "发送中…" : "发给全班"}
        </button>
      </div>
    </div>
  );
}
