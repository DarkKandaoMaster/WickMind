// 学段只是 pack.yaml 里的 profile，前端只认 profile.theme：换主题色 + 吉祥物表情。
// 颜色定义在 globals.css 的 [data-theme=...] 里；这里只放表情与文案。

const MASCOTS: Record<string, string> = {
  sunrise: "🌞",
  meadow: "🌱",
  ocean: "🐬",
  graphite: "🧠",
};

export function mascotFor(theme: string | undefined): string {
  return (theme && MASCOTS[theme]) || "💡";
}
