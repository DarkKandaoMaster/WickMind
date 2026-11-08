/* 舞台动画渲染器：widget-config.script → ST.run() 得到每步状态 → 树 / 数组 / 链表画成 SVG，栈 / 队列 / 序列 / 代码 / 说明画成 HTML。
 * 与父页面的约定（同 algoviz）：
 *   WIDGET_PROGRESS {widget:'stage', text:'7 / 15'}
 *   WIDGET_STATE    {widget:'stage', summary:'第 7 / 15 步：…', detail:{…}}
 *   WIDGET_EVENT    {widget:'stage', event:'demo_done', topicId, algo:'stage', kind, steps}  —— 第一次播到最后一步时发
 *   收 SET_WIDGET_STATE {state:{restart?, projector?, step?}}
 * 动效：结点聚焦 160 ms 放大 + 琥珀填充；边高亮沿路径描过去；栈 / 队列元素滑入滑出；序列新元素飞入；
 * 指针与树形变化 220 ms 平滑移动；代码行高亮条滑动。prefers-reduced-motion 时全部关掉。
 */
(function () {
  var cfg = {};
  try { cfg = JSON.parse(document.getElementById('widget-config').textContent) || {}; } catch (e) { cfg = {}; }
  var script = cfg.script || {};
  var $ = function (id) { return document.getElementById(id); };
  var SVGNS = 'http://www.w3.org/2000/svg';
  var reduced = false;
  try { reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) {}
  var K = 1;
  var out = ST.run(script), steps = out.steps, idx = 0, timer = null, speed = 1, doneSent = false, lastState = '';
  var sceneDefs = script.scene || [], views = [], viewById = {}, raf = 0;
  var ICON_PLAY = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4.5v15l13-7.5z"/></svg>';
  var ICON_PAUSE = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="4.5" width="4" height="15" rx="1"/><rect x="14" y="4.5" width="4" height="15" rx="1"/></svg>';
  var KIND_CN = { tree: '树', array: '数组', list: '单链表', stack: '栈', queue: '队列', sequence: '序列', code: '代码', note: '说明' };

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function sv(tag, attrs, text) {
    var e = document.createElementNS(SVGNS, tag);
    for (var k in attrs || {}) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    return e;
  }
  function clearKids(n) { while (n.firstChild) n.removeChild(n.firstChild); }
  function post(msg) { try { window.parent.postMessage(msg, '*'); } catch (e) {} }
  function textW(s, fs) { var w = 0; Array.from(String(s)).forEach(function (c) { w += c.charCodeAt(0) > 255 ? fs : fs * 0.62; }); return w; }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function setT(e, x, y) { e.setAttribute('transform', 'translate(' + x.toFixed(1) + ',' + y.toFixed(1) + ')'); }
  function inList(arr, v) { return (arr || []).indexOf(v) >= 0; }
  var shapeCache = {};
  function shapeOf(t) { if (!shapeCache[t]) shapeCache[t] = ST.parseTree(t); return shapeCache[t]; }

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

  // 箭头指针标签：名字 + 一支短箭头（down = 指向下方的结点）
  function ptrTag(name, down) {
    var g = sv('g', { 'class': 'ptr' }), fs = 14 * K;
    if (down) {
      g.appendChild(sv('text', { x: 0, y: -15 * K, 'font-size': fs }, name));
      g.appendChild(sv('path', { d: 'M0 ' + (-11 * K) + 'V0M' + (-4 * K) + ' ' + (-5 * K) + 'L0 0L' + (4 * K) + ' ' + (-5 * K) }));
    } else {
      g.appendChild(sv('path', { d: 'M0 ' + (11 * K) + 'V0M' + (-4 * K) + ' ' + (5 * K) + 'L0 0L' + (4 * K) + ' ' + (5 * K) }));
      g.appendChild(sv('text', { x: 0, y: 11 * K + fs, 'font-size': fs }, name));
    }
    return g;
  }
  function chip(text, fresh) {
    var fs = 13 * K, w = textW(text, fs) + 12 * K, h = 20 * K;
    var g = sv('g', { 'class': 'chip' + (fresh ? ' new' : '') });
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

  // ================================================================ 树
  function TreeView(s, body) {
    this.s = s;
    this.svg = sv('svg', { role: 'img', 'aria-label': (s.label || '树') + '的示意图' });
    this.gE = sv('g'); this.gH = sv('g'); this.gN = sv('g'); this.gP = sv('g');
    [this.gE, this.gH, this.gN, this.gP].forEach(function (g) { this.svg.appendChild(g); }, this);
    body.appendChild(this.svg);
    this.nodes = {}; this.edges = {}; this.ptrs = {}; this.disp = {}; this.pdisp = {};
    this.empty = null;
  }
  TreeView.prototype.geom = function (sh) {
    var R = 22 * K, UX = (sh.binary ? 58 : 64) * K, UY = 88 * K, padX = R + 28 * K, padT = R + 36 * K, padB = R + 30 * K;
    var L = ST.layout(sh), w = Math.max(L.w * UX + 2 * padX, 220 * K), offX = (w - L.w * UX) / 2, pos = {};
    for (var n in L.pos) pos[n] = { x: offX + L.pos[n].x * UX, y: padT + L.pos[n].d * UY };
    return { pos: pos, w: w, h: sh.root == null ? 2 * R + 60 * K : L.h * UY + padT + padB, R: R };
  };
  TreeView.prototype.update = function (st, prev, anim, ptrs) {
    var self = this, sh = shapeOf(st.tree), G = this.geom(sh), R = G.R;
    this.R = R; this.sh = sh;
    this.svg.setAttribute('viewBox', '0 0 ' + G.w.toFixed(1) + ' ' + G.h.toFixed(1));
    this.svg.setAttribute('width', Math.round(G.w)); this.svg.setAttribute('height', Math.round(G.h));
    if (this.empty) { this.empty.remove(); this.empty = null; }
    if (sh.root == null) {
      this.empty = sv('text', { x: G.w / 2, y: G.h / 2, 'class': 'empty', 'font-size': 16 * K }, '∅ 空树');
      this.svg.appendChild(this.empty);
    }
    var prevSt = prev || {}, prevShape = prev ? shapeOf(prev.tree) : null;
    // 结点：增删
    Object.keys(this.nodes).forEach(function (n) { if (!sh.has(n)) { self.nodes[n].g.remove(); delete self.nodes[n]; delete self.disp[n]; } });
    var from = {}, to = {};
    sh.order.forEach(function (n) {
      var nd = self.nodes[n];
      if (!nd) {
        var g = sv('g', { 'class': 'nd' }), inner = sv('g', { 'class': 'in' });
        inner.appendChild(sv('circle', { 'class': 'bg', cx: 0, cy: 0, r: R }));
        inner.appendChild(sv('text', { 'class': 'tx', x: 0, y: 0.5, 'font-size': (n.length > 2 ? 14 : 18) * K }, n));
        g.appendChild(inner);
        self.gN.appendChild(g);
        nd = self.nodes[n] = { g: g, inner: inner, chip: null, chipText: null, fresh: true };
        var p = sh.parent[n];
        var start = (p != null && self.disp[p]) || G.pos[n];
        self.disp[n] = { x: start.x, y: start.y };
      } else {
        nd.fresh = false;
        nd.inner.querySelector('circle').setAttribute('r', R);
        nd.inner.querySelector('text').setAttribute('font-size', (n.length > 2 ? 14 : 18) * K);
      }
      var wasCur = prevSt.cur && inList(prevSt.cur, n);
      var cls = 'nd' + styleCls(st.cur, st.marks, n) + (anim && inList(st.cur, n) && !wasCur ? ' pop' : '') + (anim && nd.fresh ? ' fresh' : '');
      nd.g.setAttribute('class', cls);
      // 标签
      var lab = (st.labels || {})[n] || '';
      if (lab !== nd.chipText || !anim) {
        if (nd.chip) { nd.chip.remove(); nd.chip = null; }
        if (lab) {
          var fresh = anim && lab !== ((prevSt.labels || {})[n] || '');
          nd.chip = chip(lab, fresh); setT(nd.chip, 0, R + 15 * K); nd.g.appendChild(nd.chip);
        }
        nd.chipText = lab;
      }
      from[n] = self.disp[n]; to[n] = G.pos[n];
    });
    // 边
    var keys = sh.edges(), keep = {};
    keys.forEach(function (k) { keep[k] = 1; });
    Object.keys(this.edges).forEach(function (k) { if (!keep[k]) { self.edges[k].base.remove(); self.edges[k].hl.remove(); delete self.edges[k]; } });
    keys.forEach(function (k) {
      var e = self.edges[k];
      if (!e) {
        var pc = k.split('-');
        // 结点名本身可能含 "-"：按树里真实的双亲关系拆
        var kids = sh.order.filter(function (c) { return sh.parent[c] != null && sh.parent[c] + '-' + c === k; });
        pc = kids.length ? [sh.parent[kids[0]], kids[0]] : pc;
        e = self.edges[k] = { a: pc[0], b: pc[1], base: sv('line', { 'class': 'ed' }), hl: sv('line', { 'class': 'eh' }), cls: '' };
        self.gE.appendChild(e.base); self.gH.appendChild(e.hl);
      }
      var c = inList(st.ecur, k) ? 'cur' : ((st.emarks || {})[k] || '');
      var was = prev && prevShape && prevShape.has(e.a) ? (inList(prevSt.ecur, k) ? 'cur' : ((prevSt.emarks || {})[k] || '')) : '';
      e.hl.setAttribute('class', 'eh' + (c ? ' ' + c : ''));
      e.draw = anim && c && c !== was;
      e.on = !!c;
    });
    // 指针
    var mine = ptrs || {}, names = {};
    Object.keys(mine).forEach(function (key) { mine[key].forEach(function (nm, i) { names[nm] = { key: key, i: i, m: mine[key].length }; }); });
    Object.keys(this.ptrs).forEach(function (nm) { if (!names[nm]) { self.ptrs[nm].remove(); delete self.ptrs[nm]; delete self.pdisp[nm]; } });
    var pfrom = {}, pto = {};
    Object.keys(names).forEach(function (nm) {
      var info = names[nm], tp = G.pos[info.key];
      if (!tp) return;
      if (!self.ptrs[nm] || self.ptrs[nm].k !== K) {
        if (self.ptrs[nm]) self.ptrs[nm].remove();
        self.ptrs[nm] = ptrTag(nm, true); self.ptrs[nm].k = K; self.gP.appendChild(self.ptrs[nm]);
      }
      var target = { x: tp.x + (info.i - (info.m - 1) / 2) * 26 * K, y: tp.y - R - 4 * K };
      pfrom[nm] = self.pdisp[nm] || target; pto[nm] = target;
    });
    this.from = from; this.to = to; this.pfrom = pfrom; this.pto = pto;
  };
  TreeView.prototype.frame = function (t, first) {
    var self = this, R = this.R, pos = {};
    Object.keys(this.to).forEach(function (n) {
      var a = self.from[n], b = self.to[n];
      pos[n] = { x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t) };
      self.disp[n] = pos[n];
      setT(self.nodes[n].g, pos[n].x, pos[n].y);
    });
    Object.keys(this.edges).forEach(function (k) {
      var e = self.edges[k], a = pos[e.a], b = pos[e.b];
      if (!a || !b) return;
      var dx = b.x - a.x, dy = b.y - a.y, len = Math.sqrt(dx * dx + dy * dy) || 1;
      var x1 = a.x + dx / len * R, y1 = a.y + dy / len * R, x2 = b.x - dx / len * R, y2 = b.y - dy / len * R;
      [e.base, e.hl].forEach(function (l) { l.setAttribute('x1', x1); l.setAttribute('y1', y1); l.setAttribute('x2', x2); l.setAttribute('y2', y2); });
      var L = Math.max(len - 2 * R, 1);
      if (first) {
        e.hl.style.strokeDasharray = L + ' ' + L;
        if (e.draw && !reduced) {
          e.hl.style.transition = 'none'; e.hl.style.strokeDashoffset = String(L);
          void e.hl.getBoundingClientRect();
          e.hl.style.transition = ''; e.hl.style.strokeDashoffset = '0';
        } else e.hl.style.strokeDashoffset = '0';
      } else e.hl.style.strokeDasharray = L + ' ' + L;
    });
    Object.keys(this.pto).forEach(function (nm) {
      var a = self.pfrom[nm], b = self.pto[nm], p = { x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t) };
      self.pdisp[nm] = p; setT(self.ptrs[nm], p.x, p.y);
    });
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

  // ================================================================ 数组
  var PER_ROW = 16;
  function ArrayView(s, body) {
    this.s = s; this.base = s.index_from || 0;
    this.svg = sv('svg', { role: 'img', 'aria-label': (s.label || '数组') + '的示意图' });
    this.gC = sv('g'); this.gP = sv('g'); this.svg.appendChild(this.gC); this.svg.appendChild(this.gP);
    body.appendChild(this.svg);
    this.ptrs = {}; this.pdisp = {};
  }
  ArrayView.prototype.update = function (st, prev, anim, ptrs) {
    var self = this, CW = 50 * K, CH = 44 * K, chipH = 28 * K, idxH = 18 * K, ptrH = 34 * K, pad = 8 * K;
    var n = st.items.length, cols = Math.max(1, Math.min(n, PER_ROW)), rows = Math.max(1, Math.ceil(n / PER_ROW));
    var rowH = chipH + CH + idxH + ptrH, w = cols * CW + 2 * pad, h = rows * rowH;
    this.svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h); this.svg.setAttribute('width', Math.round(w)); this.svg.setAttribute('height', Math.round(h));
    clearKids(this.gC);
    var pst = prev || { items: [], labels: {}, cur: [] };
    this.cellPos = {};
    st.items.forEach(function (v, i) {
      var x = pad + (i % PER_ROW) * CW, y = Math.floor(i / PER_ROW) * rowH + chipH;
      self.cellPos[i] = { x: x + CW / 2, y: y };
      var changed = anim && pst.items[i] !== v;
      var g = sv('g', { 'class': 'nd cl' + cellCls(st, i) + (anim && inList(st.cur, i) && !inList(pst.cur, i) ? ' pop' : '') });
      var inner = sv('g', { 'class': 'in' });
      inner.appendChild(sv('rect', { 'class': 'bg' + (v === '' ? ' hole' : ''), x: x + 2, y: y, width: CW - 4, height: CH, rx: 5 * K }));
      if (v !== '') inner.appendChild(sv('text', { 'class': 'tx', x: x + CW / 2, y: y + CH / 2 + 0.5, 'font-size': (String(v).length > 3 ? 13 : 17) * K }, v));
      g.appendChild(inner);
      if (changed && !reduced) g.setAttribute('class', g.getAttribute('class') + ' pop');
      self.gC.appendChild(g);
      self.gC.appendChild(sv('text', { 'class': 'idx', x: x + CW / 2, y: y + CH + 14 * K, 'font-size': 12 * K }, String(i + self.base)));
      var lab = (st.labels || {})[String(i)];
      if (lab) { var c = chip(lab, anim && lab !== (pst.labels || {})[String(i)]); setT(c, x + CW / 2, y - chipH / 2); self.gC.appendChild(c); }
    });
    pointerUpdate(this, st, ptrs, function (key) {
      var p = self.cellPos[key];
      return p ? { x: p.x, y: p.y + CH + idxH + 2 * K } : null;
    }, false);
  };
  // 数组 / 链表共用：指针标签（tween 平滑移动）
  function pointerUpdate(view, st, ptrs, posOf, down) {
    var mine = ptrs || {}, names = {};
    Object.keys(mine).forEach(function (key) { mine[key].forEach(function (nm, i) { names[nm] = { key: key, i: i, m: mine[key].length }; }); });
    Object.keys(view.ptrs).forEach(function (nm) { if (!names[nm]) { view.ptrs[nm].remove(); delete view.ptrs[nm]; delete view.pdisp[nm]; } });
    view.pfrom = {}; view.pto = {};
    Object.keys(names).forEach(function (nm) {
      var info = names[nm], tp = posOf(info.key);
      if (!tp) return;
      if (!view.ptrs[nm] || view.ptrs[nm].k !== K) {
        if (view.ptrs[nm]) view.ptrs[nm].remove();
        view.ptrs[nm] = ptrTag(nm, down); view.ptrs[nm].k = K; view.gP.appendChild(view.ptrs[nm]);
      }
      var target = { x: tp.x + (info.i - (info.m - 1) / 2) * 24 * K, y: tp.y };
      view.pfrom[nm] = view.pdisp[nm] || target; view.pto[nm] = target;
    });
  }
  function pointerFrame(view, t) {
    Object.keys(view.pto || {}).forEach(function (nm) {
      var a = view.pfrom[nm], b = view.pto[nm], p = { x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t) };
      view.pdisp[nm] = p; setT(view.ptrs[nm], p.x, p.y);
    });
  }
  ArrayView.prototype.frame = function (t) { pointerFrame(this, t); };
  ArrayView.prototype.text = function (st) {
    var self = this;
    return st.items.map(function (v, i) { return (i + self.base) + ':' + (v === '' ? '空' : v); }).join(' ');
  };

  // ================================================================ 单链表
  function ListView(s, body) {
    this.s = s; this.base = s.index_from || 0;
    this.svg = sv('svg', { role: 'img', 'aria-label': (s.label || '单链表') + '的示意图' });
    this.gC = sv('g'); this.gP = sv('g'); this.svg.appendChild(this.gC); this.svg.appendChild(this.gP);
    body.appendChild(this.svg);
    this.ptrs = {}; this.pdisp = {};
  }
  ListView.prototype.update = function (st, prev, anim, ptrs) {
    var self = this, DW = 46 * K, NW = 22 * K, H = 40 * K, GAP = 34 * K, top = 34 * K, pad = 8 * K, chipH = 28 * K;
    var n = st.items.length, w = pad * 2 + Math.max(n, 1) * (DW + NW + GAP), h = top + H + chipH + 6 * K;
    this.svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h); this.svg.setAttribute('width', Math.round(w)); this.svg.setAttribute('height', Math.round(h));
    clearKids(this.gC);
    var pst = prev || { items: [], labels: {}, cur: [] };
    this.cellPos = {};
    if (!n) this.gC.appendChild(sv('text', { 'class': 'empty', x: w / 2, y: top + H / 2, 'font-size': 15 * K }, '空表'));
    st.items.forEach(function (v, i) {
      var x = pad + i * (DW + NW + GAP), y = top;
      self.cellPos[i] = { x: x + DW / 2, y: y };
      var g = sv('g', { 'class': 'nd cl' + cellCls(st, i) + (anim && inList(st.cur, i) && !inList(pst.cur, i) ? ' pop' : '') });
      var inner = sv('g', { 'class': 'in' });
      inner.appendChild(sv('rect', { 'class': 'bg', x: x, y: y, width: DW, height: H, rx: 4 * K }));
      inner.appendChild(sv('rect', { 'class': 'bg', x: x + DW, y: y, width: NW, height: H, rx: 4 * K }));
      inner.appendChild(sv('text', { 'class': 'tx', x: x + DW / 2, y: y + H / 2 + 0.5, 'font-size': (String(v).length > 3 ? 13 : 17) * K }, v));
      g.appendChild(inner); self.gC.appendChild(g);
      var cx = x + DW + NW / 2, cy = y + H / 2;
      if (i < n - 1) {
        var x2 = x + DW + NW + GAP - 2;
        self.gC.appendChild(sv('path', { 'class': 'arw', d: 'M' + cx + ' ' + cy + 'H' + (x2 - 6 * K) }));
        self.gC.appendChild(sv('path', { 'class': 'arwh', d: 'M' + x2 + ' ' + cy + 'l' + (-8 * K) + ' ' + (-4.5 * K) + 'v' + (9 * K) + 'z' }));
      } else self.gC.appendChild(sv('text', { 'class': 'nul', x: cx, y: cy + 0.5, 'font-size': 15 * K }, '∧'));
      var lab = (st.labels || {})[String(i)];
      if (lab) { var c = chip(lab, anim && lab !== (pst.labels || {})[String(i)]); setT(c, x + DW / 2, y + H + chipH / 2 + 2 * K); self.gC.appendChild(c); }
    });
    pointerUpdate(this, st, ptrs, function (key) { var p = self.cellPos[key]; return p ? { x: p.x, y: p.y - 3 * K } : null; }, true);
  };
  ListView.prototype.frame = function (t) { pointerFrame(this, t); };
  ListView.prototype.text = function (st) { return st.items.length ? st.items.join(' → ') + ' → ∧' : '空表'; };

  // ================================================================ 栈 / 队列 / 序列（HTML）
  function diffTail(a, b) {   // b 比 a 在末尾多 / 少了哪些（公共前缀之后）
    var c = 0;
    while (c < a.length && c < b.length && a[c] === b[c]) c++;
    return { removed: a.slice(c), added: b.slice(c), keep: c };
  }
  function ghost(parent, text, cls, before) {
    var g = el('div', 'it ' + cls, text);
    g.setAttribute('aria-hidden', 'true');
    if (before && before.parentNode === parent) parent.insertBefore(g, before); else parent.appendChild(g);
    setTimeout(function () { g.remove(); }, reduced ? 0 : 280);
  }
  function StackView(s, body, hint) { this.s = s; this.body = body; this.hint = hint; }
  StackView.prototype.update = function (st, prev, anim) {
    var a = (prev && prev.items) || [], b = st.items, d = diffTail(a, b), box = el('div', 'stack');
    clearKids(this.body);
    this.hint.textContent = b.length ? '栈顶在上 · ' + b.length + ' 项' : '';
    if (!b.length && !(anim && d.removed.length)) { this.body.appendChild(el('div', 'none', '（空栈）')); }
    var shown = b.slice().reverse(), extra = 0;
    if (shown.length > 9) { extra = shown.length - 8; shown = shown.slice(0, 8); }
    shown.forEach(function (x, i) {
      var c = el('div', 'it' + (i === 0 ? ' top' : '') + (anim && b.length - 1 - i >= d.keep ? ' in-r' : ''), x);
      box.appendChild(c);
    });
    if (extra) box.appendChild(el('div', 'none', '……下面还有 ' + extra + ' 项'));
    this.body.appendChild(box);
    if (anim && !reduced) d.removed.slice().reverse().forEach(function (x) { ghost(box, x, 'out-r', box.firstChild); });
  };
  StackView.prototype.text = function (st) { return st.items.length ? st.items.join(' → ') + '（右边是栈顶）' : '空'; };

  function QueueView(s, body, hint) { this.s = s; this.body = body; this.hint = hint; }
  QueueView.prototype.update = function (st, prev, anim) {
    var a = (prev && prev.items) || [], b = st.items, r = 0;
    // 队头出了 r 个、队尾进了若干个
    while (r <= a.length) {
      var rest = a.slice(r), ok = rest.length <= b.length;
      for (var i = 0; ok && i < rest.length; i++) if (rest[i] !== b[i]) ok = false;
      if (ok) break;
      r++;
    }
    var keep = a.length - r;
    clearKids(this.body);
    this.hint.textContent = b.length ? b.length + ' 项' : '';
    var row = el('div', 'row');
    row.appendChild(el('span', 'tag', '队头'));
    var anchor = null;
    if (!b.length) row.appendChild(el('span', 'none', '（空队列）'));
    b.forEach(function (x, i) {
      var c = el('div', 'it' + (i === 0 ? ' front' : '') + (anim && i >= keep ? ' in-r' : ''), x);
      row.appendChild(c);
      if (i === 0) anchor = c;
    });
    row.appendChild(el('span', 'tag', '队尾'));
    this.body.appendChild(row);
    if (anim && !reduced) a.slice(0, r).reverse().forEach(function (x) { ghost(row, x, 'out-l', anchor || row.lastChild); });
  };
  QueueView.prototype.text = function (st) { return st.items.length ? st.items.join(' ') + '（左边是队头）' : '空'; };

  function SeqView(s, body, hint) { this.s = s; this.body = body; this.hint = hint; }
  SeqView.prototype.update = function (st, prev, anim) {
    var a = (prev && prev.items) || [], b = st.items, d = diffTail(a, b);
    clearKids(this.body);
    this.hint.textContent = b.length ? b.length + ' 项' : '';
    var row = el('div', 'row');
    if (!b.length) row.appendChild(el('span', 'none', '（空）'));
    b.forEach(function (x, i) {
      var isNew = i >= d.keep && d.added.length;
      row.appendChild(el('div', 'it' + (isNew ? ' new' : '') + (isNew && anim ? ' fly' : ''), x));
    });
    this.body.appendChild(row);
  };
  SeqView.prototype.text = function (st) { return st.items.length ? st.items.join(' ') : '空'; };

  // ================================================================ 代码 / 说明
  function CodeView(s, body, hint) {
    this.s = s; this.hint = hint;
    var wrap = this.wrap = el('div', 'codewrap'); this.bar = el('div', 'hlbar'); this.bar.hidden = true;
    this.ol = el('ol', 'code');
    (s.lines || []).forEach(function (line) { this.ol.appendChild(el('li', null, line)); }, this);
    wrap.appendChild(this.bar); wrap.appendChild(this.ol); body.appendChild(wrap);
  }
  CodeView.prototype.update = function (st) {
    var lis = this.ol.children, n = st.line;
    for (var i = 0; i < lis.length; i++) lis[i].classList.toggle('on', i + 1 === n);
    this.hint.textContent = n ? '第 ' + n + ' 行' : '';
    var li = lis[n - 1];
    if (!li) { this.bar.hidden = true; return; }
    var first = this.bar.hidden;
    if (first) this.bar.style.transition = 'none';
    this.bar.hidden = false;
    this.bar.style.height = li.offsetHeight + 'px';
    this.bar.style.transform = 'translateY(' + li.offsetTop + 'px)';
    if (first) { void this.bar.offsetHeight; this.bar.style.transition = ''; }
    // 高亮行滚进代码卡片的可视范围（相当于 scrollIntoView({block:'nearest'})，但只滚 .codewrap 自己，不连带滚整页 / 父页面）
    var w = this.wrap, top = li.offsetTop, bot = top + li.offsetHeight, pad = li.offsetHeight, to = null;
    if (w.scrollHeight > w.clientHeight + 1) {
      if (top < w.scrollTop) to = Math.max(0, top - pad);
      else if (bot > w.scrollTop + w.clientHeight) to = bot - w.clientHeight + pad;
    }
    if (to != null) { try { w.scrollTo({ top: to, behavior: first || reduced ? 'auto' : 'smooth' }); } catch (e) { w.scrollTop = to; } }
  };
  CodeView.prototype.text = function (st) { var l = (this.s.lines || [])[st.line - 1]; return l ? '第 ' + st.line + ' 行：' + l.trim() : ''; };

  function NoteView(s, body) { this.s = s; this.box = el('div', 'notebox'); body.appendChild(this.box); }
  NoteView.prototype.update = function (st, prev, anim) {
    this.box.textContent = st.text || '—';
    if (anim && prev && prev.text !== st.text) { this.box.classList.remove('chg'); void this.box.offsetWidth; this.box.classList.add('chg'); }
  };
  NoteView.prototype.text = function (st) { return st.text || ''; };

  // ================================================================ 搭场景
  function buildScenes() {
    var main = $('colMain'), side = $('colSide'), bottom = $('colBottom');
    [main, side, bottom].forEach(clearKids);
    views = []; viewById = {};
    var hasMain = sceneDefs.some(function (s) { return s.kind === 'tree' || s.kind === 'array' || s.kind === 'list'; });
    var used = { cur: false, vis: false, done: false };
    steps.forEach(function (snap) {
      Object.keys(snap.scenes).forEach(function (sid) {
        var x = snap.scenes[sid];
        if (x.cur && x.cur.length) used.cur = true;
        Object.keys(x.marks || {}).forEach(function (k) { if (x.marks[k] === 'visited') used.vis = true; if (x.marks[k] === 'done') used.done = true; });
      });
    });
    sceneDefs.forEach(function (s) {
      var card = el('div', 'card ' + s.kind), cap = el('div', 'cap'), hint = el('span', 'hint'), body = el('div');
      cap.appendChild(el('span', null, s.label || (s.kind === 'code' ? '代码' : KIND_CN[s.kind] || s.id)));
      cap.appendChild(hint);
      card.appendChild(cap); card.appendChild(body);
      var v;
      if (s.kind === 'tree') v = new TreeView(s, body);
      else if (s.kind === 'array') v = new ArrayView(s, body);
      else if (s.kind === 'list') v = new ListView(s, body);
      else if (s.kind === 'stack') v = new StackView(s, body, hint);
      else if (s.kind === 'queue') v = new QueueView(s, body, hint);
      else if (s.kind === 'sequence') v = new SeqView(s, body, hint);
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
      var col = s.kind === 'code' ? bottom : (s.kind === 'tree' || s.kind === 'array' || s.kind === 'list' || !hasMain) ? main : side;
      col.appendChild(card);
      views.push(v); viewById[s.id] = v;
    });
    $('stage').classList.toggle('two', !!(main.firstChild && side.firstChild));
  }

  // ================================================================ 一步
  function show(i, anim) {
    if (!steps.length) return;
    idx = Math.max(0, Math.min(steps.length - 1, i));
    var snap = steps[idx], prev = idx > 0 ? steps[idx - 1] : null, ptrs = pointerMap(snap);
    anim = !!anim && !reduced;
    sceneDefs.forEach(function (s) {
      var v = viewById[s.id];
      v.update(snap.scenes[s.id], prev ? prev.scenes[s.id] : null, anim, ptrs[s.id]);
    });
    var moving = views.filter(function (v) { return v.frame; });
    if (raf) { cancelAnimationFrame(raf); raf = 0; }
    moving.forEach(function (v) { v.frame(anim ? 0 : 1, true); });
    if (anim && moving.length) {
      var t0 = performance.now();
      var tick = function (now) {
        var t = Math.min(1, (now - t0) / 220), e = 1 - Math.pow(1 - t, 3);
        moving.forEach(function (v) { v.frame(e, false); });
        raf = t < 1 ? requestAnimationFrame(tick) : 0;
      };
      raf = requestAnimationFrame(tick);
    }
    var st = script.steps[idx] || {}, say = $('say');
    say.className = 'say'; clearKids(say);
    say.appendChild(el('span', 'no', String(idx + 1).padStart(2, '0')));
    say.appendChild(document.createTextNode(st.say || ''));
    if (out.error && idx === steps.length - 1) say.appendChild(el('div', 'none', '（剧本后面有一步出错，演示到这里为止：' + out.error + '）'));
    $('seek').value = String(idx);
    $('count').textContent = (idx + 1) + ' / ' + steps.length;
    $('prev').disabled = idx === 0;
    $('next').disabled = idx === steps.length - 1;
    post({ type: 'WIDGET_PROGRESS', widget: 'stage', text: (idx + 1) + ' / ' + steps.length });
    emitState();
    if (idx === steps.length - 1) {
      stop();
      if (!doneSent) {
        doneSent = true;
        post({ type: 'WIDGET_EVENT', widget: 'stage', event: 'demo_done', topicId: cfg.topicId || null, algo: 'stage', kind: cfg.kind || null, steps: steps.length });
      }
    }
  }
  function emitState() {
    var snap = steps[idx], st = script.steps[idx] || {}, title = $('title').textContent;
    var detail = { '演示': title, '这一步的解说': st.say || '' };
    sceneDefs.forEach(function (s) {
      var v = viewById[s.id], t = v.text ? v.text(snap.scenes[s.id]) : '';
      if (t) detail[s.label || (KIND_CN[s.kind] || s.id)] = t;
    });
    var ps = snap.pointers || {}, pk = Object.keys(ps);
    if (pk.length) detail['指针'] = pk.map(function (k) { return k + ' → ' + ps[k]; }).join('，');
    if (idx === steps.length - 1) detail['进度'] = '已播放到最后一步';
    var summary = '第 ' + (idx + 1) + ' / ' + steps.length + ' 步：' + (st.say || '');
    var msg = { type: 'WIDGET_STATE', widget: 'stage', summary: summary.length > 60 ? summary.slice(0, 59) + '…' : summary, detail: detail };
    var key = JSON.stringify(msg);
    if (key === lastState) return;
    lastState = key;
    post(msg);
  }

  // ================================================================ 播放
  function interval() { return 1700 / speed; }
  function setPlayIcon(playing) { $('play').innerHTML = playing ? ICON_PAUSE + '暂停' : ICON_PLAY + (idx === steps.length - 1 && steps.length > 1 ? '重播' : '播放'); }
  function tick() {
    if (idx >= steps.length - 1) { stop(); return; }
    show(idx + 1, true);
    if (timer !== null) timer = setTimeout(tick, interval());
  }
  function play() {
    if (!steps.length) return;
    if (idx >= steps.length - 1) show(0, false);
    timer = setTimeout(tick, Math.min(600, interval()));
    setPlayIcon(true);
  }
  function stop() { if (timer !== null) { clearTimeout(timer); timer = null; } setPlayIcon(false); }
  function toggle() { if (timer !== null) stop(); else play(); }
  function setProj(on) {
    K = on ? 1.4 : 1;
    document.body.classList.toggle('proj', on);
    $('proj').setAttribute('aria-pressed', on ? 'true' : 'false');
    shapeCache = {};
    if (steps.length) { buildScenes(); show(idx, false); }
  }

  $('prev').onclick = function () { stop(); show(idx - 1, false); };
  $('next').onclick = function () { stop(); show(idx + 1, true); };
  $('reset').onclick = function () { stop(); show(0, false); };
  $('play').onclick = toggle;
  $('seek').oninput = function () { stop(); var j = parseInt(this.value, 10) || 0; show(j, j === idx + 1); };
  $('speed').onchange = function () { speed = parseFloat(this.value) || 1; };
  $('proj').onclick = function () { setProj(!document.body.classList.contains('proj')); };
  document.addEventListener('keydown', function (e) {
    var t = e.target && e.target.tagName;
    if (t === 'INPUT' || t === 'SELECT' || t === 'TEXTAREA' || !steps.length || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'ArrowRight') { stop(); show(idx + 1, true); e.preventDefault(); }
    else if (e.key === 'ArrowLeft') { stop(); show(idx - 1, false); e.preventDefault(); }
    else if (e.key === ' ') { toggle(); e.preventDefault(); }
    else if (e.key === 'r' || e.key === 'R') { stop(); show(0, false); e.preventDefault(); }
    else if (e.key === 'p' || e.key === 'P') { setProj(!document.body.classList.contains('proj')); e.preventDefault(); }
  });
  window.addEventListener('message', function (event) {
    var d = event.data || {};
    if (d.type !== 'SET_WIDGET_STATE' || !d.state) return;
    if (d.state.projector != null) setProj(!!d.state.projector);
    if (d.state.restart) { stop(); show(0, false); }
    else if (typeof d.state.step === 'number') { stop(); show(d.state.step - 1, false); }
  });

  // ================================================================ 启动
  $('title').textContent = script.title || cfg.title || '舞台演示';
  document.title = $('title').textContent;
  if (script.intro) { $('intro').hidden = false; $('intro').textContent = script.intro; }
  else { var hd = document.querySelector('.hd'); if (hd) hd.classList.add('bare'); }
  // 嵌在工作区面板里（iframe）时藏掉 h1，面板头已有标题（同 algoviz）
  try { if (window.parent !== window) document.body.classList.add('embedded'); } catch (e) {}
  setPlayIcon(false);
  if (!steps.length) {
    var say = $('say'); say.className = 'say err';
    say.textContent = '这段演示的剧本有问题，暂时放不了' + (out.error ? '：' + out.error : '。');
    ['prev', 'next', 'play', 'reset', 'seek'].forEach(function (id) { $(id).disabled = true; });
    return;
  }
  $('seek').max = String(steps.length - 1);
  // 地址栏 #proj（投影模式）、#step=7（从第 7 步开始），可组合：#proj&step=7
  var wantProj = !!cfg.projector, startStep = 1;
  try {
    var h = location.hash.slice(1);
    if (/(^|&)proj(ector)?(=1)?($|&)/.test(h)) wantProj = true;
    var sm = /(^|&)step=(\d+)/.exec(h); if (sm) startStep = parseInt(sm[2], 10) || 1;
  } catch (e) {}
  if (wantProj) { K = 1.4; document.body.classList.add('proj'); $('proj').setAttribute('aria-pressed', 'true'); }
  buildScenes();
  show(startStep - 1, false);
})();
