/* tree_metrics：遍历的应用——求深度（算法 5.5）/ 统计结点数（算法 5.6）/ 统计叶子数 / 复制二叉树（算法 5.4）。
 * 递归的返回值标在结点旁边。params {tree, metric: depth|count|leaves|copy} */
(function () {
  var METRICS = [['depth', '深度'], ['count', '结点数'], ['leaves', '叶子数'], ['copy', '复制']];
  var FN = { depth: 'Depth', count: 'NodeCount', leaves: 'LeafCount', copy: 'Copy' };
  var CODE = {
    depth: [
      'int Depth(BiTree T)',
      '{// 计算二叉树 T 的深度',
      '  if(T==NULL) return 0;     // 空树深度为 0，递归结束',
      '  else',
      '  {',
      '    m=Depth(T->lchild);     // 左子树的深度记为 m',
      '    n=Depth(T->rchild);     // 右子树的深度记为 n',
      '    if(m>n) return(m+1);    // 取 m、n 的较大者加 1',
      '    else return(n+1);',
      '  }',
      '}'
    ],
    count: [
      'int NodeCount(BiTree T)',
      '{// 统计二叉树 T 中结点的个数',
      '  if(T==NULL) return 0;     // 空树结点个数为 0',
      '  else return NodeCount(T->lchild)+NodeCount(T->rchild)+1;',
      '  // 左子树结点数 + 右子树结点数 + 1',
      '}'
    ],
    leaves: [
      'int LeafCount(BiTree T)',
      '{// 统计二叉树 T 中叶子结点（度为 0）的个数',
      '  if(T==NULL) return 0;             // 空树',
      '  if(T->lchild==NULL&&T->rchild==NULL)',
      '    return 1;                       // 叶子结点',
      '  else return LeafCount(T->lchild)+LeafCount(T->rchild);',
      '}'
    ],
    copy: [
      'void Copy(BiTree T,BiTree &NewT)',
      '{// 复制一棵和 T 完全相同的二叉树',
      '  if(T==NULL)                 // 空树，递归结束',
      '  {',
      '    NewT=NULL;',
      '    return;',
      '  }',
      '  else',
      '  {',
      '    NewT=new BiTNode;',
      '    NewT->data=T->data;       // 复制根结点',
      '    Copy(T->lchild,NewT->lchild);   // 递归复制左子树',
      '    Copy(T->rchild,NewT->rchild);   // 递归复制右子树',
      '  }',
      '}'
    ]
  };

  AV.tracers.tree_metrics = {
    name: '遍历的应用：深度 / 结点数 / 叶子数 / 复制',
    legend: { cur: '当前 T', vis: '已算完 / 已复制', hl: '新复制的结点' },
    title: function (p) {
      return { depth: '计算二叉树的深度', count: '统计二叉树的结点个数', leaves: '统计二叉树的叶子结点个数', copy: '复制二叉树' }[p.metric];
    },
    inputs: [{ key: 'metric', type: 'select', label: '算什么', options: METRICS }, AV.IN.tree],
    panels: function () { return [{ key: 'stack', title: '递归工作栈', kind: 'stack', place: 'side' }]; },
    normalize: function (p) {
      p = p || {};
      return { metric: AV.checkChoice(p.metric, METRICS, 'depth', '指标'), tree: AV.checkTree(p.tree) };
    },
    code: function (p) { return CODE[p.metric].slice(); },
    run: function (p) {
      var root = AV.parseTree(p.tree), fn = FN[p.metric], metric = p.metric;
      var steps = [], stack = [], notes = {}, visited = [], copyRoot = null, copied = {};
      function roots() {
        if (metric !== 'copy') return [root];
        var t = AV.clone(root); t.cap = 'T';
        var c = copyRoot ? AV.clone(copyRoot) : null;
        if (c) c.cap = 'NewT';
        return c ? [t, c] : [t];
      }
      function snap(line, say, cur, hl) {
        var n = {}; for (var k in notes) n[k] = notes[k];
        steps.push({ line: line, say: say,
          tree: { roots: roots(), current: cur || null, visited: visited.slice(), highlight: hl || [], notes: n },
          panels: { stack: stack.slice() } });
      }
      var intro = {
        depth: '深度 = 左右子树深度的较大者 + 1，空树深度为 0。先算孩子、再算自己——这是后序遍历的顺序。',
        count: '结点数 = 左子树结点数 + 右子树结点数 + 1，空树为 0。',
        leaves: '左右孩子都为空的结点是叶子，返回 1；否则返回左右子树叶子数之和。',
        copy: '先复制根结点，再递归复制左、右子树——和先序遍历的顺序一样。右边会长出一棵新树 NewT。'
      }[metric];
      snap(1, '调用 ' + fn + '(T)，T 指向根 ' + root.label + '。' + intro, null);
      function nullText(T) {
        var e = [];
        if (!T.l) e.push('左子树为空');
        if (!T.r) e.push('右子树为空');
        return e.length ? '（' + e.join('、') + '，那一层调用直接返回' + (metric === 'copy' ? ' NULL' : ' 0') + '）' : '';
      }
      function val(T) {
        if (!T) return 0;
        stack.push(fn + '(' + T.label + ')');
        var r;
        if (metric === 'leaves' && !T.l && !T.r) {
          r = 1; notes[T.id] = '1'; visited.push(T.id);
          snap(5, T.label + ' 的左右孩子都为空，是叶子，LeafCount(' + T.label + ') 返回 1。', T.id);
          stack.pop();
          return r;
        }
        if (metric === 'copy') {
          var c = { id: 'c' + T.id, label: T.label, l: null, r: null };
          copied[T.id] = c;
          var parent = null;
          for (var k in copied) { var o = AV.find([root], k); if (o && (o.l === T || o.r === T)) parent = { o: o, side: o.l === T ? 'l' : 'r' }; }
          if (parent) copied[parent.o.id][parent.side] = c; else copyRoot = c;
          visited.push(T.id);
          snap(11, 'T 指向 ' + T.label + '，非空：NewT=new BiTNode，NewT->data=\'' + T.label + '\'，复制出根结点 ' + T.label + (parent ? '，挂在 NewT 中 ' + parent.o.label + ' 的' + (parent.side === 'l' ? '左' : '右') + '孩子上。' : '。'), T.id, [c.id]);
          val(T.l); val(T.r);
          stack.pop();
          snap(15, T.label + ' 的左右子树复制完毕' + nullText(T) + '，Copy(' + T.label + ') 返回。', T.id, [c.id]);
          return 0;
        }
        snap(metric === 'depth' ? 6 : 4, '进入 ' + fn + '(' + T.label + ')：T 非空，先递归算 ' + T.label + ' 的左子树，再算右子树。', T.id);
        var a = val(T.l), b = val(T.r);
        visited.push(T.id);
        stack.pop();
        if (metric === 'depth') {
          r = Math.max(a, b) + 1; notes[T.id] = '深 ' + r;
          snap(a > b ? 8 : 9, 'Depth(' + T.label + ')：m=' + a + '，n=' + b + nullText(T) + '，' + (a > b ? 'm>n，返回 m+1' : 'm≤n，返回 n+1') + ' = ' + r + '。', T.id);
        } else if (metric === 'count') {
          r = a + b + 1; notes[T.id] = String(r);
          snap(4, 'NodeCount(' + T.label + ') = 左 ' + a + ' + 右 ' + b + ' + 1 = ' + r + nullText(T) + '。', T.id);
        } else {
          r = a + b; notes[T.id] = String(r);
          snap(6, T.label + ' 不是叶子：LeafCount(' + T.label + ') = 左 ' + a + ' + 右 ' + b + ' = ' + r + nullText(T) + '。', T.id);
        }
        return r;
      }
      var value = val(root);
      var result;
      if (metric === 'copy') {
        result = { pre: AV.toPre(copyRoot) };
        snap(15, '复制完成：NewT 与 T 结构、数据完全相同（先序 ' + AV.order(copyRoot, 'pre').join('') + '）。每个结点复制一次，时间 O(n)。', null);
      } else {
        result = { value: value };
        var what = { depth: '二叉树的深度', count: '结点总数', leaves: '叶子结点数' }[metric];
        snap(metric === 'depth' ? 11 : metric === 'count' ? 6 : 7, '递归结束：' + what + ' = ' + value + '。每个结点只处理一次，时间复杂度 O(n)。', null, [root.id]);
      }
      return { steps: steps, result: result };
    }
  };
})();
