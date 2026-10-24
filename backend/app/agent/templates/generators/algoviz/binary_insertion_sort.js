/* binary_insertion_sort：折半插入排序（教材算法 8.2）。params {arr} */
(function () {
  var C = AV.S.cls, P = AV.S.ptr, T = AV.S.txt;
  AV.tracers.binary_insertion_sort = {
    name: '折半插入排序',
    legendItems: [['sorted', '有序区'], ['grp', '查找区间 r[low..high]'], ['cmp', '折半点 r[m]'], ['key', '待插入 / 刚移动的记录']],
    title: function () { return '折半插入排序'; },
    inputs: [AV.S.IN],
    panels: function () { return [{ key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }]; },
    normalize: function (p) { p = p || {}; return { arr: AV.S.check(p.arr) }; },
    code: function () {
      return [
        'void BInsertSort(SqList &L)',
        '{// 对顺序表 L 进行折半插入排序',
        '  for(i=2;i<=L.length;++i)',
        '  {',
        '    L.r[0]=L.r[i];                    // 将待插入的记录暂存到监视哨中',
        '    low=1;high=i-1;                   // 置查找区间初值',
        '    while(low<=high)                  // 在 r[low..high] 中折半查找插入的位置',
        '    {',
        '      m=(low+high)/2;                 // 折半',
        '      if(L.r[0].key<L.r[m].key) high=m-1;  // 插入点在前一子表',
        '      else low=m+1;                   // 插入点在后一子表',
        '    }                                 // while',
        '    for(j=i-1;j>=high+1;--j) L.r[j+1]=L.r[j];  // 记录后移',
        '    L.r[high+1]=L.r[0];               // 将 r[0] 即原 r[i] 插入正确位置',
        '  }                                   // for',
        '}'
      ];
    },
    run: function (p) {
      var n = p.arr.length, r = [null].concat(AV.S.recs(p.arr)), steps = [], passes = [];
      var vi = '', vlow = '', vhigh = '', vm = '', sortedTo = 1, cmps = 0;
      function S(line, say, cls, ptr) {
        var c = cls || {};
        if (!c[0] && r[0]) c[0] = 'key';
        AV.S.range(c, 1, sortedTo, 'sorted');
        steps.push({ line: line, say: say, main: { type: 'array', rows: [AV.S.row('L.r', r, 0, { cls: c, ptr: ptr || {}, bars: true, sent: true })] },
          panels: { vars: [['i', vi], ['low', vlow], ['high', vhigh], ['m', vm], ['r[0]', r[0] ? T(r[0]) : '—']] } });
      }
      function band(lo, hi, extra) { var c = extra || {}; for (var k = lo; k <= hi; k++) if (!c[k]) c[k] = 'grp'; return c; }
      S(1, '待排序列 ' + AV.S.seq(r, 1, n) + '。r[1] 自成有序区；之后每一趟用折半查找在有序区 r[1..i-1] 里找 r[i] 的插入位置。');
      for (var i = 2; i <= n; i++) {
        vi = i; vlow = vhigh = vm = '';
        r[0] = r[i];
        S(5, '第 ' + (i - 1) + ' 趟（i=' + i + '）：把 r[' + i + ']=' + T(r[0]) + ' 暂存到 r[0]。', C(i, 'dim'), P('i', i));
        var low = 1, high = i - 1;
        vlow = low; vhigh = high;
        S(6, '查找区间 r[1..' + (i - 1) + ']：low=1，high=' + high + '。', band(low, high, C(i, 'dim')), P('low', low, 'high', high));
        while (low <= high) {
          var m = Math.floor((low + high) / 2), lt;
          vm = m; cmps++;
          lt = r[0].v < r[m].v;
          S(9, 'm=(' + low + '+' + high + ')/2=' + m + '，比较 r[0]=' + T(r[0]) + ' 和 r[' + m + ']=' + T(r[m]) + '。', band(low, high, C(m, 'cmp', i, 'dim')), P('low', low, 'high', high, 'm', m));
          if (lt) { high = m - 1; vhigh = high; S(10, T(r[0]) + ' < ' + T(r[m]) + '，插入点在前一半：high=m-1=' + high + '。', band(low, high, C(i, 'dim')), P('low', low, 'high', high)); }
          else { low = m + 1; vlow = low; S(11, T(r[0]) + ' ≥ ' + T(r[m]) + '（相等也往后找，保证稳定），插入点在后一半：low=m+1=' + low + '。', band(low, high, C(i, 'dim')), P('low', low, 'high', high)); }
        }
        vm = '';
        var moved = i - 1 - high;
        for (var j = i - 1; j >= high + 1; --j) r[j + 1] = r[j];
        var mc = {}; for (var k = high + 2; k <= i; k++) mc[k] = 'key';
        S(13, 'low>high，查找结束：插入位置是 high+1=' + (high + 1) + '。' + (moved ? '把 r[' + (high + 1) + '..' + (i - 1) + '] 共 ' + moved + ' 个记录依次后移一位（从后往前移）。' : '它已经在正确位置，不用移动记录。'), mc, P('high', high));
        r[high + 1] = r[0];
        sortedTo = i;
        S(14, '把 r[0]=' + T(r[0]) + ' 放进 r[' + (high + 1) + ']，有序区 r[1..' + i + '] = ' + AV.S.seq(r, 1, i) + '。', C(high + 1, 'key'), P('i', i));
        passes.push(AV.S.vals(r, 1, n));
      }
      vi = vlow = vhigh = '';
      S(16, '排序完成：' + AV.S.seq(r, 1, n) + '。折半查找只减少了关键字比较（本例共 ' + cmps + ' 次），记录移动次数和直接插入排序一样，时间复杂度仍是 O(n²)；稳定。');
      return { steps: steps, result: { result: AV.S.vals(r, 1, n), order: AV.S.ids(r, 1, n), passes: passes } };
    }
  };
})();
