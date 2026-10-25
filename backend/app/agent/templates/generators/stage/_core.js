/* 舞台动画核心：剧本解释器（剧本 → 每一步执行完后的规范状态）。纯函数，不碰 DOM，node 也能跑（tools/stage_check.mjs）。
 * 规则与 backend/app/agent/stage_scripts.py 的 simulate() 完全一致，改一边要改另一边。
 *
 * 剧本 {title, intro, scene: [{id, kind, label, tree|items|index_from|lang|lines|text}], steps: [{say, ops: [...]}]}
 * 规范状态 {scenes: {id: …}, pointers: {name: "T.A" | "A[3]"}}：
 *   tree     {kind, tree(规范树串), cur[结点名], marks{结点名: visited|done}, ecur["P-C"], emarks{"P-C": 样式}, labels{结点名: 文字}}
 *   array / list {kind, items[], cur[0 起下标], marks{"i": 样式}, labels{"i": 文字}}
 *   stack / queue / sequence {kind, items[]}；code {kind, line}；note {kind, text}
 * current 只在本步有效：每一步开始先清掉所有 cur / ecur。
 */
var ST = typeof ST !== 'undefined' ? ST : {};
ST.MAX_NODES = 20;
ST.LIMITS = { array: 48, list: 12, items: 40, label: 12 };
ST.STYLES = ['current', 'visited', 'done', 'clear'];

// ---------------------------------------------------------------- 树：扩展先序串 / 括号表示的一般树
function StErr(msg) { var e = new Error(msg); e.stage = true; return e; }

ST.matching = function (s, i) {
  var d = 0;
  for (var k = i; k < s.length; k++) {
    if (s[k] === '(') d++; else if (s[k] === ')') d--;
    if (d === 0) return k;
  }
  return -1;
};

function finishShape(binary, root, kids) {
  var sh = { binary: binary, root: root, kids: kids, parent: {}, level: {}, order: [] };
  (function walk(n, p, lv) {
    if (n == null) return;
    sh.parent[n] = p; sh.level[n] = lv; sh.order.push(n);
    kids[n].forEach(function (c) { if (c != null) walk(c, n, lv + 1); });
  })(root, null, 1);
  sh.children = function (n) { return (kids[n] || []).filter(function (c) { return c != null; }); };
  sh.has = function (n) { return Object.prototype.hasOwnProperty.call(kids, n); };
  sh.edges = function () { return sh.order.filter(function (n) { return sh.parent[n] != null; }).map(function (n) { return sh.parent[n] + '-' + n; }); };
  sh.depth = function () { var d = 0; for (var k in sh.level) if (sh.level[k] > d) d = sh.level[k]; return d; };
  return sh;
}

function generalText(root, kids) {
  var cs = kids[root].filter(function (c) { return c != null; });
  return root + (cs.length ? '(' + cs.map(function (c) { return generalText(c, kids); }).join(',') + ')' : '');
}

function parseGeneral(s) {
  s = s.replace(/\s+/g, '');
  while (s[0] === '(' && ST.matching(s, 0) === s.length - 1) s = s.slice(1, -1);
  if (!s) throw StErr('树为空');
  var kids = {}, pos = 0;
  function label() {
    var st = pos;
    while (pos < s.length && '(),'.indexOf(s[pos]) < 0) pos++;
    var name = s.slice(st, pos);
    if (!name) throw StErr('括号表示的树在第 ' + (st + 1) + ' 个字符处缺结点名');
    if (name.length > 4 || name.indexOf('#') >= 0) throw StErr('结点名「' + name + '」不行：1～4 个字符、不含 #');
    if (Object.prototype.hasOwnProperty.call(kids, name)) throw StErr('树里有重名结点「' + name + '」');
    kids[name] = [];
    return name;
  }
  function tree() {
    var name = label();
    if (pos < s.length && s[pos] === '(') {
      pos++;
      for (;;) {
        kids[name].push(tree());
        if (pos < s.length && s[pos] === ',') { pos++; continue; }
        if (pos < s.length && s[pos] === ')') { pos++; break; }
        throw StErr('括号表示的树括号不配对');
      }
    }
    return name;
  }
  var root = tree();
  if (pos !== s.length) throw StErr('括号表示的树有多余字符：「' + s.slice(pos) + '」');
  var sh = finishShape(false, root, kids);
  sh.norm = generalText(root, kids);
  return sh;
}

function parseBinary(t) {
  if (/[,，;；]/.test(t)) throw StErr('扩展先序串里不要逗号：每个字符就是一个结点，空子树写 #');
  var chars = Array.from(t), pos = 0, kids = {};
  if (!chars.length) throw StErr('先序串为空');
  function build() {
    if (pos >= chars.length) throw StErr('扩展先序串「' + t + '」不对：字符不足，还缺空树标记 #');
    var c = chars[pos++];
    if (c === '#') return null;
    if (Object.prototype.hasOwnProperty.call(kids, c)) throw StErr('树里有重名结点「' + c + '」');
    kids[c] = [null, null];
    var l = build(), r = build();
    kids[c] = [l, r];
    return c;
  }
  var root = build();
  if (pos !== chars.length) throw StErr('扩展先序串「' + t + '」不对：有多余字符');
  var sh = finishShape(true, root, kids);
  var out = [];
  (function w(n) { if (n == null) { out.push('#'); return; } out.push(n); w(kids[n][0]); w(kids[n][1]); })(root);
  sh.norm = out.join('');
  return sh;
}

ST.parseTree = function (s) {
  if (typeof s !== 'string' || !s.trim()) throw StErr('tree 要写扩展先序串（例如 ABD##E##C#F##）或括号表示的树（例如 A(B,C(D))）');
  var t = s.replace(/\s+/g, '');
  var sh = t.indexOf('(') >= 0 || (Array.from(t).length === 1 && t !== '#') ? parseGeneral(t) : parseBinary(t);   // 单个结点名 = 只有根的树
  if (Object.keys(sh.kids).length > ST.MAX_NODES) throw StErr('结点太多（' + Object.keys(sh.kids).length + ' 个），舞台最多 ' + ST.MAX_NODES + ' 个');
  return sh;
};

// ---------------------------------------------------------------- 解释器
var REF = /^([A-Za-z_][A-Za-z0-9_]*)(?:\[(-?\d+)\]|\.([\s\S]+))?$/;

function clip(v, n) { v = String(v).trim(); var a = Array.from(v); return a.length <= n ? v : a.slice(0, n - 1).join('') + '…'; }
function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }

function Sim(script) {
  this.scenes = {}; this.shapes = {}; this.pointers = {};
  var self = this;
  (script.scene || []).forEach(function (s) { self.scenes[s.id] = self.init(s); });
}

Sim.prototype.init = function (s) {
  var k = s.kind;
  if (k === 'tree') {
    var sh = ST.parseTree(s.tree || '');
    this.shapes[s.id] = sh;
    return { kind: k, tree: sh.norm, cur: {}, marks: {}, ecur: {}, emarks: {}, labels: {} };
  }
  if (k === 'array' || k === 'list') {
    var items = (s.items || []).slice(), lim = k === 'array' ? ST.LIMITS.array : ST.LIMITS.list;
    if (items.length > lim) throw StErr('场景 ' + s.id + '（' + k + '）最多 ' + lim + ' 个元素');
    return { kind: k, items: items, base: s.index_from || 0, cur: {}, marks: {}, labels: {} };
  }
  if (k === 'stack' || k === 'queue' || k === 'sequence') return { kind: k, items: (s.items || []).slice() };
  if (k === 'code') {
    if (!(s.lines || []).length) throw StErr('代码场景 ' + s.id + ' 没有 lines');
    return { kind: k, line: 0, nlines: s.lines.length };
  }
  return { kind: 'note', text: s.text || '' };
};

Sim.prototype.scene = function (sid) {
  if (!sid || !has(this.scenes, sid)) throw StErr('没有 id 为「' + sid + '」的场景');
  return this.scenes[sid];
};

// 元素引用 → [场景 id, 键]：树 = 结点名；数组 / 链表 = 0 起下标
Sim.prototype.elem = function (ref) {
  var m = REF.exec(ref || '');
  if (!m) throw StErr('引用「' + ref + '」写法不对：树结点写 T.A，数组格写 A[3]');
  var sid = m[1], idx = m[2], key = m[3], sc = this.scene(sid);
  if (sc.kind === 'tree') {
    var name = key != null ? key : idx;
    if (name == null || !this.shapes[sid].has(name)) throw StErr('树 ' + sid + ' 里没有结点「' + name + '」');
    return [sid, name];
  }
  if (sc.kind === 'array' || sc.kind === 'list') {
    var raw = idx != null ? idx : key;
    if (raw == null || !/^-?\d+$/.test(raw)) throw StErr('「' + ref + '」要写下标');
    var i = parseInt(raw, 10) - sc.base;
    if (i < 0 || i >= sc.items.length) throw StErr('「' + ref + '」下标越界');
    return [sid, i];
  }
  throw StErr('「' + ref + '」不是树结点 / 数组格 / 链表结点');
};

Sim.prototype.refText = function (sid, key) {
  var sc = this.scenes[sid];
  return sc.kind === 'tree' ? sid + '.' + key : sid + '[' + (key + sc.base) + ']';
};

Sim.prototype.edge = function (ref) {
  var m = /^([A-Za-z_][A-Za-z0-9_]*)\.([\s\S]+)$/.exec(ref || '');
  if (!m) throw StErr('边「' + ref + '」要写成 T.A-B');
  var sid = m[1], rest = m[2], sc = this.scene(sid);
  if (sc.kind !== 'tree') throw StErr('边「' + ref + '」：' + sid + ' 不是树');
  var sh = this.shapes[sid];
  for (var k = 0; k < rest.length; k++) {
    if (rest[k] !== '-') continue;
    var a = rest.slice(0, k), b = rest.slice(k + 1);
    if (sh.has(a) && sh.has(b)) {
      if (sh.parent[b] === a) return [sid, a + '-' + b];
      if (sh.parent[a] === b) return [sid, b + '-' + a];
    }
  }
  throw StErr('树 ' + sid + ' 里没有边「' + rest + '」');
};

Sim.prototype.beginStep = function () {
  for (var id in this.scenes) {
    var sc = this.scenes[id];
    if (sc.kind === 'tree') { sc.cur = {}; sc.ecur = {}; }
    else if (sc.kind === 'array' || sc.kind === 'list') sc.cur = {};
  }
};

function styleOf(op) {
  var st = op.style || 'current';
  if (ST.STYLES.indexOf(st) < 0) throw StErr('style 只能是 current / visited / done / clear');
  return st;
}
function mark(cur, marks, key, st) {
  if (st === 'current') cur[key] = 1;
  else if (st === 'clear') { delete cur[key]; delete marks[key]; }
  else { delete cur[key]; marks[key] = st; }
}
function bare(ref) { var m = REF.exec(ref || ''); return m && m[2] == null && m[3] == null ? m[1] : null; }

Sim.prototype.apply = function (op) {
  var kind = op.op, tgt = op.target, sc, r, text, sid;
  if (kind === 'focus') {
    r = this.elem(tgt); sc = this.scenes[r[0]];
    mark(sc.cur, sc.marks, r[1], styleOf(op));
  } else if (kind === 'edge') {
    r = this.edge(tgt); sc = this.scenes[r[0]];
    mark(sc.ecur, sc.emarks, r[1], styleOf(op));
  } else if (kind === 'push' || kind === 'enqueue' || kind === 'append') {
    sc = this.scene(tgt);
    if (['stack', 'queue', 'sequence', 'array', 'list'].indexOf(sc.kind) < 0) throw StErr(kind + '：' + tgt + ' 不是栈 / 队列 / 序列 / 数组 / 链表');
    if (op.value == null) throw StErr(kind + ' ' + tgt + ' 缺少 value');
    var lim = sc.kind === 'array' ? ST.LIMITS.array : sc.kind === 'list' ? ST.LIMITS.list : ST.LIMITS.items;
    if (sc.items.length >= lim) throw StErr(tgt + ' 放不下了');
    sc.items.push(String(op.value));
  } else if (kind === 'pop' || kind === 'dequeue') {
    sc = this.scene(tgt);
    if (['stack', 'queue', 'sequence'].indexOf(sc.kind) < 0) throw StErr(kind + '：' + tgt + ' 不是栈 / 队列 / 序列');
    if (!sc.items.length) throw StErr(kind + '：' + tgt + ' 已经空了');
    if (sc.kind === 'queue') sc.items.shift(); else sc.items.pop();
  } else if (kind === 'set') {
    sid = bare(tgt);
    if (sid && has(this.scenes, sid) && this.scenes[sid].kind === 'note') {
      this.scenes[sid].text = op.text != null ? op.text : (op.value || '');
      return;
    }
    r = this.elem(tgt); sc = this.scenes[r[0]];
    if (sc.kind === 'tree') throw StErr('set 不能改树结点');
    if (op.value == null) throw StErr('set ' + tgt + ' 缺少 value');
    sc.items[r[1]] = String(op.value);
  } else if (kind === 'pointer') {
    var name = String(op.name || '').trim();
    if (!name || name.length > 8) throw StErr('pointer 要有 name');
    if (!tgt || /^(null|none)$/i.test(tgt)) delete this.pointers[name];
    else { r = this.elem(tgt); this.pointers[name] = this.refText(r[0], r[1]); }
  } else if (kind === 'line') {
    sc = this.scene(tgt);
    if (sc.kind !== 'code') throw StErr('line：' + tgt + ' 不是代码场景');
    var n = op.n;
    if (n == null && op.value != null && /^\d+$/.test(op.value)) n = parseInt(op.value, 10);
    if (n == null || n < 0 || n > sc.nlines) throw StErr('line ' + tgt + '：n 要在 0～' + sc.nlines + ' 之间');
    sc.line = n;
  } else if (kind === 'note' || kind === 'label') {
    text = op.text != null ? op.text : (op.value || '');
    if (kind === 'note' && bare(tgt)) {
      sc = this.scene(tgt);
      if (sc.kind !== 'note') throw StErr('note：' + tgt + ' 不是 note 场景');
      sc.text = text;
      return;
    }
    r = this.elem(tgt); sc = this.scenes[r[0]];
    text = clip(text, ST.LIMITS.label);
    if (text) sc.labels[r[1]] = text; else delete sc.labels[r[1]];
  } else if (kind === 'tree_set') {
    sc = this.scene(tgt);
    if (sc.kind !== 'tree') throw StErr('tree_set：' + tgt + ' 不是树');
    var sh = ST.parseTree(op.tree || op.value || '');
    this.shapes[tgt] = sh;
    sc.tree = sh.norm;
    var es = {}; sh.edges().forEach(function (e) { es[e] = 1; });
    var keepN = function (o) { var x = {}; for (var k in o) if (sh.has(k)) x[k] = o[k]; return x; };
    var keepE = function (o) { var x = {}; for (var k in o) if (es[k]) x[k] = o[k]; return x; };
    sc.cur = keepN(sc.cur); sc.marks = keepN(sc.marks); sc.labels = keepN(sc.labels);
    sc.ecur = keepE(sc.ecur); sc.emarks = keepE(sc.emarks);
    for (var pn in this.pointers) {
      var ref = this.pointers[pn];
      if (ref.indexOf(tgt + '.') === 0 && !sh.has(ref.slice(tgt.length + 1))) delete this.pointers[pn];
    }
  } else if (kind === 'clear') {
    sid = bare(tgt);
    if (sid) {
      sc = this.scene(tgt);
      if (sc.kind === 'tree') { sc.cur = {}; sc.marks = {}; sc.ecur = {}; sc.emarks = {}; sc.labels = {}; }
      else if (sc.kind === 'array' || sc.kind === 'list') { sc.cur = {}; sc.marks = {}; sc.labels = {}; }
      else if (sc.kind === 'stack' || sc.kind === 'queue' || sc.kind === 'sequence') sc.items = [];
      else if (sc.kind === 'code') sc.line = 0;
      else sc.text = '';
      return;
    }
    r = this.elem(tgt); sc = this.scenes[r[0]];
    delete sc.cur[r[1]]; delete sc.marks[r[1]]; delete sc.labels[r[1]];
  } else {
    throw StErr('未知操作 ' + kind);
  }
};

function sortedObj(o, numeric) {
  var ks = Object.keys(o);
  ks.sort(numeric ? function (a, b) { return a - b; } : undefined);
  var x = {}; ks.forEach(function (k) { x[String(k)] = o[k]; });
  return x;
}

Sim.prototype.snapshot = function () {
  var out = {};
  for (var sid in this.scenes) {
    var sc = this.scenes[sid], k = sc.kind;
    if (k === 'tree') {
      out[sid] = { kind: k, tree: sc.tree, cur: Object.keys(sc.cur).sort(), marks: sortedObj(sc.marks), ecur: Object.keys(sc.ecur).sort(),
        emarks: sortedObj(sc.emarks), labels: sortedObj(sc.labels) };
    } else if (k === 'array' || k === 'list') {
      out[sid] = { kind: k, items: sc.items.slice(), cur: Object.keys(sc.cur).map(Number).sort(function (a, b) { return a - b; }),
        marks: sortedObj(sc.marks, true), labels: sortedObj(sc.labels, true) };
    } else if (k === 'stack' || k === 'queue' || k === 'sequence') out[sid] = { kind: k, items: sc.items.slice() };
    else if (k === 'code') out[sid] = { kind: k, line: sc.line };
    else out[sid] = { kind: k, text: sc.text };
  }
  return { scenes: out, pointers: sortedObj(this.pointers) };
};

// 剧本 → {steps: [规范状态…], error}；出错时 steps 是出错之前的那些步（渲染器照样能播）
ST.run = function (script) {
  var steps = [];
  var sim;
  try { sim = new Sim(script || {}); } catch (e) { return { steps: steps, error: e.message || String(e) }; }
  var list = (script && script.steps) || [];
  for (var i = 0; i < list.length; i++) {
    sim.beginStep();
    var ops = list[i].ops || [];
    for (var j = 0; j < ops.length; j++) {
      try { sim.apply(ops[j]); }
      catch (e) { return { steps: steps, error: '第 ' + (i + 1) + ' 步第 ' + (j + 1) + ' 个操作（' + ops[j].op + '）：' + (e.message || e) }; }
    }
    steps.push(sim.snapshot());
  }
  return { steps: steps, error: null };
};

// ---------------------------------------------------------------- 布局（渲染器与对拍共用，纯计算）
// 二叉树：中序位置定 x、层次定 y（只有左孩子的结点画在左下）；一般树：叶子依次排开、双亲居中。返回 {pos: {名: {x, d}}, w, h}（单位格）
ST.layout = function (sh) {
  var pos = {}, x = 0, maxD = 0;
  if (sh.root == null) return { pos: pos, w: 0, h: 0 };
  if (sh.binary) {
    (function walk(n, d) {
      if (n == null) return;
      walk(sh.kids[n][0], d + 1);
      pos[n] = { x: x++, d: d };
      if (d > maxD) maxD = d;
      walk(sh.kids[n][1], d + 1);
    })(sh.root, 0);
  } else {
    (function walk(n, d) {
      var cs = sh.children(n);
      if (d > maxD) maxD = d;
      if (!cs.length) { pos[n] = { x: x++, d: d }; return; }
      cs.forEach(function (c) { walk(c, d + 1); });
      pos[n] = { x: (pos[cs[0]].x + pos[cs[cs.length - 1]].x) / 2, d: d };
    })(sh.root, 0);
  }
  return { pos: pos, w: Math.max(x - 1, 0), h: maxD };
};
