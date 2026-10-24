/* prim：普里姆算法构造最小生成树（教材算法 6.8，辅助数组 closedge）。params {vertices?, edges[[u,v,w]], start?}（连通无向网） */
(function () {
  var O = { def: AV.G.DEF.g5, weighted: true, directed: false, start: true };
  var INF = Infinity;
  AV.tracers.prim = {
    name: '普里姆算法',
    legendItems: [['done', 'U 中的顶点'], ['cur', '刚并入 U 的顶点'], ['etree', '已选的边（TE）'], ['ecur', '这次选中的最小边'], ['ehl', 'closedge 记着的候选边']],
    title: function () { return '普里姆算法构造最小生成树'; },
    inputs: AV.G.inputs(O),
    keepOnEdit: ['pos'],
    panels: function () {
      return [
        { key: 'vars', title: '集合与结果', kind: 'kv', place: 'bottom' },
        { key: 'ce', title: '辅助数组 closedge（U 到 V−U 的最小边）', kind: 'table', place: 'bottom' }
      ];
    },
    normalize: function (p) {
      var np = AV.G.normalize(p, O);
      if (!AV.G.connected(AV.G.build(np, false))) throw new Error('这个网不连通，求不出最小生成树');
      return np;
    },
    code: function () {
      return [
        'void MiniSpanTree_Prim(AMGraph G,VerTexType u)',
        '{// 无向网 G 以邻接矩阵形式存储，从顶点 u 出发构造 G 的最小生成树，输出树的各条边',
        '  k=LocateVex(G,u);               // k 为顶点 u 的下标',
        '  for(j=0;j<G.vexnum;++j)         // 对 V-U 的每一个顶点初始化 closedge[j]',
        '    if(j!=k) closedge[j]={u,G.arcs[k][j]};  // {adjvex, lowcost}',
        '  closedge[k].lowcost=0;          // 初始，U={u}',
        '  for(i=1;i<G.vexnum;++i)',
        '  {// 选择其余 n-1 个顶点，生成 n-1 条边',
        '    k=Min(closedge);              // 求出 T 的下一个结点：第 k 个顶点',
        '    u0=closedge[k].adjvex;        // u0 为最小边的一个顶点，u0∈U',
        '    v0=G.vexs[k];                 // v0 为最小边的另一个顶点，v0∈V-U',
        '    cout<<u0<<v0;                 // 输出当前的最小边 (u0, v0)',
        '    closedge[k].lowcost=0;        // 第 k 个顶点并入 U 集',
        '    for(j=0;j<G.vexnum;++j)',
        '      if(G.arcs[k][j]<closedge[j].lowcost)  // 新顶点并入 U 后重新选择最小边',
        '        closedge[j]={G.vexs[k],G.arcs[k][j]};',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var G = AV.G.build(p, false), N = G.names, n = G.n, steps = [], cost = [], eid = {}, i, j;
      for (i = 0; i < n; i++) { cost.push([]); for (j = 0; j < n; j++) cost[i].push(INF); }
      G.edges.forEach(function (e, k) { cost[e[0]][e[1]] = cost[e[1]][e[0]] = e[2]; eid[e[0] + ',' + e[1]] = eid[e[1] + ',' + e[0]] = k; });
      var k = G.idx[p.start], adjvex = [], low = [], inU = [], TE = [], teK = {}, total = 0, picked = [];
      for (j = 0; j < n; j++) { adjvex.push(k); low.push(cost[k][j]); inU.push(false); }
      low[k] = 0; inU[k] = true;
      function table(hlCol, changed) {
        var a = ['adjvex'], l = ['lowcost'], hc = [];
        for (var q = 0; q < n; q++) {
          a.push(low[q] === 0 ? '' : N[adjvex[q]]);
          l.push(low[q] === INF ? '∞' : String(low[q]));
        }
        if (hlCol != null) hc.push([0, hlCol + 1], [1, hlCol + 1]);
        (changed || []).forEach(function (q) { hc.push([0, q + 1], [1, q + 1]); });
        return { head: ['closedge'].concat(N.map(function (x, q) { return q + '（' + x + '）'; })), rows: [a, l], hlCells: hc };
      }
      function S(line, say, o) {
        o = o || {};
        var node = {}, edge = {};
        for (var q = 0; q < n; q++) {
          if (inU[q]) node[q] = 'done';
          else if (low[q] !== INF && eid[adjvex[q] + ',' + q] != null) edge[eid[adjvex[q] + ',' + q]] = 'hl';
        }
        for (var t in teK) edge[t] = 'tree';
        if (o.cur != null) node[o.cur] = 'cur';
        if (o.edge != null) edge[o.edge] = 'cur';
        var U = [], VU = [];
        for (q = 0; q < n; q++) (inU[q] ? U : VU).push(N[q]);
        steps.push({ line: line, say: say, main: { type: 'graph', g: G, node: node, edge: edge, notes: {} },
          panels: { vars: [['U', '{' + U.join(', ') + '}'], ['V−U', '{' + VU.join(', ') + '}'], ['TE', TE.length ? TE.join(' ') : '{}'], ['权值和', total]], ce: table(o.col, o.changed) } });
      }
      S(6, '从 ' + p.start + ' 出发：U={' + p.start + '}。closedge[j] 初始化为 ' + p.start + ' 到各顶点的边（没有边记 ∞），closedge[' + k + '].lowcost=0 表示 ' + p.start + ' 已在 U 中。', { cur: k });
      for (i = 1; i < n; i++) {
        var best = null;
        for (j = 0; j < n; j++) if (low[j] !== 0 && low[j] !== INF && (best === null || low[j] < low[best])) best = j;
        k = best;
        var u0 = adjvex[k], w = low[k], ek = eid[u0 + ',' + k];
        S(9, '第 ' + i + ' 次：在 closedge 里找 lowcost 最小（且不为 0）的顶点：k=' + k + '（' + N[k] + '），lowcost=' + w + '，对应的边是 (' + N[u0] + ',' + N[k] + ')。', { col: k, edge: ek });
        low[k] = 0; inU[k] = true; TE.push('(' + N[u0] + ',' + N[k] + ')'); picked.push([N[u0], N[k], w]); teK[ek] = 1; total += w;
        S(13, '输出最小边 (' + N[u0] + ',' + N[k] + ')，权 ' + w + '，并入 TE；' + N[k] + ' 并入 U（closedge[' + k + '].lowcost=0）。', { cur: k, col: k });
        var changed = [];
        for (j = 0; j < n; j++) if (cost[k][j] < low[j]) { adjvex[j] = k; low[j] = cost[k][j]; changed.push(j); }
        if (i < n - 1) {
          S(16, changed.length ? N[k] + ' 并入后，经过 ' + N[k] + ' 到 ' + changed.map(function (q) { return N[q] + ' 的边（权 ' + low[q] + '）'; }).join('、') + ' 比原来记的更短，更新 closedge。'
            : N[k] + ' 并入后，没有比 closedge 里记着的更短的边，不用更新。', { cur: k, changed: changed });
        }
      }
      S(18, 'U=V，最小生成树构造完成：' + TE.join('、') + '，共 ' + (n - 1) + ' 条边，权值和 ' + total + '。普里姆算法逐步“加点”，时间复杂度 O(n²)，与边数无关，适合稠密网。', {});
      return { steps: steps, result: { edges: picked, total: total } };
    }
  };
})();
