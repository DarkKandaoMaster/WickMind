/* quick_sort：快速排序（教材算法 8.5，Partition + QSort，枢轴暂存 r[0]）。params {arr} */
(function () {
  var C = AV.S.cls, P = AV.S.ptr, T = AV.S.txt;
  AV.tracers.quick_sort = {
    name: '快速排序',
    legendItems: [['pivot', '枢轴（r[0]）'], ['cmp', '正在和枢轴比较'], ['key', '刚移过去的记录'], ['dim', '空出来的位置（旧值作废）'], ['sorted', '枢轴已落定']],
    title: function () { return '快速排序'; },
    inputs: [AV.S.IN],
    panels: function () {
      return [
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' },
        { key: 'calls', title: '递归调用（左边最外层，最右边是正在执行的）', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) { p = p || {}; return { arr: AV.S.check(p.arr) }; },
    code: function () {
      return [
        'int Partition(SqList &L,int low,int high)',
        '{// 对子表 r[low..high] 进行一趟排序，返回枢轴位置',
        '  L.r[0]=L.r[low];                 // 用子表的第一个记录作枢轴记录',
        '  pivotkey=L.r[low].key;           // 枢轴记录关键字保存在 pivotkey 中',
        '  while(low<high)                  // 从表的两端交替地向中间扫描',
        '  {',
        '    while(low<high&&L.r[high].key>=pivotkey) --high;',
        '    L.r[low]=L.r[high];            // 将比枢轴记录小的记录移到低端',
        '    while(low<high&&L.r[low].key<=pivotkey) ++low;',
        '    L.r[high]=L.r[low];            // 将比枢轴记录大的记录移到高端',
        '  }                                // while',
        '  L.r[low]=L.r[0];                 // 枢轴记录到位',
        '  return low;                      // 返回枢轴位置',
        '}',
        'void QSort(SqList &L,int low,int high)',
        '{// 调用前置初值：low=1; high=L.length;',
        '  if(low<high){                    // 长度大于 1',
        '    pivotloc=Partition(L,low,high);// 一分为二，pivotloc 是枢轴位置',
        '    QSort(L,low,pivotloc-1);       // 对左子表递归排序',
        '    QSort(L,pivotloc+1,high);      // 对右子表递归排序',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var n = p.arr.length, r = [null].concat(AV.S.recs(p.arr)), steps = [], passes = [], pivots = [];
      var fixed = {}, calls = [], hole = null, span = null, vlow = '', vhigh = '', vpk = '', trip = 0;
      function S(line, say, cls, ptr) {
        var c = cls || {};
        if (hole != null && !c[hole]) c[hole] = 'dim';
        if (!c[0] && r[0]) c[0] = 'pivot';
        for (var k in fixed) if (!c[k]) c[k] = 'sorted';
        var row = AV.S.row('L.r', r, 0, { cls: c, ptr: ptr || {}, bars: true, sent: true, spans: span ? [span] : [] });
        steps.push({ line: line, say: say, main: { type: 'array', rows: [row], spanRoom: true },
          panels: { vars: [['low', vlow], ['high', vhigh], ['pivotkey', vpk], ['趟', trip || '—']], calls: calls.slice() } });
      }
      function partition(low, high) {
        trip++;
        r[0] = r[low]; hole = low; vlow = low; vhigh = high; vpk = T(r[0]);
        S(3, '第 ' + trip + ' 趟 Partition(' + low + ',' + high + ')：取子表第一个记录 r[' + low + ']=' + T(r[0]) + ' 作枢轴，暂存到 r[0]；r[' + low + '] 空了出来。', C(0, 'pivot'), P('low', low, 'high', high));
        while (low < high) {
          while (low < high && r[high].v >= r[0].v) {
            S(7, 'r[high]=r[' + high + ']=' + T(r[high]) + ' ≥ pivotkey ' + vpk + '，不用动，--high。', C(high, 'cmp'), P('low', low, 'high', high));
            high--; vhigh = high;
          }
          if (low < high) S(7, 'r[high]=r[' + high + ']=' + T(r[high]) + ' < pivotkey ' + vpk + '，停下。', C(high, 'cmp'), P('low', low, 'high', high));
          else S(7, 'low=high=' + low + '，扫描停止。', {}, P('low', low, 'high', high));
          r[low] = r[high]; hole = high;
          S(8, low < high ? '把 r[' + high + ']=' + T(r[low]) + ' 移到低端的空位 r[' + low + ']，现在 r[' + high + '] 空了。' : 'L.r[low]=L.r[high]：low 与 high 相同，相当于没动；后面向右扫描也不会执行，外层循环结束。', low < high ? C(low, 'key') : {}, P('low', low, 'high', high));
          if (low >= high) break;
          while (low < high && r[low].v <= r[0].v) {
            S(9, 'r[low]=r[' + low + ']=' + T(r[low]) + ' ≤ pivotkey ' + vpk + '，不用动，++low。', C(low, 'cmp'), P('low', low, 'high', high));
            low++; vlow = low;
          }
          if (low < high) S(9, 'r[low]=r[' + low + ']=' + T(r[low]) + ' > pivotkey ' + vpk + '，停下。', C(low, 'cmp'), P('low', low, 'high', high));
          else S(9, 'low=high=' + low + '，扫描停止。', {}, P('low', low, 'high', high));
          r[high] = r[low]; hole = low;
          S(10, low < high ? '把 r[' + low + ']=' + T(r[high]) + ' 移到高端的空位 r[' + high + ']，现在 r[' + low + '] 空了。' : 'L.r[high]=L.r[low]：low 与 high 相同，相当于没动。', low < high ? C(high, 'key') : {}, P('low', low, 'high', high));
        }
        r[low] = r[0]; hole = null; fixed[low] = 1;
        S(12, 'low=high=' + low + '：把枢轴 ' + vpk + ' 放进 r[' + low + ']，它左边都 ≤ ' + vpk + '、右边都 ≥ ' + vpk + '，枢轴落到了最终位置。这一趟结果：' + AV.S.seq(r, 1, n) + '。', C(low, 'pivot'), P('pivotloc', low));
        passes.push(AV.S.vals(r, 1, n)); pivots.push(low);
        return low;
      }
      function qsort(low, high) {
        calls.push('QSort(' + low + ',' + high + ')');
        span = low <= high ? { from: low, to: high, text: 'r[' + low + '..' + high + ']' } : null;
        vlow = low; vhigh = high; vpk = '';
        if (low < high) {
          S(17, '调用 QSort(' + low + ',' + high + ')：子表 r[' + low + '..' + high + '] = ' + AV.S.seq(r, low, high) + '，长度 ' + (high - low + 1) + ' > 1，要做一趟划分。', {}, P('low', low, 'high', high));
          var loc = partition(low, high);
          span = null;
          qsort(low, loc - 1);
          qsort(loc + 1, high);
        } else {
          if (low === high) fixed[low] = 1;
          S(17, 'QSort(' + low + ',' + high + ')：' + (low === high ? '只有一个记录 r[' + low + ']=' + T(r[low]) + '，本身就在最终位置' : '空表') + '，直接返回。', {}, low === high ? P('low', low) : {});
        }
        calls.pop();
        span = null;
      }
      S(15, '待排序列 ' + AV.S.seq(r, 1, n) + '。调用 QSort(L,1,' + n + ')：每一趟用枢轴把子表一分为二，左边都不大于枢轴、右边都不小于枢轴，再分别递归。', {});
      qsort(1, n);
      vlow = vhigh = vpk = '';
      S(22, '排序完成：' + AV.S.seq(r, 1, n) + '。共做了 ' + trip + ' 趟划分，枢轴依次落在 ' + pivots.join('、') + '。快速排序平均 O(n log n)，最坏（已有序）退化为 O(n²)；递归栈要 O(log n)～O(n) 空间；不稳定。');
      return { steps: steps, result: { result: AV.S.vals(r, 1, n), order: AV.S.ids(r, 1, n), passes: passes, pivots: pivots } };
    }
  };
})();
