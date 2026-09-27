// 单独渲染一个场景：pnpm render:scene -- <CompositionId> [其它 remotion render 参数]
// 输出 out/<id>.mp4，并打印耗时与平均渲染 fps（估算正片渲染时间用）。
import { spawnSync } from "node:child_process";

const args = process.argv.slice(2).filter((a) => a !== "--");
const id = args.find((a) => !a.startsWith("-"));
if (!id) {
  console.error("用法：pnpm render:scene -- <CompositionId>   例如 pnpm render:scene -- Smoke");
  process.exit(1);
}
const rest = args.filter((a) => a !== id);
const t0 = Date.now();
const r = spawnSync("npx", ["remotion", "render", "src/index.ts", id, `out/${id}.mp4`, ...rest], {
  stdio: "inherit",
  shell: true,
});
const secs = (Date.now() - t0) / 1000;
console.log(`\n[render:scene] ${id} 用时 ${secs.toFixed(1)} s（含打包）`);
process.exit(r.status ?? 1);
