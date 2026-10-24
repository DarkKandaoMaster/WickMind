/* bst_delete：二叉排序树的删除（教材算法 7.7；左右子树都不空时用中序直接前驱 *s 替代 *p）。params {keys, key} */
(function () {
  var CASE_CN = { leaf: '叶子结点', 'no-right': '只有左子树', 'no-left': '只有右子树', both: '左右子树都不空' };
  AV.tracers.bst_delete = {
    name: '二叉排序树的删除（算法 7.7）',
    legend: { cur: '当前处理的结点', hl: '查找路径', vis: '改动过的结点' },
    title: function (p) { return '二叉排序树的删除（删 ' + p.key + '）'; },
    inputs: [AV.L.IN_KEYS, { key: 'key', type: 'text', label: '要删除的关键字 key', placeholder: '例如 78' }],
    panels: function () { return [{ key: 'vars', title: '指针', kind: 'kv', place: 'bottom' }]; },
    normalize: function (p) {
      p = p || {};
      return {
        keys: AV.L.empty(p.keys) ? AV.L.DEF.bstDelete.slice() : AV.L.ints(p.keys, 1, 999, AV.L.MAX_KEYS, '关键字'),
        key: AV.L.empty(p.key) ? 78 : AV.L.int(p.key, 1, 999, '要删除的关键字')
      };
    },
    code: function () {
      return [
        'void DeleteBST(BSTree &T,KeyType key)',
        '{// 从二叉排序树 T 中删除关键字等于 key 的结点',
        '  p=T;f=NULL;                          // 初始化',
        '  while(p)                             // 从根开始查找关键字等于 key 的结点 *p',
        '  {',
        '    if(p->data.key==key) break;        // 找到，结束循环',
        '    f=p;                               // *f 为 *p 的双亲结点',
        '    if(p->data.key>key) p=p->lchild;   // 在 *p 的左子树中继续查找',
        '    else p=p->rchild;                  // 在 *p 的右子树中继续查找',
        '  }',
        '  if(!p) return;                       // 找不到被删结点则返回',
        '  q=p;',
        '  if((p->lchild)&&(p->rchild))         // 被删结点 *p 左右子树均不空',
        '  {',
        '    s=p->lchild;',
        '    while(s->rchild)                   // 在 *p 的左子树中找其前驱，即最右下结点',
        '      {q=s; s=s->rchild;}              // 向右到尽头',
        '    p->data=s->data;                   // s 指向被删结点的“前驱”',
        '    if(q!=p) q->rchild=s->lchild;      // 重接 *q 的右子树',
        '    else q->lchild=s->lchild;          // 重接 *q 的左子树',
        '    delete s;',
        '    return;',
        '  }',
        '  else if(!p->rchild)                  // 被删结点 *p 无右子树，只需重接其左子树',
        '    p=p->lchild;',
        '  else if(!p->lchild)                  // 被删结点 *p 无左子树，只需重接其右子树',
        '    p=p->rchild;',
        '  if(!f) T=p;                          // 被删结点为根结点',
        '  else if(q==f->lchild) f->lchild=p;   // 挂接到 *f 的左子树位置',
        '  else f->rchild=p;                    // 挂接到 *f 的右子树位置',
        '  delete q;',
        '}'
      ];
    },
    run: function (pr) {
      var key = pr.key, root = AV.L.bstBuild(pr.keys).root, steps = [], path = [];
      var snap = root ? [AV.clone(root)] : [], p = root, f = null, q = null, s = null, changed = [];
      function lab(n) { return n ? n.label : 'NULL'; }
      function notes() {
        var o = {};
        [['f', f], ['p', p], ['q', q], ['s', s]].forEach(function (x) { if (x[1]) o[x[1].id] = o[x[1].id] ? o[x[1].id] + ',' + x[0] : x[0]; });
        return o;
      }
      function S(line, say, cur, extra) {
        extra = extra || {};
        steps.push({ line: line, say: say, tree: { roots: extra.roots || snap, current: cur || null, visited: changed.slice(), highlight: path.slice(), notes: extra.notes || notes() },
          panels: { vars: [['key', key], ['f', lab(f)], ['p', lab(p)], ['q', lab(q)], ['s', lab(s)]] } });
      }
      function done(found, cs) {
        return { steps: steps, result: { inorder: AV.L.keysOf(root, 'in'), pre: AV.L.keysOf(root, 'pre'), found: found, case: cs } };
      }
      S(1, '按 ' + pr.keys.join(', ') + ' 的次序建成的二叉排序树，要删除 ' + key + '。删除后中序序列必须仍然有序：先找到被删结点 *p 和它的双亲 *f，再按 *p 有几棵子树分三种情况处理。', null, { notes: {} });
      S(3, 'p=T，f=NULL：p 从根 ' + lab(p) + ' 开始找。', p && p.id);
      var side = null;
      while (p) {
        if (p.key === key) { S(6, 'p->data.key=' + p.key + ' 等于 key：找到被删结点 *p，跳出循环。' + (f ? '它的双亲是 *f=' + f.label + '。' : '它是根结点（f=NULL）。'), p.id); break; }
        path.push(p.id);
        var lt = p.key > key;
        f = p; side = lt ? 'l' : 'r'; p = p[side];
        S(lt ? 8 : 9, f.label + (lt ? ' > ' : ' < ') + key + '：f=p 记下双亲，p 移到 ' + f.label + ' 的' + (lt ? '左' : '右') + '孩子' + (p ? ' ' + p.label : '（空）') + '。', p ? p.id : f.id);
      }
      if (!p) {
        var wn = AV.cloneAll(snap);
        AV.find(wn, f.id)[side] = { id: 'nul', label: '∧', nul: true, l: null, r: null };
        S(11, 'p 为空：树中没有关键字 ' + key + '，什么也不做直接返回。', 'nul', { roots: wn });
        return done(false, null);
      }
      q = p;
      S(12, 'q=p：q 先指向被删结点。' + (p.l && p.r ? '' : '*p 是' + CASE_CN[!p.l && !p.r ? 'leaf' : !p.r ? 'no-right' : 'no-left'] + '。'), p.id);
      if (p.l && p.r) {
        s = p.l;
        S(15, '*p 左右子树都不空（情况 3）：用它的中序直接前驱——左子树里关键字最大的结点——来替代。s=p->lchild=' + s.label + '。', s.id);
        while (s.r) {
          q = s; s = s.r;
          S(17, 's 有右孩子，q=s、s=s->rchild：s 一直向右走到尽头，现在 s=' + s.label + '（q=' + q.label + ' 是 s 的双亲）。', s.id);
        }
        var old = p.label;
        p.key = s.key; p.label = s.label; changed.push(p.id);
        snap = [AV.clone(root)];
        S(18, 's=' + s.label + ' 没有右孩子，它就是 ' + old + ' 的中序直接前驱。p->data=s->data：把 ' + s.label + ' 复制到 *p 的位置（原来的 ' + old + ' 被覆盖），接下来只要删掉 *s。', p.id);
        var sAlone = { id: s.id + '_d', label: s.label, l: null, r: null, cap: '*s（待释放）' };
        var sl = s.l;
        if (q !== p) q.r = sl; else q.l = sl;
        changed.push(q.id);
        snap = [AV.clone(root)];
        var line = q !== p ? 19 : 20;
        var sid = s.id;
        S(line, (q !== p ? 'q≠p：q->rchild=s->lchild' : 'q==p（s 就是 p 的左孩子）：q->lchild=s->lchild') + '，把 s 的左子树' + (sl ? ' ' + sl.label + ' ' : '（空）') + '接到 ' + q.label + ' 的' + (q !== p ? '右' : '左') + '孩子位置，*s 被摘下。', q.id, { roots: snap.concat([sAlone]), notes: (function () { var o = {}; o[p.id] = 'p'; o[q.id] = q === p ? 'p,q' : 'q'; o[sAlone.id] = 's'; return o; })() });
        s = null; q = null;
        changed = changed.filter(function (id) { return id !== sid; });
        S(21, 'delete s：释放 *s。删除完成，中序序列 ' + AV.L.keysOf(root, 'in').join(' ') + ' 仍然有序；用前驱替代不会增加树的深度。', null, { notes: {} });
        return done(true, 'both');
      }
      var cs = !p.l && !p.r ? 'leaf' : !p.r ? 'no-right' : 'no-left';
      var child = !p.r ? p.l : p.r;
      if (!p.r) S(25, '*p 无右子树：p=p->lchild，p 改指向左子树' + (child ? ' ' + child.label : '（空，因为 *p 是叶子）') + '，等会儿用它顶替 *q。', child ? child.id : q.id, { notes: (function () { var o = {}; o[q.id] = 'q'; if (f) o[f.id] = 'f'; if (child) o[child.id] = 'p'; return o; })() });
      else S(27, '*p 无左子树：p=p->rchild，p 改指向右子树 ' + child.label + '，等会儿用它顶替 *q。', child.id, { notes: (function () { var o = {}; o[q.id] = 'q'; if (f) o[f.id] = 'f'; o[child.id] = 'p'; return o; })() });
      p = child;
      var qAlone = { id: q.id + '_d', label: q.label, l: null, r: null, cap: '*q（待释放）' };
      var line2;
      if (!f) { root = p; line2 = 28; }
      else if (q === f.l) { f.l = p; line2 = 29; }
      else { f.r = p; line2 = 30; }
      if (f) changed.push(f.id);
      snap = root ? [AV.clone(root)] : [];
      var nts = {}; if (f) nts[f.id] = 'f'; if (p) nts[p.id] = 'p'; nts[qAlone.id] = 'q';
      S(line2, line2 === 28 ? '被删结点是根（f=NULL）：T=p，' + (p ? p.label + ' 成为新的根' : '树变空') + '。' : (line2 === 29 ? 'q 是 *f 的左孩子：f->lchild=p' : 'q 是 *f 的右孩子：f->rchild=p') + '，把' + (p ? '子树 ' + p.label : '空指针') + ' 挂到 ' + f.label + ' 下面，' + q.label + ' 就从树上摘下来了。', f ? f.id : (p ? p.id : null), { roots: snap.concat([qAlone]), notes: nts });
      var qk = q.label;
      q = null;
      S(31, 'delete q：释放结点 ' + qk + '。删除完成（' + CASE_CN[cs] + '），中序序列 ' + (AV.L.keysOf(root, 'in').join(' ') || '空') + ' 仍然有序。', null, { notes: {} });
      return done(true, cs);
    }
  };
})();
