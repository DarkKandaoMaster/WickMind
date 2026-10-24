/* rebuild_pre_in：由先序序列和中序序列确定二叉树（教材 5.5.1-2）。params {pre, in} */
(function () {
  function clean(s) { return String(s == null ? '' : s).replace(/\s+/g, ''); }
  AV.tracers.rebuild_pre_in = {
    name: '由先序和中序序列还原二叉树',
    legend: { cur: '刚确定的根', vis: '已确定的结点' },
    title: function () { return '由先序和中序序列确定二叉树'; },
    inputs: [
      { key: 'pre', type: 'text', label: '先序序列（每个字符一个结点，不能重复）' },
      { key: 'in', type: 'text', label: '中序序列' }
    ],
    panels: function () {
      return [
        { key: 'table', title: '两个序列（暗的格子不在当前子问题里）', kind: 'table', place: 'bottom' },
        { key: 'stack', title: '待还原的子树', kind: 'stack', place: 'side' }
      ];
    },
    normalize: function (p) {
      p = p || {};
      var pre = clean(p.pre), ino = clean(p['in']);
      if (!pre || !ino) throw new Error('先序和中序都要填');
      if (pre.length > AV.MAX_NODES) throw new Error('结点太多（' + pre.length + ' 个），演示最多 ' + AV.MAX_NODES + ' 个');
      AV.rebuildPreIn(pre, ino);  // 不匹配会抛错
      return { pre: pre, 'in': ino };
    },
    code: function () {
      return [
        'BiTree Build(char pre[],char in[],int n)',
        '{// 由先序序列 pre 与中序序列 in（各 n 个结点）还原二叉树',
        '  if(n==0) return NULL;            // 空序列对应空树',
        '  T=new BiTNode; T->data=pre[0];   // 先序第一个结点是根',
        '  for(k=0;in[k]!=pre[0];++k);      // 在中序里找到根：左边 k 个是左子树',
        '  T->lchild=Build(pre+1,in,k);             // 还原左子树',
        '  T->rchild=Build(pre+k+1,in+k+1,n-k-1);   // 还原右子树',
        '  return T;',
        '}'
      ];
    },
    run: function (p) {
      var pre = p.pre, ino = p['in'], n = pre.length, steps = [], stack = [], made = [], holder = { root: null };
      function table(ps, is, len, rootPre, rootIn) {
        var head = ['', ], r1 = ['先序'], r2 = ['中序'], hl = [], dim = [];
        for (var i = 0; i < n; i++) {
          head.push(String(i + 1)); r1.push(pre[i]); r2.push(ino[i]);
          if (len >= 0 && (i < ps || i >= ps + len)) dim.push([0, i + 1]);
          if (len >= 0 && (i < is || i >= is + len)) dim.push([1, i + 1]);
        }
        if (rootPre != null) hl.push([0, rootPre + 1]);
        if (rootIn != null) hl.push([1, rootIn + 1]);
        return { head: head, rows: [r1, r2], hlCells: hl, dimCells: dim };
      }
      function snap(line, say, cur, tb) {
        steps.push({ line: line, say: say, tree: { roots: holder.root ? [AV.clone(holder.root)] : [], current: cur || null, visited: made.slice(), highlight: [] },
          panels: { table: tb, stack: stack.slice() } });
      }
      snap(1, '先序 ' + pre + '、中序 ' + ino + '，共 ' + n + ' 个结点。思路：先序的第一个是根；在中序里找到根，左边是左子树、右边是右子树；两边再递归。', null, table(0, 0, -1));
      function build(ps, is, len, attach, where) {
        if (len === 0) return;
        var c = pre[ps], k = ino.indexOf(c, is) - is;
        var node = { id: 'n' + c, label: c, l: null, r: null };
        attach(node); made.push(node.id);
        stack.pop();
        var L = ino.substr(is, k), R = ino.substr(is + k + 1, len - k - 1);
        snap(5, where + '：先序片段 ' + pre.substr(ps, len) + ' 的第一个 ' + c + ' 是根；它在中序片段 ' + ino.substr(is, len) + ' 里的位置左边有 ' + k + ' 个（' + (L || '空') + '）→ 左子树，右边 ' + (len - k - 1) + ' 个（' + (R || '空') + '）→ 右子树。',
          node.id, table(ps, is, len, ps, is + k));
        var todo = [];
        if (len - k - 1 > 0) todo.push(c + ' 的右子树：' + R);
        if (k > 0) todo.push(c + ' 的左子树：' + L);
        todo.forEach(function (t) { stack.push(t); });
        build(ps + 1, is, k, function (x) { node.l = x; }, c + ' 的左子树');
        build(ps + 1 + k, is + k + 1, len - k - 1, function (x) { node.r = x; }, c + ' 的右子树');
      }
      stack.push('整棵树：' + ino);
      build(0, 0, n, function (x) { holder.root = x; }, '整棵树');
      snap(8, '还原完成，这棵二叉树是唯一的。验证：它的后序序列是 ' + AV.order(holder.root, 'post').join('') + '，扩展先序串 ' + AV.toPre(holder.root) + '。（只有先序 + 后序时一般不能唯一确定。）', null, table(0, 0, -1));
      return { steps: steps, result: { pre: AV.toPre(holder.root), post: AV.order(holder.root, 'post').join('') } };
    }
  };
})();
