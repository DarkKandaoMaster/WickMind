/* dijkstra：迪杰斯特拉算法求单源最短路径（教材算法 6.10，S / D / Path）。params {vertices?, edges[[u,v,w]], directed?（默认有向）, start?} */
(function () {
  var O = { def: AV.G.DEF.g6, weighted: true, directed: 'param', start: true };
  var INF = Infinity;
  AV.tracers.dijkstra = {
    name: '迪杰斯特拉算法',
    legendItems: [['done', '已在 S 中'], ['cur', '这次加入 S 的顶点 v'], ['etree', '已确定的最短路径'], ['ehl', '候选路径（Path 记的前驱）'], ['ecur', '这一步更新 D 用到的边']],
    kidLegend: [['done', '已找到最短路线'], ['cur', '正在看的地点'], ['etree', '已确定的最短路线'], ['ehl', '还在比较的路线'], ['ecur', '刚找到的近路']],
    title: function () { return '迪杰斯特拉算法求最短路径'; },
    inputs: AV.G.inputs(O),
    keepOnEdit: ['pos'],
    panels: function () {
      return [
        { key: 'tb', title: '辅助数组（Path 存前驱顶点的下标，−1 表示没有）', kind: 'table', place: 'bottom' },
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }
      ];
    },
    normalize: function (p) { return AV.G.normalize(p, O); },
    code: function () {
      return [
        'void ShortestPath_DIJ(AMGraph G,int v0)',
        '{// 用 Dijkstra 算法求有向网 G 的 v0 顶点到其余顶点的最短路径',
        '  n=G.vexnum;                     // n 为 G 中顶点的个数',
        '  for(v=0;v<n;++v)                // n 个顶点依次初始化',
        '  {',
        '    S[v]=false;                   // S 初始为空集',
        '    D[v]=G.arcs[v0][v];           // 最短路径长度初始化为弧上的权值',
        '    if(D[v]<MaxInt) Path[v]=v0;   // v0 和 v 之间有弧，v 的前驱置为 v0',
        '    else Path[v]=-1;              // v0 和 v 之间无弧，v 的前驱置为 -1',
        '  }',
        '  S[v0]=true;                     // 将 v0 加入 S',
        '  D[v0]=0;                        // 源点到源点的距离为 0',
        '  /*--- 初始化结束，主循环每次求得 v0 到某个顶点 v 的最短路径，将 v 加到 S ---*/',
        '  for(i=1;i<n;++i)                // 对其余 n-1 个顶点，依次进行计算',
        '  {',
        '    min=MaxInt;',
        '    for(w=0;w<n;++w)',
        '      if(!S[w]&&D[w]<min)',
        '        {v=w;min=D[w];}           // 选择一条当前的最短路径，终点为 v',
        '    S[v]=true;                    // 将 v 加入 S',
        '    for(w=0;w<n;++w)              // 更新从 v0 出发到集合 V-S 上所有顶点的最短路径长度',
        '      if(!S[w]&&(D[v]+G.arcs[v][w]<D[w]))',
        '      {',
        '        D[w]=D[v]+G.arcs[v][w];   // 更新 D[w]',
        '        Path[w]=v;                // 更改 w 的前驱为 v',
        '      }',
        '  }',
        '}'
      ];
    },
    run: function (p, kid) {
      var G = AV.G.build(p, p.directed), N = G.names, n = G.n, steps = [], arcs = [], eid = {}, i, w;
      for (i = 0; i < n; i++) { arcs.push([]); for (w = 0; w < n; w++) arcs[i].push(INF); }
      G.edges.forEach(function (e, k) {
        arcs[e[0]][e[1]] = e[2]; eid[e[0] + ',' + e[1]] = k;
        if (!G.directed) { arcs[e[1]][e[0]] = e[2]; eid[e[1] + ',' + e[0]] = k; }
      });
      var v0 = G.idx[p.start], S = [], D = [], Path = [], order = [N[v0]], vi = '', vv = '';
      for (i = 0; i < n; i++) { S.push(false); D.push(arcs[v0][i]); Path.push(arcs[v0][i] < INF ? v0 : -1); }
      S[v0] = true; D[v0] = 0; Path[v0] = -1;
      function fmt(d) { return d === INF ? '∞' : String(d); }
      function S_(line, say, kidSay, o) {
        o = o || {};
        var node = {}, edge = {}, notes = {}, hc = [];
        for (var q = 0; q < n; q++) {
          notes[q] = kid ? (q === v0 ? '起点' : D[q] === INF ? '还没找到路' : '距离 ' + D[q])
            : q === v0 ? '源点' : 'D=' + fmt(D[q]);
          if (S[q]) node[q] = 'done';
          if (Path[q] >= 0 && eid[Path[q] + ',' + q] != null) edge[eid[Path[q] + ',' + q]] = S[q] ? 'tree' : 'hl';
        }
        if (o.cur != null) node[o.cur] = 'cur';
        (o.edges || []).forEach(function (k) { edge[k] = 'cur'; });
        (o.cols || []).forEach(function (c) { hc.push([1, c + 1], [2, c + 1]); });
        if (o.cur != null) hc.push([0, o.cur + 1]);
        steps.push({ line: line, say: say, kidSay: kidSay, main: { type: 'graph', g: G, node: node, edge: edge, notes: notes },
          panels: {
            tb: { head: ['v'].concat(N.map(function (x, q) { return q + '（' + x + '）'; })),
              rows: [['S'].concat(S.map(function (x) { return x ? 'true' : 'false'; })), ['D'].concat(D.map(fmt)), ['Path'].concat(Path.map(String))], hlCells: hc },
            vars: [['源点 v0', N[v0]], ['i', vi], ['v', vv], ['S 集合', '{' + order.join(', ') + '}']]
          } });
      }
      function pathOf(t) { var ch = [], c = t; while (c !== -1) { ch.push(N[c]); c = Path[c]; } return '(' + ch.reverse().join(', ') + ')'; }
      S_(12, '初始化：S={' + N[v0] + '}；D[v] = ' + N[v0] + ' 到 v 的弧上的权值（没有弧记 ∞），有弧的 Path[v]=' + v0 + '，其余为 −1；D[' + v0 + ']=0。',
        '从 ' + N[v0] + ' 出发，先看看沿着一条路能走到哪些地方。');
      for (i = 1; i < n; i++) {
        vi = i;
        var v = -1, min = INF;
        for (w = 0; w < n; w++) if (!S[w] && D[w] < min) { v = w; min = D[w]; }
        if (v < 0) {
          vv = '';
          S_(19, '剩下的顶点 D 都是 ∞：从 ' + N[v0] + ' 到不了它们，后面不会再有新的最短路径，结束。',
            '从 ' + N[v0] + ' 出发，剩下的地点都到不了。');
          break;
        }
        vv = N[v];
        S_(19, '第 ' + i + ' 次：在 V−S 中选 D 最小的顶点 v=' + N[v] + '（D=' + D[v] + '），' + N[v0] + ' 到 ' + N[v] + ' 的最短路径确定为 ' + pathOf(v) + '，长度 ' + D[v] + '。',
          '剩下的地点里，' + N[v] + ' 最近。到这里的最短距离是 ' + D[v] + '。',
          { cur: v, cols: [v], edges: Path[v] >= 0 && eid[Path[v] + ',' + v] != null ? [eid[Path[v] + ',' + v]] : [] });
        S[v] = true; order.push(N[v]);
        var changed = [], used = [];
        for (w = 0; w < n; w++) {
          if (!S[w] && D[v] + arcs[v][w] < D[w]) {
            changed.push(N[w] + '：' + fmt(D[w]) + ' → ' + (D[v] + arcs[v][w]));
            D[w] = D[v] + arcs[v][w]; Path[w] = v; used.push(eid[v + ',' + w]);
          }
        }
        var cols = []; for (w = 0; w < n; w++) if (Path[w] === v && !S[w] && used.indexOf(eid[v + ',' + w]) >= 0) cols.push(w);
        S_(changed.length ? 25 : 21, N[v] + ' 加入 S。' + (changed.length ? '以 ' + N[v] + ' 为中转，更新 ' + changed.join('；') + '（Path 改为 ' + G.idx[N[v]] + '）。' : '经过 ' + N[v] + ' 中转都不会更短，D 不变。'),
          '试试经过 ' + N[v] + '。' + (changed.length ? '找到近路了！看看图上哪些距离变短了。' : '这样走并不会更近。'),
          { cur: v, cols: cols, edges: used });
      }
      vi = vv = '';
      var lines = [];
      for (w = 0; w < n; w++) if (w !== v0) lines.push(N[w] + '：' + (D[w] === INF ? '∞（不可达）' : D[w] + ' ' + pathOf(w)));
      S_(28, '求解结束。' + lines.join('；') + '。主循环 n−1 次、每次 O(n)，时间复杂度 O(n²)。',
        '找完了！蓝色的线标出了从起点出发的最短路线。');
      return { steps: steps, result: { D: D.map(function (d) { return d === INF ? null : d; }), path: Path.slice(), order: order } };
    }
  };
})();
