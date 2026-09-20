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
