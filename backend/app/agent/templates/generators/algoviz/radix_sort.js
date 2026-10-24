/* radix_sort：链式基数排序（教材算法 8.12，LSD：每一位先分配到 10 个链队列，再按 0..9 收集）。params {arr}（0～999，默认图 8.15 的 10 个） */
(function () {
  var C = AV.S.cls, P = AV.S.ptr;
  var PLACE = ['个位', '十位', '百位'];
  AV.tracers.radix_sort = {
    name: '链式基数排序',
    legendItems: [['key', '正在分配的记录（p 指向它）'], ['dim', '已分配到队列'], ['sorted', '排序完成']],
    title: function () { return '链式基数排序'; },
    inputs: [{ key: 'arr', type: 'nums', label: '待排序的关键字（2～16 个 0～999 的整数，逗号或空格分隔）', placeholder: '例如 278, 109, 63, 930, 589, 184, 505, 269, 8, 83', format: AV.S.IN.format }],
    panels: function () {
      return [
        { key: 'bk', title: '10 个链队列（f[j] 队头在上，e[j] 队尾在下）', kind: 'buckets', place: 'bottom' },
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }
      ];
    },
    normalize: function (p) { p = p || {}; return { arr: AV.S.check(p.arr, { lo: 0, hi: 999, def: AV.S.RADIX }) }; },
    code: function () {
      return [
        'void Distribute(SLCell &r,int i,ArrType &f,ArrType &e)',
        '{// 按第 i 个关键字 keys[i] 建立 RADIX 个子表',
        '  for(j=0;j<RADIX;++j) f[j]=0;     // 各子表初始化为空表',
        '  for(p=r[0].next;p;p=r[p].next)',
        '  {',
        '    j=ord(r[p].keys[i]);            // 取第 i 个关键字，映射到 [0..RADIX-1]',
        '    if(!f[j]) f[j]=p;',
        '    else r[e[j]].next=p;',
        '    e[j]=p;                         // 将 p 所指的结点插入第 j 个子表',
        '  }',
        '}',
        'void Collect(SLCell &r,int i,ArrType f,ArrType e)',
        '{// 按 keys[i] 自小至大将 f[0..RADIX-1] 所指各子表依次链接成一个链表',
        '  for(j=0;!f[j];j=succ(j));        // 找第一个非空子表',
        '  r[0].next=f[j];t=e[j];',
        '  while(j<RADIX)',
        '  {',
        '    for(j=succ(j);j<RADIX-1&&!f[j];j=succ(j));  // 找下一个非空子表',
        '    if(f[j]){r[t].next=f[j];t=e[j];}  // 链接两个非空子表',
        '  }',
        '  r[t].next=0;                     // t 指向最后一个非空子表中的最后一个结点',
        '}',
        'void RadixSort(SLList &L)',
        '{// 对 L 做基数排序，使 L 成为按关键字自小到大的有序静态链表，L.r[0] 为头结点',
        '  for(i=0;i<L.recnum;++i) L.r[i].next=i+1;',
        '  L.r[L.recnum].next=0;            // 将 L 改造为静态链表',
        '  for(i=0;i<L.keynum;++i)          // 按最低位优先依次对各关键字进行分配和收集',
        '  {',
        '    Distribute(L.r,i,f,e);         // 第 i 趟分配',
        '    Collect(L.r,i,f,e);            // 第 i 趟收集',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var n = p.arr.length, recs = AV.S.recs(p.arr), steps = [], passes = [];
      var d = Math.max(String(Math.max.apply(null, p.arr)).length, 1);
      var order = recs.slice(), queues = null, digit = null, vi = '', vj = '', allDone = false;
      function txt(x) { return AV.S.txt(x, d); }
      function list(xs) { return xs.map(txt).join(' → '); }
      function S(line, say, cls, ptr, fresh) {
        var c = cls || {};
        if (allDone) for (var k = 0; k < n; k++) c[k + 1] = 'sorted';
        var row = AV.S.row('链表', order, 1, { cls: c, ptr: ptr || {}, pad: d, digit: digit });
        var bk = queues ? { heads: queues.map(function (_, j) { return String(j); }), cols: queues.map(function (q) { return q.map(txt); }), on: vj === '' ? null : vj, fresh: fresh || null } : null;
        steps.push({ line: line, say: say, main: { type: 'array', rows: [row] },
          panels: { bk: bk, vars: [['关键字位数 d', d], ['第几趟', vi === '' ? '—' : (vi + 1) + '（' + PLACE[vi] + '）'], ['j', vj]] } });
      }
      S(25, '待排关键字 ' + list(order) + '：都看成 ' + d + ' 位十进制数（不足补 0），先用静态链表把记录串起来。基数排序不比较关键字，而是按' + (d > 1 ? '个位、十位' + (d > 2 ? '、百位' : '') : '个位') + '依次“分配 + 收集”。');
      for (var i = 0; i < d; i++) {
        vi = i; vj = ''; digit = i;
        queues = []; for (var j = 0; j < 10; j++) queues.push([]);
        S(3, '第 ' + (i + 1) + ' 趟分配（按' + PLACE[i] + '）：f[0..9] 全部置空，10 个队列都是空的。', {});
        var placed = {};
        for (var k = 0; k < order.length; k++) {
          var rec = order[k], dj = Math.floor(rec.v / Math.pow(10, i)) % 10;
          vj = dj;
          queues[dj].push(rec);
          placed[k + 1] = 1;
          var c = {}; for (var q in placed) c[q] = 'dim'; c[k + 1] = 'key';
          S(9, 'p 指向 ' + txt(rec) + '，' + PLACE[i] + '是 ' + dj + '，插到第 ' + dj + ' 个队列的队尾' + (queues[dj].length === 1 ? '（原来是空队列，f[' + dj + ']=e[' + dj + ']=p）' : '（r[e[' + dj + ']].next=p，e[' + dj + ']=p）') + '。',
            c, P('p', k + 1), [dj, queues[dj].length - 1]);
        }
        vj = '';
        order = [].concat.apply([], queues);
        var nonEmpty = queues.map(function (q, j) { return q.length ? j : -1; }).filter(function (j) { return j >= 0; });
        S(19, '第 ' + (i + 1) + ' 趟收集：按 0→9 把非空队列（' + nonEmpty.join('、') + '）首尾相连，得到 ' + list(order) + '。' + (i + 1 < d ? '现在按' + PLACE[i] + '有序，' + PLACE[i] + '相同的保持原来的先后次序。' : ''), {});
        passes.push(order.map(function (x) { return x.v; }));
      }
      queues = null; digit = null; vi = ''; allDone = true;
      S(31, '排序完成：' + list(order) + '。共 ' + d + ' 趟分配和收集，每趟分配 O(n)、收集 O(rd)，时间复杂度 O(d(n+rd))；辅助空间 2rd 个队列指针 + n 个 next，O(n+rd)；稳定（每趟都保持同一队列里原来的先后次序）。');
      return { steps: steps, result: { result: order.map(function (x) { return x.v; }), order: order.map(function (x) { return x.id; }), passes: passes } };
    }
  };
})();
