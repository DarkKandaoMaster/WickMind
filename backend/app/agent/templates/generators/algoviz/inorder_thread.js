/* inorder_thread：中序线索化（教材算法 5.7 + 5.8，带头结点）。虚线弧 = 线索。params {tree} */
(function () {
  AV.tracers.inorder_thread = {
    name: '二叉树的中序线索化',
    legend: { cur: '当前 p', vis: '已线索化', hl: 'pre（刚访问过的结点）' },
    title: function () { return '中序线索化（带头结点）'; },
    inputs: [AV.IN.tree],
    panels: function () {
      return [
        { key: 'vars', title: '指针', kind: 'vars', place: 'side' },
        { key: 'table', title: '标志与指针（∧ = 空）', kind: 'table', place: 'side' },
        { key: 'out', title: '中序序列', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) { p = p || {}; return { tree: AV.checkTree(p.tree, { max: 15 }) }; },
    code: function () {
      return [
        'void InThreading(BiThrTree p)',
        '{// pre 是全局变量，始终指向刚刚访问过的结点',
        '  if(p)',
        '  {',
        '    InThreading(p->lchild);           // 左子树递归线索化',
        '    if(!p->lchild)                    // p 的左孩子为空',
        '      {p->LTag=1; p->lchild=pre;}     // 左线索指向前驱 pre',
        '    else p->LTag=0;',
        '    if(!pre->rchild)                  // pre 的右孩子为空',
        '      {pre->RTag=1; pre->rchild=p;}   // 右线索指向后继 p',
        '    else pre->RTag=0;',
        '    pre=p;                            // pre 指向刚访问的 p',
        '    InThreading(p->rchild);           // 右子树递归线索化',
        '  }',
        '}',
        '// 算法 5.8：建头结点 Thrt，Thrt->lchild=T，pre=Thrt，调用 InThreading(T)；',
        '//   结束后 pre 是最后一个结点：pre->rchild=Thrt，pre->RTag=1，Thrt->rchild=pre'
      ];
    },
    run: function (p) {
      var root = AV.parseTree(p.tree);
      var head = { id: 'head', label: '头', cap: 'Thrt', l: null, r: null };
      var roots = [head, root];
      var nodes = AV.nodes(root), info = {}, steps = [], threads = [], visited = [], out = [];
      nodes.forEach(function (n) { info[n.id] = { L: n.l ? 0 : null, l: n.l ? n.l.label : '∧', R: n.r ? 0 : null, r: n.r ? n.r.label : '∧' }; });
      var pre = head, cur = null;
      function name(n) { return n === head ? 'Thrt（头结点）' : n ? n.label : 'NULL'; }
      function table() {
        return { head: ['结点', 'LTag', 'lchild', 'RTag', 'rchild'],
          rows: nodes.map(function (n) { var x = info[n.id]; return [n.label, x.L == null ? '' : String(x.L), x.l, x.R == null ? '' : String(x.R), x.r]; }),
          hl: cur ? [nodes.indexOf(cur)] : [] };
      }
      function snap(line, say, hlThread) {
        steps.push({ line: line, say: say,
          tree: { roots: roots, current: cur ? cur.id : null, visited: visited.slice(), highlight: pre && pre !== head ? [pre.id] : (pre === head ? ['head'] : []),
            threads: threads.map(function (t, i) { return { from: t.from, to: t.to, kind: t.kind, hl: hlThread && i >= threads.length - hlThread }; }) },
          panels: { vars: [['p', name(cur)], ['pre', name(pre)]], table: table(), out: out.slice() } });
      }
      snap(16, '算法 5.8：先建头结点 Thrt，它的 lchild 指向根 ' + root.label + '，pre 初值指向 Thrt。线索化就是在中序遍历的同时，把空指针改成指向前驱 / 后继的线索。');
      (function walk(n) {
        if (!n) return;
        walk(n.l);
        cur = n; visited.push(n.id); out.push(n.label);
        var add = 0, say;
        if (!n.l) {
          info[n.id].L = 1; info[n.id].l = pre === head ? 'Thrt' : pre.label;
          threads.push({ from: n.id, to: pre.id, kind: 'pred' }); add++;
          say = '中序访问 ' + n.label + '：左孩子为空 → LTag=1，lchild 改成指向前驱 ' + name(pre) + '。';
        } else {
          info[n.id].L = 0;
          say = '中序访问 ' + n.label + '：有左孩子 ' + n.l.label + ' → LTag=0，不加左线索。';
        }
        snap(n.l ? 8 : 7, say, add);
        add = 0;
        if (pre !== head) {
          if (!pre.r) {
            info[pre.id].R = 1; info[pre.id].r = n.label;
            threads.push({ from: pre.id, to: n.id, kind: 'succ' }); add++;
            say = '再看 pre=' + pre.label + '：它的右孩子为空 → RTag=1，rchild 改成指向后继 ' + n.label + '。然后 pre=' + n.label + '。';
          } else {
            info[pre.id].R = 0;
            say = '再看 pre=' + pre.label + '：它有右孩子 → RTag=0。然后 pre=' + n.label + '。';
          }
          snap(pre.r ? 11 : 10, say, add);
        } else {
          snap(12, 'pre 还是头结点（' + n.label + ' 是中序第一个结点），头结点的右线索留到最后再连。pre=' + n.label + '。', 0);
        }
        pre = n;
        walk(n.r);
      })(root);
      cur = null;
      info[pre.id].R = 1; info[pre.id].r = 'Thrt';
      threads.push({ from: pre.id, to: 'head', kind: 'succ' });
      snap(17, '遍历结束，pre=' + pre.label + ' 是中序最后一个结点：它的 rchild 线索指向头结点（RTag=1），头结点的 rchild 指向它。' +
        '现在从第一个结点顺后继、或从最后一个结点顺前驱都能走完整个序列，n 个结点的 n+1 = ' + (nodes.length + 1) + ' 个空指针全部变成了线索。', 1);
      var res = {};
      nodes.forEach(function (n) { res[n.label] = [n.l ? null : (info[n.id].l), n.r ? null : (info[n.id].r)]; });
      return { steps: steps, result: { threads: res } };
    }
  };
})();
