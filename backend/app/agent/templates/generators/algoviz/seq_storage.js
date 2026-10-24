/* seq_storage：二叉树的顺序存储——按完全二叉树编号放进数组（教材 5.4.2：编号 i 的结点存在 bt[i-1]，空位记 0）。params {tree} */
(function () {
  AV.tracers.seq_storage = {
    name: '二叉树的顺序存储',
    legend: { cur: '正在存放', vis: '已存入数组' },
    title: function () { return '二叉树的顺序存储结构'; },
    inputs: [AV.IN.tree],
    panels: function () { return [{ key: 'table', title: '一维数组 bt', kind: 'table', place: 'bottom' }]; },
    normalize: function (p) { p = p || {}; return { tree: AV.checkTree(p.tree, { maxDepth: 5 }) }; },
    code: function () {
      return [
        '//----- 二叉树的顺序存储表示 -----',
        '#define MAXTSIZE 100             // 二叉树的最大结点数',
        'typedef TElemType SqBiTree[MAXTSIZE];  // 0 号单元存储根结点',
        'SqBiTree bt;',
        '// 按完全二叉树编号：编号为 i 的结点存在 bt[i-1]',
        '//   根结点编号为 1',
        '//   结点 i 的左孩子编号为 2i',
        '//   结点 i 的右孩子编号为 2i+1',
        '//   结点 i 的双亲编号为 ⌊i/2⌋',
        '// 完全二叉树里没有的结点，数组里记 0（空）'
      ];
    },
    // 编号 → 结点（1 起，与 ds/tree.py 的 seq_storage 一致）
    slots: function (root) {
      var slots = {}, max = 1, parentOf = {};
      (function walk(n, k, par, side) {
        if (!n) return;
        slots[k] = n; parentOf[k] = { k: par, side: side }; if (k > max) max = k;
        walk(n.l, 2 * k, k, 'l'); walk(n.r, 2 * k + 1, k, 'r');
      })(root, 1, 0, '');
      return { slots: slots, max: max, parentOf: parentOf };
    },
    run: function (p) {
      var root = AV.parseTree(p.tree), info = this.slots(root), M = info.max;
      var steps = [], filled = {}, notes = {}, visited = [];
      function table(hlK, empties) {
        var head = ['下标'], num = ['编号'], val = ['bt'], hlCells = [];
        for (var k = 1; k <= M; k++) {
          head.push(String(k - 1)); num.push(String(k));
          if (filled[k]) val.push(filled[k]);
          else val.push(empties && empties[k] ? '0' : '');
          if (k === hlK) { hlCells.push([1, k], [2, k]); }
        }
        return { head: head, rows: [num, val], hlCells: hlCells, dimCells: Object.keys(empties || {}).map(function (k) { return [1, +k]; }) };
      }
      function snap(line, say, cur, hlK, empties) {
        var n = {}; for (var k in notes) n[k] = notes[k];
        steps.push({ line: line, say: say, tree: { roots: [root], current: cur || null, visited: visited.slice(), highlight: [], notes: n },
          panels: { table: table(hlK, empties) } });
      }
      snap(3, '把这棵树“补”成完全二叉树来编号：从根起按层、每层从左到右，编号最大是 ' + M + '，所以要用 ' + M + ' 个数组单元（下标 0～' + (M - 1) + '）。', null);
      for (var k = 1; k <= M; k++) {
        var n = info.slots[k];
        if (!n) continue;
        filled[k] = n.label; notes[n.id] = '#' + k; visited.push(n.id);
        var par = info.parentOf[k], why, line;
        if (k === 1) { why = '根结点编号为 1'; line = 6; }
        else {
          var pn = info.slots[par.k];
          why = n.label + ' 是 ' + pn.label + '（编号 ' + par.k + '）的' + (par.side === 'l' ? '左孩子，编号 2×' + par.k + ' = ' + k : '右孩子，编号 2×' + par.k + '+1 = ' + k);
          line = par.side === 'l' ? 7 : 8;
        }
        snap(line, why + '，存入 bt[' + (k - 1) + ']。', n.id, k);
      }
      var empties = {}, holes = [];
      for (k = 1; k <= M; k++) if (!info.slots[k]) { empties[k] = true; holes.push(k); }
      var n0 = AV.count(root);
      if (holes.length) {
        snap(10, '编号 ' + holes.join('、') + ' 上没有结点，对应单元记 0（空）。' + n0 + ' 个结点占了 ' + M + ' 个单元，浪费 ' + holes.length + ' 个。', null, 0, empties);
      }
      snap(9, '反过来，由下标也能找到亲属：bt[i-1] 里结点（编号 i）的双亲在编号 ⌊i/2⌋，孩子在 2i、2i+1。' +
        (holes.length ? '这种存储只适合完全二叉树；一般二叉树（尤其单支树，深度 k 要 2^k−1 个单元）更适合用二叉链表。' : '这是一棵完全二叉树，数组里没有空位，顺序存储正合适。'), null, 0, empties);
      var arr = [null];
      for (k = 1; k <= M; k++) arr.push(info.slots[k] ? info.slots[k].label : null);
      return { steps: steps, result: { slots: arr } };
    }
  };
})();
