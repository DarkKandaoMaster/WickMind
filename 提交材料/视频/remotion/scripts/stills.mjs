// 从底片抽整帧给动画镜头当"真实产物缩略图"：node scripts/stills.mjs
// 输出 public/stills/<秒>.png（整帧 1920×1080；组件里用 <Img> + CSS 裁出右侧纸面区域）。
// s04 用 95 / 172 / 352 / 261 / 398 s，s19 用 29 / 128 / 172 / 181 / 190 s；s17 复用 s04 的四张。
import { mkdirSync } from "node:fs";
import { spawnSync } from "node:child_process";

const TIMES = [29, 95, 128, 172, 181, 190, 261, 352, 398];
mkdirSync("public/stills", { recursive: true });
let failed = 0;
for (const t of TIMES) {
  const r = spawnSync(
    "ffmpeg",
    ["-hide_banner", "-loglevel", "error", "-y", "-ss", String(t), "-i", "public/footage/demo-real.mp4", "-frames:v", "1", `public/stills/${t}.png`],
    { stdio: "inherit" },
  );
  if (r.status !== 0) failed++;
  else console.log(`[stills] ${t}.png`);
}
process.exit(failed ? 1 : 0);
