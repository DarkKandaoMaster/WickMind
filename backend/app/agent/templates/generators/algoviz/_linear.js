/* algoviz 线性结构公共件（第 2、3、4、7 章）：参数规整（与 backend/app/ds/linear.py 的 normalize 同规则）、
 * 参考实现（对拍用）、两种自绘视图（AV.views.llist 单链表、AV.views.strmatch 串匹配）。
 * 栈 / 队列 / 散列表用 _render.js 已有的数组视图（main.type = 'array'），二叉排序树用树视图。
 * 加载顺序：_core.js → 本文件 → 追踪器 → _render.js；本文件的 DOM 部分只在浏览器里执行（node 对拍时跳过）。
 *
 * 单链表视图（步骤里的 main）：{type:'llist', row:[结点 id…], below:{id, at}|null, nodes:{id:{t, c?, head?}},
 *   links:[[from, to|null, 样式?]…], ptr:{指针名: 结点 id}}
 *   row 是画在一行上的结点（从头结点起），below 是画在下面一层的结点（新结点 s），at = 它在第几列（可以是 2.5 这样）；
 *   links 是 next 指针：to 为 null 画 ∧，样式 hl（暖色，正在改的指针）/ new（主色，新接上的）/ cut（红色虚线，将要断开的）；
 *   结点样式 c：cur（暖色，p 指向的）/ new（新结点）/ del（将被删除，虚线）/ vis（走过的）。
 * 串匹配视图：{type:'strmatch', rows:[{label, off, cells:[{t, c?, p?}], idx?: 起始下标, under?: true}]}
 *   off = 这一行第一个字符对齐到第几列（模式串滑动）；p = 指针名（画在格子上方，under 时画在下方）；
 *   c：ok（已匹配）/ cmp（正在比较）/ bad（失配）/ key（刚写入）/ dim。
 */
var AV = typeof AV !== 'undefined' ? AV : {};
AV.L = {};
AV.views = AV.views || {};

// ---------------------------------------------------------------- 默认参数（与 ds/linear.py 的 DEFAULTS 一致）
AV.L.DEF = {
  list: ['a', 'b', 'c', 'd', 'e'],
  stack: ['push 1', 'push 2', 'push 3', 'pop', 'push 4', 'push 5', 'push 6', 'push 7', 'pop', 'top'],
  queue: ['enq J1', 'enq J2', 'enq J3', 'enq J4', 'enq J5', 'deq', 'deq', 'deq', 'deq', 'enq J6', 'enq J7', 'enq J8', 'enq J9', 'enq J10', 'deq'],
  bstBuild: [45, 24, 53, 45, 12, 24, 90],
  bstSearch: [45, 12, 53, 3, 37, 100, 24, 61, 90, 78],
  bstDelete: [53, 17, 78, 9, 45, 70, 94, 23, 60, 75, 88],
  hash: [19, 14, 23, 1, 68, 20, 84, 27, 55, 11, 10, 79]
};
AV.L.MAX_LIST = 8; AV.L.MAX_OPS = 24; AV.L.MAX_KEYS = 15; AV.L.MAX_HASH = 15;

// ---------------------------------------------------------------- 规整小工具
AV.L.empty = function (v) { return v == null || v === '' || (Array.isArray(v) && !v.length); };
AV.L.tokens = function (raw) {
  if (Array.isArray(raw)) return raw.map(function (x) { return String(x).trim(); });
  return String(raw).split(/[\s,，、;；]+/).filter(function (x) { return x !== ''; });
};
AV.L.item = function (s, what) {
  if (!s || s.length > 4 || /\s/.test(s)) throw new Error(what + '「' + s + '」不行：每个元素 1～4 个字符，不含空格');
  return s;
};
AV.L.int = function (v, lo, hi, what) {
  if (v === true || v === false) throw new Error(what + '要是整数');
  var s = String(v).trim();
  if (!/^-?\d+$/.test(s)) throw new Error(what + '要是整数：「' + s + '」不行');
  var n = parseInt(s, 10);
  if (n < lo || n > hi) throw new Error(what + '要在 ' + lo + '～' + hi + ' 之间：' + n + ' 不行');
  return n;
};
AV.L.ints = function (raw, lo, hi, maxN, what, unique) {
  var out = AV.L.tokens(raw).map(function (x) { return AV.L.int(x, lo, hi, what); });
  if (!out.length) throw new Error('至少要 1 个' + what);
  if (out.length > maxN) throw new Error(what + '最多 ' + maxN + ' 个（现在 ' + out.length + ' 个）');
  if (unique && new Set(out).size !== out.length) throw new Error(what + '不能重复');
  return out;
};
AV.L.bool = function (v, what) {
  if (v == null || v === '') return false;
  if (v === true || v === false) return v;
  var s = String(v).trim().toLowerCase();
  if (['true', '1', 'yes', '是'].indexOf(s) >= 0) return true;
  if (['false', '0', 'no', '否'].indexOf(s) >= 0) return false;
  throw new Error(what + '只能是 true 或 false');
};
AV.L.text = function (v, maxLen, what) {
  var s = v == null ? '' : String(v).replace(/\s+/g, '');
  if (!s) throw new Error(what + '不能为空');
  if (s.length > maxLen) throw new Error(what + '最多 ' + maxLen + ' 个字符（现在 ' + s.length + ' 个）');
  return s;
};
AV.L.OPS = { stack: { push: 1, pop: 0, top: 0 }, queue: { enq: 1, deq: 0 } };
AV.L.ops = function (raw, kind) {
  var spec = AV.L.OPS[kind];
  var items = Array.isArray(raw) ? raw.map(String) : String(raw).split(/[,，;；、\n]+/);
  var out = [];
  items.forEach(function (it) {
    var t = it.trim().split(/\s+/).filter(function (x) { return x !== ''; });
    if (!t.length) return;
    var name = t[0].toLowerCase();
    if (!Object.prototype.hasOwnProperty.call(spec, name)) {
      throw new Error('操作「' + it.trim() + '」看不懂：只能是 ' + Object.keys(spec).map(function (k) { return spec[k] ? k + ' X' : k; }).join(' / '));
    }
    if (t.length !== 1 + spec[name]) throw new Error('操作「' + it.trim() + '」' + (spec[name] ? '要带一个元素值' : '不带参数'));
    out.push(name + (spec[name] ? ' ' + AV.L.item(t[1], '元素') : ''));
  });
  if (!out.length) throw new Error('至少要 1 个操作');
  if (out.length > AV.L.MAX_OPS) throw new Error('操作最多 ' + AV.L.MAX_OPS + ' 个（现在 ' + out.length + ' 个）');
  return out;
};
AV.L.list = function (raw) {
  var lst = AV.L.empty(raw) ? AV.L.DEF.list.slice() : AV.L.tokens(raw).map(function (x) { return AV.L.item(x, '元素'); });
  if (!lst.length) throw new Error('链表至少要 1 个元素');
  if (lst.length > AV.L.MAX_LIST) throw new Error('链表最多 ' + AV.L.MAX_LIST + ' 个元素（现在 ' + lst.length + ' 个）');
  return lst;
};
AV.L.maxPrime = function (m) {
  for (var k = m; k > 1; k--) { var ok = true; for (var d = 2; d * d <= k; d++) if (k % d === 0) { ok = false; break; } if (ok) return k; }
  return 2;
};

// ---------------------------------------------------------------- 参考实现（追踪器与对拍都用）
AV.L.getNext = function (t) {
  var m = t.length, T = ' ' + t, nx = [], i = 1, j = 0;
  for (var k = 0; k <= m; k++) nx.push(0);
  while (i < m) { if (j === 0 || T[i] === T[j]) { i++; j++; nx[i] = j; } else j = nx[j]; }
  return nx.slice(1);
};
AV.L.getNextval = function (t) {
  var m = t.length, T = ' ' + t, nv = [], i = 1, j = 0;
  for (var k = 0; k <= m; k++) nv.push(0);
  while (i < m) {
    if (j === 0 || T[i] === T[j]) { i++; j++; nv[i] = T[i] !== T[j] ? j : nv[j]; } else j = nv[j];
  }
  return nv.slice(1);
};
// 二叉排序树：结点 {id:'k'+关键字, label, key, l, r}（关键字唯一，id 稳定）
AV.L.bstNode = function (key) { return { id: 'k' + key, label: String(key), key: key, l: null, r: null }; };
AV.L.bstBuild = function (keys) {
  var root = null, skipped = [];
  keys.forEach(function (k) {
    if (!root) { root = AV.L.bstNode(k); return; }
    var p = root;
    for (;;) {
      if (k === p.key) { skipped.push(k); return; }
      var side = k < p.key ? 'l' : 'r';
      if (!p[side]) { p[side] = AV.L.bstNode(k); return; }
      p = p[side];
    }
  });
  return { root: root, skipped: skipped };
};
AV.L.keysOf = function (root, kind) {
  var out = [];
  (function w(n) { if (!n) return; if (kind === 'pre') out.push(n.key); w(n.l); if (kind === 'in') out.push(n.key); w(n.r); })(root);
  return out;
};
AV.L.IN_KEYS = { key: 'keys', type: 'text', label: '关键字序列（1～15 个 1～999 的整数，逗号或空格分隔）', placeholder: '例如 45, 24, 53, 45, 12, 24, 90',
    format: function (v) { return Array.isArray(v) ? v.join(', ') : String(v); } };
AV.L.MOD = function (a, b) { return ((a % b) + b) % b; };

// ---------------------------------------------------------------- 视图（只在浏览器里）
(function () {
  if (typeof document === 'undefined') return;
  var NS = 'http://www.w3.org/2000/svg';
  function sv(tag, attrs, text) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs || {}) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    return e;
  }
  function clear(svg) { while (svg.firstChild) svg.removeChild(svg.firstChild); }
  function tr(x, y) { return 'translate(' + (+x).toFixed(2) + ' ' + (+y).toFixed(2) + ')'; }
  // 带 data-k 的元素由 _render.js 经 WMPlayer.morph 在相邻两步之间补间：结点 / 格子 / 指针按 key 平移，样式变化渐变

  // 失配 / 删除 / 断开的链用 --av-rej（灰色虚线，定义在 algoviz.html）：红绿只留给练习结算
  var css = [
    '.ln .bx,.ln .nx{fill:var(--paper);stroke:var(--ink-2);stroke-width:1.4;transition:fill .2s,stroke .2s}',
    '.ln .t{font-family:var(--mono);font-size:15px;font-weight:600;fill:var(--ink);text-anchor:middle;dominant-baseline:central}',
    '.ln .t.small{font-size:12px}',
    '.ln .nil{font-family:var(--mono);font-size:14px;fill:var(--muted);text-anchor:middle;dominant-baseline:central}',
    '.ln.head .bx{fill:var(--desk)}.ln.head .t{fill:var(--muted);font-weight:500}',
    '.ln.cur .bx,.ln.cur .nx{fill:var(--glow-soft);stroke:var(--glow-deep);stroke-width:2.2}',
    '.ln.new .bx,.ln.new .nx{fill:var(--primary-soft);stroke:var(--primary);stroke-width:2.2}',
    '.ln.vis .bx{fill:var(--primary-soft);stroke:var(--primary)}',
    '.ln.del{opacity:.55}.ln.del .bx,.ln.del .nx{stroke-dasharray:5 3;stroke:var(--av-rej)}',
    '.lk{fill:none;stroke:var(--ink-2);stroke-width:1.5;stroke-opacity:.75}',
    '.lk.hl{stroke:var(--glow-deep);stroke-width:2.6;stroke-opacity:1}',
    '.lk.new{stroke:var(--primary);stroke-width:2.6;stroke-opacity:1}',
    '.lk.cut{stroke:var(--av-rej);stroke-dasharray:5 4;stroke-width:1.8}',
    '.lkm{fill:var(--ink-2)}.lkm.hl{fill:var(--glow-deep)}.lkm.new{fill:var(--primary)}.lkm.cut{fill:var(--av-rej)}',
    '.lp{font-family:var(--mono);font-size:12.5px;font-weight:700;fill:var(--glow-deep);text-anchor:middle}',
    '.lp.L{fill:var(--muted)}',
    '.lcap{font-size:11px;fill:var(--muted);text-anchor:middle}',
    '.sc .box{fill:var(--paper);stroke:var(--ink-2);stroke-width:1.3;transition:fill .2s,stroke .2s}',
    '.sc .v{font-family:var(--mono);font-size:15px;font-weight:600;fill:var(--ink);text-anchor:middle;dominant-baseline:central}',
    '.sc.ok .box{fill:var(--primary-soft);stroke:var(--primary)}.sc.ok .v{fill:var(--primary-deep)}',
    '.sc.cmp .box{fill:var(--glow-soft);stroke:var(--glow);stroke-width:2.2}',
    '.sc.bad .box{fill:var(--av-bg);stroke:var(--av-ink);stroke-width:2.2;stroke-dasharray:4 3}.sc.bad .v{fill:var(--av-ink-2);text-decoration:line-through}',
    '.sc.key .box{fill:var(--glow);stroke:var(--glow-deep);stroke-width:2.2}',
    '.sc.dim{opacity:.35}',
    '.sidx{font-family:var(--mono);font-size:10.5px;fill:var(--muted);text-anchor:middle}',
    '.sptr{font-family:var(--mono);font-size:12px;font-weight:700;fill:var(--glow-deep);text-anchor:middle}',
    '.slab{font-family:var(--mono);font-size:12.5px;fill:var(--muted);text-anchor:end;dominant-baseline:central}',
    '.legend i.sw-ok{background:var(--primary-soft);border-color:var(--primary)}',
    '.legend i.sw-bad{background:var(--av-bg);border-color:var(--av-ink);border-style:dashed}',
    '.legend i.sw-new{background:var(--primary-soft);border-color:var(--primary);border-width:2.2px}',
    '.legend i.sw-del{background:transparent;border-color:var(--av-rej);border-style:dashed}',
    '.legend i.sw-empty{background:transparent;border-color:var(--muted);border-style:dashed}'
  ].join('\n');
  var st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

  // ---------------- 单链表
  var DX = 100, BW = 44, NW = 26, BH = 34, RY = 46, BELOW = 86;
  AV.views.llist = {
    draw: function (svg, m) {
      clear(svg);
      var pos = {}, x0 = 34, row = m.row || [], nodes = m.nodes || {};
      row.forEach(function (id, k) { pos[id] = { x: x0 + k * DX, y: RY, lvl: 0, k: k }; });
      var hasBelow = m.below && nodes[m.below.id];
      if (hasBelow) pos[m.below.id] = { x: x0 + m.below.at * DX, y: RY + BELOW, lvl: 1, k: m.below.at };
      var arcs = (m.links || []).some(function (lk) { var a = pos[lk[0]], b = lk[1] && pos[lk[1]]; return a && b && a.lvl === 0 && b.lvl === 0 && b.k - a.k > 1; });
      var W = x0 + Math.max(row.length, hasBelow ? m.below.at + 1 : 0) * DX + 4;
      var H = RY + BH + (hasBelow ? BELOW + 30 : arcs ? 52 : 26);
      svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
      svg.style.maxWidth = Math.round(W * 1.25) + 'px';
      svg.style.margin = '0 auto';
      svg.setAttribute('aria-label', '单链表示意图');
      var defs = sv('defs');
      ['', 'hl', 'new', 'cut'].forEach(function (k) {
        var mk = sv('marker', { id: 'llm' + k, viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 8, markerHeight: 8, markerUnits: 'userSpaceOnUse', orient: 'auto' });
        mk.appendChild(sv('path', { d: 'M0 0L10 5L0 10z', 'class': 'lkm ' + k }));
        defs.appendChild(mk);
      });
      svg.appendChild(defs);
      var gL = sv('g'), gN = sv('g');
      svg.appendChild(gL); svg.appendChild(gN);
      // 结点
      Object.keys(pos).forEach(function (id) {
        var p = pos[id], nd = nodes[id] || {}, g = sv('g', { 'class': 'ln ' + (nd.head ? 'head ' : '') + (nd.c || ''), transform: tr(p.x, p.y), 'data-k': 'L-n-' + id, 'data-arc': 0, 'data-enter': '0,16', 'data-exit': '0,16' });
        g.appendChild(sv('rect', { 'class': 'bx', x: 0, y: 0, width: BW, height: BH, rx: 4 }));
        g.appendChild(sv('rect', { 'class': 'nx', x: BW, y: 0, width: NW, height: BH, rx: 4 }));
        var t = nd.head ? 'H' : String(nd.t == null ? '' : nd.t);
        g.appendChild(sv('text', { 'class': 't' + (t.length > 2 ? ' small' : ''), x: BW / 2, y: BH / 2 + 0.5 }, t));
        if (nd.head) g.appendChild(sv('text', { 'class': 'lcap', x: (BW + NW) / 2, y: BH + 14 }, '头结点'));
        gN.appendChild(g);
      });
      // 指针（结点 next 域）
      (m.links || []).forEach(function (lk) {
        var a = pos[lk[0]]; if (!a) return;
        var cls = lk[2] || '', cx = a.x + BW + NW / 2, cy = a.y + BH / 2;
        if (lk[1] == null) { gN.appendChild(sv('text', { 'class': 'nil', x: 0, y: 0, transform: tr(cx, cy + 3), 'data-k': 'L-nil-' + lk[0], 'data-arc': 0 }, '∧')); return; }
        var b = pos[lk[1]]; if (!b) return;
        var d;
        if (a.lvl === b.lvl && b.k > a.k && b.k - a.k <= 1) d = 'M' + cx + ' ' + cy + ' L' + (b.x - 1) + ' ' + (b.y + BH / 2);
        else if (a.lvl === b.lvl && b.k > a.k) {   // 跨过中间结点：从下方绕过去
          var ex = b.x + BW / 2, ey = b.y + BH + 1, dy = 40;
          d = 'M' + cx + ' ' + (a.y + BH) + ' C' + cx + ' ' + (a.y + BH + dy) + ' ' + ex + ' ' + (ey + dy) + ' ' + ex + ' ' + ey;
        } else if (b.lvl > a.lvl) d = 'M' + cx + ' ' + (a.y + BH) + ' L' + (b.x + BW / 2) + ' ' + (b.y - 1);   // 往下指
        else if (b.lvl < a.lvl) d = 'M' + cx + ' ' + a.y + ' L' + (b.x + BW / 2 + 6) + ' ' + (b.y + BH + 1);   // 往上指
        else d = 'M' + cx + ' ' + cy + ' L' + (b.x - 1) + ' ' + (b.y + BH / 2);
        gN.appendChild(sv('circle', { cx: 0, cy: 0, r: 2.6, 'class': 'lkm ' + cls, transform: tr(cx, cy), 'data-k': 'L-dot-' + lk[0], 'data-arc': 0 }));
        gL.appendChild(sv('path', { d: d, 'class': 'lk ' + cls, 'marker-end': 'url(#llm' + cls + ')', 'data-k': 'L-lk-' + lk[0], 'data-late': '' }));
      });
      // 指针变量（L、p、q、s）
      var at = {};
      Object.keys(m.ptr || {}).forEach(function (name) { var id = m.ptr[name]; if (id && pos[id]) (at[id] = at[id] || []).push(name); });
      Object.keys(at).forEach(function (id) {
        var p = pos[id], names = at[id].join(',');
        if (p.lvl === 0) {
          var pg = sv('g', { transform: tr(p.x + BW / 2, p.y), 'data-k': 'L-p-' + names, 'data-arc': 0, 'data-enter': '0,-10' });
          pg.appendChild(sv('text', { 'class': 'lp' + (names === 'L' ? ' L' : ''), x: 0, y: -22 }, names));
          pg.appendChild(sv('text', { 'class': 'lp' + (names === 'L' ? ' L' : ''), x: 0, y: -7 }, '↓'));
          gN.appendChild(pg);
        } else {
          gN.appendChild(sv('text', { 'class': 'lp', x: 0, y: 0, transform: tr(p.x - 16, p.y + BH / 2 + 4), 'data-k': 'L-p-' + names, 'data-arc': 0 }, names + '→'));
        }
      });
    },
    text: function (m) {
      var nodes = m.nodes || {}, nx = {};
      (m.links || []).forEach(function (lk) { nx[lk[0]] = lk[1]; });
      var row = (m.row || []).map(function (id) { return nodes[id] && nodes[id].head ? '头结点' : String(nodes[id] ? nodes[id].t : id); });
      var s = row.join(' → ');
      if (m.below && nodes[m.below.id]) s += '；新结点 s=' + nodes[m.below.id].t;
      var ptr = Object.keys(m.ptr || {}).filter(function (k) { return m.ptr[k] && k !== 'L'; }).map(function (k) {
        var nd = nodes[m.ptr[k]]; return k + '→' + (nd ? (nd.head ? '头结点' : nd.t) : '∧');
      });
      return s + (ptr.length ? '；' + ptr.join('，') : '');
    }
  };

  // ---------------- 串匹配
  var SW = 32, SH = 30, LW = 62;
  AV.views.strmatch = {
    draw: function (svg, m) {
      clear(svg);
      var rows = m.rows || [], y = 4, maxCol = 1;
      rows.forEach(function (r) { maxCol = Math.max(maxCol, (r.off || 0) + r.cells.length); });
      var W = LW + maxCol * SW + 8;
      rows.forEach(function (r, ri) {
        var hasPtr = r.cells.some(function (c) { return c.p; });
        if (hasPtr && !r.under) y += 18;
        if (r.idx != null) y += 13;
        var cy = y;
        if (r.label) svg.appendChild(sv('text', { 'class': 'slab', x: LW - 8, y: cy + SH / 2 }, r.label));
        r.cells.forEach(function (c, k) {
          // 模式串整行右移（off 变了）时格子按 key 平移过去
          var x = LW + ((r.off || 0) + k) * SW, g = sv('g', { 'class': 'sc ' + (c.c || ''), transform: tr(x, cy), 'data-k': 'S-c-' + ri + '-' + k, 'data-arc': 0 });
          g.appendChild(sv('rect', { 'class': 'box', x: 1.5, y: 0, width: SW - 3, height: SH, rx: 5 }));
          g.appendChild(sv('text', { 'class': 'v', x: SW / 2, y: SH / 2 + 0.5 }, String(c.t)));
          svg.appendChild(g);
          if (r.idx != null) svg.appendChild(sv('text', { 'class': 'sidx', x: 0, y: 0, transform: tr(x + SW / 2, cy - 4), 'data-k': 'S-i-' + ri + '-' + k, 'data-arc': 0 }, String(r.idx + k)));
          if (c.p) svg.appendChild(sv('text', { 'class': 'sptr', x: 0, y: 0, transform: tr(x + SW / 2, r.under ? cy + SH + 15 : cy - (r.idx != null ? 17 : 5)), 'data-k': 'S-p-' + ri + '-' + c.p, 'data-arc': 0 }, r.under ? '↑' + c.p : c.p + '↓'));
        });
        y = cy + SH + (hasPtr && r.under ? 20 : 0) + 10;
      });
      svg.setAttribute('viewBox', '0 0 ' + W + ' ' + y);
      svg.style.maxWidth = Math.round(W * 1.25) + 'px';
      svg.style.margin = '0 auto';
      svg.setAttribute('aria-label', '串的示意图');
    },
    text: function (m) {
      return (m.rows || []).map(function (r) {
        var ptr = r.cells.map(function (c, k) { return c.p ? c.p + '=' + ((r.idx != null ? r.idx : 1) + k) : ''; }).filter(Boolean);
        return (r.label || '') + '：' + r.cells.map(function (c) { return c.t; }).join('') + (ptr.length ? '（' + ptr.join('，') + '）' : '');
      }).join('\n');
    }
  };
})();
