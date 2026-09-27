# WickMind 演示视频（Remotion 工程）

竞赛提交用的 ≤ 5 分钟演示视频：真实录屏底片 + 科普动画式的讲解层（纸面背景、章节卡、小灯、注释、旁白字幕）。
成片规格：1920×1080、30 fps、H.264 yuv420p（bt709）+ AAC，目标 ≤ 4:45、< 100 MB。

- 写场景的同事先读 **[SCENES.md](SCENES.md)**（契约），再看样例 `src/video/scenes/s00-smoke.tsx`。
- 分镜脚本：`../科普版/脚本.md`；旁白原文：`../科普版/narration.json`；配音脚本说明：`scripts/README-tts.md`。

## 结构

```
src/
  index.ts                  入口（registerRoot）
  index.css                 Tailwind（目前没用到，可以不管）
  video/
    Root.tsx                Composition 注册：正片 WickMind + Scenes 文件夹里每个场景一个
    Main.tsx                SCENES 场景清单 + TransitionSeries 拼接（场景间 15 帧淡化）
    theme.ts                色板 COLORS / 阴影 SHADOW / 字体 FONT / 学段 PROFILES（与 frontend/src/app/globals.css 同步）
    anim.ts                 EASE_OUT / EASE_CAMERA、fadeIn / rise / progress / stagger / keyframes / sec
    fonts.ts                @remotion/fonts 从 public/fonts 加载三种字体
    narration.tsx           NarrationClip / clipFrames / lineUp / beatFrames / useNarration
    narration.generated.ts  由 scripts/tts.py 生成（旁白文字、音频路径、精确时长），勿手改
    components/             PaperBackground、Subtitle、ChapterCard、Mascot、Footage、Callout、Cursor、KeyPoint
    scenes/                 sXX-name.tsx，一个场景一个文件
scripts/
  render-scene.mjs          pnpm render:scene -- <id>
  frames.mjs                pnpm frames -- <id> [fps]
  tts.py 等                 配音（同事维护）
public/
  fonts/     字体（gitignore）
  footage/   底片（gitignore）
  audio/     旁白 mp3（tts.py 产出）+ placeholder.mp3（缺旁白时的占位）
```

## 命令（在本目录下）

```powershell
pnpm install                      # 装依赖（pnpm-lock.yaml 已入库）
pnpm dev                          # Remotion Studio 预览
pnpm render                       # 正片 → out/WickMind.mp4
pnpm render:scene -- Smoke        # 单个场景 → out/Smoke.mp4，并打印耗时
pnpm frames -- Smoke 1            # 从 out/Smoke.mp4 每秒抽一帧 → out/frames/Smoke/
npx remotion still src/index.ts Smoke out/f120.png --frame=120   # 单帧
pnpm lint                         # eslint + tsc
```

渲染参数在 `remotion.config.ts`：h264、yuv420p、bt709、CRF 20、JPEG 92、delayRender 超时 120 s。
首次渲染会下载 Chrome Headless Shell（几分钟）。中文路径下用相对路径 `out/…` 输出即可。

## 三类资源从哪来

| 资源 | 位置 | 来源 | 入库 |
|---|---|---|---|
| 字体 | `public/fonts/NotoSansSC-VF.ttf`、`NotoSerifSC-VF.ttf`、`consola.ttf`、`consolab.ttf` | 从 `C:\Windows\Fonts\` 直接复制同名文件（Noto 两个是完整可变字重字库，约 17 / 25 MB） | 否 |
| 底片 | `public/footage/demo-real.mp4` | 复制 `../demo-real.mp4`（真实录屏，1920×1080、30 fps、433.9 s、无声）；各步起止见 `../demo-real.timeline.json` | 否 |
| 底片截帧 | `public/stills/<秒>.png` | `node scripts/stills.mjs` 从底片抽整帧（s04 / s17 / s19 的真实产物缩略图；裁切框在 `src/video/components/Still.tsx`） | 否 |
| 旁白 | `public/audio/nXX.mp3` + `src/video/narration.generated.ts` | `scripts/tts.py` 按 `../科普版/narration.json` 合成并写清单（见 `scripts/README-tts.md`） | 按同事的约定 |

新机器恢复：

```powershell
Copy-Item C:\Windows\Fonts\NotoSansSC-VF.ttf, C:\Windows\Fonts\NotoSerifSC-VF.ttf, C:\Windows\Fonts\consola.ttf, C:\Windows\Fonts\consolab.ttf public\fonts\
Copy-Item ..\demo-real.mp4 public\footage\
```

字体用专门的族名（`WM Sans / WM Serif / WM Mono`）加载，保证渲染时一定用的是这几个文件，不会被系统字体或回退字体替换。

## 渲染时长估算

实测（本机 32 线程，默认 8 并发）：冒烟场景 418 帧（13.9 s，含底片推拉、纸纹、阴影、字幕）

- 打包约 7 s；从打包结果渲染 + 编码约 33 s → **约 12.7 帧/秒**（并发 16 反而 38 s，不划算）；
- 单场景命令 `pnpm render:scene` 总用时约 35 s（含打包）；输出 3.0 MB（≈ 1.7 Mbit/s）。

正片按 4:45 ≈ 8550 帧估：**约 11～12 分钟**；体积按冒烟场景的码率外推约 60 MB 以内（录屏静止段多时更小），低于 100 MB 上限。
