/* bst_search：二叉排序树的递归查找（教材算法 7.4）。树按 keys 的次序逐个插入建成。params {keys, key} */
(function () {
  AV.tracers.bst_search = {
    name: '二叉排序树的递归查找（算法 7.4）',
    legend: { cur: '当前 T', hl: '查找路径', vis: '找到的结点' },
    title: function (p) { return '二叉排序树的查找（key=' + p.key + '）'; },
    inputs: [AV.L.IN_KEYS, { key: 'key', type: 'text', label: '要查找的关键字 key', placeholder: '例如 100' }],
    panels: function () {
      return [
        { key: 'stack', title: '递归工作栈', kind: 'stack', place: 'side' },
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }
      ];
    },
    normalize: function (p) {
      p = p || {};
      return {
        keys: AV.L.empty(p.keys) ? AV.L.DEF.bstSearch.slice() : AV.L.ints(p.keys, 1, 999, AV.L.MAX_KEYS, '关键字'),
        key: AV.L.empty(p.key) ? 100 : AV.L.int(p.key, 1, 999, '要查找的关键字')
      };
    },
    code: function () {
      return [
        'BSTree SearchBST(BSTree T,KeyType key)',
        '{// 在根指针 T 所指二叉排序树中递归地查找关键字等于 key 的数据元素',
        '  if((!T)||key==T->data.key) return T;          // 查找结束',
        '  else if(key<T->data.key)',
        '    return SearchBST(T->lchild,key);            // 在左子树中继续查找',
        '  else return SearchBST(T->rchild,key);         // 在右子树中继续查找',
        '}'
      ];
    },
    run: function (p) {
      var b = AV.L.bstBuild(p.keys), root = b.root, key = p.key, steps = [], calls = [], path = [], cmp = 0;
      var roots = [AV.clone(root)];
      function S(line, say, cur, extra) {
        extra = extra || {};
        steps.push({ line: line, say: say, tree: { roots: extra.roots || roots, current: cur || null, visited: extra.found ? [extra.found] : [], highlight: path.slice(), notes: extra.notes || {} },
          panels: { stack: calls.slice(), vars: [['key', key], ['比较次数', cmp], ['路径', path.length ? path.map(function (id) { return id.slice(1); }).join(' → ') : '']] } });
      }
      S(1, '按 ' + p.keys.join(', ') + ' 的次序插入建成的二叉排序树（中序 ' + AV.L.keysOf(root, 'in').join(' ') + '）。在其中查找 key=' + key + '：和折半查找一样，每比较一次就把范围缩小到一棵子树。');
      var t = root, parent = null, side = null;
      calls.push('SearchBST(' + root.label + ')');
      while (t) {
        cmp++;
        var nt = {};
        if (key === t.key) {
          nt[t.id] = key + ' = ' + t.key;
          path.push(t.id);
          S(3, 'key=' + key + ' 等于 T->data.key：查找成功，返回指向结点 ' + t.label + ' 的指针。共和 ' + cmp + ' 个关键字比较过（= 该结点所在的层次），不超过树的深度。', t.id, { notes: nt, found: t.id });
          return { steps: steps, result: { path: path.map(function (id) { return parseInt(id.slice(1), 10); }), found: true } };
        }
        var lt = key < t.key;
        nt[t.id] = key + (lt ? ' < ' : ' > ') + t.key;
        S(lt ? 5 : 6, 'T 非空，' + key + (lt ? ' < ' : ' > ') + t.key + '：到 ' + t.label + ' 的' + (lt ? '左' : '右') + '子树里继续查找，递归调用 SearchBST(T->' + (lt ? 'lchild' : 'rchild') + ', ' + key + ')。', t.id, { notes: nt });
        path.push(t.id);
        parent = t; side = lt ? 'l' : 'r';
        t = t[side];
        calls.push('SearchBST(' + (t ? t.label : parent.label + ' 的' + (side === 'l' ? '左' : '右') + '子树 ∧') + ')');
      }
      var withNul = AV.cloneAll([root]);
      AV.find(withNul, parent.id)[side] = { id: 'nul', label: '∧', nul: true, l: null, r: null };
      S(3, parent.label + ' 的' + (side === 'l' ? '左' : '右') + '子树为空：!T 成立，查找失败，返回 NULL。和 ' + cmp + ' 个关键字比较过。若此时要插入 ' + key + '，它就应接在这个空位置上。', 'nul', { roots: withNul });
      return { steps: steps, result: { path: path.map(function (id) { return parseInt(id.slice(1), 10); }), found: false } };
    }
  };
})();
