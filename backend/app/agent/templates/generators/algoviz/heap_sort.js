/* heap_sort：堆排序（教材算法 8.7 筛选法 HeapAdjust、8.8 建初堆、8.9 HeapSort）——完全二叉树 + 数组双视图。params {arr}
 * HeapAdjust 里 rc 暂存、沿较大的孩子往下“筛”：图上把 rc 画在它当前所在的空位 s 上（数组里那一格实际是旧值，筛完才写入）。 */
(function () {
  var C = AV.S.cls, P = AV.S.ptr, T = AV.S.txt;
  AV.tracers.heap_sort = {
    name: '堆排序',
    legend: { cur: 'rc 所在的位置 s', hl: '正在比较的孩子', vis: '已排好序（不在堆里）' },
    title: function () { return '堆排序'; },
    inputs: [AV.S.IN],
    panels: function () {
      return [
        { key: 'arr', title: '数组 L.r[1..n]（与左边的完全二叉树一一对应：结点下面的小字是下标）', kind: 'array', place: 'bottom' },
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }
      ];
    },
    normalize: function (p) { p = p || {}; return { arr: AV.S.check(p.arr) }; },
    code: function () {
      return [
        'void HeapAdjust(SqList &L,int s,int m)',
        '{// r[s+1..m] 已是堆，将 r[s..m] 调整为以 r[s] 为根的大根堆',
        '  rc=L.r[s];',
        '  for(j=2*s;j<=m;j*=2)              // 沿 key 较大的孩子结点向下筛选',
        '  {',
        '    if(j<m&&L.r[j].key<L.r[j+1].key) ++j;  // j 为 key 较大的记录的下标',
        '    if(rc.key>=L.r[j].key) break;    // rc 应插入在位置 s 上',
        '    L.r[s]=L.r[j];s=j;',
        '  }',
        '  L.r[s]=rc;                         // 插入',
        '}',
        'void CreatHeap(SqList &L)',
        '{// 把无序序列 L.r[1..n] 建成大根堆',
        '  n=L.length;',
        '  for(i=n/2;i>0;--i)                 // 反复调用 HeapAdjust',
        '    HeapAdjust(L,i,n);',
        '}',
        'void HeapSort(SqList &L)',
        '{// 对顺序表 L 进行堆排序',
        '  CreatHeap(L);                      // 把无序序列建成大根堆',
        '  for(i=L.length;i>1;--i)',
        '  {',
        '    x=L.r[1];                        // 堆顶和未排序子序列 r[1..i] 的最后一个互换',
        '    L.r[1]=L.r[i];',
        '    L.r[i]=x;',
        '    HeapAdjust(L,1,i-1);             // 将 r[1..i-1] 重新调整为大根堆',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var n = p.arr.length, r = [null].concat(AV.S.recs(p.arr)), steps = [], passes = [];
      var heapEnd = n, vi = '', vs = '', vj = '', vrc = '', vm = '', phase = '建初堆';
      function roots() {
        var nodes = {};
        for (var k = n; k >= 1; k--) nodes[k] = { id: 'p' + k, label: T(r[k]), sub: String(k), l: nodes[2 * k] || null, r: nodes[2 * k + 1] || null };
        return [nodes[1]];
      }
      function S(line, say, o) {
        o = o || {};
        var vis = [], c = {};
        for (var k = heapEnd + 1; k <= n; k++) { vis.push('p' + k); c[k] = 'sorted'; }
        (o.hl || []).forEach(function (k) { c[k] = 'cmp'; });
        if (o.cur) c[o.cur] = 'key';
        steps.push({ line: line, say: say,
          tree: { roots: roots(), current: o.cur ? 'p' + o.cur : null, visited: vis, highlight: (o.hl || []).map(function (k) { return 'p' + k; }) },
          panels: {
            arr: { type: 'array', rows: [AV.S.row('L.r', r.slice(1), 1, { cls: c, ptr: o.ptr || {} })] },
            vars: [['阶段', phase], ['i', vi], ['s', vs], ['j', vj], ['m', vm], ['rc', vrc]]
          } });
      }
      // HeapAdjust：rc 画在空位 s 上
      function adjust(s, m) {
        var rc = r[s]; vrc = T(rc); vs = s; vm = m; vj = '';
        S(3, 'HeapAdjust(L,' + s + ',' + m + ')：r[' + (s + 1) + '..' + m + '] 已满足堆的定义，把 rc=r[' + s + ']=' + vrc + ' 暂存，从 s=' + s + ' 往下筛。', { cur: s, ptr: P('s', s) });
        var j = 2 * s;
        while (j <= m) {
          vj = j;
          if (j < m) {
            var pick = r[j].v < r[j + 1].v ? j + 1 : j;
            S(6, 'r[' + s + '] 的孩子 r[' + j + ']=' + T(r[j]) + '、r[' + (j + 1) + ']=' + T(r[j + 1]) + '，较大的是 r[' + pick + ']' + (pick === j + 1 ? '，++j。' : '。'), { cur: s, hl: [j, j + 1], ptr: P('s', s, 'j', pick) });
            j = pick; vj = j;
          } else {
            S(6, 'r[' + s + '] 只有左孩子 r[' + j + ']=' + T(r[j]) + '（j=m）。', { cur: s, hl: [j], ptr: P('s', s, 'j', j) });
          }
          if (rc.v >= r[j].v) {
            S(7, 'rc=' + vrc + ' ≥ r[' + j + ']=' + T(r[j]) + '，以 s=' + s + ' 为根的子树已经是堆，break。', { cur: s, hl: [j], ptr: P('s', s, 'j', j) });
            break;
          }
          r[s] = r[j]; r[j] = rc;    // 画法：较大的孩子上移，rc 下到 j（真实代码里 r[j] 此时还是旧值，最后才写 rc）
          S(8, 'rc=' + vrc + ' < r[' + j + ']，把较大的孩子 ' + T(r[s]) + ' 上移到 r[' + s + ']，s=j=' + j + '，rc 继续往下筛。', { cur: j, hl: [s], ptr: P('s', j) });
          s = j; vs = s; j *= 2;
        }
        r[s] = rc; vj = '';
        S(10, '把 rc=' + vrc + ' 放进 r[' + s + ']，这次筛选结束，r[1..' + m + '] = ' + AV.S.seq(r, 1, m) + '。', { cur: s, ptr: P('s', s) });
        vs = vrc = vm = '';
      }
      S(13, '待排序列 ' + AV.S.seq(r, 1, n) + '，把 r[1..' + n + '] 看成一棵完全二叉树（结点 i 的孩子是 2i、2i+1）。先建初堆：从最后一个非终端结点 ⌊n/2⌋=' + Math.floor(n / 2) + ' 开始，依次往前筛选。', {});
      for (var i = Math.floor(n / 2); i > 0; i--) {
        vi = i;
        S(15, '建初堆：i=' + i + '，对以 r[' + i + ']=' + T(r[i]) + ' 为根的子树调用 HeapAdjust(L,' + i + ',' + n + ')。', { cur: i, ptr: P('i', i) });
        adjust(i, n);
      }
      vi = '';
      passes.push(AV.S.vals(r, 1, n));
      S(20, '初堆建好了：' + AV.S.seq(r, 1, n) + '。每个结点都不小于它的孩子，堆顶 r[1]=' + T(r[1]) + ' 是最大值。', {});
      phase = '排序';
      for (var t = n; t > 1; t--) {
        vi = t;
        var top = T(r[1]), last = T(r[t]);
        var x = r[1]; r[1] = r[t]; r[t] = x;
        heapEnd = t - 1;
        S(25, 'i=' + t + '：堆顶 ' + top + ' 和未排序部分的最后一个 r[' + t + ']=' + last + ' 互换，' + top + ' 到了最终位置 r[' + t + ']，堆缩小为 r[1..' + (t - 1) + ']。', { cur: 1, hl: [t], ptr: P('i', t) });
        if (t - 1 >= 1) adjust(1, t - 1);
        passes.push(AV.S.vals(r, 1, n));
      }
      heapEnd = 0; vi = ''; phase = '完成';
      S(28, '排序完成：' + AV.S.seq(r, 1, n) + '。建初堆比较次数不超过 4n，每次重建堆不超过 2⌊log₂n⌋ 次比较，最坏情况下也是 O(n log n)；空间 O(1)；不稳定。', {});
      return { steps: steps, result: { result: AV.S.vals(r, 1, n), order: AV.S.ids(r, 1, n), passes: passes } };
    }
  };
})();
