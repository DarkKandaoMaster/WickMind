/* graph_dfs：深度优先搜索遍历（教材算法 6.3 / 6.6 DFS_AL，非连通时按算法 6.4 换起点）。params {vertices?, edges, directed?, start?} */
(function () {
  var O = { def: AV.G.DEF.g4, weighted: false, directed: 'param', start: true };
  AV.tracers.graph_dfs = {
    name: '深度优先搜索遍历',
    legendItems: [['cur', '当前顶点 v'], ['hl', '递归栈里的顶点'], ['vis', '已访问'], ['ecur', '正在检查的边'], ['etree', '深度优先生成树的边']],
    title: function () { return '深度优先搜索遍历'; },
    inputs: AV.G.inputs(O),
    keepOnEdit: ['pos'],
    panels: function () {
      return [
        { key: 'stack', title: '递归工作栈', kind: 'stack', place: 'side' },
        { key: 'adj', title: '邻接表', kind: 'table', place: 'bottom' },
        { key: 'out', title: '访问序列', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) { return AV.G.normalize(p, O); },
    code: function () {
      return [
        'bool visited[MVNum];               // 访问标志数组，初值为 false',
        'void DFS_AL(ALGraph G,int v)',
        '{// 图 G 为邻接表类型，从第 v 个顶点出发深度优先搜索遍历图 G',
        '  cout<<v;visited[v]=true;         // 访问第 v 个顶点',
        '  p=G.vertices[v].firstarc;        // p 指向 v 的边链表的第一个边结点',
        '  while(p!=NULL)                   // 边结点非空',
        '  {',
        '    w=p->adjvex;                   // w 是 v 的邻接点',
        '    if(!visited[w]) DFS_AL(G,w);   // 如果 w 未访问，则递归调用 DFS_AL',
        '    p=p->nextarc;                  // p 指向下一个边结点',
        '  }',
        '}',
        'void DFSTraverse(Graph G)',
        '{// 对非连通图 G 做深度优先搜索遍历（算法 6.4）',
        '  for(v=0;v<G.vexnum;++v) visited[v]=false;',
        '  for(v=0;v<G.vexnum;++v)',
        '    if(!visited[v]) DFS(G,v);      // 对尚未访问的顶点调用 DFS',
        '}'
      ];
    },
    run: function (p) {
      var G = AV.G.build(p, p.directed), N = G.names, steps = [], visited = [], out = [], stack = [], tree = [], treeE = {};
      function S(line, say, o) {
        o = o || {};
        var node = {}, edge = {};
        visited.forEach(function (v, i) { if (v) node[i] = 'vis'; });
        stack.forEach(function (v) { node[v] = 'hl'; });
        if (o.cur != null) node[o.cur] = 'cur';
        for (var k in treeE) edge[k] = 'tree';
        if (o.edge != null) edge[o.edge] = 'cur';
        steps.push({ line: line, say: say, main: { type: 'graph', g: G, node: node, edge: edge, notes: {} },
          panels: { stack: stack.map(function (v) { return 'DFS(' + N[v] + ')'; }), adj: AV.G.adjTable(G, o.row), out: out.slice() } });
      }
      function dfs(v, from) {
        stack.push(v);
        visited[v] = true; out.push(N[v]);
        S(4, (from == null ? '调用 DFS(' + N[v] + ')：' : '') + '访问 ' + N[v] + '，visited[' + N[v] + ']=true。访问序列：' + out.join(' ') + '。', { cur: v, row: v });
        G.adj[v].forEach(function (a) {
          var w = a.v;
          if (!visited[w]) {
            S(9, N[v] + ' 的邻接点 ' + N[w] + ' 还没访问，沿边 ' + AV.G.ename(G, a.k) + ' 走过去，递归调用 DFS(' + N[w] + ')。', { cur: v, edge: a.k, row: v });
            treeE[a.k] = 1; tree.push([N[v], N[w]]);
            dfs(w, v);
            S(10, '从 DFS(' + N[w] + ') 返回到 ' + N[v] + '，p 指向下一个边结点，继续看 ' + N[v] + ' 的下一个邻接点。', { cur: v, row: v });
          } else {
            S(9, N[v] + ' 的邻接点 ' + N[w] + ' 已经访问过，跳过。', { cur: v, edge: a.k, row: v });
          }
        });
        stack.pop();
        S(12, N[v] + ' 的邻接点都检查完了，DFS(' + N[v] + ') 结束' + (stack.length ? '，回溯到 ' + N[stack[stack.length - 1]] + '。' : '。'), { cur: stack.length ? stack[stack.length - 1] : null, row: v });
      }
      for (var i = 0; i < G.n; i++) visited.push(false);
      var s0 = G.idx[p.start];
      S(15, (G.directed ? '有' : '无') + '向图，' + G.n + ' 个顶点、' + G.edges.length + ' 条边；visited[] 全部置 false。从 ' + p.start + ' 出发做深度优先搜索：先访问，再依次沿未访问的邻接点往深处走，走不动就回溯。邻接点按编号从小到大检查。', {});
      dfs(s0, null);
      for (var v = 0; v < G.n; v++) {
        if (!visited[v]) {
          S(17, '从 ' + p.start + ' 出发能到达的顶点都访问完了，但 ' + N[v] + ' 还没访问（图不连通' + (G.directed ? ' / 从起点到不了' : '') + '）。按算法 6.4，从 ' + N[v] + ' 再调用一次 DFS。', { cur: v });
          dfs(v, null);
        }
      }
      S(18, '遍历结束，访问序列：' + out.join(' → ') + '。实线加粗的 ' + tree.length + ' 条边构成深度优先生成' + (tree.length === G.n - 1 ? '树' : '森林') + '。用邻接表存储时，时间复杂度 O(n+e)。', {});
      return { steps: steps, result: { order: out.slice(), tree: tree } };
    }
  };
})();
