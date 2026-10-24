/* algoviz 公共核心：树解析 / 遍历 / 哈夫曼等确定性算法 + 追踪器注册表。
 * 不碰 DOM（node 对拍脚本 tools/algoviz_check.mjs 也加载它）。规则与 backend/app/ds/tree.py 一致，改一边要改另一边。
 *
 * 追踪器接口（每个 algoviz/<algo>.js 注册一个 AV.tracers[algo]）：
 *   name        算法中文名
 *   title(p)    默认标题
 *   inputs      「换一个输入」表单字段：[{key, type: tree|weights|symbols|text|select, label, options?, optional?}]
 *   panels(p)   需要的面板：[{key, title, kind: stack|queue|seq|read|table|vars, place: side|bottom}]
 *   normalize(p) 校验并规整参数，非法抛 Error（中文提示）
 *   code(p)     代码面板的行（教材类 C 写法）
 *   run(p)      → {steps: [...], result: {...}}
 *   view        可选：{edgeLabels: true}（哈夫曼编码左 0 右 1）、{speed: 毫秒}
 * 步骤：{line, say, tree: {roots, current, visited[], highlight[], threads[], notes{}}, panels: {stack[], queue[], out[], read{}, table{}, vars[]}}
 * 结点：{id, label, l, r, sub?, nul?, cap?}；roots 是森林（一棵树就是一个元素的数组）。
 */
var AV = typeof AV !== 'undefined' ? AV : {};
AV.tracers = AV.tracers || {};
AV.MAX_NODES = 20;

// ---------------------------------------------------------------- 树
AV.parseTree = function (s, empty) {
  empty = empty || '#';
  var chars = String(s == null ? '' : s).replace(/\s+/g, '').split('');
  if (!chars.length) throw new Error('先序串为空');
  var pos = 0, seq = 0;
  function build() {
    if (pos >= chars.length) throw new Error('先序串字符不足：还缺空树标记 ' + empty);
    var c = chars[pos++];
    if (c === empty) return null;
    var node = { id: 'n' + (seq++), label: c, l: null, r: null };
    node.l = build();
    node.r = build();
    return node;
  }
  var root = build();
  if (pos !== chars.length) throw new Error('先序串有多余字符：从第 ' + (pos + 1) + ' 个字符起的「' + chars.slice(pos).join('') + '」');
  return root;
};

AV.toPre = function (root, empty) {
  empty = empty || '#';
  var out = [];
  (function walk(n) {
    if (!n || n.nul) { out.push(empty); return; }
    out.push(n.label); walk(n.l); walk(n.r);
  })(root);
  return out.join('');
};

AV.order = function (root, kind) {
  var out = [];
  if (kind === 'level') {
    var q = root ? [root] : [];
    while (q.length) { var n = q.shift(); out.push(n.label); if (n.l) q.push(n.l); if (n.r) q.push(n.r); }
    return out;
  }
  (function walk(n) {
    if (!n) return;
    if (kind === 'pre') out.push(n.label);
    walk(n.l);
    if (kind === 'in') out.push(n.label);
    walk(n.r);
    if (kind === 'post') out.push(n.label);
  })(root);
  return out;
};

AV.nodes = function (root) { var out = []; (function w(n) { if (!n) return; out.push(n); w(n.l); w(n.r); })(root); return out; };
AV.count = function (root) { return AV.nodes(root).length; };
AV.depth = function (n) { return n ? Math.max(AV.depth(n.l), AV.depth(n.r)) + 1 : 0; };
AV.leaves = function (n) { if (!n) return 0; if (!n.l && !n.r) return 1; return AV.leaves(n.l) + AV.leaves(n.r); };
AV.find = function (roots, id) {
  var hit = null;
  (roots || []).forEach(function (r) { AV.nodes(r).forEach(function (n) { if (n.id === id) hit = n; }); });
  return hit;
};
// 深拷贝（步骤快照用：结构在演示中会变的追踪器每步存一份）
AV.clone = function (n) {
  if (!n) return null;
  var c = {}; for (var k in n) if (k !== 'l' && k !== 'r') c[k] = n[k];
  c.l = AV.clone(n.l); c.r = AV.clone(n.r);
  return c;
};
AV.cloneAll = function (roots) { return roots.map(AV.clone); };

// 由先序 + 中序还原（与 ds/tree.py 的 rebuild_pre_in 同规则）
AV.rebuildPreIn = function (pre, ino) {
  pre = String(pre || '').replace(/\s+/g, ''); ino = String(ino || '').replace(/\s+/g, '');
  if (pre.length !== ino.length) throw new Error('先序与中序长度不同');
  if (!pre.length) throw new Error('序列为空');
  if (new Set(pre.split('')).size !== pre.length) throw new Error('结点字符有重复，无法唯一还原');
  if (pre.split('').sort().join('') !== ino.split('').sort().join('')) throw new Error('先序与中序的结点集合不同');
  var seq = 0;
  function build(p, i) {
    if (!p.length) return null;
    var k = i.indexOf(p[0]);
    var lp = p.slice(1, k + 1), li = i.slice(0, k);
    if (k < 0 || lp.split('').sort().join('') !== li.split('').sort().join('')) throw new Error('先序与中序不能对应同一棵二叉树');
    var node = { id: 'n' + (seq++), label: p[0], l: null, r: null };
    node.l = build(lp, li);
    node.r = build(p.slice(k + 1), i.slice(k + 1));
    return node;
  }
  return build(pre, ino);
};

// ---------------------------------------------------------------- 输入校验
AV.checkTree = function (s, opts) {
  opts = opts || {};
  var t = String(s == null ? '' : s).replace(/\s+/g, '');
  if (!t) throw new Error('请输入扩展先序串，空子树用 # 表示，例如 ABD##E##C#F##');
  if (/[,，;；]/.test(t)) throw new Error('先序串里不要逗号：每个字符就是一个结点，空子树写 #');
  var root = AV.parseTree(t);
  if (!root) throw new Error('这是一棵空树，换一个至少有一个结点的先序串');
  var n = AV.count(root), max = opts.max || AV.MAX_NODES;
  if (n > max) throw new Error('结点太多（' + n + ' 个），演示最多 ' + max + ' 个');
  if (opts.maxDepth && AV.depth(root) > opts.maxDepth) throw new Error('树太深（' + AV.depth(root) + ' 层），这个演示最多 ' + opts.maxDepth + ' 层');
  return t;
};

AV.checkWeights = function (w) {
  var arr = Array.isArray(w) ? w : String(w == null ? '' : w).split(/[\s,，、;；]+/).filter(function (x) { return x !== ''; });
  var out = arr.map(function (x) {
    var s = String(x).trim();
    if (!/^\d+$/.test(s)) throw new Error('权值要是正整数：「' + s + '」不行');
    return parseInt(s, 10);
  });
  if (out.length < 2) throw new Error('至少要 2 个权值');
  if (out.length > 12) throw new Error('权值最多 12 个（现在 ' + out.length + ' 个）');
  out.forEach(function (v) { if (v <= 0 || v > 9999) throw new Error('权值要在 1～9999 之间'); });
  return out;
};

AV.checkSymbols = function (s, n) {
  if (s == null || s === '' || (Array.isArray(s) && !s.length)) return null;
  var arr = Array.isArray(s) ? s.map(String) : String(s).split(/[\s,，、;；]+/).filter(function (x) { return x !== ''; });
  if (arr.length !== n) throw new Error('符号个数（' + arr.length + '）要和权值个数（' + n + '）一样');
  if (new Set(arr).size !== arr.length) throw new Error('符号不能重复');
  arr.forEach(function (x) { if (x.length > 4) throw new Error('符号「' + x + '」太长，最多 4 个字符'); });
  return arr;
};

AV.checkChoice = function (v, options, def, what) {
  if (v == null || v === '') return def;
  for (var i = 0; i < options.length; i++) if (options[i][0] === v) return v;
  throw new Error(what + '只能是 ' + options.map(function (o) { return o[0] + '（' + o[1] + '）'; }).join(' / '));
};

// 常用表单字段
AV.ORDERS = [['pre', '先序'], ['in', '中序'], ['post', '后序']];
AV.IN = {
  tree: { key: 'tree', type: 'tree', label: '二叉树（扩展先序串，空子树写 #）' },
  order: { key: 'order', type: 'select', label: '次序', options: AV.ORDERS },
  weights: { key: 'weights', type: 'weights', label: '权值（逗号或空格分隔，2～12 个正整数）' },
  symbols: { key: 'symbols', type: 'symbols', label: '字符（可不填，个数与权值相同）', optional: true }
};

// ---------------------------------------------------------------- 哈夫曼（算法 5.10 / 5.11）
// 返回 {ht: [[w,p,l,r] × (2n-1)]（ht[k-1] = 教材第 k 行）, wpl, steps: [{i,s1,s2,weight}]}
AV.huffman = function (weights) {
  var n = weights.length, m = 2 * n - 1, ht = [[0, 0, 0, 0]], i, steps = [];
  for (i = 1; i <= m; i++) ht.push([i <= n ? weights[i - 1] : 0, 0, 0, 0]);
  for (i = n + 1; i <= m; i++) {
    var cand = [];
    for (var j = 1; j < i; j++) if (ht[j][1] === 0) cand.push(j);
    cand.sort(function (a, b) { return ht[a][0] - ht[b][0] || a - b; });
    var s1 = cand[0], s2 = cand[1];
    ht[s1][1] = i; ht[s2][1] = i; ht[i][2] = s1; ht[i][3] = s2; ht[i][0] = ht[s1][0] + ht[s2][0];
    steps.push({ i: i, s1: s1, s2: s2, weight: ht[i][0] });
  }
  var wpl = 0;
  for (i = n + 1; i <= m; i++) wpl += ht[i][0];
  return { ht: ht.slice(1), wpl: wpl, steps: steps };
};

AV.huffmanCodes = function (weights, symbols) {
  var n = weights.length, ht = [[0, 0, 0, 0]].concat(AV.huffman(weights).ht), codes = {};
  for (var i = 1; i <= n; i++) {
    var cd = [], c = i, f = ht[i][1];
    while (f !== 0) { cd.unshift(ht[f][2] === c ? '0' : '1'); c = f; f = ht[f][1]; }
    codes[symbols ? symbols[i - 1] : String(i)] = cd.join('');
  }
  return codes;
};

// 由 ht（含第 0 行，教材下标）造森林结点：k → {id:'h'+k, label: 权值, sub}
AV.huffNodes = function (ht, n, symbols) {
  var nodes = {};
  for (var k = 1; k < ht.length; k++) {
    nodes[k] = { id: 'h' + k, label: String(ht[k][0]), l: null, r: null, sub: k <= n && symbols ? symbols[k - 1] + '·' + k : String(k), k: k };
  }
  return nodes;
};

// HT 表面板（ht 含第 0 行；upto 之后、下标 > n 的行权值显示 －）与当前森林（parent 为 0 的是树根，按下标排）
AV.huffTable = function (ht, n, upto, hlRows, hlCells) {
  var rows = [];
  for (var k = 1; k < ht.length; k++) {
    var r = ht[k];
    rows.push([String(k), k <= n || k <= upto ? String(r[0]) : '－', String(r[1]), String(r[2]), String(r[3])]);
  }
  return { head: ['i', 'weight', 'parent', 'lchild', 'rchild'], rows: rows, hl: hlRows || [], hlCells: hlCells || [] };
};
// 由当前 ht（含第 0 行）造森林：parent 为 0 的结点是树根，按下标排
AV.huffForest = function (ht, n, upto, symbols) {
  var nodes = AV.huffNodes(ht, n, symbols), roots = [];
  for (var k = 1; k <= upto; k++) {
    var r = ht[k];
    if (r[2]) { nodes[k].l = nodes[r[2]]; nodes[k].r = nodes[r[3]]; }
    if (r[1] === 0) roots.push(nodes[k]);
  }
  return roots;
};

// ---------------------------------------------------------------- 步骤记录小工具
AV.fmt = function (arr, sep) { return arr && arr.length ? arr.join(sep || ' ') : '空'; };
AV.clip = function (s, n) { s = String(s); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
