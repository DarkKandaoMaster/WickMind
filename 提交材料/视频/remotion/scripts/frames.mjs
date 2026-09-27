// 抽帧看图：pnpm frames -- <id> [每秒几帧，默认 1]
// 读 out/<id>.mp4，输出 out/frames/<id>/<id>_001.png …（用 Read 工具看图验收）
import { mkdirSync, rmSync } from "node:fs";
import { spawnSync } from "node:child_process";

const args = process.argv.slice(2).filter((a) => a !== "--");
const [id, rate = "1"] = args;
if (!id) {
  console.error("用法：pnpm frames -- <id> [fps]");
  process.exit(1);
}
const dir = `out/frames/${id}`;
rmSync(dir, { recursive: true, force: true });
mkdirSync(dir, { recursive: true });
const r = spawnSync("ffmpeg", ["-hide_banner", "-loglevel", "error", "-i", `out/${id}.mp4`, "-vf", `fps=${rate}`, `${dir}/${id}_%03d.png`], {
  stdio: "inherit",
});
console.log(`[frames] → ${dir}`);
process.exit(r.status ?? 1);
