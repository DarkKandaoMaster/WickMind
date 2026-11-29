/* WMPlayer —— 讲解动画共享播放器（algoviz 追踪器 / stage 舞台 / 预制动画 / 模型兜底动画共用）
 * 纯浏览器 JS（ES2017），无依赖，挂 window.WMPlayer。由 backend/app/agent/generators/player.py 的 inject_player()
 * 内联进产物 HTML（模板里写占位注释 WM_PLAYER（写法见 player.py 的 PLACEHOLDER）；没有占位就插在 </head> 前）。本文件里不能出现脚本结束标签字样。
 *
 * ======================================================================== 一、它做什么
 * 产物一打开（父页面说"可见"）就自动按"拍"（beat）往下讲：每拍 = 画面动效 + 一句字幕旁白；
 * 隐藏时暂停、再可见时从当前拍继续；不再有"开始"按钮。底部 sticky 控件条：重播 / 上一步 / 暂停·继续 / 下一步 /
 * 进度（"3 / 28" + 细进度条，可点击跳转）/ 倍速（0.75× 1× 1.25× 1.5× 循环切换），可以再挂页面自己的按钮。
 * 字幕在舞台上方（captionHost），换句时旧句淡出、新句淡入（约 180 ms），字幕永远是当前这一拍的旁白；
 * 字幕区至少占 2 行高（CSS 变量 --wm-cap-min 可改），超过 72 / 120 字自动缩字号，最多显示约 3 行、再长在框内滚动。
 * 画风：页面 <html> 上有 data-style="kid"（小学童趣：白底气泡字幕、3D 按压按钮、太阳黄主按钮、珊瑚色步数胶囊）或
 * "teen"（初高中：深色玻璃、琥珀主按钮）时，字幕区与控件条换游戏风（K12 预制动画用，见 player.with_scene_style）；
 * 没有 data-style（algoviz / stage / 兜底动画）保持方格纸样式不变。颜色仍取页面的 --ink / --panel / --amber 等 token。
 *
 * ======================================================================== 二、接口
 * var player = WMPlayer.create({
 *   count:        拍数（必填，≥ 1）
 *   caption:      function (i) → 第 i 拍（0 起）的旁白文字（纯文字；html:true 时可带 <b> 等简单标签）
 *   render:       function (i, ctx) → Promise | void   画第 i 拍。
 *                   ctx.animate  为真 = 从上一拍补间过来（返回的 Promise 结束 = 动效结束）；
 *                                为假 = 直接画成第 i 拍结束时的静态快照（必须同步画完，期间调用 tween 会瞬时完成）
 *                   ctx.from     animate 时是上一拍下标，否则 null
 *                   ctx.alive()  这次渲染是否仍有效（跳步 / 重播后变假，异步多段动效每段前检查一下）
 *   motionMs:     function (i) → 第 i 拍动效的名义时长（1× 时的毫秒，默认 600），用于定拍长
 *   captionHost:  放字幕的元素（舞台上方）；不给就在 root 最前面建一个
 *   controlsHost: 放控件条的元素（会加 class wm-bar，sticky 在底部）；不给就在 root 最后建一个
 *   root:         不给 host 时用来放它们的容器，默认 document.body
 *   extraControls:[元素…] 追加在控件条最后（页面自己的按钮，建议加 class "wm-btn"）
 *   doneEvent:    'demo_done'（algoviz / stage）| 'animation_finished'（预制 / 兜底动画）；播完最后一拍时发一次
 *   donePayload:  对象或返回对象的函数，字段平铺进 WIDGET_EVENT 消息（如 {topicId, algo, steps}）
 *   widget:       消息里的 widget 字段（'algoviz' / 'stage'；动画不写）
 *   onStep:       function (i) 每换一拍调用（发 WIDGET_STATE 之类）
 *   onDone:       function () 每次播到最后一拍结束时调用（WIDGET_EVENT 只发一次，onDone 每次都调）
 *   autoplay:     默认 true；html:false 字幕按纯文字放；keys:true 键盘 空格 / ← / →
 *   minMs 1800 / maxMs 15000 / dwellMs 350：拍长下限、上限、配音读完后的停留
 *   cps:          没有配音时的默读速度（每秒音节，默认 5.5；algoviz 给大学生用 7）
 *   overlap:      true = 没有配音时字幕与动效重叠计时（拍长 = max(默读 + 600, 动效 + 400)），默认 false（相加）
 * })
 * 返回 player：play() pause() toggle() next() prev() goto(i) replay() setSpeed(x)
 *   reset({count?, caption?, render?, motionMs?, play?, emitted?})（换输入后重新装载，回到第 0 拍）
 *   state() → {index, count, playing, visible, voice, speed, done, reduced}    destroy()
 *
 * 补间工具（所有时长都是 1× 的名义毫秒，实际按当前倍速缩放；暂停 / 隐藏时冻结，继续时接着走）：
 *   WMPlayer.tween(ms, fn(t), ease?) → Promise   每帧调 fn(缓动后的 0→1)，最后一定以 fn(1) 结束
 *   WMPlayer.wait(ms) → Promise                  虚拟时钟上的等待（暂停时也冻结）
 *   WMPlayer.ease.{linear, inOut, out, in, outBack}   WMPlayer.lerp(a, b, t)   WMPlayer.mix('#hex', '#hex', t) → 'rgb()'
 *   WMPlayer.cancelAll()   立即把在途补间推到终点（跳步时播放器自己会调）
 *   WMPlayer.snap(root) → 快照；WMPlayer.morph(快照, {ms, arc, ease}) → Promise
 *     "按 key 复用元素"：渲染前 snap，整块重画，再 morph —— 带 data-k 的元素按 key 对上旧元素：
 *     SVG 元素位置写在 transform="translate(x y)" 上，HTML 元素按版面位置；位置变了就从旧位置挪过去
 *     （data-arc="18" 沿弧线，向右走的上拱、向左走的下沉，交换时两个错开）；样式 / 文字变了旧元素叠在上面淡出（渐变）；
 *     新出现的淡入（data-enter="dx,dy" 从偏移处落入）；消失的旧元素原地淡出（data-exit="dx,dy" 往那边滑走）；
 *     data-from="旧key" = 复制品，从旧 key 的位置飞过来；data-late = 前半程旧的淡出、后半程新的淡入（连线）。
 *   WMPlayer.estimateMs(text) 旁白估计读时；WMPlayer.reduced 是否减少动态
 *   WMPlayer.active() → 当前页面的 player（调试 / 自动化验收用）
 *
 * ======================================================================== 三、拍长（时长公式）
 * 读时 read = 音节数 / 5.5 每秒（汉字 1；连续数字按读音粗估：1 位 1、2 位 2.5、3 位 3.5；连续字母 1 + 0.4×(长度−1)；
 *   ASCII 符号 0.3；中文标点和其它符号 0.5；空白不算）。见 WMPlayer.estimateMs。
 * 没有配音：拍长 = clamp(read + motionMs(i), minMs 1800, maxMs 15000)，与动效同时开始，动效没完也要等它完；
 *   给了 cps 时 read 按 cps 算；overlap:true 时拍长 = clamp(max(read + 600, motionMs + 400), …)。
 * 有配音：旁白与动效同时开始，等 NARRATE_DONE（或超时 read×1.6+2500+6000）且动效结束、且已过 minMs，再停留 dwellMs 350 进下一拍。
 * 倍速 x：上面所有时间 ÷ x（虚拟时钟按 x 倍走），NARRATE 带 rate:x。
 * 最后一拍结束后停住，发完成事件（每个 player 只发一次；reset 后可再发）。
 *
 * ======================================================================== 四、与父页面的消息
 * 父 → iframe：{type:'WIDGET_VISIBILITY', visible, narration?:{voice}}  加载完发一次，显示 / 隐藏变化再发。
 *   visible 真 → 开始 / 继续播；假 → 暂停（冻结动效 + NARRATE_STOP）。narration.voice 真 = 请父页面朗读旁白。
 * iframe → 父：{type:'NARRATE', seq, text, rate}   请读一句；父页面读完回 {type:'NARRATE_DONE', seq, ok}
 *   （ok:false，reason 可能是 preempted / stopped / timeout = 没读完，iframe 按估计读时补足剩余时间）；
 *   每句另设超时 = read × 1.6 + 2500 ms + 6000 ms 加载余量（TTS 首字节要几秒；父页面不回也能往下走）。
 *   {type:'NARRATE_STOP'} 暂停 / 跳步 / 重播 / 隐藏时发；{type:'NARRATE_PREFETCH', texts:[后两句]} 预热。
 * iframe → 父：{type:'WIDGET_PROGRESS', widget, text:'3 / 28'} 每拍；
 *   {type:'WIDGET_EVENT', event: doneEvent, widget?, ...donePayload} 播完最后一拍（或停着时手动翻到最后一拍）发一次。
 * 兜底：独立打开（window.parent === window）立即当作 visible:true、voice:false；嵌在 iframe 里 800 ms 内没收到
 *   WIDGET_VISIBILITY 也当作 visible:true、voice:false（截图验收靠这个）；之后迟到的 WIDGET_VISIBILITY 只更新
 *   可见 / 配音状态，不会重复开播（配音从下一拍起生效）。
 *
 * ======================================================================== 五、减少动态与地址钩子
 * prefers-reduced-motion: reduce → 不自动播，停在第 1 拍显示字幕；学生点"下一步 / 播放"才走；补间一律瞬时。
 * 地址 #step=N → 直接显示第 N 拍（1 起）的静态快照并暂停；#autoplay=0 → 不自动播。可与页面自己的钩子组合：#proj&step=5。
 *
 * ======================================================================== 六、最小示例（预制动画 / 兜底动画照这个写）
 *   <div id="cap"></div><svg viewBox="0 0 600 300"><rect id="box" x="0" y="110" width="80" height="80"/></svg><div id="bar"></div>
 *   // 在这个文件之后的脚本里：
 *   var beats = [
 *     { say: '先看这一排数。', draw: function (anim) { return setX(0, anim); } },
 *     { say: '把最大的挪到最后。', draw: function (anim) { return setX(400, anim); } }
 *   ];
 *   var box = document.getElementById('box'), x = 0;
 *   function setX(to, anim) {
 *     var from = x; x = to;
 *     return WMPlayer.tween(anim ? 700 : 0, function (t) {
 *       box.setAttribute('x', WMPlayer.lerp(from, to, t));
 *     }, WMPlayer.ease.inOut);
 *   }
 *   WMPlayer.create({
 *     count: beats.length,
 *     caption: function (i) { return beats[i].say; },
 *     render: function (i, ctx) { return beats[i].draw(ctx.animate); },
 *     motionMs: function () { return 700; },
 *     captionHost: document.getElementById('cap'),
 *     controlsHost: document.getElementById('bar'),
 *     doneEvent: 'animation_finished'
 *   });
 *   要点：render(i, {animate:false}) 必须把画面直接画成第 i 拍结束时的样子（跳步、#step=N 截图都走这条）；
 *   颜色只用 CSS 变量（var(--ink,#16213B) 这种带兜底的写法）；不要自己再做"开始"按钮和计时器。
 */
(function () {
  'use strict';
  if (typeof window === 'undefined') return;
  if (window.WMPlayer && window.WMPlayer.version) return;
  var W = { version: '1.0' };
  var noop = function () {};

  // ------------------------------------------------------------------ 减少动态
  var mq = null;
  try { mq = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null; } catch (e) { mq = null; }
  W.reduced = !!(mq && mq.matches);

  // ------------------------------------------------------------------ 缓动 / 插值
  W.ease = {
    linear: function (t) { return t; },
    inOut: function (t) { return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2; },
    out: function (t) { return 1 - Math.pow(1 - t, 3); },
    'in': function (t) { return t * t * t; },
    outBack: function (t) { var c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2); }
  };
  W.lerp = function (a, b, t) { return a + (b - a) * t; };
  function hexRgb(h) {
    h = String(h || '').replace('#', '');
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var n = parseInt(h, 16) || 0;
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  W.mix = function (a, b, t) {
    var x = hexRgb(a), y = hexRgb(b);
    return 'rgb(' + Math.round(W.lerp(x[0], y[0], t)) + ',' + Math.round(W.lerp(x[1], y[1], t)) + ',' + Math.round(W.lerp(x[2], y[2], t)) + ')';
  };
  function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }

  // ------------------------------------------------------------------ 补间引擎（虚拟时钟：暂停时冻结，按倍速走）
  var E = { vt: 0, last: 0, raf: 0, rate: 1, paused: false, list: [], instant: 0 };
  function kick() {
    if (E.raf) return;
    E.raf = (window.requestAnimationFrame || function (f) { return setTimeout(function () { f(Date.now()); }, 16); })(frame);
  }
  function frame(now) {
    E.raf = 0;
    if (typeof now !== 'number') now = Date.now();
    var dt = E.last ? Math.min(now - E.last, 100) : 0;
    E.last = now;
    if (!E.paused) E.vt += dt * E.rate;
    var l = E.list.slice();
    for (var i = 0; i < l.length; i++) {
      var a = l[i];
      if (a.done) continue;
      var p = a.dur <= 0 ? 1 : clamp((E.vt - a.t0) / a.dur, 0, 1);
      try { a.fn(a.ease(p)); } catch (err) { if (window.console) console.error(err); }
      if (p >= 1) finish(a);
    }
    if (E.list.length) kick(); else E.last = 0;
  }
  function finish(a) {
    if (a.done) return;
    a.done = true;
    var k = E.list.indexOf(a);
    if (k >= 0) E.list.splice(k, 1);
    a.res();
  }
  function addTimer(ms, fn, ease, instantOk) {
    return new Promise(function (res) {
      if (instantOk && (ms <= 0 || E.instant > 0 || W.reduced)) {
        try { fn(1); } catch (err) { if (window.console) console.error(err); }
        res();
        return;
      }
      var a = { t0: E.vt, dur: Math.max(0, ms), fn: fn, ease: ease, res: res, done: false };
      try { fn(ease(0)); } catch (err) { if (window.console) console.error(err); }
      E.list.push(a);
      kick();
    });
  }
  W.tween = function (ms, fn, ease) { return addTimer(+ms || 0, fn || noop, ease || W.ease.inOut, true); };
  W.wait = function (ms) { return addTimer(+ms || 0, noop, W.ease.linear, false); };
  W.cancelAll = function () {
    var l = E.list.slice();
    for (var i = 0; i < l.length; i++) {
      try { l[i].fn(1); } catch (err) { /* 元素可能已经被换掉 */ }
      finish(l[i]);
    }
  };

  // ------------------------------------------------------------------ 旁白读时估计
  W.CPS = 5.5;
  W.TTS_LOAD_MS = 6000;   // 父页面 TTS 首字节要 3～9 s：每句超时再加这段加载余量
  // 按"读出来的音节"粗估：汉字 1；连续数字 1 位 1、2 位 2.5、3 位 3.5、更长按位数；连续字母（变量名 r、flag、top）
  // 1 + 0.4×(长度−1)；ASCII 符号（[ ] = ( ) * , . + - 等）0.3；中文标点和其它符号 0.5；空白不算。
  W.estimateMs = function (text) {
    var s = String(text == null ? '' : text).replace(/<[^>]*>/g, ''), u = 0, i = 0, n = s.length;
    function isD(c) { return c >= 48 && c <= 57; }
    function isL(c) { return (c >= 65 && c <= 90) || (c >= 97 && c <= 122); }
    while (i < n) {
      var c = s.charCodeAt(i), j = i;
      if (c <= 32 || c === 0x3000) { i++; continue; }
      if (isD(c)) { while (j < n && isD(s.charCodeAt(j))) j++; var d = j - i; u += d === 1 ? 1 : d === 2 ? 2.5 : d === 3 ? 3.5 : d; i = j; continue; }
      if (isL(c)) { while (j < n && isL(s.charCodeAt(j))) j++; u += 1 + 0.4 * (j - i - 1); i = j; continue; }
      if ((c >= 0x3400 && c <= 0x9fff) || (c >= 0xf900 && c <= 0xfaff)) u += 1;
      else if (c < 128) u += 0.3;
      else u += 0.5;
      i++;
    }
    return Math.round(u / W.CPS * 1000);
  };

  // ------------------------------------------------------------------ 按 key 复用元素（snap → 重画 → morph）
  var SVG_TF = /translate\(\s*(-?[\d.eE+-]+)(?:[\s,]+(-?[\d.eE+-]+))?\s*\)/;
  function isSvg(el) { return typeof SVGElement !== 'undefined' && el instanceof SVGElement; }
  function svgPos(el) {
    var m = SVG_TF.exec(el.getAttribute('transform') || '');
    return { x: m ? parseFloat(m[1]) || 0 : 0, y: m && m[2] != null ? parseFloat(m[2]) || 0 : 0 };
  }
  function setSvgPos(el, base, x, y) {
    var rest = (base || '').replace(SVG_TF, '').trim();
    el.setAttribute('transform', 'translate(' + x.toFixed(2) + ' ' + y.toFixed(2) + ')' + (rest ? ' ' + rest : ''));
  }
  function offs(el, attr) {
    var v = el && el.getAttribute(attr);
    if (!v) return null;
    var p = v.split(/[\s,]+/);
    return { x: parseFloat(p[0]) || 0, y: parseFloat(p[1]) || 0 };
  }
  function opacityOf(el) {
    try { var o = parseFloat(getComputedStyle(el).opacity); return isNaN(o) ? 1 : o; } catch (e) { return 1; }
  }
  function collect(root) {
    var out = {}, rr = root.getBoundingClientRect(), list = root.querySelectorAll('[data-k]');
    for (var i = 0; i < list.length; i++) {
      var el = list[i], k = el.getAttribute('data-k'), it = { el: el, key: k };
      if (isSvg(el)) {
        var p = svgPos(el);
        it.svg = true; it.x = p.x; it.y = p.y; it.tf = el.getAttribute('transform') || '';
        it.host = el.ownerSVGElement; it.sig = (el.getAttribute('class') || '') + '\u0001' + el.innerHTML;
      } else {
        var r = el.getBoundingClientRect();
        it.svg = false; it.x = r.left - rr.left; it.y = r.top - rr.top; it.w = r.width; it.h = r.height;
        it.sig = (el.className || '') + '\u0001' + el.textContent;
      }
      it.op = opacityOf(el);
      out[k] = it;
    }
    return out;
  }
  W.snap = function (root) { return { root: root, items: root ? collect(root) : {} }; };
  W.morph = function (snap, o) {
    o = o || {};
    var root = snap && snap.root;
    if (!root) return Promise.resolve();
    var ms = o.ms == null ? 480 : o.ms, before = snap.items, after = collect(root), jobs = [], used = {};
    var defArc = o.arc || 0;
    function arcOf(el) { var a = el.getAttribute('data-arc'); return a == null ? defArc : parseFloat(a) || 0; }
    function ensureRel() {
      try { if (getComputedStyle(root).position === 'static') root.style.position = 'relative'; } catch (e) { /* 忽略 */ }
    }
    function htmlGhost(p) {
      ensureRel();
      var g = p.el;
      g.removeAttribute('data-k');
      g.style.position = 'absolute'; g.style.left = (p.x + root.scrollLeft) + 'px'; g.style.top = (p.y + root.scrollTop) + 'px';
      g.style.width = p.w + 'px'; g.style.height = p.h + 'px'; g.style.margin = '0'; g.style.pointerEvents = 'none';
      g.style.boxSizing = 'border-box'; g.style.transform = '';
      root.appendChild(g);
      return g;
    }
    Object.keys(after).forEach(function (k) {
      var c = after[k], p = before[k], copy = false;
      if (!p) { var fk = c.el.getAttribute('data-from'); if (fk && before[fk]) { p = before[fk]; copy = true; } }
      if (p && !copy) used[k] = 1;
      var late = c.el.hasAttribute('data-late');
      if (!p) {   // 新出现：淡入（可从偏移处落入）
        var en = offs(c.el, 'data-enter') || o.enter || { x: 0, y: 0 };
        jobs.push({ kind: 'enter', c: c, dx: en.x, dy: en.y, late: late });
        return;
      }
      if (p.el === c.el && Math.abs(p.x - c.x) < 0.5 && Math.abs(p.y - c.y) < 0.5) return;   // 原地复用（页面自己改了属性）
      var dx = p.x - c.x, dy = p.y - c.y, moved = Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5;
      var changed = !copy && p.el !== c.el && p.sig !== c.sig;
      if (!moved && !changed) return;
      jobs.push({ kind: 'move', c: c, p: p, dx: moved ? dx : 0, dy: moved ? dy : 0, arc: moved ? arcOf(c.el) : 0, changed: changed, late: late });
    });
    Object.keys(before).forEach(function (k) {
      if (after[k] || used[k]) return;
      var p = before[k];
      if (p.el.isConnected && root.contains(p.el)) return;
      var ex = offs(p.el, 'data-exit') || o.exit || { x: 0, y: 0 };
      jobs.push({ kind: 'exit', p: p, dx: ex.x, dy: ex.y });
    });
    if (!jobs.length) return Promise.resolve();
    // 准备：幽灵元素（旧样式淡出 / 离场）、初始位置
    jobs.forEach(function (j) {
      if (j.kind === 'move' && j.changed) {
        var g = j.p.el;
        if (g.isConnected) g = g.cloneNode(true);
        g.removeAttribute('data-k');
        if (j.c.svg) { if (j.c.el.parentNode) j.c.el.parentNode.insertBefore(g, j.c.el.nextSibling); j.ghost = g; }
        else j.c.el.style.opacity = String(0.25 * j.c.op);   // HTML：新内容从浅到深"刷新"一下
      } else if (j.kind === 'exit') {
        var p = j.p;
        if (p.svg) {
          var host = (p.host && p.host.isConnected) ? p.host : (isSvg(root) ? root : root.querySelector('svg'));
          if (!host) return;
          p.el.removeAttribute('data-k');
          host.appendChild(p.el);
          j.ghost = p.el;
        } else j.ghost = htmlGhost(p);
      }
    });
    function place(el, it, x, y, isSvgEl) {
      if (isSvgEl) setSvgPos(el, it.tf, x, y);
      else el.style.transform = 'translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)';
    }
    return W.tween(ms, function (t) {
      var end = t >= 1;
      jobs.forEach(function (j) {
        var c = j.c, el;
        if (j.kind === 'enter') {
          el = c.el;
          var te = j.late ? clamp(t * 2 - 1, 0, 1) : t;
          if (end) { el.style.opacity = ''; if (c.svg) { if (c.tf) el.setAttribute('transform', c.tf); else el.removeAttribute('transform'); } else el.style.transform = ''; return; }
          el.style.opacity = String(te * c.op);
          if (j.dx || j.dy) {
            if (c.svg) setSvgPos(el, c.tf, c.x + j.dx * (1 - te), c.y + j.dy * (1 - te));
            else el.style.transform = 'translate(' + (j.dx * (1 - te)).toFixed(1) + 'px,' + (j.dy * (1 - te)).toFixed(1) + 'px)';
          }
        } else if (j.kind === 'move') {
          el = c.el;
          var ox = j.dx * (1 - t), oy = j.dy * (1 - t);
          if (j.arc && Math.abs(j.dx) > 2) oy += Math.sin(Math.PI * t) * Math.min(j.arc, Math.abs(j.dx) * 0.4) * (j.dx < 0 ? -1 : 1);
          if (end) {
            if (c.svg) { if (c.tf) el.setAttribute('transform', c.tf); else el.removeAttribute('transform'); } else el.style.transform = '';
            el.style.opacity = '';
            if (j.ghost && j.ghost.parentNode) j.ghost.parentNode.removeChild(j.ghost);
            return;
          }
          if (c.svg) setSvgPos(el, c.tf, c.x + ox, c.y + oy);
          else if (ox || oy) el.style.transform = 'translate(' + ox.toFixed(1) + 'px,' + oy.toFixed(1) + 'px)';
          if (j.changed) {
            if (j.ghost) {
              var go = j.late ? clamp(1 - t * 2, 0, 1) : 1 - t;
              j.ghost.style.opacity = String(go * j.p.op);
              if (j.late) el.style.opacity = String(clamp(t * 2 - 1, 0, 1) * c.op);
              setSvgPos(j.ghost, j.p.tf, j.p.x + (c.x + ox - j.p.x), j.p.y + (c.y + oy - j.p.y));
            } else el.style.opacity = String((0.25 + 0.75 * t) * c.op);
          }
        } else if (j.kind === 'exit') {
          var g = j.ghost;
          if (!g) return;
          if (end) { if (g.parentNode) g.parentNode.removeChild(g); return; }
          g.style.opacity = String((1 - t) * j.p.op);
          place(g, j.p, (j.p.svg ? j.p.x : 0) + j.dx * t, (j.p.svg ? j.p.y : 0) + j.dy * t, j.p.svg);
        }
      });
    }, o.ease || W.ease.inOut);
  };

  // ------------------------------------------------------------------ 样式（颜色只用 CSS 变量，带兜底值）
  var CSS = [
    ':root{--wm-ink:var(--ink,#16213B);--wm-ink-2:var(--ink-2,#5A6478);--wm-line:var(--line,#D9DEE7);--wm-line-soft:var(--line-soft,#EEF1F5);',
    '--wm-btn-line:var(--btn-line,#C7CED9);--wm-panel:var(--panel,var(--paper,#FFFFFF));--wm-chip:var(--chip,var(--primary-soft,#F0F3F8));',
    '--wm-track:var(--track,#E6EAF1);--wm-amber:var(--amber,var(--accent,#D9962B));--wm-amber-soft:var(--amber-soft,var(--glow-soft,#FBEFD6));',
    '--wm-amber-deep:var(--amber-deep,var(--glow-deep,#7A4F0A));',
    '--wm-mono:ui-monospace,Consolas,"Cascadia Mono","Microsoft YaHei",monospace}',
    '.wm-caption{position:relative;display:grid;align-items:start;min-height:calc(var(--wm-cap-min,2) * 1.6em + 2px);font-size:calc(17px * var(--wm-k,1));line-height:1.6;color:var(--wm-ink);margin:0;padding:0 2px}',
    '.wm-caption>.wm-cap-line{grid-area:1/1;opacity:0;transition:opacity .18s ease;max-height:calc(4.8em + 2px);overflow-y:auto;overscroll-behavior:contain;text-wrap:pretty}',
    '.wm-caption>.wm-cap-line.wm-in{opacity:1}',
    '.wm-caption>.wm-cap-line.wm-out{opacity:0;pointer-events:none}',
    '.wm-caption>.wm-cap-line.wm-m{font-size:.91em}',
    '.wm-caption>.wm-cap-line.wm-s{font-size:.83em}',
    '.wm-bar{position:sticky;bottom:0;z-index:20;display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 0;background:var(--wm-panel);border-top:1px solid var(--wm-line-soft)}',
    '.wm-btn{height:32px;min-width:32px;padding:0 10px;border-radius:6px;border:1px solid var(--wm-btn-line);background:var(--wm-panel);color:var(--wm-ink);',
    'font:inherit;font-size:13px;font-weight:500;line-height:1;display:inline-flex;align-items:center;justify-content:center;gap:5px;cursor:pointer;white-space:nowrap;box-sizing:border-box}',
    '.wm-btn:hover{background:var(--wm-chip)}',
    '.wm-btn.wm-icon{width:32px;padding:0}',
    '.wm-btn.wm-main{min-width:76px;background:var(--wm-ink);border-color:var(--wm-ink);color:var(--wm-panel);font-weight:600}',
    '.wm-btn.wm-main:hover{background:var(--wm-ink)}',
    '.wm-btn[aria-pressed="true"]{background:var(--wm-amber-soft);border-color:var(--wm-amber);color:var(--wm-amber-deep)}',
    '.wm-btn:disabled{opacity:.45;cursor:default}',
    '.wm-btn:focus-visible{outline:2px solid var(--wm-amber);outline-offset:1px}',
    '.wm-btn svg{width:15px;height:15px;flex:none}',
    '.wm-speed{min-width:48px;font-family:var(--wm-mono)}',
    '.wm-prog{flex:1 1 120px;min-width:96px;display:flex;align-items:center;gap:8px}',
    '.wm-track{position:relative;flex:1;height:6px;border-radius:999px;background:var(--wm-track);cursor:pointer}',
    '.wm-track::before{content:"";position:absolute;left:0;right:0;top:-10px;bottom:-10px}',
    '.wm-fill{position:absolute;left:0;top:0;bottom:0;width:0;border-radius:inherit;background:var(--wm-amber);transition:width .25s ease}',
    '.wm-count{font-family:var(--wm-mono);font-size:12.5px;color:var(--wm-ink-2);min-width:52px;text-align:right;white-space:nowrap}',
    '@media (max-width:480px){.wm-prog{order:10;flex-basis:100%}}',
    '@media (prefers-reduced-motion: reduce){.wm-caption>.wm-cap-line,.wm-fill{transition:none}}',
    // 游戏风（K12 预制动画在 <html data-style="kid|teen"> 下用；algoviz / stage / 兜底动画没有 data-style，不受影响）。
    // 颜色仍从页面 token 取（--ink / --panel / --amber …，页面按画风定义），这里只补形状与少量画风专属色。
    ':root[data-style]{--wm-cap-min:2}',
    '[data-style] .wm-caption{min-height:calc(var(--wm-cap-min,2) * 1.6em + 22px);padding:9px 14px 9px 40px;border-radius:16px;background:var(--wm-panel)}',
    // 字幕前的小灯：琥珀水滴 + 两个眼点（纯 CSS）
    '[data-style] .wm-caption::before{content:"";position:absolute;left:14px;top:calc(9px + .8em - 7px);width:17px;height:17px;border-radius:50% 0 50% 50%;transform:rotate(-45deg);background:var(--wm-amber)}',
    '[data-style] .wm-caption::after{content:"";position:absolute;left:18px;top:calc(9px + .8em);width:3px;height:3.5px;border-radius:50%;background:var(--on-amber,#3C290B);box-shadow:6px 0 0 var(--on-amber,#3C290B)}',
    '[data-style] .wm-bar{gap:8px;padding:10px 0 12px;background:transparent;border-top:0}',
    '[data-style] .wm-btn{font-family:inherit}',
    '[data-style] .wm-prog{gap:10px}',
    '[data-style="kid"] .wm-caption{font-size:calc(18px * var(--wm-k,1));font-weight:800;box-shadow:0 3px 0 var(--wm-line),inset 0 0 0 2px var(--wm-line-soft)}',
    '[data-style="kid"] .wm-bar{position:sticky;background:linear-gradient(transparent,var(--g-paper,#FFF8EA) 30%)}',
    '[data-style="kid"] .wm-btn{height:40px;min-width:40px;padding:0 14px;border:0;border-radius:14px;background:#fff;color:var(--wm-ink);font-size:14px;font-weight:800;',
    'box-shadow:inset 0 0 0 2px var(--wm-line-soft),0 4px 0 var(--wm-line);transition:transform .1s,box-shadow .1s,filter .15s}',
    '[data-style="kid"] .wm-btn.wm-icon{width:40px;padding:0}',
    '[data-style="kid"] .wm-btn svg{width:18px;height:18px;stroke-width:2.6}',
    '[data-style="kid"] .wm-btn:hover{background:#fff;filter:brightness(1.03)}',
    '[data-style="kid"] .wm-btn:enabled:active{transform:translateY(3px);box-shadow:inset 0 0 0 2px var(--wm-line-soft),0 1px 0 var(--wm-line)}',
    '[data-style="kid"] .wm-btn:disabled{box-shadow:inset 0 0 0 2px var(--wm-line-soft);opacity:.5}',
    '[data-style="kid"] .wm-btn.wm-main{min-width:96px;background:linear-gradient(#FFE272,var(--wm-amber) 70%);color:var(--on-amber,#3C290B);font-weight:900;box-shadow:0 4px 0 #E9A100}',
    '[data-style="kid"] .wm-btn.wm-main:enabled:active{box-shadow:0 1px 0 #E9A100}',
    '[data-style="kid"] .wm-track{height:12px;background:var(--wm-chip);box-shadow:inset 0 2px 0 rgba(0,0,0,.06)}',
    '[data-style="kid"] .wm-fill{background:linear-gradient(90deg,#FFC93C,#FF9F43)}',
    '[data-style="kid"] .wm-count{min-width:0;padding:5px 11px;border-radius:999px;background:#FF7A6B;color:#3B2035;font-weight:800;font-size:13px;box-shadow:0 3px 0 #D65A4C}',
    '[data-style="teen"] .wm-caption{font-weight:500;background:rgba(255,255,255,.05);box-shadow:inset 0 0 0 1px var(--wm-line-soft)}',
    '[data-style="teen"] .wm-caption::before{box-shadow:0 0 12px var(--wm-amber)}',
    '[data-style="teen"] .wm-btn{height:36px;min-width:36px;padding:0 12px;border-radius:10px;border:1px solid var(--wm-line);background:rgba(255,255,255,.06);color:var(--wm-ink);font-size:13px;font-weight:600}',
    '[data-style="teen"] .wm-btn.wm-icon{width:36px;padding:0}',
    '[data-style="teen"] .wm-btn:hover{background:rgba(255,255,255,.13)}',
    '[data-style="teen"] .wm-btn.wm-main{min-width:88px;border-color:transparent;background:var(--wm-amber);color:var(--on-amber,#1E160E);font-weight:700;box-shadow:0 0 14px rgba(255,199,120,.35)}',
    '[data-style="teen"] .wm-btn.wm-main:hover{background:#FFD392}',
    '[data-style="teen"] .wm-track{height:6px;background:rgba(255,255,255,.12)}',
    '[data-style="teen"] .wm-fill{box-shadow:0 0 10px var(--wm-amber)}',
    '[data-style="teen"] .wm-count{color:var(--wm-ink-2)}'
  ].join('\n');
  function injectCss() {
    if (document.getElementById('wm-player-css')) return;
    var st = document.createElement('style');
    st.id = 'wm-player-css';
    st.textContent = CSS;
    (document.head || document.documentElement).appendChild(st);
  }

  var ICON = {
    play: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4.5v15l13-7.5z"/></svg>',
    pause: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="4.5" width="4" height="15" rx="1"/><rect x="14" y="4.5" width="4" height="15" rx="1"/></svg>',
    replay: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/></svg>',
    prev: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>',
    next: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>'
  };
  var SPEEDS = [0.75, 1, 1.25, 1.5];

  function post(msg) { try { if (window.parent && window.parent !== window) window.parent.postMessage(msg, '*'); } catch (e) { /* 忽略 */ } }
  function parseHash() {
    var h = '', out = {};
    try { h = String(location.hash || '').slice(1); } catch (e) { h = ''; }
    var m = /(^|&)step=(\d+)/.exec(h);
    if (m) out.step = parseInt(m[2], 10) || 1;
    if (/(^|&)autoplay=0($|&)/.test(h)) out.autoplay = false;
    return out;
  }

  // ------------------------------------------------------------------ 播放器
  var active = null;
  W.create = function (opts) {
    if (active) active.destroy();
    injectCss();
    var o = {}, k;
    for (k in opts || {}) o[k] = opts[k];
    var MIN = o.minMs == null ? 1800 : o.minMs, MAX = o.maxMs == null ? 15000 : o.maxMs, DWELL = o.dwellMs == null ? 350 : o.dwellMs;
    var standalone = false;
    try { standalone = window.parent === window; } catch (e) { standalone = false; }
    var S = { index: 0, count: Math.max(0, o.count | 0), playing: false, visible: standalone, voice: false, speed: 1, done: false,
      emitted: !!o.emitted, running: false, beatDone: false, started: false, autoplay: true };
    var runTok = 0, renderTok = 0, narr = null, narrSeq = 0, gotVis = standalone, fallback = null, dead = false;
    var P = {};
    var hs = parseHash();
    S.autoplay = o.autoplay !== false && hs.autoplay !== false && hs.step == null && !W.reduced;

    // ---------- 字幕
    var root = o.root || document.body;
    var cap = o.captionHost;
    if (!cap) { cap = document.createElement('div'); root.insertBefore(cap, root.firstChild); }
    cap.classList.add('wm-caption');
    cap.setAttribute('aria-live', 'polite');
    cap.innerHTML = '';
    var capText = null;
    function showCaption(i) {
      var text = S.count ? String(o.caption ? o.caption(i) || '' : '') : '';
      if (text === capText) return;
      capText = text;
      var olds = cap.querySelectorAll('.wm-cap-line');
      for (var q = 0; q < olds.length; q++) {
        var od = olds[q];
        if (W.reduced) { od.parentNode.removeChild(od); continue; }
        od.classList.remove('wm-in'); od.classList.add('wm-out');
        (function (node) { setTimeout(function () { if (node.parentNode) node.parentNode.removeChild(node); }, 220); })(od);
      }
      var line = document.createElement('div');
      var plain = o.html ? text.replace(/<[^>]*>/g, '') : text;
      line.className = 'wm-cap-line' + (plain.length > 120 ? ' wm-s' : plain.length > 72 ? ' wm-m' : '');
      if (o.html) line.innerHTML = text; else line.textContent = text;
      cap.appendChild(line);
      if (W.reduced) line.classList.add('wm-in');
      else { void line.offsetWidth; line.classList.add('wm-in'); }
    }

    // ---------- 控件条
    var bar = o.controlsHost;
    if (!bar) { bar = document.createElement('div'); root.appendChild(bar); }
    bar.classList.add('wm-bar');
    var extras = (o.extraControls || []).filter(Boolean);
    extras.forEach(function (x) { if (x.parentNode) x.parentNode.removeChild(x); });
    bar.innerHTML = '';
    function mkBtn(cls, html, title, fn) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'wm-btn ' + cls; b.innerHTML = html;
      if (title) { b.title = title; b.setAttribute('aria-label', title); }
      b.addEventListener('click', fn);
      bar.appendChild(b);
      return b;
    }
    var bReplay = mkBtn('wm-icon', ICON.replay, '重播', function () { P.replay(); });
    var bPrev = mkBtn('wm-icon', ICON.prev, '上一步（←）', function () { P.prev(); });
    var bMain = mkBtn('wm-main', '', '', function () { P.toggle(); });
    var bNext = mkBtn('wm-icon', ICON.next, '下一步（→）', function () { P.next(); });
    var prog = document.createElement('div'); prog.className = 'wm-prog';
    var track = document.createElement('div'); track.className = 'wm-track'; track.setAttribute('role', 'slider'); track.setAttribute('aria-label', '播放进度');
    var fill = document.createElement('div'); fill.className = 'wm-fill';
    var cnt = document.createElement('span'); cnt.className = 'wm-count';
    track.appendChild(fill); prog.appendChild(track); prog.appendChild(cnt); bar.appendChild(prog);
    track.addEventListener('click', function (e) {
      var r = track.getBoundingClientRect();
      if (!r.width || !S.count) return;
      P.goto(Math.floor(clamp((e.clientX - r.left) / r.width, 0, 0.9999) * S.count));
    });
    var bSpeed = mkBtn('wm-speed', '1×', '播放速度', function () {
      var i = SPEEDS.indexOf(S.speed);
      P.setSpeed(SPEEDS[(i + 1) % SPEEDS.length]);
    });
    extras.forEach(function (x) { bar.appendChild(x); });

    function updateUI() {
      var n = S.count, i = S.index, last = n > 0 && i >= n - 1;
      cnt.textContent = n ? (i + 1) + ' / ' + n : '';
      fill.style.width = n ? ((i + 1) / n * 100).toFixed(2) + '%' : '0';
      track.setAttribute('aria-valuenow', String(i + 1)); track.setAttribute('aria-valuemax', String(n));
      bPrev.disabled = !n || i <= 0;
      bNext.disabled = !n || last;
      bReplay.disabled = !n;
      bMain.disabled = !n;
      var label, icon;
      if (S.playing) { label = '暂停'; icon = ICON.pause; }
      else if (S.done && last) { label = '重播'; icon = ICON.replay; }
      else { label = (S.started || i > 0) ? '继续' : '播放'; icon = ICON.play; }
      bMain.innerHTML = icon + label;
      bMain.title = label + '（空格）';
      bMain.setAttribute('aria-label', label);
      bSpeed.textContent = S.speed + '×';
    }
    function syncEngine() {
      E.paused = !(S.playing && S.visible);
      E.rate = S.speed;
      if (!E.paused) kick();
    }

    // ---------- 旁白
    function stopNarr(keep) {
      if (narr && !narr.done && narr.seq) post({ type: 'NARRATE_STOP' });
      if (narr && !narr.done) { narr.seq = 0; narr.pending = true; }
      if (!keep) narr = null;
    }
    function finishNarr(n) { if (n && !n.done) { n.done = true; n.res(); } }
    function sendNarr() {
      var n = narr;
      if (!n || n.done || !S.playing || !S.visible) return;
      var seq = ++narrSeq;
      n.seq = seq; n.pending = false; n.t0 = E.vt;
      post({ type: 'NARRATE', seq: seq, text: n.text, rate: S.speed });
      var pre = [];
      for (var j = n.index + 1; j < S.count && pre.length < 2; j++) { var t = plainCaption(j); if (t) pre.push(t); }
      if (pre.length) post({ type: 'NARRATE_PREFETCH', texts: pre });
      W.wait(n.est * 1.6 + 2500 + W.TTS_LOAD_MS).then(function () { if (narr === n && n.seq === seq) finishNarr(n); });
    }
    function plainCaption(i) { var t = o.caption ? String(o.caption(i) || '') : ''; return o.html ? t.replace(/<[^>]*>/g, '') : t; }
    function narrate(i, text, est) {
      return new Promise(function (res) {
        narr = { index: i, text: text, est: est, res: res, seq: 0, done: false, pending: true, t0: 0 };
        sendNarr();
      });
    }
    function onNarrDone(seq, ok) {
      var n = narr;
      if (!n || n.done || !seq || n.seq !== seq) return;
      if (ok) { finishNarr(n); return; }
      var rest = Math.max(0, n.est - (E.vt - n.t0));
      W.wait(rest).then(function () { if (narr === n && n.seq === seq) finishNarr(n); });
    }

    // ---------- 一拍
    function callRender(i, animate, from) {
      var my = ++renderTok, r;
      var ctx = { animate: !!animate, from: animate ? from : null, index: i, player: P, alive: function () { return my === renderTok && !dead; } };
      if (!animate) E.instant++;
      try { r = o.render ? o.render(i, ctx) : null; }
      catch (err) { if (window.console) console.error(err); r = null; }
      finally { if (!animate) E.instant--; }
      return Promise.resolve(r).catch(function (err) { if (window.console) console.error(err); });
    }
    function runBeat(i, animate, manual) {
      var tok = ++runTok;
      var from = S.index;
      S.index = i; S.beatDone = false; S.running = false;
      var motionP = callRender(i, animate && !W.reduced, from);
      showCaption(i);
      updateUI();
      post({ type: 'WIDGET_PROGRESS', widget: o.widget, text: (i + 1) + ' / ' + S.count });
      if (o.onStep) { try { o.onStep(i); } catch (err) { if (window.console) console.error(err); } }
      if (!S.playing) {
        if (i >= S.count - 1) { S.done = true; updateUI(); if (manual) emitDone(false); }   // 停在最后一拍：主按钮显示「重播」
        return;
      }
      S.running = true;
      var text = plainCaption(i), est = W.estimateMs(text);
      var mot = animate && !W.reduced ? Math.max(0, +(o.motionMs ? o.motionMs(i) : 600) || 0) : 0;
      var voiceNow = S.voice;
      var silent = est * W.CPS / (o.cps > 0 ? o.cps : W.CPS);   // 没配音时按默读速度算
      var narrP = voiceNow && text ? narrate(i, text, est) : W.wait(clamp(o.overlap ? Math.max(silent + 600, mot + 400) : silent + mot, MIN, MAX));
      Promise.all([motionP, narrP, W.wait(MIN)]).then(function () {
        if (tok !== runTok) return null;
        return voiceNow ? W.wait(DWELL) : null;
      }).then(function () {
        if (tok !== runTok) return;
        narr = null;
        S.running = false; S.beatDone = true;
        if (S.playing) advance();
      });
    }
    function advance() {
      if (S.index < S.count - 1) runBeat(S.index + 1, true);
      else finishPlay();
    }
    function finishPlay() {
      S.playing = false; S.done = true; S.running = false;
      syncEngine(); updateUI();
      emitDone(true);
    }
    function emitDone(viaPlay) {
      if (!S.emitted && o.doneEvent) {
        S.emitted = true;
        var pl = typeof o.donePayload === 'function' ? o.donePayload() : o.donePayload, msg = { type: 'WIDGET_EVENT', event: o.doneEvent };
        if (o.widget) msg.widget = o.widget;
        for (var key in pl || {}) if (key !== 'type' && key !== 'event') msg[key] = pl[key];
        post(msg);
      } else if (!o.doneEvent) S.emitted = true;
      if (viaPlay && o.onDone) { try { o.onDone(); } catch (err) { if (window.console) console.error(err); } }
    }

    // ---------- 公开方法
    P.play = function () {
      if (dead || !S.count) return;
      if (S.done && S.index >= S.count - 1) { P.replay(); return; }
      S.started = true; S.playing = true; S.done = false;
      syncEngine(); updateUI();
      if (S.running) { if (narr && narr.pending) sendNarr(); return; }
      if (S.beatDone) advance(); else runBeat(S.index, false);
    };
    P.pause = function () {
      if (!S.playing) return;
      S.playing = false;
      stopNarr(true);
      syncEngine(); updateUI();
    };
    P.toggle = function () { if (S.playing) P.pause(); else P.play(); };
    P.goto = function (i) {
      if (dead || !S.count) return;
      i = clamp(i | 0, 0, S.count - 1);
      runTok++;
      stopNarr(false);
      W.cancelAll();
      S.done = false;
      runBeat(i, false, true);
    };
    P.next = function () { if (S.index < S.count - 1) P.goto(S.index + 1); };
    P.prev = function () { if (S.index > 0) P.goto(S.index - 1); };
    P.replay = function () {
      if (dead || !S.count) return;
      S.started = true; S.playing = true; S.done = false;
      syncEngine();
      P.goto(0);
    };
    P.setSpeed = function (x) {
      x = +x;
      if (!(x > 0)) return;
      S.speed = x;
      syncEngine(); updateUI();
    };
    P.reset = function (r) {
      r = r || {};
      ['count', 'caption', 'render', 'motionMs', 'donePayload', 'doneEvent'].forEach(function (key) { if (r[key] != null) o[key] = r[key]; });
      S.count = Math.max(0, o.count | 0);
      S.emitted = !!r.emitted;
      S.done = false; S.beatDone = false; S.running = false;
      capText = null;
      runTok++; stopNarr(false); W.cancelAll();
      S.index = 0;
      if (r.play && S.count) { S.started = true; S.playing = true; syncEngine(); }
      runBeat(0, false);
    };
    P.state = function () {
      return { index: S.index, count: S.count, playing: S.playing, visible: S.visible, voice: S.voice, speed: S.speed, done: S.done, reduced: W.reduced };
    };
    P.destroy = function () {
      if (dead) return;
      dead = true; runTok++;
      stopNarr(false);
      W.cancelAll();
      window.removeEventListener('message', onMsg);
      document.removeEventListener('keydown', onKey);
      if (fallback) clearTimeout(fallback);
      if (active === P) active = null;
    };

    // ---------- 可见性 / 消息 / 键盘
    function setVisible(v, voice) {
      var wasVoice = S.voice;
      S.visible = !!v;
      if (v) S.voice = !!voice;
      syncEngine();
      if (!v) { stopNarr(true); updateUI(); return; }
      if (wasVoice && !S.voice && narr && !narr.done) {   // 中途关了配音：按估计读时补足
        var n = narr; n.seq = 0; n.pending = false; post({ type: 'NARRATE_STOP' });
        W.wait(Math.max(0, n.est - (E.vt - n.t0))).then(function () { finishNarr(n); });
      }
      if (!S.started && S.autoplay) { P.play(); return; }
      if (S.playing && narr && narr.pending && S.voice) sendNarr();
      updateUI();
    }
    function onMsg(ev) {
      var d = ev && ev.data;
      if (!d || typeof d !== 'object') return;
      try { if (window.parent !== window && ev.source && ev.source !== window.parent) return; } catch (e) { /* 忽略 */ }
      if (d.type === 'WIDGET_VISIBILITY') {
        gotVis = true;
        if (fallback) { clearTimeout(fallback); fallback = null; }
        setVisible(d.visible !== false, !!(d.narration && d.narration.voice));
      } else if (d.type === 'NARRATE_DONE') onNarrDone(d.seq, d.ok !== false);
    }
    function onKey(e) {
      var t = e.target && e.target.tagName;
      if (t === 'INPUT' || t === 'SELECT' || t === 'TEXTAREA' || t === 'BUTTON' && e.key === ' ' || e.ctrlKey || e.metaKey || e.altKey || !S.count) return;
      if (e.key === 'ArrowRight') { P.next(); e.preventDefault(); }
      else if (e.key === 'ArrowLeft') { P.prev(); e.preventDefault(); }
      else if (e.key === ' ') { P.toggle(); e.preventDefault(); }
    }
    window.addEventListener('message', onMsg);
    if (o.keys !== false) document.addEventListener('keydown', onKey);

    active = P;
    // 起步：先画第一拍（或 #step=N 那一拍）的静态快照，等"可见"再自动播
    var start = hs.step != null ? clamp(hs.step - 1, 0, Math.max(0, S.count - 1)) : 0;
    if (S.count) runBeat(start, false); else updateUI();
    if (standalone) setVisible(true, false);
    else fallback = setTimeout(function () { fallback = null; if (!gotVis && !dead) setVisible(true, false); }, 800);
    return P;
  };

  W.active = function () { return active; };   // 当前播放器（调试 / 自动化验收用）
  window.WMPlayer = W;
})();
