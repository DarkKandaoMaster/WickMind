/* kruskal：克鲁斯卡尔算法构造最小生成树（教材算法 6.9，Edge 按权排序 + Vexset 连通分量）。params {vertices?, edges[[u,v,w]]}（连通无向网）
 * 权值相同的边按输入顺序（稳定排序）；选够 n-1 条边就停（后面的边一定都会形成回路）。 */
(function () {
  var O = { def: AV.G.DEF.g5, weighted: true, directed: false, start: false };
  AV.tracers.kruskal = {
    name: '克鲁斯卡尔算法',
    legendItems: [['cur', '正在看的边的两个端点'], ['vis', '已连上生成树的顶点'], ['ecur', '正在看的边'], ['etree', '已选的边'], ['ebad', '舍去（会形成回路）']],
    title: function () { return '克鲁斯卡尔算法构造最小生成树'; },
    inputs: AV.G.inputs(O),
    keepOnEdit: ['pos'],
    panels: function () {
      return [
        { key: 'list', title: 'Edge（已按权值排序）', kind: 'table', place: 'side' },
        { key: 'vs', title: '辅助数组 Vexset（顶点所属连通分量的编号）', kind: 'table', place: 'bottom' },
        { key: 'vars', title: '结果', kind: 'kv', place: 'bottom' }
      ];
    },
    normalize: function (p) {
      var np = AV.G.normalize(p, O);
      if (!AV.G.connected(AV.G.build(np, false))) throw new Error('这个网不连通，求不出最小生成树');
      return np;
    },
    code: function () {
      return [
        'void MiniSpanTree_Kruskal(AMGraph G)',
        '{// 无向网 G 以邻接矩阵形式存储，构造 G 的最小生成树，输出树的各条边',
        '  Sort(Edge);                       // 将数组 Edge 中的元素按权值从小到大排序',
        '  for(i=0;i<G.vexnum;++i)           // 辅助数组，表示各顶点自成一个连通分量',
        '    Vexset[i]=i;',
        '  for(i=0;i<G.arcnum;++i)           // 依次查看数组 Edge 中的边',
        '  {',
        '    v1=LocateVex(G,Edge[i].Head);   // v1 为边的始点 Head 的下标',
        '    v2=LocateVex(G,Edge[i].Tail);   // v2 为边的终点 Tail 的下标',
        '    vs1=Vexset[v1];                 // 获取边 Edge[i] 的始点所在的连通分量 vs1',
        '    vs2=Vexset[v2];                 // 获取边 Edge[i] 的终点所在的连通分量 vs2',
        '    if(vs1!=vs2)                    // 边的两个顶点分属不同的连通分量',
        '    {',
        '      cout<<Edge[i].Head<<Edge[i].Tail;  // 输出此边',
        '      for(j=0;j<G.vexnum;++j)       // 合并 vs1 和 vs2 两个分量，即两个集合统一编号',
        '        if(Vexset[j]==vs2) Vexset[j]=vs1;  // 集合编号为 vs2 的都改为 vs1',
        '    }',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var G = AV.G.build(p, false), N = G.names, n = G.n, steps = [];
      var order = G.edges.map(function (_, k) { return k; }).sort(function (a, b) { return G.edges[a][2] - G.edges[b][2] || a - b; });
      var status = {}, vexset = [], acc = [], rej = [], total = 0, touched = {}, i;
      for (i = 0; i < n; i++) vexset.push(i);
      function S(line, say, o) {
        o = o || {};
        var node = {}, edge = {};
        for (var t in touched) node[t] = 'vis';
        order.forEach(function (k) { if (status[k] === 'ok') edge[k] = 'tree'; else if (status[k] === 'no') edge[k] = 'bad'; });
        if (o.e != null) { var e = G.edges[o.e]; node[e[0]] = 'cur'; node[e[1]] = 'cur'; edge[o.e] = 'cur'; }
        var rows = order.map(function (k, q) {
          var e = G.edges[k];
          return [String(q), '(' + N[e[0]] + ',' + N[e[1]] + ')', String(e[2]), status[k] === 'ok' ? '选入' : status[k] === 'no' ? '舍去' : ''];
        });
        var hc = (o.changed || []).map(function (q) { return [0, q + 1]; });
        steps.push({ line: line, say: say, main: { type: 'graph', g: G, node: node, edge: edge, notes: {} },
          panels: {
            list: { head: ['i', '边', '权', ''], rows: rows, hl: o.row == null ? [] : [o.row] },
            vs: { head: [''].concat(N), rows: [['Vexset'].concat(vexset.map(String))], hlCells: hc },
            vars: [['已选边数', acc.length + ' / ' + (n - 1)], ['已选', acc.length ? acc.join(' ') : '无'], ['权值和', total]]
          } });
      }
      S(3, G.n + ' 个顶点、' + G.edges.length + ' 条边。先把所有边按权值从小到大排序（权值相同按输入顺序），初始时 T 只有顶点、没有边。', {});
      S(5, 'Vexset[i]=i：每个顶点自成一个连通分量。', { changed: vexset.map(function (_, q) { return q; }) });
      for (var q = 0; q < order.length; q++) {
        var k = order[q], e = G.edges[k], vs1 = vexset[e[0]], vs2 = vexset[e[1]];
        if (acc.length === n - 1) {
          S(6, '已经选够 n−1=' + (n - 1) + ' 条边，所有顶点都在同一个连通分量里了，剩下的边加进来都会形成回路（教材的循环会把它们看完，结果不变）。', {});
          break;
        }
        S(11, '看第 ' + q + ' 条边 (' + N[e[0]] + ',' + N[e[1]] + ')，权 ' + e[2] + '：vs1=Vexset[' + e[0] + ']=' + vs1 + '，vs2=Vexset[' + e[1] + ']=' + vs2 + '。', { e: k, row: q });
        if (vs1 !== vs2) {
          var changed = [];
          for (var j = 0; j < n; j++) if (vexset[j] === vs2) { vexset[j] = vs1; changed.push(j); }
          status[k] = 'ok'; acc.push('(' + N[e[0]] + ',' + N[e[1]] + ')'); total += e[2]; touched[e[0]] = touched[e[1]] = 1;
          S(16, 'vs1≠vs2，两个端点在不同的连通分量里，选入这条边；把分量 ' + vs2 + ' 的顶点都改成 ' + vs1 + '（合并）。', { row: q, changed: changed });
        } else {
          status[k] = 'no'; rej.push([N[e[0]], N[e[1]], e[2]]);
          S(12, 'vs1=vs2=' + vs1 + '，两个端点已经连通，加上这条边会形成回路，舍去。', { e: k, row: q });
        }
      }
      S(19, '最小生成树构造完成：' + acc.join('、') + '，权值和 ' + total + '。克鲁斯卡尔算法逐步“加边”，时间复杂度 O(e log e)，与边数有关，适合稀疏网。', {});
      var picked = order.filter(function (k) { return status[k] === 'ok'; }).map(function (k) { var e = G.edges[k]; return [N[e[0]], N[e[1]], e[2]]; });
      return { steps: steps, result: { edges: picked, rejected: rej, total: total } };
    }
  };
})();
