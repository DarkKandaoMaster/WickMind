/* traverse：先序 / 中序 / 后序遍历的递归算法（教材算法 5.1）+ 递归工作栈。params {order: pre|in|post, tree} */
(function () {
  var FN = { pre: 'PreOrderTraverse', in: 'InOrderTraverse', post: 'PostOrderTraverse' };
  var SHORT = { pre: 'PreOrder', in: 'InOrder', post: 'PostOrder' };
  var CN = { pre: '先序', in: '中序', post: '后序' };
  // 函数体三行的顺序：V = 访问根，L = 遍历左子树，R = 遍历右子树
  var BODY = { pre: ['V', 'L', 'R'], in: ['L', 'V', 'R'], post: ['L', 'R', 'V'] };

  AV.tracers.traverse = {
    name: '二叉树遍历（递归）',
    legend: { cur: '当前 T', vis: '已访问' },
    title: function (p) { return CN[p.order] + '遍历的递归算法'; },
    inputs: [AV.IN.order, AV.IN.tree],
    panels: function () {
      return [
        { key: 'stack', title: '递归工作栈', kind: 'stack', place: 'side' },
        { key: 'out', title: '访问序列', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) {
      p = p || {};
      return { order: AV.checkChoice(p.order, AV.ORDERS, 'in', '次序'), tree: AV.checkTree(p.tree) };
    },
    lineOf: function (p, what) { return 5 + BODY[p.order].indexOf(what); },
    code: function (p) {
      var f = FN[p.order];
      var text = {
        V: '    cout<<T->data;           // 访问根结点',
        L: '    ' + f + '(T->lchild);   // ' + CN[p.order] + '遍历左子树',
        R: '    ' + f + '(T->rchild);   // ' + CN[p.order] + '遍历右子树'
      };
      return [
        'void ' + f + '(BiTree T)',
        '{// ' + CN[p.order] + '遍历二叉树 T 的递归算法',
        '  if(T)                       // 若二叉树非空',
        '  {'
      ].concat(BODY[p.order].map(function (k) { return text[k]; }), ['  }', '}']);
    },
    run: function (p) {
      var self = this, root = AV.parseTree(p.tree), sh = SHORT[p.order];
      var steps = [], stack = [], out = [], visited = [];
      function S(line, say, cur) {
        steps.push({ line: line, say: say, tree: { roots: [root], current: cur || null, visited: visited.slice(), highlight: [] },
          panels: { stack: stack.slice(), out: out.slice() } });
      }
      S(1, '从根结点开始调用 ' + FN[p.order] + '(T)，T 指向根 ' + root.label + '。每调用一次就在递归工作栈里压一帧。', null);
      function walk(T, where, caller) {
        if (!T) {
          stack.push(sh + '(∧)');
          S(3, where + '为空：if(T) 不成立，这一层什么也不做，直接返回到 ' + caller + '。', null);
          stack.pop();
          return;
        }
        stack.push(sh + '(' + T.label + ')');
        S(3, (caller ? where + '非空：' : '') + '进入 ' + sh + '(' + T.label + ')，T 指向 ' + T.label + '，if(T) 成立。', T.id);
        BODY[p.order].forEach(function (k) {
          if (k === 'V') {
            visited.push(T.id); out.push(T.label);
            S(self.lineOf(p, 'V'), '访问根结点 ' + T.label + '（输出 ' + T.label + '），' + CN[p.order] + '序列现在是：' + out.join(' '), T.id);
          } else if (k === 'L') {
            walk(T.l, T.label + ' 的左子树', sh + '(' + T.label + ')');
          } else {
            walk(T.r, T.label + ' 的右子树', sh + '(' + T.label + ')');
          }
        });
        stack.pop();
        S(9, sh + '(' + T.label + ') 执行完毕，这一帧出栈' + (caller ? '，回到 ' + caller + ' 继续往下执行。' : '。'), T.id);
      }
      walk(root, '', '');
      S(9, '遍历结束，递归工作栈已空。' + CN[p.order] + '序列：' + out.join(' ') + '。每个结点恰好访问一次，时间复杂度 O(n)；递归工作栈最深 ' + (AV.depth(root) + 1) + ' 帧（树深 ' + AV.depth(root) + ' 再加一层空树调用），空间复杂度 O(h)。', null);
      return { steps: steps, result: { seq: out.slice() } };
    }
  };
})();
