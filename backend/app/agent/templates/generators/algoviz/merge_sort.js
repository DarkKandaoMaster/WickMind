/* merge_sort：2-路归并排序（教材算法 8.10 Merge + 8.11 MSort，递归分治）。params {arr}（默认例 8.8 的 7 个关键字）
 * 画法：上一行是序列（每次 Merge 完把 T[low..high] 写回，方便看每一层的结果），下一行是 Merge 正在填的 T。 */
(function () {
  var C = AV.S.cls, P = AV.S.ptr, T = AV.S.txt;
  AV.tracers.merge_sort = {
    name: '2-路归并排序',
    legendItems: [['grp', '正在归并的两段'], ['cmp', '正在比较 R[i]、R[j]'], ['key', '刚放进 T 的记录'], ['sorted', '已归并好的段']],
    title: function () { return '2-路归并排序'; },
    inputs: [{ key: 'arr', type: 'nums', label: AV.S.IN.label, placeholder: '例如 49, 38, 65, 97, 76, 13, 27', format: AV.S.IN.format }],
    panels: function () {
      return [
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' },
        { key: 'calls', title: '递归调用（左边最外层，最右边是正在执行的）', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) { p = p || {}; return { arr: AV.S.check(p.arr, { def: AV.S.MERGE }) }; },
    code: function () {
      return [
        'void Merge(RedType R[],RedType T[],int low,int mid,int high)',
        '{// 将有序表 R[low..mid] 和 R[mid+1..high] 归并为有序表 T[low..high]',
        '  i=low;j=mid+1;k=low;',
        '  while(i<=mid&&j<=high)           // 将 R 中记录由小到大地并入 T 中',
        '  {',
        '    if(R[i].key<=R[j].key) T[k++]=R[i++];',
        '    else T[k++]=R[j++];',
        '  }                                // while',
        '  while(i<=mid) T[k++]=R[i++];     // 将剩余的 R[i..mid] 复制到 T 中',
        '  while(j<=high) T[k++]=R[j++];    // 将剩余的 R[j..high] 复制到 T 中',
        '}',
        'void MSort(RedType R[],RedType T[],int low,int high)',
        '{// R[low..high] 归并排序后放入 T[low..high] 中',
        '  if(low==high) T[low]=R[low];',
        '  else',
        '  {',
        '    mid=(low+high)/2;              // 将当前序列一分为二，求出分裂点 mid',
        '    S=new RedType[MAXSIZE];',
        '    MSort(R,S,low,mid);            // 对 R[low..mid] 递归归并排序，结果放入 S[low..mid]',
        '    MSort(R,S,mid+1,high);         // 对 R[mid+1..high] 递归归并排序，结果放入 S[mid+1..high]',
        '    Merge(S,T,low,mid,high);       // 将 S[low..mid] 和 S[mid+1..high] 归并到 T[low..high]',
        '  }                                // else',
        '}'
      ];
    },
    run: function (p) {
      var n = p.arr.length, r = [null].concat(AV.S.recs(p.arr)), t = [], steps = [], passes = [], merges = [], calls = [];
      var spans = [], vlow = '', vmid = '', vhigh = '', vi = '', vj = '', vk = '', sortedSeg = {};
      for (var q = 0; q <= n; q++) t.push(null);
      function S(line, say, c1, c2, p1, p2) {
        var c = c1 || {};
        for (var k in sortedSeg) if (!c[k]) c[k] = 'sorted';
        var rows = [AV.S.row('R', r.slice(1), 1, { cls: c, ptr: p1 || {}, bars: true, spans: spans.slice() }),
          AV.S.row('T', t.slice(1), 1, { cls: c2 || {}, ptr: p2 || {} })];
        steps.push({ line: line, say: say, main: { type: 'array', rows: rows, spanRoom: true },
          panels: { vars: [['low', vlow], ['mid', vmid], ['high', vhigh], ['i', vi], ['j', vj], ['k', vk]], calls: calls.slice() } });
      }
      function band(a, b, c) { c = c || {}; for (var k = a; k <= b; k++) if (!c[k]) c[k] = 'grp'; return c; }
      function merge(low, mid, high) {
        var i = low, j = mid + 1, k = low;
        vi = i; vj = j; vk = k;
        spans = [{ from: low, to: mid, text: 'R[' + low + '..' + mid + ']' }, { from: mid + 1, to: high, text: 'R[' + (mid + 1) + '..' + high + ']', alt: true }];
        S(3, 'Merge(' + low + ',' + mid + ',' + high + ')：把有序的 ' + AV.S.seq(r, low, mid) + ' 和 ' + AV.S.seq(r, mid + 1, high) + ' 归并到 T[' + low + '..' + high + ']。i=' + i + '，j=' + j + '，k=' + k + '。',
          band(low, high), {}, P('i', i, 'j', j), P('k', k));
        while (i <= mid && j <= high) {
          var takeI = r[i].v <= r[j].v, a = T(r[i]), b = T(r[j]);
          var from = takeI ? i : j;
          t[k] = r[from];
          var say = '比较 R[' + i + ']=' + a + ' 和 R[' + j + ']=' + b + '：' + (takeI ? a + (r[i].v === r[j].v ? ' 与它相等，取前一段的（“<=” 保证稳定）' : ' 较小') : b + ' 较小') + '，放进 T[' + k + ']。';
          var c1 = band(low, high, C(i, 'cmp', j, 'cmp'));
          var ii = i, jj = j, kk = k;
          if (takeI) i++; else j++;
          k++;
          vi = i; vj = j; vk = k;
          S(takeI ? 6 : 7, say, c1, C(kk, 'key'), P('i', ii, 'j', jj), P('k', kk));
        }
        if (i <= mid) {
          var rest = AV.S.seq(r, i, mid), k0 = k;
          while (i <= mid) t[k++] = r[i++];
          vi = i; vk = k;
          S(9, '后一段已经取完，把前一段剩下的 ' + rest + ' 依次复制到 T[' + k0 + '..' + (k - 1) + ']。', band(low, high), AV.S.range({}, k0, k - 1, 'key'), P('i', i - 1), {});
        }
        if (j <= high) {
          var rest2 = AV.S.seq(r, j, high), k1 = k;
          while (j <= high) t[k++] = r[j++];
          vj = j; vk = k;
          S(10, '前一段已经取完，把后一段剩下的 ' + rest2 + ' 依次复制到 T[' + k1 + '..' + (k - 1) + ']。', band(low, high), AV.S.range({}, k1, k - 1, 'key'), P('j', j - 1), {});
        }
        for (var w = low; w <= high; w++) { r[w] = t[w]; t[w] = null; sortedSeg[w] = 1; }
        spans = [{ from: low, to: high, text: '有序段 [' + low + '..' + high + ']' }];
        vi = vj = vk = '';
        passes.push(AV.S.vals(r, 1, n)); merges.push([low, mid, high]);
        S(11, '归并完成：T[' + low + '..' + high + '] = ' + AV.S.seq(r, low, high) + '（图上写回到这一段，它就是上一层要用的有序子序列）。', {}, {});
      }
      function msort(low, high) {
        calls.push('MSort(' + low + ',' + high + ')');
        vlow = low; vhigh = high; vmid = '';
        if (low === high) {
          spans = [{ from: low, to: low, text: '[' + low + ']' }];
          sortedSeg[low] = 1;
          S(14, 'MSort(' + low + ',' + high + ')：只有一个记录 ' + T(r[low]) + '，本身就有序，直接放进 T[' + low + ']。', C(low, 'grp'), {}, P('low', low));
        } else {
          var mid = Math.floor((low + high) / 2);
          vmid = mid;
          spans = [{ from: low, to: mid, text: '[' + low + '..' + mid + ']' }, { from: mid + 1, to: high, text: '[' + (mid + 1) + '..' + high + ']', alt: true }];
          for (var k = low; k <= high; k++) delete sortedSeg[k];
          S(17, 'MSort(' + low + ',' + high + ')：mid=(' + low + '+' + high + ')/2=' + mid + '，一分为二：先排 [' + low + '..' + mid + ']，再排 [' + (mid + 1) + '..' + high + ']，最后归并。',
            band(low, high), {}, P('low', low, 'mid', mid, 'high', high));
          msort(low, mid);
          msort(mid + 1, high);
          vlow = low; vhigh = high; vmid = mid;
          calls.push('Merge(' + low + ',' + mid + ',' + high + ')');
          merge(low, mid, high);
          calls.pop();
        }
        calls.pop();
      }
      S(12, '待排序列 ' + AV.S.seq(r, 1, n) + '。调用 MSort(L.r,L.r,1,' + n + ')：把序列一分为二、分别递归排序、再把两个有序子序列归并（分治）。');
      sortedSeg = {};
      msort(1, n);
      spans = []; vlow = vmid = vhigh = '';
      S(23, '排序完成：' + AV.S.seq(r, 1, n) + '。共归并 ' + merges.length + ' 次，递归深度 ⌈log₂n⌉=' + Math.ceil(Math.log(n) / Math.log(2)) + ' 层；每层比较不超过 n 次，时间复杂度 O(n log n)；需要和 n 等长的辅助空间 O(n)；稳定。');
      return { steps: steps, result: { result: AV.S.vals(r, 1, n), order: AV.S.ids(r, 1, n), passes: passes, merges: merges } };
    }
  };
})();
