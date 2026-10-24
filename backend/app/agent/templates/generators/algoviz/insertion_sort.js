/* insertion_sort：直接插入排序（教材算法 8.1，r[0] 作监视哨）。params {arr} */
(function () {
  var C = AV.S.cls, P = AV.S.ptr, T = AV.S.txt;
  AV.tracers.insertion_sort = {
    name: '直接插入排序',
    legendItems: [['sorted', '有序区'], ['cmp', '正在比较'], ['key', '待插入 / 刚移动的记录'], ['grp', '监视哨 r[0]']],
    title: function () { return '直接插入排序'; },
    inputs: [AV.S.IN],
    panels: function () { return [{ key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }]; },
    normalize: function (p) { p = p || {}; return { arr: AV.S.check(p.arr) }; },
    code: function () {
      return [
        'void InsertSort(SqList &L)',
        '{// 对顺序表 L 进行直接插入排序',
        '  for(i=2;i<=L.length;++i)',
        '    if(L.r[i].key<L.r[i-1].key)          // “<”，需将 r[i] 插入有序子表',
        '    {',
        '      L.r[0]=L.r[i];                     // 将待插入的记录暂存到监视哨中',
        '      L.r[i]=L.r[i-1];                   // r[i-1] 后移',
        '      for(j=i-2;L.r[0].key<L.r[j].key;--j)  // 从后向前寻找插入位置',
        '        L.r[j+1]=L.r[j];                 // 记录逐个后移，直到找到插入位置',
        '      L.r[j+1]=L.r[0];                   // 将 r[0] 即原 r[i] 插入正确位置',
        '    }                                    // if',
        '}'
      ];
    },
    run: function (p) {
      var n = p.arr.length, r = [null].concat(AV.S.recs(p.arr)), steps = [], passes = [];
      var vi = '', vj = '', sortedTo = 1;
      function S(line, say, cls, ptr) {
        var c = cls || {};
        if (!c[0] && r[0]) c[0] = 'grp';
        AV.S.range(c, 1, sortedTo, 'sorted');
        steps.push({ line: line, say: say, main: { type: 'array', rows: [AV.S.row('L.r', r, 0, { cls: c, ptr: ptr || {}, bars: true, sent: true })] },
          panels: { vars: [['i', vi], ['j', vj], ['r[0]', r[0] ? T(r[0]) : '—']] } });
      }
      S(1, '待排序列 ' + AV.S.seq(r, 1, n) + '（共 ' + n + ' 个，存在 r[1..' + n + ']，r[0] 留作监视哨）。开始时 r[1] 自己就是一个有序序列。');
      for (var i = 2; i <= n; i++) {
        vi = i; vj = '';
        var less = r[i].v < r[i - 1].v;
        S(4, '第 ' + (i - 1) + ' 趟（i=' + i + '）：比较 r[' + i + ']=' + T(r[i]) + ' 和有序区最后一个 r[' + (i - 1) + ']=' + T(r[i - 1]) + '：' +
          (less ? T(r[i]) + ' 更小，要把它插到前面去。' : '不小于它，不用移动，有序区直接扩大到 r[1..' + i + ']。'), C(i, 'cmp', i - 1, 'cmp'), P('i', i));
        if (less) {
          r[0] = r[i];
          S(6, '把 r[' + i + ']=' + T(r[0]) + ' 暂存到监视哨 r[0]。', C(0, 'key', i, 'dim'), P('i', i));
          r[i] = r[i - 1];
          S(7, '已经知道 r[' + (i - 1) + '] 比它大，先把 r[' + (i - 1) + ']=' + T(r[i]) + ' 后移到 r[' + i + ']。', C(0, 'key', i, 'key'), P('i', i));
          var j = i - 2;
          for (;;) {
            vj = j;
            var go = r[0].v < r[j].v;
            S(8, 'j=' + j + '：比较 r[0]=' + T(r[0]) + ' 和 r[' + j + ']=' + (j === 0 ? T(r[0]) + '（就是监视哨自己）' : T(r[j])) + '：' +
              (go ? '还更小，r[' + j + '] 也要后移。' : (j === 0 ? '不小于自己，循环一定在这里停——这就是监视哨的作用，省掉了 j>0 的判断。' : '不小于 r[' + j + ']，插入位置是 j+1=' + (j + 1) + '。')),
              C(j, 'cmp', 0, 'key'), P('i', i, 'j', j));
            if (!go) break;
            r[j + 1] = r[j];
            S(9, 'r[' + j + ']=' + T(r[j]) + ' 后移到 r[' + (j + 1) + ']。', C(0, 'key', j + 1, 'key'), P('i', i, 'j', j));
            j--;
          }
          r[j + 1] = r[0];
          sortedTo = i;
          S(10, '把 r[0]=' + T(r[0]) + ' 放进 r[' + (j + 1) + ']。第 ' + (i - 1) + ' 趟结束，有序区 r[1..' + i + '] = ' + AV.S.seq(r, 1, i) + '。', C(j + 1, 'key'), P('i', i, 'j', j));
        }
        sortedTo = i;
        passes.push(AV.S.vals(r, 1, n));
      }
      vi = ''; vj = '';
      S(12, '排序完成：' + AV.S.seq(r, 1, n) + '。共 ' + (n - 1) + ' 趟；相同关键字的先后次序没有变（带 * 的仍在后面），直接插入排序是稳定的。时间复杂度 O(n²)，空间复杂度 O(1)（只用了 r[0]）。');
      return { steps: steps, result: { result: AV.S.vals(r, 1, n), order: AV.S.ids(r, 1, n), passes: passes } };
    }
  };
})();
