/* selection_sort：简单选择排序（教材算法 8.6）。params {arr}（默认例 8.5 的 {49,38,65,97,49*,13,27,76}） */
(function () {
  var C = AV.S.cls, P = AV.S.ptr, T = AV.S.txt;
  AV.tracers.selection_sort = {
    name: '简单选择排序',
    legendItems: [['key', '当前最小 r[k]'], ['cmp', '正在比较 r[j]'], ['sorted', '已到最终位置']],
    title: function () { return '简单选择排序'; },
    inputs: [{ key: 'arr', type: 'nums', label: AV.S.IN.label, placeholder: '例如 49, 38, 65, 97, 49, 13, 27, 76', format: AV.S.IN.format }],
    panels: function () { return [{ key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }]; },
    normalize: function (p) { p = p || {}; return { arr: AV.S.check(p.arr, { def: AV.S.SELECT }) }; },
    code: function () {
      return [
        'void SelectSort(SqList &L)',
        '{// 对顺序表 L 进行简单选择排序',
        '  for(i=1;i<L.length;++i){         // 在 L.r[i..L.length] 中选择关键字最小的记录',
        '    k=i;',
        '    for(j=i+1;j<=L.length;++j)',
        '      if(L.r[j].key<L.r[k].key) k=j;  // k 指向此趟排序中关键字最小的记录',
        '    if(k!=i)',
        '      {t=L.r[i];L.r[i]=L.r[k];L.r[k]=t;}  // 交换 r[i] 与 r[k]',
        '  }                                // for',
        '}'
      ];
    },
    run: function (p) {
      var n = p.arr.length, r = [null].concat(AV.S.recs(p.arr)), steps = [], passes = [];
      var vi = '', vj = '', vk = '', done = 0, cmps = 0, moves = 0;
      function S(line, say, cls, ptr) {
        var c = cls || {};
        AV.S.range(c, 1, done, 'sorted');
        steps.push({ line: line, say: say, main: { type: 'array', rows: [AV.S.row('L.r', r.slice(1), 1, { cls: c, ptr: ptr || {}, bars: true })] },
          panels: { vars: [['i', vi], ['j', vj], ['k', vk], ['r[k]', vk ? T(r[vk]) : '—'], ['比较次数', cmps]] } });
      }
      S(1, '待排序列 ' + AV.S.seq(r, 1, n) + '。每一趟从 r[i..n] 里选出关键字最小的记录，和 r[i] 交换。');
      for (var i = 1; i < n; i++) {
        vi = i; vk = i; vj = '';
        S(4, '第 ' + i + ' 趟：在 r[' + i + '..' + n + '] 中选最小的。先假设 k=i=' + i + '（r[k]=' + T(r[i]) + '）。', C(i, 'key'), P('i', i, 'k', i));
        for (var j = i + 1; j <= n; j++) {
          vj = j; cmps++;
          var lt = r[j].v < r[vk].v, old = vk;
          if (lt) vk = j;
          S(6, '比较 r[' + j + ']=' + T(r[j]) + ' 和当前最小 r[' + old + ']=' + T(r[old]) + '：' + (lt ? '更小，k=' + j + '。' : '不更小，k 不变。'),
            lt ? C(j, 'key') : C(old, 'key', j, 'cmp'), P('i', i, 'j', j, 'k', vk));
        }
        vj = '';
        if (vk !== i) {
          var a = T(r[i]), b = T(r[vk]);
          var t = r[i]; r[i] = r[vk]; r[vk] = t; moves += 3;
          done = i;
          S(8, 'k=' + vk + '≠i，交换 r[' + i + ']=' + a + ' 和 r[' + vk + ']=' + b + '。第 ' + i + ' 趟结果：' + AV.S.seq(r, 1, n) + '。', C(i, 'key', vk, 'key'), P('i', i, 'k', vk));
        } else {
          done = i;
          S(7, 'k=i，最小的 ' + T(r[i]) + ' 本来就在 r[' + i + ']，不用交换。第 ' + i + ' 趟结果：' + AV.S.seq(r, 1, n) + '。', {}, P('i', i, 'k', vk));
        }
        passes.push(AV.S.vals(r, 1, n));
      }
      vi = vk = ''; done = n;
      var unstable = false, last = {};
      for (var q = 1; q <= n; q++) { var key = r[q].v; if (last[key] != null && last[key] > r[q].id) unstable = true; last[key] = r[q].id; }
      S(10, '排序完成：' + AV.S.seq(r, 1, n) + '。不管初始次序如何，比较次数都是 n(n-1)/2=' + cmps + ' 次；记录移动 ' + moves + ' 次。时间复杂度 O(n²)。' +
        (unstable ? '注意带 * 的记录跑到了前面——“交换”策略使它表现出不稳定。' : '用“交换记录”的写法是不稳定的。'));
      return { steps: steps, result: { result: AV.S.vals(r, 1, n), order: AV.S.ids(r, 1, n), passes: passes } };
    }
  };
})();
