/* level_order：层次遍历（借助队列）。params {tree} */
(function () {
  AV.tracers.level_order = {
    name: '层次遍历（借助队列）',
    legend: { cur: '刚出队的结点', vis: '已访问', hl: '在队列 Q 中' },
    title: function () { return '二叉树的层次遍历'; },
    inputs: [AV.IN.tree],
    panels: function () {
      return [
        { key: 'queue', title: '队列 Q', kind: 'queue', place: 'bottom' },
        { key: 'out', title: '访问序列', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) { p = p || {}; return { tree: AV.checkTree(p.tree) }; },
    code: function () {
      return [
        'void LevelOrder(BiTree T)',
        '{// 层次遍历：自上而下、每层自左至右',
        '  InitQueue(Q);',
        '  if(T) EnQueue(Q,T);               // 根结点入队',
        '  while(!QueueEmpty(Q))',
        '  {',
        '    DeQueue(Q,p);                   // 队头结点出队',
        '    cout<<p->data;                  // 访问 p',
        '    if(p->lchild) EnQueue(Q,p->lchild);  // 左孩子入队',
        '    if(p->rchild) EnQueue(Q,p->rchild);  // 右孩子入队',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var root = AV.parseTree(p.tree), steps = [], Q = [], out = [], visited = [];
      function snap(line, say, cur, hl) {
        steps.push({ line: line, say: say,
          tree: { roots: [root], current: cur ? cur.id : null, visited: visited.slice(), highlight: (hl || []).concat(Q.map(function (n) { return n.id; })) },
          panels: { queue: Q.map(function (n) { return n.label; }), out: out.slice() } });
      }
      snap(3, '初始化空队列 Q。层次遍历按“先进先出”处理：先入队的结点先访问。', null);
      Q.push(root);
      snap(4, '根结点 ' + root.label + ' 入队。', root);
      while (Q.length) {
        var n = Q.shift();
        visited.push(n.id); out.push(n.label);
        snap(8, '队头 ' + n.label + ' 出队并访问。序列：' + out.join(' '), n);
        var kids = [n.l, n.r].filter(Boolean);
        kids.forEach(function (k) { Q.push(k); });
        if (kids.length) {
          snap(kids.length === 2 || n.l ? 9 : 10, n.label + ' 的' + (kids.length === 2 ? '左右孩子 ' + n.l.label + '、' + n.r.label + ' 依次' : (n.l ? '左孩子 ' + n.l.label : '右孩子 ' + n.r.label)) + '入队，排在队尾。', n);
        } else {
          snap(9, n.label + ' 是叶子，没有孩子入队。', n);
        }
      }
      snap(5, '队列空了，遍历结束。层序序列：' + out.join(' ') + '。每个结点入队、出队各一次，时间 O(n)。', null);
      return { steps: steps, result: { seq: out.slice() } };
    }
  };
})();
