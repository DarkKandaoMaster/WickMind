/* bst_insert：二叉排序树的插入与创建（教材算法 7.5、7.6；关键字相同的不再插入）。params {keys} */
(function () {
  AV.tracers.bst_insert = {
    name: '二叉排序树的插入与创建（算法 7.5、7.6）',
    legend: { cur: '正在比较的结点', vis: '刚插入的结点', hl: '查找路径' },
    title: function () { return '二叉排序树的创建'; },
    inputs: [AV.L.IN_KEYS],
    panels: function () {
      return [
        { key: 'read', title: '输入序列（cin>>e）', kind: 'read', place: 'bottom' },
        { key: 'stack', title: '递归调用', kind: 'stack', place: 'side' },
        { key: 'out', title: '中序遍历（有序）', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) {
      p = p || {};
      return { keys: AV.L.empty(p.keys) ? AV.L.DEF.bstBuild.slice() : AV.L.ints(p.keys, 1, 999, AV.L.MAX_KEYS, '关键字') };
    },
    code: function () {
      return [
        'void InsertBST(BSTree &T,ElemType e)',
        '{// 当 T 中不存在关键字等于 e.key 的数据元素时，插入该元素',
        '  if(!T)',
        '  {                              // 找到插入位置，递归结束',
        '    S=new BSTNode;               // 生成新结点 *S',
        '    S->data=e;                   // 新结点 *S 的数据域置为 e',
        '    S->lchild=S->rchild=NULL;    // 新结点 *S 作为叶子结点',
        '    T=S;                         // 把新结点 *S 链接到已找到的插入位置',
        '  }',
        '  else if(e.key<T->data.key)',
        '    InsertBST(T->lchild,e);      // 将 *S 插入左子树',
        '  else if(e.key>T->data.key)',
        '    InsertBST(T->rchild,e);      // 将 *S 插入右子树',
        '}',
        'void CreatBST(BSTree &T)',
        '{// 依次读入关键字为 key 的结点，插入二叉排序树 T 中',
        '  T=NULL;                        // 将二叉排序树 T 初始化为空树',
        '  cin>>e;',
        '  while(e.key!=ENDFLAG)          // ENDFLAG 为输入结束标志',
        '  {',
        '    InsertBST(T,e);              // 将此结点插入二叉排序树 T 中',
        '    cin>>e;',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var keys = p.keys, root = null, snap = [], steps = [], pos = -1, calls = [], skipped = [], fresh = null;
      function S(line, say, cur, path, notes, roots) {
        steps.push({ line: line, say: say, tree: { roots: roots || snap, current: cur || null, visited: fresh ? [fresh] : [], highlight: path || [], notes: notes || {} },
          panels: { read: { items: keys.map(String), pos: pos, unit: '关键字', done: '读完' }, stack: calls.slice(), out: AV.L.keysOf(root, 'in').map(String) } });
      }
      S(17, '从空树开始：T=NULL。按输入次序 ' + keys.join(', ') + ' 逐个插入，每个新结点都是查找失败时路径上最后一个结点的孩子（一片新叶子）。');
      keys.forEach(function (k, idx) {
        pos = idx; fresh = null;
        S(idx ? 22 : 18, 'cin>>e：读入 ' + k + '，调用 InsertBST(T, ' + k + ')。');
        var t = root, path = [], parent = null, side = null;
        calls = ['InsertBST(T, ' + k + ')'];
        while (t) {
          var nt = {}; path.push(t.id);
          if (k === t.key) {
            nt[t.id] = k + ' = ' + t.key;
            S(12, k + ' 既不小于也不大于 ' + t.key + '：树中已有关键字 ' + k + '，什么也不做（二叉排序树不存重复关键字）。', t.id, path.slice(0, -1), nt);
            skipped.push(k);
            calls = []; return;
          }
          var lt = k < t.key;
          nt[t.id] = k + (lt ? ' < ' : ' > ') + t.key;
          S(lt ? 11 : 13, k + (lt ? ' < ' : ' > ') + t.key + '：插入 ' + t.label + ' 的' + (lt ? '左' : '右') + '子树，递归调用 InsertBST(T->' + (lt ? 'lchild' : 'rchild') + ')。', t.id, path.slice(0, -1), nt);
          calls.push('InsertBST(' + t.label + ' 的' + (lt ? '左' : '右') + '子树)');
          parent = t; side = lt ? 'l' : 'r';
          t = t[side];
        }
        // 走到空指针：用一个“∧”占位结点表示插入位置
        var withNul = null, nulId = 'nul';
        if (root) {
          withNul = AV.cloneAll([root]);
          AV.find(withNul, parent.id)[side] = { id: nulId, label: '∧', nul: true, l: null, r: null };
        }
        S(3, (root ? parent.label + ' 的' + (side === 'l' ? '左' : '右') + '子树为空' : '树为空') + '：!T 成立，找到插入位置。', root ? nulId : null, path, {}, withNul || []);
        var node = AV.L.bstNode(k);
        if (!root) root = node; else parent[side] = node;
        snap = AV.cloneAll([root]); fresh = node.id;
        S(8, '生成新结点 ' + k + '（左右孩子都为空，是叶子），T=S 把它接到' + (parent ? ' ' + parent.label + ' 的' + (side === 'l' ? '左' : '右') + '孩子位置' : '根的位置') + '。', node.id, path);
        calls = [];
      });
      pos = keys.length; fresh = null;
      var ino = AV.L.keysOf(root, 'in');
      S(19, '输入结束。' + (skipped.length ? '重复的 ' + skipped.join(', ') + ' 没有再插入；' : '') + '中序遍历得到有序序列 ' + ino.join(' ') + '——构造二叉排序树的过程就是对序列排序的过程。插入不移动其他结点，只改一个空指针。', null, []);
      return { steps: steps, result: { inorder: ino, pre: AV.L.keysOf(root, 'pre'), skipped: skipped } };
    }
  };
})();
