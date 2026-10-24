/* build_preorder：按先序次序建立二叉链表（教材算法 5.3），逐字符读入、逐结点出现。params {tree} */
(function () {
  AV.tracers.build_preorder = {
    name: '按先序次序建立二叉链表',
    legend: { cur: '刚生成的结点', vis: '已建立' },
    title: function () { return '先序建立二叉链表'; },
    inputs: [AV.IN.tree],
    panels: function () {
      return [
        { key: 'read', title: '输入序列（cin>>ch）', kind: 'read', place: 'bottom' },
        { key: 'stack', title: '递归工作栈', kind: 'stack', place: 'side' }
      ];
    },
    normalize: function (p) { p = p || {}; return { tree: AV.checkTree(p.tree) }; },
    code: function () {
      return [
        'void CreateBiTree(BiTree &T)',
        '{// 按先序次序输入结点的值（单字符），建二叉链表',
        '  cin>>ch;',
        '  if(ch==\'#\') T=NULL;          // 递归结束，建空树',
        '  else                          // 递归创建二叉树',
        '  {',
        '    T=new BiTNode;              // 生成根结点',
        '    T->data=ch;                 // 根结点数据域置为 ch',
        '    CreateBiTree(T->lchild);    // 递归创建左子树',
        '    CreateBiTree(T->rchild);    // 递归创建右子树',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var chars = p.tree.replace(/\s+/g, '').split('');
      var steps = [], stack = [], pos = 0, seq = 0, zseq = 0, holder = { root: null }, created = [];
      function snap(line, say, cur) {
        steps.push({ line: line, say: say,
          tree: { roots: holder.root ? [AV.clone(holder.root)] : [], current: cur || null, visited: created.slice(), highlight: [] },
          panels: { read: { items: chars, pos: pos - 1 }, stack: stack.slice() } });
      }
      snap(1, '调用 CreateBiTree(T) 建整棵树。输入串 ' + chars.join('') + ' 是先序序列，# 表示空树。', null);
      // attach(node)：把新结点（或空标记）挂到双亲的对应位置
      function build(attach, where, frame) {
        stack.push(frame);
        var ch = chars[pos++];
        if (ch === '#') {
          var z = { id: 'z' + (zseq++), label: '∧', nul: true, l: null, r: null };
          attach(z);
          snap(4, '读入 #：' + where + '是空树，T=NULL（图中 ∧），这一层返回。', null);
          stack.pop();
          return null;
        }
        var node = { id: 'n' + (seq++), label: ch, l: null, r: null };
        attach(node); created.push(node.id);
        snap(8, '读入 ' + ch + '：生成结点 ' + ch + '，作为' + where + '。接着递归创建 ' + ch + ' 的左子树。', node.id);
        build(function (c) { node.l = c; }, ch + ' 的左子树', 'Create(' + ch + '.左)');
        build(function (c) { node.r = c; }, ch + ' 的右子树', 'Create(' + ch + '.右)');
        stack.pop();
        snap(12, ch + ' 的左右子树都建好了，Create 这一层返回' + (stack.length ? '到 ' + stack[stack.length - 1] + '。' : '，整棵树建成。'), node.id);
        return node;
      }
      build(function (c) { holder.root = c; }, '根结点', 'Create(根)');
      var clean = AV.parseTree(p.tree);
      snap(12, '输入串读完，二叉链表建成：先序 ' + AV.order(clean, 'pre').join('') + '，中序 ' + AV.order(clean, 'in').join('') + '。n 个结点的二叉链表有 n+1 = ' + (AV.count(clean) + 1) + ' 个空链域，正好对应输入里的 ' + (AV.count(clean) + 1) + ' 个 #。', null);
      return { steps: steps, result: { pre: AV.toPre(holder.root) } };
    }
  };
})();
