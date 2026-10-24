/* algoviz 图公共件（第 6 章）：参数规整（与 backend/app/ds/graph.py 的 normalize 同规则）、邻接表、默认例图、表单字段。
 * 规整后的参数：{vertices: [名字…], edges: [[u, v] 或 [u, v, w] …（顶点写名字）], directed?, start?, pos?}
 * 内部图对象 G：{names, n, idx{名字→下标}, edges[[u, v, w|null]]（下标）, directed, pos, adj[[{v, k, w}]]（邻接点按编号升序）}
 * 主视图（步骤里的 main）：{type:'graph', g: G, node{下标: cur|vis|hl|done|dim}, edge{边号: cur|tree|hl|dim|bad}, notes{下标: 文字}}
 */
var AV = typeof AV !== 'undefined' ? AV : {};
AV.G = {};

// 教材例图（坐标只用来画图，参考教材插图的摆法）
AV.G.DEF = {
  // 图 6.17(a) 无向图 G4（DFS / BFS）
  g4: { vertices: ['v1', 'v2', 'v3', 'v4', 'v5', 'v6', 'v7', 'v8'],
    edges: [['v1', 'v2'], ['v1', 'v3'], ['v2', 'v4'], ['v2', 'v5'], ['v3', 'v6'], ['v3', 'v7'], ['v4', 'v8'], ['v5', 'v8'], ['v6', 'v7']],
    directed: false, start: 'v1',
    pos: { v1: [3, 0], v2: [1.5, 1], v3: [4.5, 1], v4: [0.5, 2], v5: [2.5, 2], v6: [3.8, 2], v7: [5.2, 2], v8: [1.5, 3] } },
  // 图 6.19(a) 连通网 G5（Prim / Kruskal）
  g5: { vertices: ['v1', 'v2', 'v3', 'v4', 'v5', 'v6'],
    edges: [['v1', 'v2', 6], ['v1', 'v3', 1], ['v1', 'v4', 5], ['v2', 'v3', 5], ['v2', 'v5', 3], ['v3', 'v4', 5], ['v3', 'v5', 6], ['v3', 'v6', 4], ['v4', 'v6', 2], ['v5', 'v6', 6]],
    start: 'v1',
    pos: { v1: [2, 0], v2: [0, 1.1], v3: [2, 1.45], v4: [4, 1.1], v5: [0.8, 2.8], v6: [3.2, 2.8] } },
  // 图 6.22 带权有向图 G6（Dijkstra）
  g6: { vertices: ['v0', 'v1', 'v2', 'v3', 'v4', 'v5'],
    edges: [['v0', 'v2', 10], ['v0', 'v4', 30], ['v0', 'v5', 100], ['v1', 'v2', 5], ['v2', 'v3', 50], ['v3', 'v5', 10], ['v4', 'v3', 20], ['v4', 'v5', 60]],
    directed: true, start: 'v0',
    pos: { v0: [0, 1], v1: [0, 2.6], v2: [2, 3.2], v3: [4, 2.6], v4: [4, 1], v5: [2, 0] } },
  // 图 6.27(a) AOV-网（拓扑排序）
  aov: { vertices: ['v1', 'v2', 'v3', 'v4', 'v5', 'v6'],
    edges: [['v1', 'v2'], ['v1', 'v3'], ['v1', 'v4'], ['v3', 'v2'], ['v3', 'v5'], ['v4', 'v5'], ['v6', 'v4'], ['v6', 'v5']],
    pos: { v1: [0, 0], v2: [2, 0], v3: [2, 1.2], v4: [0, 1.2], v5: [2, 2.4], v6: [0, 2.4] } }
};
AV.G.MAX_V = 10;
AV.G.MAX_E = 45;

function avCopy(x) { return JSON.parse(JSON.stringify(x)); }
AV.G.natCmp = function (a, b) {
  var ma = /^(.*?)(\d+)$/.exec(a), mb = /^(.*?)(\d+)$/.exec(b);
  var pa = ma ? ma[1] : a, pb = mb ? mb[1] : b, na = ma ? parseInt(ma[2], 10) : -1, nb = mb ? parseInt(mb[2], 10) : -1;
  if (pa !== pb) return pa < pb ? -1 : 1;
  if (na !== nb) return na - nb;
  return a < b ? -1 : a > b ? 1 : 0;
};
AV.G.bool = function (v, def) {
  if (v == null || v === '') return def;
  if (v === true || v === 1) return true;
  if (v === false || v === 0) return false;
  var s = String(v).trim().toLowerCase();
  if (['true', '1', 'yes', '有向', '有向图', '有向网'].indexOf(s) >= 0) return true;
  if (['false', '0', 'no', '无向', '无向图', '无向网'].indexOf(s) >= 0) return false;
  throw new Error('directed 只能是 true（有向）或 false（无向）');
};
var BAD_NAME = /[\s\-–—:：>→,，;；、]/;
AV.G.tokens = function (s) { return String(s).split(/[\s\-–—:：>→]+/).filter(function (x) { return x !== ''; }); };
// 原始边列表 → [[a, b, w?] 字符串]
AV.G.rawEdges = function (raw) {
  var list = Array.isArray(raw) ? raw : String(raw).split(/[,，;；\n]+/).filter(function (x) { return x.trim() !== ''; });
  return list.map(function (e) {
    var t = Array.isArray(e) ? e.map(function (x) { return String(x).trim(); }) : AV.G.tokens(e);
    if (t.length < 2 || t.length > 3) throw new Error('边「' + (Array.isArray(e) ? e.join(' ') : e) + '」看不懂：每条边写成 u-v 或 u-v 权值');
    return t;
  });
};

// o: {def, weighted, directed: 'param'|true|false, start: bool, what}
AV.G.normalize = function (p, o) {
  p = p || {};
  var noEdges = p.edges == null || p.edges === '' || (Array.isArray(p.edges) && !p.edges.length);
  if (noEdges) {
    var d = avCopy(o.def);
    if (p.start != null && p.start !== '') d.start = p.start;
    p = d;
  }
  var directed;
  if (o.directed === 'param') directed = AV.G.bool(p.directed, !!o.def.directed);
  else {
    if (p.directed != null && p.directed !== '' && AV.G.bool(p.directed, o.directed) !== o.directed) throw new Error(o.directed ? '拓扑排序只能用于有向图' : '最小生成树只能用于无向网');
    directed = o.directed;
  }
  var raw = AV.G.rawEdges(p.edges);
  if (raw.length > AV.G.MAX_E) throw new Error('边太多（' + raw.length + ' 条），最多 ' + AV.G.MAX_E + ' 条');
  var names;
  if (p.vertices != null && p.vertices !== '' && !(Array.isArray(p.vertices) && !p.vertices.length)) {
    names = (Array.isArray(p.vertices) ? p.vertices : String(p.vertices).split(/[\s,，、;；]+/)).map(function (x) { return String(x).trim(); }).filter(function (x) { return x !== ''; });
  } else if (p.n != null && p.n !== '') {
    var nn = String(p.n).trim();
    if (!/^\d+$/.test(nn)) throw new Error('n（顶点数）要是整数');
    names = []; for (var i = 1; i <= parseInt(nn, 10); i++) names.push('v' + i);
  } else {
    var seen = {};
    raw.forEach(function (e) { [e[0], e[1]].forEach(function (x) { seen[/^\d+$/.test(x) ? 'v' + x : x] = 1; }); });
    names = Object.keys(seen).sort(AV.G.natCmp);
  }
  names.forEach(function (x) {
    if (x.length > 4) throw new Error('顶点名「' + x + '」太长，最多 4 个字符');
    if (BAD_NAME.test(x)) throw new Error('顶点名「' + x + '」里不能有空格、横线、冒号、箭头或逗号');
  });
  var set = {};
  names.forEach(function (x) { if (set[x]) throw new Error('顶点「' + x + '」重复了'); set[x] = 1; });
  if (names.length < 2) throw new Error('至少要 2 个顶点');
  if (names.length > AV.G.MAX_V) throw new Error('顶点太多（' + names.length + ' 个），最多 ' + AV.G.MAX_V + ' 个');
  function res(x, e) {
    if (set[x]) return x;
    if (/^\d+$/.test(x) && set['v' + x]) return 'v' + x;
    throw new Error('边「' + e.join(' ') + '」里的顶点 ' + x + ' 不在顶点表（' + names.join(' ') + '）里');
  }
  var dup = {}, edges = raw.map(function (e) {
    var u = res(e[0], e), v = res(e[1], e);
    if (u === v) throw new Error('边「' + e.join(' ') + '」是自环，不支持');
    var key = directed ? u + '>' + v : [u, v].sort().join('-');
    if (dup[key]) throw new Error('边 ' + u + (directed ? '→' : '-') + v + ' 重复了');
    dup[key] = 1;
    if (!o.weighted) return [u, v];
    if (e.length < 3 || !/^\d+$/.test(e[2])) throw new Error('边 ' + u + (directed ? '→' : '-') + v + ' 要写权值（1～999 的整数）');
    var w = parseInt(e[2], 10);
    if (w < 1 || w > 999) throw new Error('权值要在 1～999 之间：' + e[2] + ' 不行');
    return [u, v, w];
  });
  if (!edges.length) throw new Error('至少要 1 条边');
  var out = { vertices: names, edges: edges };
  if (o.directed === 'param') out.directed = directed;
  if (o.start) {
    var st = p.start == null || p.start === '' ? names[0] : String(p.start).trim();
    if (!set[st] && /^\d+$/.test(st) && set['v' + st]) st = 'v' + st;
    if (!set[st]) throw new Error('起点 ' + st + ' 不在顶点表里');
    out.start = st;
  }
  if (p.pos && typeof p.pos === 'object' && !Array.isArray(p.pos)) {
    var ok = names.every(function (nm) {
      var q = p.pos[nm];
      return Array.isArray(q) && q.length === 2 && q.every(function (x) { return typeof x === 'number' && isFinite(x); });
    });
    if (ok) { out.pos = {}; names.forEach(function (nm) { out.pos[nm] = p.pos[nm].slice(); }); }
  }
  return out;
};

AV.G.build = function (np, directed) {
  var names = np.vertices, idx = {}, n = names.length, adj = [], i;
  names.forEach(function (x, k) { idx[x] = k; });
  for (i = 0; i < n; i++) adj.push([]);
  var edges = np.edges.map(function (e, k) {
    var u = idx[e[0]], v = idx[e[1]], w = e.length > 2 ? e[2] : null;
    adj[u].push({ v: v, k: k, w: w });
    if (!directed) adj[v].push({ v: u, k: k, w: w });
    return [u, v, w];
  });
  adj.forEach(function (a) { a.sort(function (x, y) { return x.v - y.v; }); });
  return { names: names, n: n, idx: idx, edges: edges, directed: !!directed, pos: np.pos || null, adj: adj };
};
// 无向图是否连通
AV.G.connected = function (G) {
  var seen = [0], q = [0], mark = {}; mark[0] = 1;
  while (q.length) { var u = q.shift(); G.adj[u].forEach(function (a) { if (!mark[a.v]) { mark[a.v] = 1; seen.push(a.v); q.push(a.v); } }); }
  return seen.length === G.n;
};
AV.G.ename = function (G, k) { var e = G.edges[k]; return G.directed ? '<' + G.names[e[0]] + ',' + G.names[e[1]] + '>' : '(' + G.names[e[0]] + ',' + G.names[e[1]] + ')'; };
AV.G.adjTable = function (G, hlRow, hlNb) {
  var weighted = G.edges.some(function (e) { return e[2] != null; });
  return {
    head: ['顶点', G.directed ? '邻接点（出边，编号升序）' : '邻接点（编号升序）'],
    rows: G.names.map(function (nm, i) {
      return [nm, G.adj[i].length ? G.adj[i].map(function (a) { return G.names[a.v] + (weighted ? '(' + a.w + ')' : ''); }).join(' → ') : '∧'];
    }),
    hl: hlRow == null ? [] : [hlRow]
  };
};
AV.G.fmtEdges = function (edges, p) {
  var dir = p && (p.directed === true || p.directed === 'true');
  return (edges || []).map(function (e) { return Array.isArray(e) ? e[0] + (dir ? '→' : '-') + e[1] + (e.length > 2 ? ' ' + e[2] : '') : String(e); }).join(', ');
};
// 表单字段
AV.G.inputs = function (o) {
  var f = [
    { key: 'vertices', type: 'text', label: '顶点（空格分隔；可不填，按边里出现的顶点自动排序编号）', placeholder: '例如 v1 v2 v3 v4', optional: true,
      format: function (v) { return Array.isArray(v) ? v.join(' ') : String(v == null ? '' : v); } },
    { key: 'edges', type: 'text', label: o.weighted ? '边（逗号分隔，每条写 u-v 权值；有向写 u→v 权值）' : '边（逗号分隔，每条写 u-v；有向写 u→v）',
      placeholder: o.weighted ? '例如 v1-v2 6, v1-v3 1, v2-v3 5' : '例如 v1-v2, v1-v3, v2-v4',
      format: function (v, p) { return AV.G.fmtEdges(v, o.directed === 'param' ? p : { directed: o.directed }); } }
  ];
  if (o.directed === 'param') f.push({ key: 'directed', type: 'select', label: '有向 / 无向', options: [['false', '无向'], ['true', '有向']] });
  if (o.start) f.push({ key: 'start', type: 'text', label: '起点', placeholder: '例如 v1', optional: true });
  return f;
};
AV.G.VIEW = function (G) { return { type: 'graph', g: G, node: {}, edge: {}, notes: {} }; };
