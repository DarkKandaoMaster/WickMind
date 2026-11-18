/* 舞台动画渲染器：widget-config.script → ST.run() 得到每步状态 → 树 / 数组 / 链表画成 SVG，栈 / 队列 / 序列 / 代码 / 说明画成 HTML；
 * 播放交给共享播放器 WMPlayer（_player/wm_player.js）：打开就自动讲，字幕在舞台上方，底部控件条（重播 / 上一步 / 暂停·继续 /
 * 下一步 / 进度 / 倍速）+ 本页的「投影」按钮。
 *
 * 节拍：一拍 = 剧本里的一步（say 就是这一拍的字幕 / 旁白）；只有"纯说明步"（没有 ops）会并进紧跟的下一步成一拍
 *   （STR.beats；第一步、最后一步永远单独成拍，合并后字幕不超过 110 字）。不改剧本，也不碰 _core.js。
 * 动效（都走 WMPlayer 的虚拟时钟：暂停冻结、按倍速走；跳步 / #step=N 时直接画静态快照）：
 *   一步里先动"主舞台"（树 / 数组 / 链表 / 代码），再动"旁边的面板"（栈 / 队列 / 序列 / 说明，落后 MS.lag）：
 *   - 树：每步整张重画后 WMPlayer.snap → morph 按 key 复用元素——结点 N-名字、标注 L-名字、指针 P-名字、树枝 E-双亲-孩子、
 *     高亮边 H-双亲-孩子；指针沿直线平移过去，树形变化（tree_set）时结点从旧位置挪到新位置、新结点从双亲处长出来、
 *     viewBox 与树枝同步插值；新高亮的边沿"双亲 → 孩子"描出来（多条依次）；结点换色（当前 / 已访问 / 完成）等指针到了再渐变，
 *     新的当前结点轻轻放大一下。
 *   - 数组 / 链表：格子按下标 C-i、指针按名字 morph；改值的格子放大一下。
 *   - 栈 / 队列 / 序列：元素 key 由 ops 逐个推出来（push / enqueue / append 发新 key，pop / dequeue / clear 去掉），
 *     出栈往上滑走、出队往左滑走、其余元素平移补位；新进的元素依次落入，值恰好是树上某个结点名时从那个结点"飞"过来（如访问序列）。
 *   - 代码：高亮条平移到新行，代码框内部滚动跟着补间。
 *   动效名义时长见 MS（1×，一般一步 0.5～1.2 s），每拍的总长由 motionMs() 报给播放器。
 * 与父页面的约定（朗读 / 可见性见 wm_player.js 顶部）：
 *   WIDGET_PROGRESS {widget:'stage', text:'7 / 15'}（播放器发，按拍计）
 *   WIDGET_STATE    {widget:'stage', summary:'第 7 / 15 步：…', detail:{…}}
 *   WIDGET_EVENT    {widget:'stage', event:'demo_done', topicId, algo:'stage', kind, steps}  —— 第一次播完最后一拍时发（隐藏时暂停，不会隐藏着播完）
 *   收 SET_WIDGET_STATE {state:{restart?, projector?, step?}}（step 按剧本步数 1 起）
 * 地址：#proj 投影模式；#step=N 停在第 N 拍（不合并时 = 第 N 步）的静态快照；#autoplay=0 不自动播；可组合 #proj&step=7。
 */
var STR = typeof STR !== 'undefined' ? STR : {};

// ---------------------------------------------------------------- 合并节拍（不碰 DOM，node 里也能跑）
STR.MAXC = 110;
STR.pure = function (st) { return !((st && st.ops) || []).length; };
// n = ST.run 跑出来的步数（剧本出错时比 script.steps 少）→ [[步下标…] 每拍]
STR.beats = function (script, n) {
  var list = (script && script.steps) || [], out = [], cur = null;
  function len(k) { return String((list[k] || {}).say || '').length; }
  for (var i = 0; i < n; i++) {
    var join = cur && cur.length === 1 && cur[0] > 0 && STR.pure(list[cur[0]]) && i < n - 1 && len(cur[0]) + len(i) <= STR.MAXC;
    if (join) cur.push(i);
    else { cur = [i]; out.push(cur); }
  }
  return out;
};

(function () {
  if (typeof document === 'undefined') return;   // node 里只用上面的 STR.beats
  var cfg = {};
  try { cfg = JSON.parse(document.getElementById('widget-config').textContent) || {}; } catch (e) { cfg = {}; }
  var script = cfg.script || {};
  var $ = function (id) { return document.getElementById(id); };
  var SVGNS = 'http://www.w3.org/2000/svg';
  var WM = window.WMPlayer;
  var K = 1;
  var out = ST.run(script), steps = out.steps, list = script.steps || [];
  var sceneDefs = script.scene || [], views = [], viewById = {}, gen = 0, cur = -1, lastState = '', player = null;
  var beats = STR.beats(script, steps.length), keysAt = {}, freshAt = {}, plans = [];
  var KIND_CN = { tree: '树', array: '数组', list: '单链表', stack: '栈', queue: '队列', sequence: '序列', code: '代码', note: '说明' };
  var MAIN = { tree: 1, array: 1, list: 1, code: 1 };   // 先动的"主舞台"；其余是落后 MS.lag 再动的面板
  // 动效名义时长（1× 毫秒）
  var MS = { move: 560, layout: 820, draw: 520, lightAt: 260, light: 460, lag: 360, panel: 520, fly: 680, stagger: 170, code: 460, gap: 260 };

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function sv(tag, attrs, text) {
    var e = document.createElementNS(SVGNS, tag);
    for (var k in attrs || {}) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    return e;
  }
  function clearKids(n) { while (n.firstChild) n.removeChild(n.firstChild); }
  function post(msg) { try { window.parent.postMessage(msg, '*'); } catch (e) {} }
  function textW(s, fs) { var w = 0; Array.from(String(s)).forEach(function (c) { w += c.charCodeAt(0) > 255 ? fs : fs * 0.62; }); return w; }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function tr(x, y) { return 'translate(' + (+x).toFixed(2) + ' ' + (+y).toFixed(2) + ')'; }
  function inList(arr, v) { return (arr || []).indexOf(v) >= 0; }
  function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
  var shapeCache = {};
  function shapeOf(t) { if (!shapeCache[t]) shapeCache[t] = ST.parseTree(t); return shapeCache[t]; }
  function alive(ctx, g) { return ctx.alive() && g === gen; }
  // 先从 morph 里摘掉（自己做动效的元素），morph 收集完再挂回 key，下一步才能按 key 对上
  function hideKey(e) { var k = e.getAttribute('data-k'); e.removeAttribute('data-k'); return function () { e.setAttribute('data-k', k); }; }

  // 指针按场景分组：{sid: {key: [name…]}}（数组 / 链表的 key 是 0 起下标）
  function pointerMap(snap) {
    var m = {};
    var ps = (snap && snap.pointers) || {};
    Object.keys(ps).forEach(function (name) {
      var r = /^([A-Za-z_][A-Za-z0-9_]*)(?:\[(-?\d+)\]|\.([\s\S]+))$/.exec(ps[name]);
      if (!r) return;
      var sid = r[1], def = viewById[sid] && viewById[sid].s, key;
      if (!def) return;
      key = r[2] != null ? parseInt(r[2], 10) - (def.index_from || 0) : r[3];
      (m[sid] = m[sid] || {});
      (m[sid][key] = m[sid][key] || []).push(name);
    });
    return m;
  }

  // 箭头指针标签：名字 + 一支短箭头（down = 指向下方的结点）。key P-名字，位置写在 translate 上（morph 平移）
  function ptrTag(name, down, x, y) {
    var g = sv('g', { 'class': 'ptr', 'data-k': 'P-' + name, transform: tr(x, y), 'data-enter': down ? '0,-12' : '0,12', 'data-exit': down ? '0,-12' : '0,12' }), fs = 14 * K;
    if (down) {
      g.appendChild(sv('text', { x: 0, y: -15 * K, 'font-size': fs }, name));
      g.appendChild(sv('path', { d: 'M0 ' + (-11 * K) + 'V0M' + (-4 * K) + ' ' + (-5 * K) + 'L0 0L' + (4 * K) + ' ' + (-5 * K) }));
    } else {
      g.appendChild(sv('path', { d: 'M0 ' + (11 * K) + 'V0M' + (-4 * K) + ' ' + (5 * K) + 'L0 0L' + (4 * K) + ' ' + (5 * K) }));
      g.appendChild(sv('text', { x: 0, y: 11 * K + fs, 'font-size': fs }, name));
    }
    return g;
  }
  function chip(text, fresh, key, x, y) {
    var fs = 13 * K, w = textW(text, fs) + 12 * K, h = 20 * K;
    var g = sv('g', { 'class': 'chip' + (fresh ? ' new' : ''), 'data-k': key, transform: tr(x, y), 'data-enter': '0,6' });
    g.appendChild(sv('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 4 * K }));
    g.appendChild(sv('text', { x: 0, y: 0.5, 'font-size': fs }, text));
    return g;
  }
  function styleCls(cur, marks, key) {
    var m = marks && marks[key];
    return (m === 'visited' ? ' vis' : m === 'done' ? ' done' : '') + (inList(cur, key) ? ' cur' : '');
  }
  function cellCls(st, i) {
    var m = (st.marks || {})[String(i)];
    return (m === 'visited' ? ' vis' : m === 'done' ? ' done' : '') + (inList(st.cur, i) ? ' cur' : '');
  }
  // 放大一下（scale 在 (cx, cy) 处），用于新的当前结点 / 改了值的格子
  function pulse(inner, cx, cy, ms) {
    return WM.tween(ms, function (t) {
      var s = 1 + 0.16 * Math.sin(Math.PI * t);
      if (t >= 1) inner.removeAttribute('transform');
      else inner.setAttribute('transform', 'translate(' + cx + ' ' + cy + ') scale(' + s.toFixed(4) + ') translate(' + (-cx) + ' ' + (-cy) + ')');
    }, WM.ease.linear);
  }
  // SVG 元素换样式：旧样子的复制品叠在上面淡出
  function crossClass(g, want, ms, onT) {
    var ghost = g.cloneNode(true);
    ghost.removeAttribute('data-k');
    ghost.setAttribute('aria-hidden', 'true');
    if (g.parentNode) g.parentNode.insertBefore(ghost, g.nextSibling);
    g.setAttribute('class', want);
    return WM.tween(ms, function (t) {
      ghost.style.opacity = String(1 - t);
      if (onT) onT(t);
      if (t >= 1 && ghost.parentNode) ghost.parentNode.removeChild(ghost);
    }, WM.ease.inOut);
  }
  function seg(a, b, R) {
    var dx = b.x - a.x, dy = b.y - a.y, len = Math.sqrt(dx * dx + dy * dy) || 1;
    return { x1: a.x + dx / len * R, y1: a.y + dy / len * R, x2: b.x - dx / len * R, y2: b.y - dy / len * R, len: Math.max(len - 2 * R, 1) };
  }
  function setSeg(l, s) { l.setAttribute('x1', s.x1.toFixed(2)); l.setAttribute('y1', s.y1.toFixed(2)); l.setAttribute('x2', s.x2.toFixed(2)); l.setAttribute('y2', s.y2.toFixed(2)); }

  // ================================================================ 树
  function TreeView(s, body) {
    this.s = s;
    this.svg = sv('svg', { role: 'img', 'aria-label': (s.label || '树') + '的示意图' });
    body.appendChild(this.svg);
    this.pos = null; this.vb = null; this.tree = null; this.nodes = {}; this.lines = {}; this.R = 0;
  }
  TreeView.prototype.geom = function (sh) {
    var R = 22 * K, UX = (sh.binary ? 58 : 64) * K, UY = 88 * K, padX = R + 28 * K, padT = R + 36 * K, padB = R + 30 * K;
    var L = ST.layout(sh), w = Math.max(L.w * UX + 2 * padX, 220 * K), offX = (w - L.w * UX) / 2, pos = {};
    for (var n in L.pos) pos[n] = { x: offX + L.pos[n].x * UX, y: padT + L.pos[n].d * UY };
    return { pos: pos, w: w, h: sh.root == null ? 2 * R + 60 * K : L.h * UY + padT + padB, R: R };
  };
  // 静态画第 st 步（整张重画，元素都带 key）
  TreeView.prototype.paint = function (st, prev, ptrs) {
    var self = this, sh = shapeOf(st.tree), G = this.geom(sh), R = G.R, svg = this.svg;
    var pl = (prev && prev.labels) || {};
    clearKids(svg);
    svg.setAttribute('viewBox', '0 0 ' + G.w.toFixed(1) + ' ' + G.h.toFixed(1));
    svg.setAttribute('width', Math.round(G.w)); svg.setAttribute('height', Math.round(G.h));
    this.pos = G.pos; this.vb = [G.w, G.h]; this.tree = st.tree; this.R = R; this.nodes = {}; this.lines = {};
    var gE = sv('g'), gH = sv('g'), gN = sv('g'), gL = sv('g'), gP = sv('g');
    [gE, gH, gN, gL, gP].forEach(function (g) { svg.appendChild(g); });
    if (sh.root == null) gN.appendChild(sv('text', { x: G.w / 2, y: G.h / 2, 'class': 'empty', 'font-size': 16 * K, 'data-k': 'empty' }, '∅ 空树'));
    // 树枝（按双亲 → 孩子，结点名里有 "-" 也不会拆错）
    sh.order.forEach(function (n) {
      var p = sh.parent[n];
      if (p == null) return;
      var k = p + '-' + n, s = seg(G.pos[p], G.pos[n], R);
      var base = sv('line', { 'class': 'ed', 'data-k': 'E-' + k, 'data-late': '' });
      setSeg(base, s); gE.appendChild(base);
      var c = inList(st.ecur, k) ? 'cur' : ((st.emarks || {})[k] || ''), hl = null;
      if (c) { hl = sv('line', { 'class': 'eh ' + c, 'data-k': 'H-' + k }); setSeg(hl, s); gH.appendChild(hl); }
      self.lines[k] = { a: p, b: n, base: base, hl: hl, cls: c, len: s.len };
    });
    // 结点：新结点从双亲的位置长出来
    sh.order.forEach(function (n) {
      var p = G.pos[n], par = sh.parent[n], pp = par != null ? G.pos[par] : null;
      var g = sv('g', { 'class': 'nd' + styleCls(st.cur, st.marks, n), 'data-k': 'N-' + n, transform: tr(p.x, p.y),
        'data-enter': pp ? (pp.x - p.x).toFixed(1) + ',' + (pp.y - p.y).toFixed(1) : '0,-14' });
      var inner = sv('g', { 'class': 'in' });
      inner.appendChild(sv('circle', { 'class': 'bg', cx: 0, cy: 0, r: R }));
      inner.appendChild(sv('text', { 'class': 'tx', x: 0, y: 0.5, 'font-size': (n.length > 2 ? 14 : 18) * K }, n));
      g.appendChild(inner); gN.appendChild(g);
      self.nodes[n] = g;
      var lab = (st.labels || {})[n] || '';
      if (lab) gL.appendChild(chip(lab, !!prev && lab !== (pl[n] || ''), 'L-' + n, p.x, p.y + R + 15 * K));
    });
    // 指针
    var mine = ptrs || {};
    Object.keys(mine).forEach(function (key) {
      var tp = G.pos[key];
      if (!tp) return;
      mine[key].forEach(function (nm, i) { gP.appendChild(ptrTag(nm, true, tp.x + (i - (mine[key].length - 1) / 2) * 26 * K, tp.y - R - 4 * K)); });
    });
    this.ptrSig = JSON.stringify(mine);
  };
  // 从上一步补间到这一步
  TreeView.prototype.animate = function (st, prev, ptrs, ctx, plan) {
    var self = this, g0 = gen, oldPos = this.pos, oldVb = this.vb, oldTree = this.tree, oldPtr = this.ptrSig;
    var oldCls = {}, oldEdge = {};
    Object.keys(this.nodes).forEach(function (n) { oldCls[n] = self.nodes[n].getAttribute('class'); });
    Object.keys(this.lines).forEach(function (k) { oldEdge[k] = self.lines[k].cls; });
    var snap = WM.snap(this.svg);
    this.paint(st, prev, ptrs);
    var layout = !!oldPos && oldTree !== st.tree, R = this.R, jobs = [];
    // 原地换色的结点：先保持旧样式，等指针 / 描边到了再渐变（位置变了的交给 morph 交叉淡化）
    var hold = [];
    Object.keys(this.nodes).forEach(function (n) {
      var g = self.nodes[n], want = g.getAttribute('class'), op = oldPos && oldPos[n], np = self.pos[n];
      if (oldCls[n] == null || oldCls[n] === want || !op || Math.abs(op.x - np.x) > 0.5 || Math.abs(op.y - np.y) > 0.5) return;
      g.setAttribute('class', oldCls[n]);
      hold.push({ g: g, want: want, pop: inList(st.cur, n) && !/\bcur\b/.test(oldCls[n]) });
    });
    // 新亮起的边：自己描（不进 morph）
    var draws = [], restore = [];
    Object.keys(this.lines).forEach(function (k) {
      var L = self.lines[k];
      if (!L.hl || oldEdge[k]) return;
      restore.push(hideKey(L.hl));
      L.hl.style.strokeDasharray = L.len + ' ' + L.len; L.hl.style.strokeDashoffset = String(L.len);
      draws.push(L);
    });
    var ms = layout ? MS.layout : MS.move;
    jobs.push(WM.morph(snap, { ms: ms }));
    restore.forEach(function (f) { f(); });
    draws.forEach(function (L, j) {
      jobs.push(WM.wait(j * MS.stagger).then(function () {
        if (!alive(ctx, g0)) return null;
        return WM.tween(MS.draw, function (t) {
          L.hl.style.strokeDashoffset = String(L.len * (1 - t));
          if (t >= 1) { L.hl.style.strokeDasharray = ''; L.hl.style.strokeDashoffset = ''; }
        }, WM.ease.inOut);
      }));
    });
    // 树形变了：viewBox 与还在的树枝跟着结点一起插值
    if (layout) {
      var nvb = this.vb, npos = this.pos, svg = this.svg;
      jobs.push(WM.tween(ms, function (t) {
        var w = lerp(oldVb[0], nvb[0], t), h = lerp(oldVb[1], nvb[1], t);
        svg.setAttribute('viewBox', '0 0 ' + w.toFixed(1) + ' ' + h.toFixed(1));
        svg.setAttribute('width', Math.round(w)); svg.setAttribute('height', Math.round(h));
        Object.keys(self.lines).forEach(function (k) {
          var L = self.lines[k], a0 = oldPos[L.a], b0 = oldPos[L.b];
          if (!a0 || !b0) return;
          var a = { x: lerp(a0.x, npos[L.a].x, t), y: lerp(a0.y, npos[L.a].y, t) }, b = { x: lerp(b0.x, npos[L.b].x, t), y: lerp(b0.y, npos[L.b].y, t) };
          var s = seg(a, b, R);
          setSeg(L.base, s); if (L.hl) setSeg(L.hl, s);
        });
      }, WM.ease.inOut));
    }
    if (hold.length) {
      var at = (layout || draws.length || oldPtr !== this.ptrSig) ? plan.lightAt : 0;
      jobs.push(WM.wait(at).then(function () {
        if (!alive(ctx, g0)) return null;
        return Promise.all(hold.map(function (h) {
          var inner = h.g.querySelector('.in');
          return crossClass(h.g, h.want, MS.light, h.pop && inner ? function (t) {
            var s = 1 + 0.16 * Math.sin(Math.PI * t);
            if (t >= 1) inner.removeAttribute('transform'); else inner.setAttribute('transform', 'scale(' + s.toFixed(4) + ')');
          } : null);
        }));
      }));
    }
    return Promise.all(jobs);
  };
  TreeView.prototype.text = function (st) {
    var sh = shapeOf(st.tree);
    if (sh.root == null) return '空树';
    var parts = [(sh.binary ? '扩展先序串 ' : '括号表示 ') + st.tree];
    if ((st.cur || []).length) parts.push('当前 ' + st.cur.join('、'));
    var vis = Object.keys(st.marks || {}).filter(function (k) { return st.marks[k] === 'visited'; });
    if (vis.length) parts.push('已访问 ' + vis.join('、'));
    var labs = Object.keys(st.labels || {});
    if (labs.length) parts.push('标注 ' + labs.map(function (k) { return k + '「' + st.labels[k] + '」'; }).join(' '));
    return parts.join('；');
  };

  // ================================================================ 数组 / 单链表（格子按下标 C-i、指针按名字 morph）
  var PER_ROW = 16;
  function CellsView(s, body) {
    this.s = s; this.base = s.index_from || 0; this.list = s.kind === 'list';
    this.svg = sv('svg', { role: 'img', 'aria-label': (s.label || (this.list ? '单链表' : '数组')) + '的示意图' });
    body.appendChild(this.svg);
    this.cells = {};
  }
  CellsView.prototype.paint = function (st, prev, ptrs) {
    var self = this, svg = this.svg, pst = prev || { items: [], labels: {} }, posOf = {}, w, h, CH;
    clearKids(svg);
    this.cells = {};
    var gC = sv('g'), gL = sv('g'), gP = sv('g');
    svg.appendChild(gC); svg.appendChild(gL); svg.appendChild(gP);
    var n = st.items.length;
    if (!this.list) {
      var CW = 50 * K, chipH = 28 * K, idxH = 18 * K, ptrH = 34 * K, pad = 8 * K;
      CH = 44 * K;
      var cols = Math.max(1, Math.min(n, PER_ROW)), rows = Math.max(1, Math.ceil(n / PER_ROW)), rowH = chipH + CH + idxH + ptrH;
      w = cols * CW + 2 * pad; h = rows * rowH;
      st.items.forEach(function (v, i) {
        var cx = pad + (i % PER_ROW) * CW + CW / 2, y = Math.floor(i / PER_ROW) * rowH + chipH;
        posOf[i] = { x: cx, y: y + CH + idxH + 2 * K };
        var g = sv('g', { 'class': 'nd cl' + cellCls(st, i), 'data-k': 'C-' + i, transform: tr(cx, y), 'data-enter': '0,-14' });
        var inner = sv('g', { 'class': 'in' });
        inner.appendChild(sv('rect', { 'class': 'bg' + (v === '' ? ' hole' : ''), x: -CW / 2 + 2, y: 0, width: CW - 4, height: CH, rx: 5 * K }));
        if (v !== '') inner.appendChild(sv('text', { 'class': 'tx', x: 0, y: CH / 2 + 0.5, 'font-size': (String(v).length > 3 ? 13 : 17) * K }, v));
        g.appendChild(inner); gC.appendChild(g); self.cells[i] = { g: g, inner: inner, cy: CH / 2 };
        gC.appendChild(sv('text', { 'class': 'idx', x: cx, y: y + CH + 14 * K, 'font-size': 12 * K }, String(i + self.base)));
        var lab = (st.labels || {})[String(i)];
        if (lab) gL.appendChild(chip(lab, !!prev && lab !== (pst.labels || {})[String(i)], 'L-' + i, cx, y - chipH / 2));
      });
    } else {
      var DW = 46 * K, NW = 22 * K, GAP = 34 * K, top = 34 * K, lp = 8 * K, lchipH = 28 * K;
      CH = 40 * K;
      w = lp * 2 + Math.max(n, 1) * (DW + NW + GAP); h = top + CH + lchipH + 6 * K;
      if (!n) gC.appendChild(sv('text', { 'class': 'empty', x: w / 2, y: top + CH / 2, 'font-size': 15 * K, 'data-k': 'empty' }, '空表'));
      st.items.forEach(function (v, i) {
        var x = lp + i * (DW + NW + GAP);
        posOf[i] = { x: x + DW / 2, y: top - 3 * K };
        var g = sv('g', { 'class': 'nd cl' + cellCls(st, i), 'data-k': 'C-' + i, transform: tr(x, top), 'data-enter': '14,0' });
        var inner = sv('g', { 'class': 'in' });
        inner.appendChild(sv('rect', { 'class': 'bg', x: 0, y: 0, width: DW, height: CH, rx: 4 * K }));
        inner.appendChild(sv('rect', { 'class': 'bg', x: DW, y: 0, width: NW, height: CH, rx: 4 * K }));
        inner.appendChild(sv('text', { 'class': 'tx', x: DW / 2, y: CH / 2 + 0.5, 'font-size': (String(v).length > 3 ? 13 : 17) * K }, v));
        g.appendChild(inner); gC.appendChild(g); self.cells[i] = { g: g, inner: inner, cx: DW / 2, cy: CH / 2 };
        var cx = x + DW + NW / 2, cy = top + CH / 2;
        if (i < n - 1) {
          var a = sv('g', { 'data-k': 'A-' + i, transform: tr(cx, cy), 'data-late': '' }), x2 = DW + NW + GAP - 2 - (DW + NW / 2);
          a.appendChild(sv('path', { 'class': 'arw', d: 'M0 0H' + (x2 - 6 * K) }));
          a.appendChild(sv('path', { 'class': 'arwh', d: 'M' + x2 + ' 0l' + (-8 * K) + ' ' + (-4.5 * K) + 'v' + (9 * K) + 'z' }));
          gC.appendChild(a);
        } else gC.appendChild(sv('text', { 'class': 'nul', 'data-k': 'nul', transform: tr(cx, cy + 0.5), 'font-size': 15 * K }, '∧'));
        var lab = (st.labels || {})[String(i)];
        if (lab) gL.appendChild(chip(lab, !!prev && lab !== (pst.labels || {})[String(i)], 'L-' + i, x + DW / 2, top + CH + lchipH / 2 + 2 * K));
      });
    }
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h); svg.setAttribute('width', Math.round(w)); svg.setAttribute('height', Math.round(h));
    var mine = ptrs || {};
    Object.keys(mine).forEach(function (key) {
      var tp = posOf[key];
      if (!tp) return;
      mine[key].forEach(function (nm, i) { gP.appendChild(ptrTag(nm, self.list, tp.x + (i - (mine[key].length - 1) / 2) * 24 * K, tp.y)); });
    });
  };
  CellsView.prototype.animate = function (st, prev, ptrs, ctx) {
    var self = this, g0 = gen, snap = WM.snap(this.svg), old = (prev && prev.items) || [];
    this.paint(st, prev, ptrs);
    var jobs = [WM.morph(snap, { ms: MS.move })];
    st.items.forEach(function (v, i) {
      if (i >= old.length || old[i] === v || !self.cells[i]) return;
      var c = self.cells[i];
      jobs.push(WM.wait(MS.move * 0.4).then(function () { return alive(ctx, g0) ? pulse(c.inner, c.cx || 0, c.cy, MS.light) : null; }));
    });
    return Promise.all(jobs);
  };
  CellsView.prototype.text = function (st) {
    var self = this;
    if (this.list) return st.items.length ? st.items.join(' → ') + ' → ∧' : '空表';
    return st.items.map(function (v, i) { return (i + self.base) + ':' + (v === '' ? '空' : v); }).join(' ');
  };

  // ================================================================ 栈 / 队列 / 序列（HTML，元素 key 由 ops 推出）
  function buildKeys() {
    keysAt = {}; freshAt = {};
    sceneDefs.forEach(function (s) {
      if (s.kind !== 'stack' && s.kind !== 'queue' && s.kind !== 'sequence') return;
      var n = 0, curL = (s.items || []).map(function (v) { return { v: String(v), k: 'q' + (++n) }; }), ks = [], fr = [];
      steps.forEach(function (snap, k) {
        var added = {}, items = (snap.scenes[s.id] || {}).items || [];
        ((list[k] || {}).ops || []).forEach(function (op) {
          if (String(op.target || '').trim() !== s.id) return;
          if (op.op === 'push' || op.op === 'enqueue' || op.op === 'append') { var key = 'q' + (++n); curL.push({ v: String(op.value), k: key }); added[key] = 1; }
          else if (op.op === 'pop') curL.pop();
          else if (op.op === 'dequeue') curL.shift();
          else if (op.op === 'clear') curL = [];
        });
        var ok = curL.length === items.length && curL.every(function (c, i) { return c.v === String(items[i]); });
        if (!ok) {   // 推不出来（理论上不会）：按最长公共前缀对齐
          var prev = k > 0 ? ks[k - 1].map(function (key, i) { return { v: String(steps[k - 1].scenes[s.id].items[i]), k: key }; }) : [], lcp = 0;
          while (lcp < prev.length && lcp < items.length && prev[lcp].v === String(items[lcp])) lcp++;
          added = {};
          curL = items.map(function (v, i) { if (i < lcp) return prev[i]; var key = 'q' + (++n); added[key] = 1; return { v: String(v), k: key }; });
        }
        ks.push(curL.map(function (c) { return c.k; }));
        fr.push(curL.filter(function (c) { return added[c.k]; }).map(function (c) { return c.k; }));
      });
      keysAt[s.id] = ks; freshAt[s.id] = fr;
    });
  }
  // 值恰好是树上某个结点名：那个结点的元素（序列 / 队列里的新元素从它那里飞过来）
  function nodeEl(v) {
    for (var i = 0; i < views.length; i++) if (views[i] instanceof TreeView && views[i].nodes[v]) return views[i].nodes[v];
    return null;
  }
  function nodeIn(k, v) {
    return sceneDefs.some(function (s) { return s.kind === 'tree' && steps[k].scenes[s.id] && shapeOf(steps[k].scenes[s.id].tree).has(v); });
  }
  function PanelView(s, body, hint) { this.s = s; this.body = body; this.hint = hint; this.maxN = 0; }
  // 返回画出的元素 [{el, key, cls, fresh, v}]；noCls = 先只给基础样式（morph 收集完再补），避免样式变化被当成"刷新"
  PanelView.prototype.paint = function (st, k, noCls) {
    var s = this.s, keys = (keysAt[s.id] || [])[k] || [], fresh = {}, items = st.items, outEls = [];
    ((freshAt[s.id] || [])[k] || []).forEach(function (x) { fresh[x] = 1; });
    clearKids(this.body);
    function item(v, i, cls, exit) {
      var e = el('div', 'it', v);
      e.setAttribute('data-k', 'K-' + (keys[i] || 'x' + i));
      e.setAttribute('data-exit', exit);
      var o = { el: e, key: keys[i], cls: cls, fresh: !!fresh[keys[i]], v: v };
      if (!noCls && cls) e.className = 'it ' + cls;
      outEls.push(o);
      return e;
    }
    if (s.kind === 'stack') {
      this.hint.textContent = items.length ? '栈顶在上 · ' + items.length + ' 项' : '';
      var box = el('div', 'stack');
      if (this.minH) box.style.minHeight = this.minH + 'px';
      if (!items.length) box.appendChild(el('div', 'none', '（空栈）'));
      // 栈底在下：DOM 里从栈顶往下排，容器底对齐；太深时只画上面 8 项
      var lo = items.length > 9 ? items.length - 8 : 0;
      for (var i = items.length - 1; i >= lo; i--) box.appendChild(item(items[i], i, i === items.length - 1 ? 'top' : '', '0,-18'));
      if (lo) box.appendChild(el('div', 'none', '……下面还有 ' + lo + ' 项'));
      this.body.appendChild(box);
    } else {
      var row = el('div', 'row');
      this.hint.textContent = items.length ? items.length + ' 项' : '';
      if (s.kind === 'queue') row.appendChild(el('span', 'tag', '队头'));
      if (!items.length) row.appendChild(el('span', 'none', s.kind === 'queue' ? '（空队列）' : '（空）'));
      items.forEach(function (v, i) {
        var cls = s.kind === 'queue' ? (i === 0 ? 'front' : '') : (fresh[keys[i]] ? 'new' : '');
        row.appendChild(item(v, i, cls, s.kind === 'queue' ? '-26,0' : '0,-14'));
      });
      if (s.kind === 'queue') row.appendChild(el('span', 'tag', '队尾'));
      this.body.appendChild(row);
    }
    return outEls;
  };
  PanelView.prototype.animate = function (st, k, ctx) {
    var g0 = gen, kind = this.s.kind;
    // 旧元素先去掉状态样式（栈顶 / 队头 / 新），snap 只比较文字和位置
    Array.prototype.forEach.call(this.body.querySelectorAll('.it'), function (e) { e.className = 'it'; });
    var snap = WM.snap(this.body);
    var items = this.paint(st, k, true), entering = [], restore = [];
    items.forEach(function (o) {
      if (!o.fresh) return;
      restore.push(hideKey(o.el));
      o.el.style.opacity = '0';
      entering.push(o);
    });
    var jobs = [WM.morph(snap, { ms: MS.panel })];
    restore.forEach(function (f) { f(); });
    items.forEach(function (o) { if (o.cls) o.el.classList.add(o.cls); });
    entering.forEach(function (o, j) {
      jobs.push(WM.wait(j * MS.stagger).then(function () {
        if (!alive(ctx, g0)) { o.el.style.opacity = ''; return null; }
        var src = kind !== 'stack' ? nodeEl(o.v) : null;
        return src ? fly(o.el, src) : drop(o.el, kind === 'queue' ? 26 : 0, kind === 'queue' ? 0 : -18);
      }));
    });
    return Promise.all(jobs);
  };
  PanelView.prototype.text = function (st) {
    var k = this.s.kind;
    if (k === 'stack') return st.items.length ? st.items.join(' → ') + '（右边是栈顶）' : '空';
    if (k === 'queue') return st.items.length ? st.items.join(' ') + '（左边是队头）' : '空';
    return st.items.length ? st.items.join(' ') : '空';
  };
  function drop(e, dx, dy) {
    return WM.tween(MS.panel, function (t) {
      if (t >= 1) { e.style.transform = ''; e.style.opacity = ''; return; }
      e.style.transform = 'translate(' + (dx * (1 - t)).toFixed(1) + 'px,' + (dy * (1 - t)).toFixed(1) + 'px)';
      e.style.opacity = String(t);
    }, WM.ease.out);
  }
  // 从树结点处沿弧线飞进来（放大 → 落位）
  function fly(e, src) {
    var a = src.getBoundingClientRect(), b = e.getBoundingClientRect();
    var dx = (a.left + a.width / 2) - (b.left + b.width / 2), dy = (a.top + a.height / 2) - (b.top + b.height / 2);
    var lift = Math.min(70, 24 + Math.abs(dx) * 0.2);
    e.style.position = 'relative'; e.style.zIndex = '30';
    return WM.tween(MS.fly, function (t) {
      if (t >= 1) { e.style.transform = ''; e.style.opacity = ''; e.style.position = ''; e.style.zIndex = ''; return; }
      var x = dx * (1 - t), y = dy * (1 - t) - Math.sin(Math.PI * t) * lift, s = 1.35 - 0.35 * t;
      e.style.transform = 'translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px) scale(' + s.toFixed(3) + ')';
      e.style.opacity = String(Math.min(1, t * 4));
    }, WM.ease.inOut);
  }

  // ================================================================ 代码 / 说明
  function CodeView(s, body, hint) {
    this.s = s; this.hint = hint;
    var wrap = this.wrap = el('div', 'codewrap'); this.bar = el('div', 'hlbar'); this.bar.hidden = true;
    this.ol = el('ol', 'code');
    (s.lines || []).forEach(function (line) { this.ol.appendChild(el('li', null, line)); }, this);
    wrap.appendChild(this.bar); wrap.appendChild(this.ol); body.appendChild(wrap);
    this.line = 0;
  }
  // 让第 n 行在代码框里可见时的 scrollTop（相当于 scrollIntoView({block:'nearest'})，只滚代码框自己，不连带滚页面）
  CodeView.prototype.scrollFor = function (li) {
    var w = this.wrap, top = li.offsetTop, bot = top + li.offsetHeight, pad = li.offsetHeight;
    if (w.scrollHeight <= w.clientHeight + 1) return w.scrollTop;
    if (top < w.scrollTop) return Math.max(0, top - pad);
    if (bot > w.scrollTop + w.clientHeight) return Math.min(w.scrollHeight - w.clientHeight, bot - w.clientHeight + pad);
    return w.scrollTop;
  };
  CodeView.prototype.paint = function (st) {
    var lis = this.ol.children, n = st.line;
    for (var i = 0; i < lis.length; i++) lis[i].classList.toggle('on', i + 1 === n);
    this.hint.textContent = n ? '第 ' + n + ' 行' : '';
    this.line = n;
    var li = lis[n - 1];
    this.bar.style.opacity = '';
    if (!li) { this.bar.hidden = true; return; }
    this.bar.hidden = false;
    this.bar.style.height = li.offsetHeight + 'px';
    this.bar.style.transform = 'translateY(' + li.offsetTop + 'px)';
    this.wrap.scrollTop = this.scrollFor(li);
  };
  CodeView.prototype.animate = function (st) {
    var lis = this.ol.children, from = lis[this.line - 1], to = lis[st.line - 1], bar = this.bar, w = this.wrap;
    if (st.line === this.line) return null;
    var y0 = from ? from.offsetTop : (to ? to.offsetTop : 0), h0 = from ? from.offsetHeight : (to ? to.offsetHeight : 0);
    var y1 = to ? to.offsetTop : y0, h1 = to ? to.offsetHeight : h0, s0 = w.scrollTop, s1 = to ? this.scrollFor(to) : s0;
    for (var i = 0; i < lis.length; i++) lis[i].classList.toggle('on', i + 1 === st.line);
    this.hint.textContent = st.line ? '第 ' + st.line + ' 行' : '';
    this.line = st.line;
    bar.hidden = false;
    return WM.tween(MS.code, function (t) {
      bar.style.transform = 'translateY(' + lerp(y0, y1, t).toFixed(1) + 'px)';
      bar.style.height = lerp(h0, h1, t).toFixed(1) + 'px';
      bar.style.opacity = !from ? String(t) : !to ? String(1 - t) : '';
      if (s1 !== s0) w.scrollTop = lerp(s0, s1, t);
      if (t >= 1) { bar.style.opacity = ''; if (!to) bar.hidden = true; }
    }, WM.ease.inOut);
  };
  CodeView.prototype.text = function (st) { var l = (this.s.lines || [])[st.line - 1]; return l ? '第 ' + st.line + ' 行：' + l.trim() : ''; };

  function NoteView(s, body) { this.s = s; this.body = body; }
  NoteView.prototype.paint = function (st) {
    clearKids(this.body);
    var box = el('div', 'notebox', st.text || '—');
    box.setAttribute('data-k', 'note');
    this.body.appendChild(box);
  };
  NoteView.prototype.animate = function (st) {
    var snap = WM.snap(this.body);
    this.paint(st);
    return WM.morph(snap, { ms: MS.panel });
  };
  NoteView.prototype.text = function (st) { return st.text || ''; };

  // ================================================================ 搭场景
  function buildScenes() {
    var main = $('colMain'), side = $('colSide'), bottom = $('colBottom');
    [main, side, bottom].forEach(clearKids);
    views = []; viewById = {}; gen++; cur = -1;
    var hasMain = sceneDefs.some(function (s) { return s.kind === 'tree' || s.kind === 'array' || s.kind === 'list'; });
    var used = { cur: false, vis: false, done: false };
    steps.forEach(function (snap) {
      Object.keys(snap.scenes).forEach(function (sid) {
        var x = snap.scenes[sid];
        if (x.kind !== 'tree') return;
        if (x.cur && x.cur.length) used.cur = true;
        Object.keys(x.marks || {}).forEach(function (k) { if (x.marks[k] === 'visited') used.vis = true; if (x.marks[k] === 'done') used.done = true; });
      });
    });
    sceneDefs.forEach(function (s) {
      var card = el('div', 'card ' + s.kind), cap = el('div', 'cap'), hint = el('span', 'hint'), body = el('div', 'body');
      cap.appendChild(el('span', null, s.label || (s.kind === 'code' ? '代码' : KIND_CN[s.kind] || s.id)));
      cap.appendChild(hint);
      card.appendChild(cap); card.appendChild(body);
      var v;
      if (s.kind === 'tree') v = new TreeView(s, body);
      else if (s.kind === 'array' || s.kind === 'list') v = new CellsView(s, body);
      else if (s.kind === 'stack' || s.kind === 'queue' || s.kind === 'sequence') v = new PanelView(s, body, hint);
      else if (s.kind === 'code') v = new CodeView(s, body, hint);
      else v = new NoteView(s, body);
      if (s.kind === 'tree' && (used.cur || used.vis || used.done)) {
        var lg = el('div', 'legend');
        [['cur', '当前', used.cur], ['vis', '已访问', used.vis], ['done', '完成', used.done]].forEach(function (x) {
          if (!x[2]) return;
          var sp = el('span'); sp.appendChild(el('i', x[0])); sp.appendChild(document.createTextNode(x[1])); lg.appendChild(sp);
        });
        card.appendChild(lg);
      }
      var colEl = s.kind === 'code' ? bottom : (s.kind === 'tree' || s.kind === 'array' || s.kind === 'list' || !hasMain) ? main : side;
      colEl.appendChild(card);
      views.push(v); viewById[s.id] = v;
      // 栈：按全程最深的那一刻定高度，栈底对齐，压栈 / 出栈时卡片不跳
      if (s.kind === 'stack') {
        var mx = 0;
        steps.forEach(function (snap) { mx = Math.max(mx, Math.min(9, ((snap.scenes[s.id] || {}).items || []).length)); });
        var probe = el('div', 'stack'), it = el('div', 'it', 'X');
        probe.appendChild(it); body.appendChild(probe);
        var ih = it.offsetHeight, gap = parseFloat(getComputedStyle(probe).rowGap) || 4;
        body.removeChild(probe);
        v.minH = mx ? mx * ih + (mx - 1) * gap : 0;
      }
    });
    $('stage').classList.toggle('two', !!(main.firstChild && side.firstChild));
  }

  // ================================================================ 一步 / 一拍
  function paintStep(k) {
    if (!steps.length) return;
    k = Math.max(0, Math.min(steps.length - 1, k));
    var snap = steps[k], prev = k > 0 ? steps[k - 1] : null, ptrs = pointerMap(snap);
    sceneDefs.forEach(function (s) {
      var v = viewById[s.id], st = snap.scenes[s.id], pv = prev ? prev.scenes[s.id] : null;
      if (v instanceof PanelView) v.paint(st, k);
      else v.paint(st, pv, ptrs[s.id]);
    });
    cur = k;
  }
  // 这一步相对上一步的动效计划（只看数据，motionMs 与实际补间共用）
  function planOf(k) {
    if (plans[k]) return plans[k];
    var p = { ms: 0, lag: 0, lightAt: MS.lightAt };
    if (k <= 0 || !steps[k]) return (plans[k] = p);
    var a = steps[k - 1], b = steps[k], moved = !same(a.pointers, b.pointers), layout = false, light = false, draws = 0, code = false;
    var panel = false, enters = 0, flyIn = false, mainMove = false;
    sceneDefs.forEach(function (s) {
      var x = a.scenes[s.id], y = b.scenes[s.id];
      if (!x || !y || same(x, y)) return;
      if (s.kind === 'tree') {
        if (x.tree !== y.tree) layout = true;
        if (!same(x.cur, y.cur) || !same(x.marks, y.marks)) light = true;
        if (!same(x.labels, y.labels)) mainMove = true;
        var was = {};
        (x.ecur || []).forEach(function (e) { was[e] = 1; }); Object.keys(x.emarks || {}).forEach(function (e) { was[e] = 1; });
        (y.ecur || []).concat(Object.keys(y.emarks || {})).forEach(function (e) { if (!was[e]) { draws++; was[e] = 1; } });
        if (!same(x.ecur, y.ecur) || !same(x.emarks, y.emarks)) mainMove = true;
      } else if (s.kind === 'array' || s.kind === 'list') { mainMove = true; if (!same(x.items, y.items)) light = true; }
      else if (s.kind === 'code') code = true;
      else {
        panel = true;
        var fr = (freshAt[s.id] || [])[k] || [];
        enters = Math.max(enters, fr.length);
        if (s.kind !== 'stack' && fr.length) (y.items || []).slice(-fr.length).forEach(function (v) { if (nodeIn(k, v)) flyIn = true; });
      }
    });
    var a1 = layout ? MS.layout : (moved || mainMove ? MS.move : 0);
    var aDraw = draws ? MS.draw + (draws - 1) * MS.stagger : 0;
    p.lightAt = (layout || draws || moved) ? MS.lightAt : 0;
    var aEnd = Math.max(a1, aDraw, light ? p.lightAt + MS.light : 0, code ? MS.code : 0);
    p.lag = panel && aEnd > 0 ? MS.lag : 0;
    var bEnd = panel ? p.lag + (enters ? (enters - 1) * MS.stagger + (flyIn ? MS.fly : MS.panel) : MS.panel) : 0;
    p.ms = Math.max(aEnd, bEnd);
    return (plans[k] = p);
  }
  function animateStep(k, ctx) {
    var a = steps[k - 1], b = steps[k];
    if (!a || cur !== k - 1) { paintStep(k); return null; }
    var g0 = gen, plan = planOf(k), pa = pointerMap(a), pb = pointerMap(b), jobs = [], later = [];
    sceneDefs.forEach(function (s) {
      var v = viewById[s.id], x = a.scenes[s.id], y = b.scenes[s.id];
      if (MAIN[s.kind]) {
        if (v instanceof CodeView) { jobs.push(v.animate(y)); return; }
        if (same(x, y) && same(pa[s.id] || {}, pb[s.id] || {})) { v.paint(y, x, pb[s.id]); return; }   // 没变：只撤掉"新"标注之类的样式
        jobs.push(v.animate(y, x, pb[s.id], ctx, plan));
      } else if (same(x, y)) {
        if (v instanceof PanelView) v.paint(y, k); else v.paint(y);   // 没变：只更新"新"之类的样式
      } else later.push(s);
    });
    cur = k;
    if (later.length) {
      jobs.push(WM.wait(plan.lag).then(function () {
        if (!alive(ctx, g0)) return null;
        return Promise.all(later.map(function (s) {
          var v = viewById[s.id];
          return v instanceof PanelView ? v.animate(b.scenes[s.id], k, ctx) : v.animate(b.scenes[s.id]);
        }));
      }));
    }
    return Promise.all(jobs);
  }
  function renderBeat(bi, ctx) {
    var b = beats[bi];
    if (!b) return null;
    if (!ctx.animate) { paintStep(b[b.length - 1]); return null; }
    if (cur !== b[0] - 1) paintStep(b[0] - 1);
    var p = Promise.resolve();
    b.forEach(function (k, j) {
      p = p.then(function () { return ctx.alive() && j ? WM.wait(MS.gap) : null; })
        .then(function () { return ctx.alive() ? animateStep(k, ctx) : null; });
    });
    return p;
  }
  function beatCaption(bi) {
    var t = (beats[bi] || []).map(function (k) { return (list[k] || {}).say || ''; }).join(' ');
    if (out.error && bi === beats.length - 1) t += '（剧本后面有一步出错，演示到这里为止：' + out.error + '）';
    return t;
  }
  function beatMotion(bi) {
    var b = beats[bi] || [], ms = 0;
    b.forEach(function (k, j) { ms += planOf(k).ms + (j ? MS.gap : 0); });
    return ms;
  }
  function beatOfStep(k) {
    for (var i = 0; i < beats.length; i++) if (beats[i].indexOf(k) >= 0) return i;
    return k < 0 ? 0 : beats.length - 1;
  }
  function emitState(bi) {
    var b = beats[bi];
    if (!b) return;
    var k = b[b.length - 1], snap = steps[k], say = beatCaption(bi), title = $('title').textContent;
    var detail = { '演示': title, '这一步的解说': say };
    sceneDefs.forEach(function (s) {
      var v = viewById[s.id], t = v.text ? v.text(snap.scenes[s.id]) : '';
      if (t) detail[s.label || (KIND_CN[s.kind] || s.id)] = t;
    });
    var ps = snap.pointers || {}, pk = Object.keys(ps);
    if (pk.length) detail['指针'] = pk.map(function (x) { return x + ' → ' + ps[x]; }).join('，');
    if (bi === beats.length - 1) detail['进度'] = '已播放到最后一步';
    var summary = '第 ' + (bi + 1) + ' / ' + beats.length + ' 步：' + say;
    var msg = { type: 'WIDGET_STATE', widget: 'stage', summary: summary.length > 60 ? summary.slice(0, 59) + '…' : summary, detail: detail };
    var key = JSON.stringify(msg);
    if (key === lastState) return;
    lastState = key;
    post(msg);
  }

  // ================================================================ 投影 / 消息 / 键盘
  function setProj(on) {
    K = on ? 1.4 : 1;
    document.body.classList.toggle('proj', on);
    $('proj').setAttribute('aria-pressed', on ? 'true' : 'false');
    if (steps.length) { var k = cur; buildScenes(); paintStep(k < 0 ? 0 : k); }
  }
  function toggleProj() { setProj(!document.body.classList.contains('proj')); }
  $('proj').onclick = toggleProj;
  document.addEventListener('keydown', function (e) {   // 空格 / ← / → 由播放器处理
    var t = e.target && e.target.tagName;
    if (t === 'INPUT' || t === 'SELECT' || t === 'TEXTAREA' || !steps.length || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'p' || e.key === 'P') { toggleProj(); e.preventDefault(); }
    else if ((e.key === 'r' || e.key === 'R') && player) { player.replay(); e.preventDefault(); }
  });
  window.addEventListener('message', function (event) {
    var d = event.data || {};
    if (d.type !== 'SET_WIDGET_STATE' || !d.state) return;
    if (d.state.projector != null) setProj(!!d.state.projector);
    if (!player) return;
    if (d.state.restart) player.replay();
    else if (typeof d.state.step === 'number') { player.pause(); player.goto(beatOfStep(d.state.step - 1)); }
  });

  // ================================================================ 启动
  $('title').textContent = script.title || cfg.title || '舞台演示';
  document.title = $('title').textContent;
  if (script.intro) { $('intro').hidden = false; $('intro').textContent = script.intro; }
  else { var hd = document.querySelector('.hd'); if (hd) hd.classList.add('bare'); }
  // 嵌在工作区面板里（iframe）时藏掉 h1，面板头已有标题（同 algoviz）
  try { if (window.parent !== window) document.body.classList.add('embedded'); } catch (e) {}
  function fail(text) {
    var say = $('say'); say.className = 'say err'; say.textContent = text;
    $('stage').hidden = true; $('colBottom').hidden = true; $('bar').hidden = true;
  }
  if (!steps.length) { fail('这段演示的剧本有问题，暂时放不了' + (out.error ? '：' + out.error : '。')); return; }
  if (!WM) { fail('播放器没有加载，演示放不了。'); return; }
  // 地址栏 #proj（投影模式）；#step=N / #autoplay=0 由播放器处理（可组合：#proj&step=7）
  var wantProj = !!cfg.projector;
  try { if (/(^|&)proj(ector)?(=1)?($|&)/.test(location.hash.slice(1))) wantProj = true; } catch (e) {}
  if (wantProj) { K = 1.4; document.body.classList.add('proj'); $('proj').setAttribute('aria-pressed', 'true'); }
  buildKeys();
  buildScenes();
  player = WM.create({
    count: beats.length, caption: beatCaption, render: renderBeat, motionMs: beatMotion,
    captionHost: $('say'), controlsHost: $('bar'), extraControls: [$('proj')],
    widget: 'stage', doneEvent: 'demo_done', onStep: emitState,
    donePayload: function () { return { topicId: cfg.topicId || null, algo: 'stage', kind: cfg.kind || null, steps: steps.length }; }
  });
})();
