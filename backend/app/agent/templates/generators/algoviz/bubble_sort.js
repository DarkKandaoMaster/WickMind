/* bubble_sort：冒泡排序（教材算法 8.4，flag 标记本趟是否交换）。params {arr} */
(function () {
  var C = AV.S.cls, P = AV.S.ptr, T = AV.S.txt;
  AV.tracers.bubble_sort = {
    name: '冒泡排序',
    legendItems: AV.S.LEGEND_SORTED,
    kidLegend: [['cmp', '正在比较'], ['key', '刚刚交换'], ['sorted', '已到最终位置']],
    title: function () { return '冒泡排序'; },
    inputs: [AV.S.IN],
    panels: function () { return [{ key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }]; },
    normalize: function (p) { p = p || {}; return { arr: AV.S.check(p.arr) }; },
    code: function () {
      return [
        'void BubbleSort(SqList &L)',
        '{// 对顺序表 L 进行冒泡排序',
        '  m=L.length-1;flag=1;           // flag 用来标记某一趟排序是否发生交换',
        '  while((m>0)&&(flag==1))',
        '  {',
        '    flag=0;                      // 置 0，如果本趟没有交换，就不再执行下一趟',
        '    for(j=1;j<=m;j++)',
        '      if(L.r[j].key>L.r[j+1].key)',
        '      {',
        '        flag=1;                  // 置 1，表示本趟排序发生了交换',
        '        t=L.r[j];L.r[j]=L.r[j+1];L.r[j+1]=t;  // 交换前后两个记录',
        '      }                          // if',
        '    --m;',
        '  }                              // while',
        '}'
      ];
    },
    run: function (p) {
      var n = p.arr.length, r = [null].concat(AV.S.recs(p.arr)), steps = [], passes = [];
      var m = n - 1, flag = 1, vj = '', done = n + 1, pass = 0, swaps = 0, cmps = 0;
      function S(line, say, kidSay, cls, ptr) {
        var c = cls || {};
        AV.S.range(c, done, n, 'sorted');
        steps.push({ line: line, say: say, kidSay: kidSay, main: { type: 'array', rows: [AV.S.row('L.r', r.slice(1), 1, { cls: c, ptr: ptr || {}, bars: true })] },
          panels: { vars: [['趟', pass || '—'], ['m', m], ['flag', flag], ['j', vj], ['比较次数', cmps], ['交换次数', swaps]] } });
      }
      S(3, '待排序列 ' + AV.S.seq(r, 1, n) + '。m=n-1=' + m + '，flag=1。每一趟从前往后两两比较相邻记录，逆序就交换，大的记录像石块一样沉到后面。',
        '从左到右，一次比两个相邻的数。如果左边的数更大，就把它俩换个位置。');
      while (m > 0 && flag === 1) {
        pass++; flag = 0; vj = '';
        S(6, '第 ' + pass + ' 趟：比较 r[1..' + (m + 1) + '] 里的相邻记录，先把 flag 置 0。',
          '第 ' + pass + ' 轮，从左边开始比。', {}, P('m', m));
        for (var j = 1; j <= m; j++) {
          vj = j; cmps++;
          var gt = r[j].v > r[j + 1].v;
          S(8, '比较 r[' + j + ']=' + T(r[j]) + ' 和 r[' + (j + 1) + ']=' + T(r[j + 1]) + '：' + (gt ? '前面的更大，逆序，要交换。' : '不逆序' + (r[j].v === r[j + 1].v ? '（相等不交换，所以冒泡排序稳定）' : '') + '，不交换。'),
            '比一比 ' + T(r[j]) + ' 和 ' + T(r[j + 1]) + '。' + (gt ? '左边更大。' : '这两个数不用换。'),
            C(j, 'cmp', j + 1, 'cmp'), P('j', j, 'j+1', j + 1, 'm', m));
          if (gt) {
            flag = 1; swaps++;
            var t = r[j]; r[j] = r[j + 1]; r[j + 1] = t;
            S(11, '交换后 r[' + j + ']=' + T(r[j]) + '，r[' + (j + 1) + ']=' + T(r[j + 1]) + '，flag=1。',
              '交换位置，让 ' + T(r[j + 1]) + ' 往右移。', C(j, 'key', j + 1, 'key'), P('j', j, 'j+1', j + 1, 'm', m));
          }
        }
        vj = '';
        done = m + 1;
        passes.push(AV.S.vals(r, 1, n));
        var lastPass = !(m - 1 > 0 && flag === 1);
        S(13, '第 ' + pass + ' 趟结束：' + AV.S.seq(r, 1, n) + '，' + (flag ? 'r[' + (m + 1) + ']=' + T(r[m + 1]) + ' 到了最终位置。' : '这一趟一次交换都没有（flag=0），说明已经全部有序。') + '--m 后 m=' + (m - 1) + '。' +
          (lastPass ? '' : '继续下一趟。'),
          flag ? T(r[m + 1]) + ' 已经到了最后该在的位置。' : '这一轮没有交换，数字已经排好啦。', {});
        m--;
        if (!flag) done = 1;
      }
      done = 1;
      S(15, '排序完成：' + AV.S.seq(r, 1, n) + '。共 ' + pass + ' 趟、比较 ' + cmps + ' 次、交换 ' + swaps + ' 次' + (pass < n - 1 ? '（第 ' + pass + ' 趟没有交换就提前结束了）' : '') + '。冒泡排序是稳定的，时间复杂度 O(n²)，空间复杂度 O(1)。',
        '排好啦！从左到右，数字从小到大。');
      return { steps: steps, result: { result: AV.S.vals(r, 1, n), order: AV.S.ids(r, 1, n), passes: passes } };
    }
  };
})();
