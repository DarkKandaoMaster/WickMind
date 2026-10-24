/* shell_sort：希尔排序（教材算法 8.3，ShellInsert + ShellSort）。params {arr, gaps?}（gaps 默认 5,3,1 里小于 n 的） */
(function () {
  var C = AV.S.cls, P = AV.S.ptr, T = AV.S.txt;
  function defGaps(n) { return [5, 3].filter(function (d) { return d < n; }).concat([1]); }
  function checkGaps(raw, n) {
    if (raw == null || raw === '' || (Array.isArray(raw) && !raw.length)) return defGaps(n);
    var arr = Array.isArray(raw) ? raw : String(raw).split(/[\s,，、;；]+/).filter(function (x) { return x !== ''; });
    var g = arr.map(function (x) {
      var s = String(x).trim();
      if (!/^\d+$/.test(s) || parseInt(s, 10) <= 0) throw new Error('增量要是正整数：「' + s + '」不行');
      return parseInt(s, 10);
    });
    if (g.length > 5) throw new Error('增量最多 5 个');
    for (var i = 1; i < g.length; i++) if (g[i - 1] <= g[i]) throw new Error('增量要从大到小排，例如 5, 3, 1');
    if (g[g.length - 1] !== 1) throw new Error('最后一个增量必须是 1');
    if (g[0] >= n) throw new Error('增量要小于关键字个数 ' + n);
    return g;
  }
  AV.tracers.shell_sort = {
    name: '希尔排序',
    legendItems: [['grp', '当前这一组（下标相差 dk）'], ['cmp', '正在比较'], ['key', '待插入 / 刚移动的记录']],
    title: function () { return '希尔排序'; },
    inputs: [
      { key: 'arr', type: 'nums', label: AV.S.IN.label, placeholder: '例如 49, 38, 65, 97, 76, 13, 27, 49, 55, 4', format: AV.S.IN.format },
      { key: 'gaps', type: 'nums', label: '增量序列（从大到小、最后是 1，可不填 = 5, 3, 1）', placeholder: '例如 5, 3, 1', format: AV.S.IN.format, optional: true }
    ],
    panels: function () { return [{ key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }]; },
    normalize: function (p) {
      p = p || {};
      var arr = AV.S.check(p.arr, { def: AV.S.SHELL });
      return { arr: arr, gaps: checkGaps(p.gaps, arr.length) };
    },
    code: function () {
      return [
        'void ShellInsert(SqList &L,int dk)',
        '{// 对顺序表 L 做一趟增量是 dk 的希尔插入排序',
        '  for(i=dk+1;i<=L.length;++i)',
        '    if(L.r[i].key<L.r[i-dk].key)       // 需将 L.r[i] 插入有序增量子表',
        '    {',
        '      L.r[0]=L.r[i];                   // 暂存在 r[0] 中',
        '      for(j=i-dk;j>0&&L.r[0].key<L.r[j].key;j-=dk)',
        '        L.r[j+dk]=L.r[j];              // 记录后移，直到找到插入位置',
        '      L.r[j+dk]=L.r[0];                // 将 r[0] 即原 r[i] 插入正确位置',
        '    }                                  // if',
        '}',
        'void ShellSort(SqList &L,int dt[],int t)',
        '{// 按增量序列 dt[0..t-1] 对顺序表 L 进行 t 趟希尔排序',
        '  for(k=0;k<t;++k)',
        '    ShellInsert(L,dt[k]);              // 一趟增量为 dt[k] 的希尔插入排序',
        '}'
      ];
    },
    run: function (p) {
      var n = p.arr.length, r = [null].concat(AV.S.recs(p.arr)), steps = [], passes = [];
      var vdk = '', vi = '', vj = '';
      function S(line, say, cls, ptr, grp) {
        var c = cls || {};
        if (grp != null && vdk) for (var k = 1; k <= n; k++) if (!c[k] && k % vdk === grp % vdk) c[k] = 'grp';
        if (!c[0] && r[0]) c[0] = 'dim';
        steps.push({ line: line, say: say, main: { type: 'array', rows: [AV.S.row('L.r', r, 0, { cls: c, ptr: ptr || {}, bars: true, sent: true })] },
          panels: { vars: [['增量序列', p.gaps.join(', ')], ['dk', vdk], ['i', vi], ['j', vj], ['r[0]', r[0] ? T(r[0]) : '—']] } });
      }
      function members(i, dk) { var out = []; for (var k = ((i - 1) % dk) + 1; k <= n; k += dk) out.push(T(r[k])); return out.join(' '); }
      S(12, '待排序列 ' + AV.S.seq(r, 1, n) + '，增量序列 ' + p.gaps.join('、') + '：先按大增量把相隔 dk 的记录分成一组、组内直接插入排序，再逐步缩小增量，最后 dk=1 对全体做一次直接插入排序。');
      p.gaps.forEach(function (dk, t) {
        vdk = dk; vi = vj = '';
        S(15, '第 ' + (t + 1) + ' 趟：dk=' + dk + '，下标相差 ' + dk + ' 的记录分在同一组，共 ' + dk + ' 组' + (dk === 1 ? '（就是对整个序列做直接插入排序）' : '') + '。r[0] 在这里只是暂存单元，不是监视哨。');
        for (var i = dk + 1; i <= n; i++) {
          vi = i; vj = '';
          var lt = r[i].v < r[i - dk].v;
          S(4, 'i=' + i + '：所在组 {' + members(i, dk) + '}；比较 r[' + i + ']=' + T(r[i]) + ' 和同组前一个 r[' + (i - dk) + ']=' + T(r[i - dk]) + '：' +
            (lt ? '更小，要在组内往前插。' : '不小于它，不用动。'), C(i, 'cmp', i - dk, 'cmp'), P('i', i), i);
          if (!lt) continue;
          r[0] = r[i];
          S(6, '把 r[' + i + ']=' + T(r[0]) + ' 暂存到 r[0]。', C(0, 'key', i, 'dim'), P('i', i), i);
          var j = i - dk;
          for (;;) {
            vj = j;
            if (j <= 0) { S(7, 'j=' + j + ' ≤ 0，已经越过这一组的第一个记录，循环结束，插入位置是 j+dk=' + (j + dk) + '。', C(0, 'key'), P('i', i), i); break; }
            var go = r[0].v < r[j].v;
            S(7, 'j=' + j + '：比较 r[0]=' + T(r[0]) + ' 和 r[' + j + ']=' + T(r[j]) + '：' + (go ? '更小，r[' + j + '] 后移 dk 位。' : '不小于它，插入位置是 j+dk=' + (j + dk) + '。'),
              C(0, 'key', j, 'cmp'), P('i', i, 'j', j), i);
            if (!go) break;
            r[j + dk] = r[j];
            S(8, 'r[' + j + ']=' + T(r[j]) + ' 后移到 r[' + (j + dk) + ']。', C(0, 'key', j + dk, 'key'), P('i', i, 'j', j), i);
            j -= dk;
          }
          r[j + dk] = r[0];
          S(9, '把 r[0]=' + T(r[0]) + ' 放进 r[' + (j + dk) + ']，这一组现在是 {' + members(i, dk) + '}。', C(j + dk, 'key'), P('i', i), i);
        }
        vi = vj = '';
        passes.push(AV.S.vals(r, 1, n));
        S(11, '增量 dk=' + dk + ' 这一趟结束：' + AV.S.seq(r, 1, n) + '。' + (dk > 1 ? '每组内部已有序，整个序列更接近有序了。' : ''), {});
      });
      vdk = '';
      var stableBroken = false, last = {};
      for (var k = 1; k <= n; k++) { var key = r[k].v; if (last[key] != null && last[key] > r[k].id) stableBroken = true; last[key] = r[k].id; }
      S(16, '排序完成：' + AV.S.seq(r, 1, n) + '。记录跳跃式移动，希尔排序是不稳定的' + (stableBroken ? '（本例中相同关键字的先后次序就变了，看带 * 的那个）' : '') + '；时间复杂度和增量序列有关（约 n^1.3），空间复杂度 O(1)。');
      return { steps: steps, result: { result: AV.S.vals(r, 1, n), order: AV.S.ids(r, 1, n), passes: passes } };
    }
  };
})();
