/* topo_sort：拓扑排序（教材算法 6.12，入度数组 + 栈，邻接表存储）。params {vertices?, edges[[u,v]]}（有向图，可以有环——演示会报“有回路”） */
(function () {
  var O = { def: AV.G.DEF.aov, weighted: false, directed: true, start: false };
  AV.tracers.topo_sort = {
    name: '拓扑排序',
    legendItems: [['cur', '刚出栈输出的顶点'], ['hl', '在栈里（入度已为 0）'], ['done', '已输出'], ['ecur', '正在删除的弧'], ['edim', '已删除的弧']],
    title: function () { return '拓扑排序'; },
    inputs: AV.G.inputs(O),
    keepOnEdit: ['pos'],
    panels: function () {
      return [
        { key: 'stack', title: '栈 S', kind: 'stack', place: 'side' },
        { key: 'deg', title: '入度数组 indegree', kind: 'table', place: 'bottom' },
        { key: 'out', title: '拓扑序列 topo', kind: 'seq', place: 'bottom' },
        { key: 'adj', title: '邻接表', kind: 'table', place: 'bottom' }
      ];
    },
    normalize: function (p) { return AV.G.normalize(p, O); },
    code: function () {
      return [
        'Status TopologicalSort(ALGraph G,int topo[])',
        '{// 有向图 G 采用邻接表存储结构',
        ' // 若 G 无回路，则生成 G 的一个拓扑序列 topo[] 并返回 OK，否则 ERROR',
        '  FindInDegree(G,indegree);       // 求出各顶点的入度存入数组 indegree 中',
        '  InitStack(S);                   // 栈 S 初始化为空',
        '  for(i=0;i<G.vexnum;++i)',
        '    if(!indegree[i]) Push(S,i);   // 入度为 0 者进栈',
        '  m=0;                            // 对输出顶点计数，初始为 0',
        '  while(!StackEmpty(S))           // 栈 S 非空',
        '  {',
        '    Pop(S,i);                     // 将栈顶顶点 vi 出栈',
        '    topo[m]=i;                    // 将 vi 保存在拓扑序列数组 topo 中',
        '    ++m;                          // 对输出顶点计数',
        '    p=G.vertices[i].firstarc;     // p 指向 vi 的第一个邻接点',
        '    while(p!=NULL)',
        '    {',
        '      k=p->adjvex;                // vk 为 vi 的邻接点',
        '      --indegree[k];              // vi 的每个邻接点的入度减 1',
        '      if(indegree[k]==0) Push(S,k);  // 若入度减为 0，则入栈',
        '      p=p->nextarc;               // p 指向顶点 vi 下一个邻接结点',
        '    }',
        '  }',
        '  if(m<G.vexnum) return ERROR;    // 该有向图有回路',
        '  else return OK;',
        '}'
      ];
    },
    run: function (p) {
      var G = AV.G.build(p, true), N = G.names, n = G.n, steps = [], indeg = [], stack = [], out = [], outIdx = {}, gone = {}, i;
      for (i = 0; i < n; i++) indeg.push(0);
      G.edges.forEach(function (e) { indeg[e[1]]++; });
      function S(line, say, o) {
        o = o || {};
        var node = {}, edge = {};
        for (var t in outIdx) node[t] = 'done';
        stack.forEach(function (v) { node[v] = 'hl'; });
        if (o.cur != null) node[o.cur] = 'cur';
        for (var k in gone) edge[k] = 'dim';
        if (o.edge != null) edge[o.edge] = 'cur';
        var hc = (o.cols || []).map(function (c) { return [0, c + 1]; });
        steps.push({ line: line, say: say, main: { type: 'graph', g: G, node: node, edge: edge, notes: {} },
          panels: {
            stack: stack.map(function (v) { return N[v]; }),
            deg: { head: [''].concat(N), rows: [['indegree'].concat(indeg.map(String))], hlCells: hc },
            out: out.slice(),
            adj: AV.G.adjTable(G, o.row)
          } });
      }
      S(4, '有向图 ' + n + ' 个顶点、' + G.edges.length + ' 条弧。先求出每个顶点的入度：' + N.map(function (x, q) { return x + '=' + indeg[q]; }).join('，') + '。入度为 0 = 没有前驱。', { cols: N.map(function (_, q) { return q; }) });
      var zeros = [];
      for (i = 0; i < n; i++) if (!indeg[i]) { stack.push(i); zeros.push(N[i]); }
      S(7, zeros.length ? '按编号依次检查，入度为 0 的 ' + zeros.join('、') + ' 进栈（栈顶是 ' + zeros[zeros.length - 1] + '）。' : '没有入度为 0 的顶点——图里有回路，一个顶点也输出不了。', {});
      while (stack.length) {
        var v = stack.pop();
        out.push(N[v]); outIdx[v] = 1;
        S(12, '栈顶 ' + N[v] + ' 出栈，输出到拓扑序列：' + out.join(' ') + '。接着“删除”它发出的弧：' + (G.adj[v].length ? '把邻接点的入度各减 1。' : N[v] + ' 没有出弧。'), { cur: v, row: v });
        G.adj[v].forEach(function (a) {
          var k = a.v;
          indeg[k]--; gone[a.k] = 1;
          var pushed = indeg[k] === 0;
          if (pushed) stack.push(k);
          S(19, '弧 <' + N[v] + ',' + N[k] + '>：indegree[' + N[k] + '] 减 1 变成 ' + indeg[k] + (pushed ? '，减到 0 了，' + N[k] + ' 进栈。' : '。'), { cur: v, edge: a.k, cols: [k], row: v });
        });
      }
      var cycle = out.length < n;
      if (cycle) {
        var rest = N.filter(function (_, q) { return !outIdx[q]; });
        S(23, '栈空了，但只输出了 ' + out.length + ' 个顶点（m=' + out.length + ' < ' + n + '），剩下的 ' + rest.join('、') + ' 入度始终不为 0——它们在有向环上，返回 ERROR：这个有向图有回路，不是 AOV-网。', {});
      } else {
        S(24, '栈空，m=' + n + '，全部顶点都输出了，返回 OK。拓扑序列：' + out.join(' → ') + '。拓扑序列不唯一（栈里同时有多个顶点时，先出哪个都行）；每个顶点进出栈一次、每条弧减一次入度，时间复杂度 O(n+e)。', {});
      }
      return { steps: steps, result: { order: out.slice(), cycle: cycle } };
    }
  };
})();
