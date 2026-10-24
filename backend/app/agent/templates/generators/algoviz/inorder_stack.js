/* inorder_stack：中序遍历的非递归算法（教材算法 5.2），栈 S 的变化。params {tree} */
(function () {
  AV.tracers.inorder_stack = {
    name: '中序遍历（非递归，借助栈）',
    legend: { cur: '当前 p / 刚访问的 q', vis: '已访问', hl: '在栈 S 中' },
    title: function () { return '中序遍历的非递归算法'; },
    inputs: [AV.IN.tree],
    panels: function () {
      return [
        { key: 'stack', title: '栈 S', kind: 'stack', place: 'side' },
        { key: 'vars', title: '指针', kind: 'vars', place: 'side' },
        { key: 'out', title: '访问序列', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) { p = p || {}; return { tree: AV.checkTree(p.tree) }; },
    code: function () {
      return [
        'void InOrderTraverse(BiTree T)',
        '{// 中序遍历二叉树 T 的非递归算法',
        '  InitStack(S); p=T;',
        '  q=new BiTNode;',
        '  while(p||!StackEmpty(S))',
        '  {',
        '    if(p)                   // p 非空',
        '    {',
        '      Push(S,p);            // 根指针进栈',
        '      p=p->lchild;          // 遍历左子树',
        '    }',
        '    else                    // p 为空',
        '    {',
        '      Pop(S,q);             // 退栈',
        '      cout<<q->data;        // 访问根结点',
        '      p=q->rchild;          // 遍历右子树',
        '    }',
        '  }  // while',
        '}'
      ];
    },
    run: function (p) {
      var root = AV.parseTree(p.tree), steps = [], S = [], out = [], visited = [];
      var ptr = root, q = null;
      function name(n) { return n ? n.label : 'NULL'; }
      function snap(line, say, cur) {
        steps.push({ line: line, say: say,
          tree: { roots: [root], current: cur ? cur.id : null, visited: visited.slice(), highlight: S.map(function (n) { return n.id; }) },
          panels: { stack: S.map(function (n) { return n.label; }), out: out.slice(), vars: [['p', name(ptr)], ['q', name(q)]] } });
      }
      snap(3, '初始化空栈 S，p 指向根结点 ' + root.label + '。', ptr);
      while (ptr || S.length) {
        if (ptr) {
          var t = ptr;
          S.push(t); ptr = t.l;
          snap(10, 'p=' + t.label + ' 非空：' + t.label + ' 进栈，p 移到 ' + t.label + ' 的左孩子' + (ptr ? ' ' + ptr.label : '（空）') + '。', ptr || t);
        } else {
          q = S.pop(); visited.push(q.id); out.push(q.label); ptr = q.r;
          snap(15, 'p 为空：退栈得 q=' + q.label + '，访问 ' + q.label + '，p 移到 ' + q.label + ' 的右孩子' + (ptr ? ' ' + ptr.label : '（空）') + '。序列：' + out.join(' '), q);
        }
      }
      snap(5, 'p 为空且栈 S 已空，循环结束。中序序列：' + out.join(' ') + '。每个结点进栈、出栈各一次，时间 O(n)；栈里同时存放的结点不超过树深 ' + AV.depth(root) + '，空间 O(h)。', null);
      return { steps: steps, result: { seq: out.slice() } };
    }
  };
})();
