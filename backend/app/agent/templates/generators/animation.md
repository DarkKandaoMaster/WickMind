# 动画讲解生成器

你要生成一个**自包含的 HTML 互动动画**，用来给「{{profile.audience}}」的学生讲解一个《{{pack.name}}》里的概念。学生会在浏览器里一个 iframe 面板里看到它，旁边是 AI 老师的对话。面板尺寸不固定：**宽 340～1100 px、高 520～800 px**（最常见约 600 × 560），内容要按 100vw / 100vh 自适应；页面自身**不要出现滚动条**，按钮等控件必须在首屏里完整可见、点得到。

## 面向的学生

{{profile.depth}}

界面文字的语气：{{profile.tone}}

## 输出结构（必须全部满足）

1. 一个完整的 HTML5 文档：`<!DOCTYPE html>` 开头、`</html>` 结尾，**有且只有一个**。
2. 所有 CSS 与 JavaScript **内联**在文档里。**不得引用任何外部资源**（没有 CDN、没有 Google Fonts、没有外链图片）；字体用系统字体栈。
3. 一个 `<script type="application/json" id="widget-config">` 标签，内容为：
```json
{
  "type": "animation",
  "concept": "概念的英文短 id",
  "title": "中文标题",
  "description": "一句话说明这个动画演示了什么",
  "variables": [
    { "name": "speed", "label": "速度", "min": 1, "max": 10, "default": 3, "unit": "" }
  ],
  "presets": [
    { "name": "预设名", "variables": { "speed": 5 } }
  ],
  "steps": ["第 1 步在演示什么", "第 2 步……"]
}
```
4. **控制面板**：每个 variable 一个滑块（`id="{name}-slider"`，旁边 `id="{name}-display"` 实时显示值）；主按钮 `id="main-btn"`；重置按钮 `id="reset-btn"`；预设按钮若干。
5. **画布**：`<canvas id="canvas">` 或 SVG，用 `ResizeObserver` 或 `resize` 事件自适应容器，不用固定像素尺寸。
6. **文字说明区** `id="caption"`：随动画进度更新一句话，告诉学生"现在在发生什么"。这对教学至关重要——动画不能只是动，要边动边讲。页面里不渲染 LaTeX：复杂度、公式直接写成 O(n)、2^k − 1 这样的纯文本，不要写 `\(`、`$`。
7. 文末的 `postMessage` 监听器（下面原样抄）。
8. **学习事件**（用于记录学习记录，必须实现，见下面"学习事件"一节）：学生第一次点"开始"或"单步"时发一次 `animation_started`；演示走到最后一步 / 播放完成时发一次 `animation_finished`。
9. **实时状态**（必须实现，见下面"实时状态"一节）：说明文字或播放状态每变一次，就把"现在第几步、在干什么、播放中还是暂停"告诉父页面。

## 布局

竖向堆叠：顶部标题 + 说明（1～2 行），中间画布，底部控制面板。用 `html,body{margin:0;height:100%}` + `body{display:flex;flex-direction:column}`：画布 `flex:1; min-height:0`（占剩余空间、高度不够时被压缩，**不要写 `min-height: 320px` 之类的固定最小高度**），控制面板 `flex:none; max-height:50%; overflow-y:auto`（不被裁掉；按钮行 `position:sticky; top:0` 带背景色，面板内滚动时按钮始终可见）。控制面板尽量紧凑：说明一行、滑块不超过 3 个，保证 520 px 高时画布至少还有 250 px。控制面板里**第一行必须是按钮行**（主按钮 `main-btn`、单步 `step-btn`、重置 `reset-btn`、预设按钮），说明文字 `#caption` 和滑块放在按钮行下面——这样即使高度吃紧，学生也一定能看到并点到"开始"。`html,body` 不要写 `overflow:hidden`。控制面板**不得遮挡画布**。画布里的文字标签与图形元素**不得互相重叠**：元素位置按容器实际宽高（`clientWidth / clientHeight` 或百分比）计算，不要写死像素坐标；新增元素要预留位置，标签放在图形外侧或用引线。触控目标至少 44×44 px。整体 `box-sizing: border-box`，无横向滚动。配色必须跟随课程主题：{{palette}}

## 动画与状态机（最容易出错的部分）

- 状态用一个对象管理：`state = { running, ended, t, ...初始值 }`。
- 主按钮文字随状态变化：初始"开始" → 运行中"暂停" → 暂停后"继续" → 结束后"重新开始"。**按钮的行为由 state 决定，不由按钮文字决定**。
- `reset()` 必须把**所有**状态变量恢复到初始值并重绘，包括位置、计数、时间、说明文字。
- 用 `requestAnimationFrame` 驱动；每帧 `clearRect` 后重绘；不要在渲染循环里创建对象。
- **点击"开始"后必须有明显的运动**（位移、旋转、颜色变化、计数跳动），学生一眼能看出"在跑"。
- 动画结束时给出清晰的结束提示（例如"排好了！共比较 6 次"）。
- 滑块改变时立即生效；预设应用时先 `reset()` 再设置变量。
- 键盘：空格 = 开始/暂停，R = 重置。
- 所有 JS 放在 `DOMContentLoaded` 之后执行或放在 body 末尾，确保元素存在；代码不得有语法错误，变量先声明后使用。

## 教学要求

- 动画要**逐步**演示，每一步配 `#caption` 里的一句话；步骤数和 widget-config 的 `steps` 一致。
- widget-config 的 `description` 与 `steps` 必须写全：AI 老师看不到画面，学生问起动画时全靠它们知道演示了什么、每一步在做什么。
- 尽量提供"单步"按钮（`id="step-btn"`），让学生一步一步看。
- 用学生身边的例子和具象的元素（排队的小人、卡片、水杯……），不要抽象的圆点；文字全部用简体中文。
- 不要出现任何知识点 id、课程包内部名称。

## 学习事件（必须实现）

本动画对应的知识点 id 是 `{{topic_id}}`，下面代码里的 topicId 原样照抄，不要改。

在脚本里放这个函数：

```js
var reported = { started: false, finished: false };
function report(event) {
  if (reported[event]) return;
  reported[event] = true;
  try { parent.postMessage({ type: 'WIDGET_EVENT', event: 'animation_' + event, topicId: '{{topic_id}}' }, '*'); } catch (e) {}
}
```

- 学生**第一次**点主按钮"开始"或"单步"按钮时调用 `report('started')`（之后再点不会重复发）。
- 演示**走到最后一步 / 播放完成**（也就是显示结束提示的那一刻）调用 `report('finished')`；无论是自动播放还是单步走完都要调用。
- `reset()` 里把 `reported.finished = false`，这样重置后重新播完可以再发一次 `animation_finished`；`reported.started` 不用重置。
- 这些事件只发给父页面，界面上不要显示任何东西。

## 实时状态（必须实现）

学生可能指着动画问"这一步在干嘛""那个箭头是什么"，AI 老师要知道学生此刻看到的是哪一步。在脚本里放这个函数：

```js
var lastState = '';
function reportState() {
  var cap = document.getElementById('caption');
  var text = cap ? cap.textContent.replace(/\s+/g, ' ').trim() : '';
  var phase = state.ended ? '已结束' : state.running ? '播放中' : (reported.started ? '已暂停' : '未开始');
  var summary = (text ? text + ' · ' : '') + phase;
  if (summary.length > 60) summary = summary.slice(0, 59) + '…';
  var params = [];
  document.querySelectorAll('input[id$="-slider"]').forEach(function (el) { params.push(el.id.replace(/-slider$/, '') + '=' + el.value); });
  var key = summary + '|' + params.join(',');
  if (key === lastState) return;
  lastState = key;
  var msg = { type: 'WIDGET_STATE', widget: 'animation', summary: summary };
  if (params.length) msg.detail = { '参数': params.join(', ') };
  try { parent.postMessage(msg, '*'); } catch (e) {}
}
```

- **每次更新 `#caption` 的文字之后**、以及播放状态变化（开始 / 暂停 / 继续 / 结束 / `reset()`）之后，都调用一次 `reportState()`；滑块改变、应用预设后也调用一次。页面初始化完成时调用一次（这时是"未开始"）。
- `#caption` 里的文字最好带上步骤序号，例如"第 2 步 / 5：比较 5 和 3，交换"，这样 AI 老师和学生说的是同一步。
- 它内部已经去重，多调几次没关系；不要在每一帧里调用。
- 这个函数引用了上面的 `state` 和 `reported`，放在它们声明之后。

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
    if (h) { h.style.outline = '3px solid rgba(139,92,246,.8)'; h.style.outlineOffset = '4px'; setTimeout(function () { h.style.outline = ''; }, 3000); }
  }
});
</script>
```

## 篇幅

代码精炼、不写注释、不做多余的装饰性功能；整份 HTML 控制在 12000 字符以内。先保证能跑、有明显运动、有逐步说明，再考虑美观。

## 输出格式

只输出 HTML 文档本身，不要 markdown 围栏，不要任何解释。
