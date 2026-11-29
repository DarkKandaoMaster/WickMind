/* graph_bfs：广度优先搜索遍历（教材算法 6.7，辅助队列；非连通时换起点）。params {vertices?, edges, directed?, start?} */
(function () {
  var O = { def: AV.G.DEF.g4, weighted: false, directed: 'param', start: true };
  AV.tracers.graph_bfs = {
    name: '广度优先搜索遍历',
    legendItems: [['cur', '出队的顶点 u'], ['hl', '在队列里'], ['vis', '已访问'], ['ecur', '正在检查的边'], ['etree', '广度优先生成树的边']],
    kidLegend: [['cur', '正在看的点'], ['hl', '等着向外找'], ['vis', '已经找过'], ['ecur', '正在看的连线'], ['etree', '找到新点的连线']],
    title: function () { return '广度优先搜索遍历'; },
    inputs: AV.G.inputs(O),
    keepOnEdit: ['pos'],
    panels: function () {
      return [
        { key: 'queue', title: '队列 Q', kind: 'queue', place: 'side' },
        { key: 'adj', title: '邻接表', kind: 'table', place: 'bottom' },
        { key: 'out', title: '访问序列', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) { return AV.G.normalize(p, O); },
    code: function () {
      return [
        'void BFS(Graph G,int v)',
        '{// 按广度优先非递归遍历连通图 G',
        '  cout<<v;visited[v]=true;         // 访问第 v 个顶点',
        '  InitQueue(Q);                    // 辅助队列 Q 初始化，置空',
        '  EnQueue(Q,v);                    // v 进队',
        '  while(!QueueEmpty(Q))            // 队列非空',
        '  {',
        '    DeQueue(Q,u);                  // 队头元素出队并置为 u',
        '    for(w=FirstAdjVex(G,u);w>=0;w=NextAdjVex(G,u,w))',
        '      if(!visited[w])              // w 为 u 的尚未访问的邻接顶点',
        '      {',
        '        cout<<w;visited[w]=true;   // 访问 w',
        '        EnQueue(Q,w);              // w 进队',
        '      }                            // if',
        '  }                                // while',
        '}'
      ];
    },
    run: function (p) {
      var G = AV.G.build(p, p.directed), N = G.names, steps = [], visited = [], out = [], q = [], tree = [], treeE = {};
      function S(line, say, kidSay, o) {
        o = o || {};
        var node = {}, edge = {};
        visited.forEach(function (v, i) { if (v) node[i] = 'vis'; });
        q.forEach(function (v) { node[v] = 'hl'; });
        if (o.cur != null) node[o.cur] = 'cur';
        for (var k in treeE) edge[k] = 'tree';
        if (o.edge != null) edge[o.edge] = 'cur';
        steps.push({ line: line, say: say, kidSay: kidSay, main: { type: 'graph', g: G, node: node, edge: edge, notes: {} },
          panels: { queue: q.map(function (v) { return N[v]; }), adj: AV.G.adjTable(G, o.row), out: out.slice() } });
      }
      function bfs(v) {
        visited[v] = true; out.push(N[v]);
        S(3, '访问 ' + N[v] + '，visited[' + N[v] + ']=true。', '先给 ' + N[v] + ' 做个记号。', { cur: v });
        q.push(v);
        S(5, N[v] + ' 进队。', '等会儿就从这里往外找。', { cur: v });
        while (q.length) {
          var u = q.shift();
          S(8, '队头 ' + N[u] + ' 出队，u=' + N[u] + '，依次检查它的邻接点' + (G.adj[u].length ? '：' + G.adj[u].map(function (a) { return N[a.v]; }).join('、') + '。' : '（没有）。'),
            '轮到 ' + N[u] + ' 了，看看它连着哪些点。', { cur: u, row: u });
          G.adj[u].forEach(function (a) {
            var w = a.v;
            if (!visited[w]) {
              visited[w] = true; out.push(N[w]); q.push(w); treeE[a.k] = 1; tree.push([N[u], N[w]]);
              S(13, N[w] + ' 还没访问：访问它（visited[' + N[w] + ']=true）并进队。访问序列：' + out.join(' ') + '。',
                '找到了 ' + N[w] + '，给它做个记号。', { cur: u, edge: a.k, row: u });
            } else {
              S(10, N[w] + ' 已经访问过，跳过。', N[w] + ' 已经找过了，接着找。', { cur: u, edge: a.k, row: u });
            }
          });
        }
      }
      for (var i = 0; i < G.n; i++) visited.push(false);
      S(1, (G.directed ? '有' : '无') + '向图，' + G.n + ' 个顶点、' + G.edges.length + ' 条边。从 ' + p.start + ' 出发做广度优先搜索：先访问起点，再依次访问它所有未访问的邻接点，“先被访问的顶点的邻接点”先被访问——用队列来保证这个次序。',
        '从 ' + p.start + ' 出发，先找一步就能到的点，再一层一层往外找。');
      bfs(G.idx[p.start]);
      for (var v = 0; v < G.n; v++) {
        if (!visited[v]) {
          S(1, '队列空了，但 ' + N[v] + ' 还没访问（从 ' + p.start + ' 到不了它）。像算法 6.4 那样，从 ' + N[v] + ' 再调用一次 BFS。',
            '这样走不到 ' + N[v] + '。换到 ' + N[v] + '，再向外找。', { cur: v });
          bfs(v);
        }
      }
      S(16, '队列空，遍历结束。访问序列：' + out.join(' → ') + '。实线加粗的 ' + tree.length + ' 条边构成广度优先生成' + (tree.length === G.n - 1 ? '树' : '森林') + '。每个顶点只进一次队列，邻接表存储时时间复杂度 O(n+e)。',
        '所有点都找过了。找到的顺序是：' + out.join('、') + '。');
      return { steps: steps, result: { order: out.slice(), tree: tree } };
    }
  };
})();
