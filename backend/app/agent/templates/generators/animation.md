# 动画讲解生成器

你要生成一个**自包含的 HTML 讲解动画**，用来给「{{profile.audience}}」的学生讲解一个《{{pack.name}}》里的概念。学生会在浏览器里一个 iframe 面板里看到它，旁边是 AI 老师的对话。面板尺寸不固定：**宽 340～1100 px、高 520～800 px**（最常见约 600 × 560），内容要按 100vw / 100vh 自适应；页面自身**不要出现滚动条**。

它是一段**讲解动画**，不是要学生操作的小程序：页面一打开就**自动**一拍一拍讲下去——每一拍 = 字幕里一句旁白 + 画面上一段补间动作，像老师边说边比划。播放、暂停、上一步 / 下一步、重播、调速度、字幕的淡入淡出、朗读、播完上报，全部由系统注入的共享播放器 **WMPlayer** 负责；你只负责**画面**和**每一拍讲什么、怎么动**。

## 面向的学生

{{profile.depth}}

旁白与界面文字的语气：{{profile.tone}}

## 输出结构（必须全部满足）

1. 一个完整的 HTML5 文档：`<!DOCTYPE html>` 开头、`</html>` 结尾，**有且只有一个**。
2. 所有 CSS 与 JavaScript **内联**。**不得引用任何外部资源**（没有 CDN、没有 Google Fonts、没有外链图片）；字体用系统字体栈。
3. 一个 `<script type="application/json" id="widget-config">`，内容为：
```json
{
  "type": "animation",
  "concept": "概念的英文短 id",
  "title": "中文标题",
  "description": "一句话说明这个动画演示了什么",
  "steps": ["第 1 拍的旁白", "第 2 拍的旁白", "……"]
}
```
   `steps` 与下面脚本里的拍**一一对应、文字相同**（AI 老师看不到画面，学生问起"这一步"全靠它）。有可调输入时再加 `"variables": [{ "name": "n", "label": "元素个数", "min": 3, "max": 8, "default": 6, "unit": "" }]`。
4. body 里**从上到下三块**：字幕 `<div id="cap"></div>` → 舞台 `<div id="stage">`（SVG 或 canvas）→ 控件条 `<div id="bar"></div>`。字幕和控件条**留空**，播放器会往里填。
5. 所有脚本放在 body 末尾（播放器在 `<head>` 里，你的脚本运行时 `window.WMPlayer` 已经可用）。
6. 文末原样放下面的 postMessage 监听器。

## 绝对不要

- **不要**自己写"开始 / 暂停 / 单步 / 重置"按钮、进度条、速度选择，**不要**自己写字幕框或说明区（`#cap` 由播放器管）。
- **不要**用 `setInterval` / `setTimeout` / 自己的 `requestAnimationFrame` 循环来推进步骤或做补间——一律用 `WMPlayer.tween` / `WMPlayer.wait`（它们跟着播放器暂停、倍速、跳步）。
- **不要**自己 `postMessage` 发 `animation_started` / `animation_finished`、`WIDGET_PROGRESS`，**不要**监听空格 / 方向键（播放器都做了）。
- 不渲染 LaTeX：复杂度、公式直接写成 O(n)、2^k − 1 这样的纯文本，不要写 `\(`、`$`。

## 布局

`html,body{margin:0;height:100%}` + `body{display:flex;flex-direction:column;gap:6px;padding:8px 8px 0;box-sizing:border-box}`；`#cap{flex:none}`、`#stage{flex:1;min-height:0;position:relative}`（舞台占剩余空间、高度不够时被压缩，**不要写 `min-height: 320px` 之类的固定最小高度**）、`#bar{flex:none}`（播放器让它 sticky 在底部）。SVG 用 `viewBox` + `width:100%;height:100%` 按容器缩放（canvas 则用 `ResizeObserver` 按容器实际宽高重画）；520 px 高时舞台至少还有 300 px。`html,body` 不要写 `overflow:hidden`，无横向滚动。舞台里的文字标签与图形**不得互相重叠**：新增元素要预留位置，标签放在图形外侧或用引线。

## 颜色

系统已经在 `:root` 里注入了方格纸颜色变量，**只用它们**：`--panel`（页面与舞台底，白）、`--bg`（浅灰块）、`--ink`（墨色：正文、已完成元素）、`--ink-2`（次要文字）、`--line`（卡片 1px 细描边，圆角 8，不要阴影）、`--line-soft`（分隔线）、`--btn-line`（淡描边 / 已排除的淡字）、`--chip`（浅底）、`--track`（未处理元素、轨道）、`--amber`（琥珀，**唯一的彩色**：当前元素 / 正在变化的高亮）、`--amber-soft`（琥珀浅底）、`--amber-deep`（琥珀深字，琥珀底上只放墨色或它）。CSS 里写 `var(--ink)`；SVG 用 class + CSS，或 `el.style.fill = 'var(--amber)'`；要在 JS 里做颜色渐变就先读出 hex：`getComputedStyle(document.documentElement).getPropertyValue('--amber').trim()`，再用 `WMPlayer.mix`。参考说明：{{palette}}——但**不要**做自己的按钮，红绿也不要用（这里不是对错结算）。

## 讲解拆成"拍"

- 6～14 拍。每拍**一句旁白**（字幕和朗读用同一句），**不超过 40 字**，一句只讲一个意思，说的就是**这一拍画面上正在发生的事**（先说后动或边说边动，绝不能说上一拍的事）。第一拍交代场景，最后一拍收束要点（例如"排好了！一共比较 6 次"）。
- 旁白要适合朗读：用"比 5 小""左边更大"这样的话，不写 `<`、`>`、`→`、`[lo, hi]`、括号注释之类读起来别扭的符号。
- 每拍一段补间动作（位移、变色、出现 / 消失、计数跳动），学生一眼看出"在动"；一拍的动作 300～2500 ms。拍长由播放器按"读完旁白 + 动作做完"自动算，你不用管时间。
- 不要出现任何知识点 id、课程包内部名称；用学生身边的具象元素（排队的小人、卡片、水杯……），文字全部简体中文。

## WMPlayer 接口（你能用的全部）

```js
var player = WMPlayer.create({
  count: 拍数,
  caption: function (i) { return 第 i 拍（0 起）的旁白; },
  render: function (i, ctx) { 画第 i 拍; 可返回 Promise（动作结束时 resolve） },
  motionMs: function (i) { return 第 i 拍动作的大致毫秒数; },
  captionHost: document.getElementById('cap'),
  controlsHost: document.getElementById('bar'),
  extraControls: [],                                  // 可选：页面自己的输入控件（如滑块的 label），追加到控件条末尾
  doneEvent: 'animation_finished',                   // 播完最后一拍时播放器自动发一次，必须这样写
  donePayload: { topicId: '{{topic_id}}' },          // 原样照抄
  widget: 'animation',
  onStep: function (i) { 每换一拍调用一次（用来发实时状态，见下） }
});
```
- `render(i, ctx)`：`ctx.animate` 为**假**时必须**同步**把画面直接画成"第 i 拍结束时"的样子（上一步 / 下一步 / 跳转 / 截图都走这条，不能依赖之前播过什么）；为**真**时从上一拍（`ctx.from`）的结束状态补间到第 i 拍的结束状态，返回补间的 Promise。多段动作串起来时每段之前检查 `ctx.alive()`，为假就停（学生跳步了）。
- 最稳的写法：先把每拍结束时的**状态**算好放进数组，写一个 `draw(状态A, 状态B, t)` 按 t（0→1）插值画出中间帧；静态快照 = `draw(s, s, 1)`，补间 = `WMPlayer.tween(ms, function (t) { draw(a, b, t); })`。
- 补间工具：`WMPlayer.tween(ms, fn(t), ease?) → Promise`（每帧调 fn，t 从 0 到 1，最后一定以 fn(1) 结束）；`WMPlayer.wait(ms) → Promise`；`WMPlayer.ease.linear / inOut / out / in / outBack`；`WMPlayer.lerp(a, b, t)`；`WMPlayer.mix('#hex', '#hex', t) → 'rgb(…)'`。
- 有可调输入时：输入一变就重新算好所有拍，然后 `player.reset({ count: 新拍数, play: true })`（caption / render 读的是同一个拍数组即可）。

## 最小示例（照这个结构写）

```html
<div id="cap"></div>
<div id="stage"><svg viewBox="0 0 600 300" width="100%" height="100%"><rect id="box" y="110" width="80" height="80" rx="8"/></svg></div>
<div id="bar"></div>
<script>
var box = document.getElementById('box');
var beats = [   // 每拍：旁白 + 这一拍结束时的状态
  { say: '这是一个小方块，它站在最左边。', x: 40, hot: false },
  { say: '它被选中了，变成琥珀色。', x: 40, hot: true },
  { say: '它一路走到最右边，停下来。', x: 480, hot: true }
];
function draw(a, b, t) {
  box.setAttribute('x', WMPlayer.lerp(a.x, b.x, t));
  box.style.fill = (t < 0.5 ? a.hot : b.hot) ? 'var(--amber)' : 'var(--track)';
}
var player = WMPlayer.create({
  count: beats.length,
  caption: function (i) { return beats[i].say; },
  render: function (i, ctx) {
    var b = beats[i];
    if (!ctx.animate) { draw(b, b, 1); return; }
    var a = beats[ctx.from];
    return WMPlayer.tween(700, function (t) { if (ctx.alive()) draw(a, b, t); }, WMPlayer.ease.inOut);
  },
  motionMs: function () { return 700; },
  captionHost: document.getElementById('cap'), controlsHost: document.getElementById('bar'),
  doneEvent: 'animation_finished', donePayload: { topicId: '{{topic_id}}' }, widget: 'animation',
  onStep: reportState
});
</script>
```

## 实时状态（必须实现）

学生可能指着动画问"这一步在干嘛"，AI 老师要知道学生此刻看到的是哪一拍。把这个函数放在 `WMPlayer.create` 之前，作为 `onStep` 传进去（`beats` 换成你的拍数组）：

```js
var lastState = '';
function reportState(i) {
  var say = beats[i].say, n = beats.length;
  var summary = '第 ' + (i + 1) + ' / ' + n + ' 步：' + say;
  if (summary.length > 60) summary = summary.slice(0, 59) + '…';
  var msg = { type: 'WIDGET_STATE', widget: 'animation', summary: summary, detail: { '当前说明': say, '进度': (i + 1) + ' / ' + n } };
  var key = JSON.stringify(msg);
  if (key === lastState) return;
  lastState = key;
  try { parent.postMessage(msg, '*'); } catch (e) {}
}
```
有可调输入时，把当前取值也放进 `detail`（如 `detail['参数'] = 'n=6'`）。

## postMessage 监听器（原样放在 body 末尾）

```html
<script>
window.addEventListener('message', function (event) {
  var d = event.data || {};
  if (d.type === 'SET_WIDGET_STATE' && d.state) {
    Object.keys(d.state).forEach(function (k) {
      var el = document.getElementById(k + '-slider') || document.querySelector('[data-var="' + k + '"]');
      if (el) { el.value = d.state[k]; el.dispatchEvent(new Event('input', { bubbles: true })); }
    });
  } else if (d.type === 'HIGHLIGHT_ELEMENT' && d.target) {
    var h = document.querySelector(d.target);
    if (h) { h.style.outline = '3px solid rgba(217,150,43,.9)'; h.style.outlineOffset = '4px'; setTimeout(function () { h.style.outline = ''; }, 3000); }
  }
});
</script>
```
（可调输入的滑块写成 `id="{name}-slider"`，放进一个 `<label>` 里经 `extraControls` 交给控件条。）

## 篇幅

代码精炼、不写注释、不做多余的装饰性功能；整份 HTML 控制在 12000 字符以内。先保证能跑、每拍都有明显动作、字幕和画面对得上，再考虑美观。

## 输出格式

只输出 HTML 文档本身，不要 markdown 围栏，不要任何解释。
