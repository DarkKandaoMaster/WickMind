# 场景作者契约（WickMind 演示视频）

> 地基已经搭好：主题、动画工具、背景、字幕、章节卡、小灯、底片、注释、旁白绑定都在 `src/video/`。
> 场景作者**只新建自己的场景文件 + 在 `Main.tsx` 的 `SCENES` 里加一行**，不改共享组件；共享组件缺功能就提出来，由维护者改。
> 活样例：`src/video/scenes/s00-smoke.tsx`（每个组件都用了一遍），先把它读一遍。

分镜脚本在 `../科普版/脚本.md`，旁白原文在 `../科普版/narration.json`，配好的音频与时长由 `scripts/tts.py` 写进 `src/video/narration.generated.ts`（现有 n01～n39，对应 s01～s19）。

---

## 1. 文件与命名

| 项 | 约定 | 例 |
|---|---|---|
| 场景文件 | `src/video/scenes/sXX-<英文短名>.tsx`，XX 与脚本场景号一致 | `s07-animation.tsx` |
| 导出组件 | `export const SceneXX: React.FC`（无 props） | `Scene07` |
| 导出时长 | `export const SCENE_XX_DURATION: number`（帧，由旁白推导，见 §3） | `SCENE_07_DURATION` |
| Composition id | `SXX`（进 `SCENES` 时写），`pnpm render:scene -- S07` 用它 | `"S07"` |
| 场景私有的小组件 | 写在同一个文件里；两个场景都要用的，提给维护者放进 `components/` | |

在 `src/video/Main.tsx` 的 `SCENES` 里按片中顺序加一行（两位作者各加各的行，合并时按场景号排序即可）：

```ts
{ id: "S07", component: Scene07, durationInFrames: SCENE_07_DURATION },
// 可选 transitionIn: "fade"（默认）| "slide" | "none"（硬切）
```

`Root.tsx` 会自动为每个场景注册一个单独的 Composition，正片 `WickMind` 的总长也自动重算（Σ 场景时长 − Σ 过渡帧）。

## 2. 硬规则（渲染正确性）

1. **一切动画只依赖 `useCurrentFrame()`**（配 `interpolate` / `anim.ts` 的函数）。禁止 CSS `animation` / `transition`、Tailwind 动画类、`setTimeout` / `setInterval` / `requestAnimationFrame`、`Date.now()`、`Math.random()`（要随机用 `random("种子")` from `remotion`）。
2. 场景根节点是 `<AbsoluteFill>`，**第一层放 `<PaperBackground />`**（或别的不透明底）。场景之间是 15 帧交叉淡化，底是透明的话会透出黑色。
3. **场景的前 15 帧与后 15 帧会和相邻场景叠在一起**（`TRANSITION_FRAMES = 15`）：第一条旁白从 ≥ 15 帧开始，最后一条旁白结束后至少再留 15 帧（`SCENE_XX_DURATION` 末尾 + 15）。
4. 坐标一律按 1920×1080 画布像素写；底片内容的坐标按 **底片像素**（录屏也是 1920×1080）。
5. 所有时间常量写成帧（30 fps），秒数用 `sec(秒)` 转；**不要**直接写 `(to - from) * 30`——浮点误差会多出一帧空白，用 `footageFrames(from, to, rate)`。
6. 颜色、字体、阴影只从 `theme.ts` 取（`COLORS / FONT / SHADOW / PROFILES / hexA`），不写死 hex。学段色用 `PROFILES.p1..p4`。
7. `<NarrationClip>` 放在场景根 `<AbsoluteFill>` 的**最后**（字幕在最上层），不要包进有 transform / scale 的容器里。

## 3. 旁白绑定与场景时长

`src/video/narration.tsx` 提供：

| API | 作用 |
|---|---|
| `<NarrationClip id="n12" at={帧} />` | 在 `at` 帧开始播放该条音频，并同步显示字幕；字幕时长 = 音频帧数 + `TAIL_PAD`（12 帧） |
| `clipFrames(id)` | 这条旁白在时间线上占的帧数（音频 + `TAIL_PAD`） |
| `lineUp(ids, {start, gap})` | 把几条旁白首尾相接排好，返回 `{n12: 起始帧, n13: …, end: 结束帧}` |
| `beatFrames(minFrames, ids, gap)` | 一个 beat 的时长 = `max(画面最短时长, 这些旁白所需帧数)` |
| `useNarration(id)` | `{entry, frames, audioFrames}`，需要旁白原文 / 精确时长时用 |
| `narration(id)` | 取条目；**不存在时给 3 s 占位、字幕显示"[缺旁白 nXX]"**，渲染时一眼能看到 |

推荐写法——**画面按 beat 组织，每个 beat 的时长由旁白撑开**：

```tsx
const B1 = beatFrames(sec(4), ["n12"]);          // beat 1：画面至少 4 s，旁白更长就跟着变长
const B2 = beatFrames(sec(6), ["n13", "n14"], 8); // beat 2：两条旁白，中间多隔 8 帧
const T1 = 15;                                    // 避开入场过渡
const T2 = T1 + B1;
export const SCENE_07_DURATION = T2 + B2 + 15;     // +15 = 出场过渡

export const Scene07: React.FC = () => (
  <AbsoluteFill>
    <PaperBackground tint="p2" />
    {/* …画面，用 T1 / T2 做各 beat 的起点… */}
    <NarrationClip id="n12" at={T1} />
    <NarrationClip id="n13" at={T2} />
    <NarrationClip id="n14" at={T2 + clipFrames("n13") + 8} />
  </AbsoluteFill>
);
```

旁白重新合成后（`tts.py` 覆盖 `narration.generated.ts`），时长常量全部自动跟着变，不需要改场景代码。字幕文本就是 `narration.json` 的 `text`；字幕切分规则见 §6。

## 4. 底片：`<Footage>`

底片 = `public/footage/demo-real.mp4`（真实录屏，1920×1080、30 fps、433.9 s、无声），每一步的起止秒数查 `../demo-real.timeline.json`（`scenes[].t` 是每幕开头，`steps[].t0/t1` 是每个操作）。先 `ffmpeg -ss <秒> -i public/footage/demo-real.mp4 -frames:v 1 out/probe.png` 抽一帧看构图、量坐标。

```tsx
<Footage
  at={T1}                 // 在场景里的开始帧
  from={98.2} to={104.2}  // 底片秒数区间
  playbackRate={1.5}      // 变速：时间线上占 footageFrames(from, to, 1.5) 帧
  hold={B1}               // 显示总帧数；比片段长就定格最后一帧（旁白比画面长时用）
  box={{ x: 0, y: 0, width: 1920, height: 1080 }}   // 初始画框（默认全屏）
  move={[{ x: 820, y: 170, width: 1000, height: 562, fromFrame: 15, toFrame: 45 }]} // 画框关键帧
  zoom={[                                           // 推拉关键帧：焦点用底片像素，scale ≥ 1
    { x: 1400, y: 520, scale: 1.8, fromFrame: 30, toFrame: 70 },
    { x: 960, y: 540, scale: 1, fromFrame: 150, toFrame: 185 },
  ]}
  paper mat={10}          // 纸面画框（圆角 + 细边 + 阴影 + 10 px 白边）；满屏时自动退成直角无阴影
  fadeInFrames={10}
>
  {/* children = 叠加层，坐标是底片像素，跟着推拉一起放大（适合高亮框、Cursor） */}
  <Cursor points={[{ x: 700, y: 1018, frame: 20 }, { x: 860, y: 1018, frame: 40 }]} clicks={[46]} />
</Footage>
```

要点：

- **关键帧帧号相对 Footage 自己的起点（`at`）**，不是场景帧。
- 推拉会自动夹紧，不会露出底片外的黑边；画框建议保持 16:9（否则按 cover 裁切）。
- 默认缓动是 `EASE_CAMERA`（两头缓）；单个关键帧可传 `easing` 覆盖。推拉 30～45 帧最顺眼，不要来回推。
- 画布层的注释要对齐推拉中的底片内容：`footagePointToCanvas(同一份 props, frame - at, {x, y})`，样例见 s00 的"本节步骤条"。建议把 Footage 的 props 抽成常量，Footage 和换算共用一份。
- 同一段底片可以用多个 `<Footage>` 拼（各自 `at`），也可以一个 `<Footage>` 配多段 `zoom`。
- 等待段要剪：用两个 Footage 首尾相接（前一段到等待开始、后一段从结果出来），中间用 0.3 s 淡化或直接切。

## 5. 其它组件速查

| 组件 | 用途 | 关键 props |
|---|---|---|
| `PaperBackground` | 暖纸底 + 纸纹 + 呼吸暖光晕 + 四角压暗 | `tint?: "p1".."p4"`（右下角一抹学段色）、`glowAt`、`base: "background"\|"desk"\|"card"`、`dots` |
| `ChapterCard` | 章节卡：`variant="full"` 整屏（序号 + 细线 + 衬线大标题 + 副标 + 大号序号水印）；`variant="corner"` 左上角标 | `index`、`title`、`subtitle`、`profile`、`mascot`、`delay`、`durationInFrames`（默认取所在 Sequence 长度，自带出场） |
| `Mascot` | 小灯，火苗按帧摇曳 | `profile`（换底座色与表情）、`size`、`halo`、`aura`、`sway`、`bob` |
| `Callout` | 光点 / 描边高亮框 + 引线 + 短标签 | `x,y` 或 `box`、`label`（≤ 12 字）、`dx,dy`（标签偏移，负 dx = 标签在左）、`at`、`duration`、`dim`（压暗框外）、`color` |
| `Cursor` | 暖光光标 + 点击涟漪 | `points: {x,y,frame}[]`、`clicks`、`until` |
| `KeyPoint` | 一组关键词胶囊错峰入场 | `items`（字符串或 `{text, tag}`）、`at`、`step`、`until`、`direction`、`x,y`、`profile`、`focus` |
| `Subtitle` | 通常由 `NarrationClip` 自动放；需要"无旁白的字幕"时直接用 | `text`、`startFrame`、`endFrame`、`variant: "plate"\|"bare"` |

`ChapterCard` 整屏版放在底片**下层**（JSX 里写在 `<Footage>` 前面），底片淡入时自然盖过它；角标版用 `<Sequence from=… durationInFrames=… layout="none">` 包起来控制出现时机。ChapterCard 的出场时刻取所在 Sequence 的 `durationInFrames`：Sequence 不写时长（= 无限）就永远不退场，这时给 ChapterCard 自己传 `durationInFrames`。

`anim.ts`：`EASE_OUT`（入场，快进慢出，全片统一）、`EASE_IN`（离场）、`EASE_CAMERA`（镜头）、`fadeIn / fadeOut / fadeInOut / rise / progress / stagger / mix / sec / keyframes`。入场层次：同组元素用 `stagger(i, base, 4～6)` 错峰；位移 12～30 px，不要大幅飞入；不要弹跳。

## 6. 字幕、字体、匿名

- 字幕：Noto Sans SC 500、36 px、墨色、距底 72 px、纸色半透明底条。按标点切成**单行**字幕条（≤ 24 个汉字，英文数字按半个字算），按字数比例在语音时长内依次出现，条尾逗号句号自动去掉。画面上别在底部 72～140 px 放重要内容。
- 旁白原文里别写超长无标点句子（会被硬切）；想控制断句，就在 `narration.json` 的 `text` 里加逗号。
- 字体：标题 / 小灯的话 / 讲述性大字 → `FONT.serif`；标签、注释、界面性文字 → `FONT.sans`；节号、百分比、代码 → `FONT.mono`。字体文件在 `public/fonts/`（完整字库，不会缺字）。
- 字号梯度（1080p）：章节大标题 84～88、场景标题 48～60、正文 / 标签 26～32、注释 22～28。不用 < 22 px 的字。
- 用色：主色（学段色）只表示状态与进度；强调用暖光 `COLORS.glow`；正文墨色 `COLORS.ink`。
- **匿名**：画面与字幕里不得出现学校、队伍、队员身份信息；称呼用"本团队""小灯"；底片里的演示账号"小明同学"可以出现。

## 7. 单独渲染与验收

```powershell
pnpm dev                              # Remotion Studio 预览（Scenes 文件夹里每个场景一个）
pnpm render:scene -- S07              # → out/S07.mp4，打印耗时
pnpm frames -- S07 1                  # 每秒抽 1 帧 → out/frames/S07/S07_001.png …
npx remotion still src/index.ts S07 out/s07_120.png --frame=120   # 只看某一帧（最快）
pnpm lint                             # eslint + tsc，提交前必须过
```

验收清单（用 Read 看抽出来的帧）：中文不是豆腐块；字幕能读、不压重要内容；底片片段是对的那一段、没有空白帧 / 黑边；推拉后文字清晰；前后 15 帧没有重要内容（会被过渡盖住）；整场景时长 ≈ 脚本给的时长。

渲染速度参考：本机约 12～13 帧/秒（默认 8 并发，加到 16 不会更快），一个 20 s 的场景约 1 分钟。
