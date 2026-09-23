// 等待态的时长估计：后端 status 事件给出 config/settings.toml 的预计秒数，
// 这里用本机最近 5 次实际耗时的中位数自适应（localStorage，按模态分开存）。

const KEY = "wickmind.durations";
const KEEP = 5;

type Store = Record<string, number[]>;

function read(): Store {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Store) : {};
  } catch {
    return {};
  }
}

export function recordDuration(modality: string, seconds: number) {
  if (!Number.isFinite(seconds) || seconds <= 0) return;
  try {
    const store = read();
    store[modality] = [...(store[modality] ?? []), Math.round(seconds)].slice(-KEEP);
    localStorage.setItem(KEY, JSON.stringify(store));
  } catch {
    /* 私密模式等存不了就用配置值 */
  }
}

/** 预计秒数：有历史用中位数，否则用后端给的配置值 */
export function expectedSeconds(modality: string | undefined, fallback: number | null | undefined): number | null {
  if (modality) {
    const xs = [...(read()[modality] ?? [])].sort((a, b) => a - b);
    if (xs.length > 0) return xs[Math.floor(xs.length / 2)];
  }
  return fallback ?? null;
}

/** 超过这个秒数没有结果就提示"再试一次 / 换个方式讲" */
export const TIMEOUT_SECONDS = 60;
/** 预计 ≥ 这个秒数才展开阶段步骤 + 工作区骨架；更短的只用单行状态 */
export const EXPANDED_THRESHOLD = 20;

/** 流式生成器按字符数算进度时的封顶（写完到产物落地之间还要清洗、落库） */
export const PARTIAL_CAP = 92;

/** 已写 / 估计总量 → 百分比，封顶 PARTIAL_CAP；构思阶段（0 字）给 2% 让进度条有个起点 */
export function partialPercent(p: { chars: number; estimated_total: number }): number {
  if (!p.estimated_total || p.chars <= 0) return 2;
  return Math.min(PARTIAL_CAP, Math.max(2, Math.round((p.chars / p.estimated_total) * 100)));
}

/** 12345 → "12.3k"；不到 1000 原样 */
export function formatK(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

/** 纸面右上角 / 进度条旁的计数："已写 8.2k / ≈13k" */
export function writtenCounter(p: { chars: number; estimated_total: number }): string {
  const total = p.estimated_total >= 1000 ? `${Math.round(p.estimated_total / 100) / 10}k` :String(p.estimated_total);
  return `已写 ${formatK(p.chars)} / ≈${total}`;
}
