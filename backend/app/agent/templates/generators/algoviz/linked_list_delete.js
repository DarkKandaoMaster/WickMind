/* linked_list_delete：单链表的删除（教材算法 2.10，带头结点；循环条件是 p->next 非空）。params {list, i} */
(function () {
  AV.tracers.linked_list_delete = {
    name: '单链表的删除（算法 2.10）',
    legendItems: [['cur', 'p 指向的结点'], ['del', '被删结点 *q'], ['ehl', '正在看的指针'], ['etree', '改接后的指针']],
    title: function () { return '单链表的删除'; },
    inputs: [
      { key: 'list', type: 'text', label: '单链表的元素（1～8 个，空格或逗号分隔，每个 1～4 个字符）', placeholder: '例如 a b c d e', format: function (v) { return Array.isArray(v) ? v.join(' ') : String(v); } },
      { key: 'i', type: 'text', label: '删除第几个结点 i（合法范围 1～n）', placeholder: '例如 3' }
    ],
    panels: function () { return [{ key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }]; },
    normalize: function (p) {
      p = p || {};
      var lst = AV.L.list(p.list), n = lst.length;
      return { list: lst, i: AV.L.empty(p.i) ? Math.min(3, n) : AV.L.int(p.i, 0, 20, '位置 i') };
    },
    code: function () {
      return [
        'Status ListDelete(LinkList &L,int i)',
        '{// 在带头结点的单链表 L 中，删除第 i 个元素',
        '  p=L;j=0;',
        '  while((p->next) && (j<i-1))         // 查找第 i-1 个结点，p 指向该结点',
        '    {p=p->next; ++j;}',
        '  if(!(p->next)||(j>i-1)) return ERROR;// 当 i>n 或 i<1 时，删除位置不合理',
        '  q=p->next;                          // 临时保存被删结点的地址以备释放',
        '  p->next=q->next;                    // 改变删除结点前驱结点的指针域',
        '  delete q;                           // 释放删除结点的空间',
        '  return OK;',
        '}'
      ];
    },
    run: function (pr) {
      var lst = pr.list, n = lst.length, i = pr.i, steps = [];
      var ids = ['H'].concat(lst.map(function (_, k) { return 'n' + (k + 1); }));
      var p = 0, j = 0, q = null;
      function name(k) { return k === 0 ? '头结点' : '第 ' + k + ' 个结点 ' + lst[k - 1]; }
      function vars() { return [['i', i], ['j', j], ['p', name(p)], ['q', q == null ? '' : name(q)]]; }
      function main(opt) {
        opt = opt || {};
        var nd = { H: { head: true } };
        lst.forEach(function (v, k) { nd['n' + (k + 1)] = { t: v }; });
        if (opt.cur != null) nd[ids[opt.cur]].c = 'cur';
        if (q != null) nd[ids[q]].c = 'del';
        var links = ids.map(function (id, k) { return [id, k + 1 < ids.length ? ids[k + 1] : null, opt.hl === k ? 'hl' : '']; });
        var ptr = { L: 'H' };
        if (opt.cur != null) ptr.p = ids[opt.cur];
        if (q != null) ptr.q = ids[q];
        return { type: 'llist', row: ids.slice(), below: null, nodes: nd, links: links, ptr: ptr };
      }
      function S(line, say, m, v) { steps.push({ line: line, say: say, main: m, panels: { vars: v || vars() } }); }
      S(1, '删除带头结点的单链表 (' + lst.join(', ') + ') 的第 ' + i + ' 个结点。合法位置只有 1～' + n + '（n 个）；要改的是第 i-1 个结点的指针域，所以先找第 i-1 个结点。', main(), [['i', i], ['表长 n', n]]);
      S(3, 'p=L：p 指向头结点，j=0。', main({ cur: 0 }));
      while (p < n && j < i - 1) {
        S(4, 'p->next 非空，且 j=' + j + ' < i-1=' + (i - 1) + '，继续向后找。', main({ cur: p, hl: p }));
        p++; j++;
        S(5, 'p=p->next，++j：p 移到' + name(p) + '，j=' + j + '。', main({ cur: p }));
      }
      if (p >= n) {
        S(4, 'p->next 为空（p 已是尾结点），循环结束。', main({ cur: p, hl: p }));
        S(6, '!(p->next) 成立：没有第 i 个结点（i=' + i + ' > n=' + n + '），删除位置不合理，返回 ERROR，链表不变。注意这里的循环条件用 p->next 而不是 p：否则 i=n+1 时会去引用空指针。', main({ cur: p }));
        return { steps: steps, result: { result: lst.slice(), ok: false, deleted: null } };
      }
      S(4, j >= i - 1 && i - 1 >= 0 ? 'j=' + j + ' 已经等于 i-1，循环结束，p 指向' + name(p) + '（第 i-1 个结点）。' : 'j=0 不小于 i-1=' + (i - 1) + '，一次也不循环。', main({ cur: p }));
      if (j > i - 1) {
        S(6, 'j=' + j + ' > i-1=' + (i - 1) + '：i<1，删除位置不合理，返回 ERROR，链表不变。', main({ cur: p }));
        return { steps: steps, result: { result: lst.slice(), ok: false, deleted: null } };
      }
      S(6, 'p->next 非空且 j 不大于 i-1，位置合法。', main({ cur: p, hl: p }));
      q = p + 1;
      S(7, 'q=p->next：用 q 临时保存被删结点（' + name(q) + '）的地址，删掉之后还要释放它。', main({ cur: p }));
      var m8 = main({ cur: p });
      var after = q + 1 < ids.length ? ids[q + 1] : null;
      m8.links[p] = [ids[p], after, 'new'];
      m8.links[q] = [ids[q], after, after ? 'cut' : ''];
      S(8, 'p->next=q->next：' + name(p) + ' 的指针域直接指向' + (after ? '结点 ' + lst[q] + '（被删结点的后继）' : 'NULL（删的是尾结点，p 成为新的尾结点）') + '，' + lst[q - 1] + ' 就从链上摘下来了。', m8);
      var res = lst.slice(0, q - 1).concat(lst.slice(q));
      var del = lst[q - 1];
      var ids2 = ids.filter(function (_, k) { return k !== q; });
      var nd2 = { H: { head: true } };
      ids2.forEach(function (id, k) { if (k) nd2[id] = { t: res[k - 1] }; });
      nd2[ids[p]].c = 'cur';
      var lk2 = ids2.map(function (id, k) { return [id, k + 1 < ids2.length ? ids2[k + 1] : null, k === p ? 'new' : '']; });
      q = null;
      S(9, 'delete q：释放被删结点 ' + del + ' 的空间。', { type: 'llist', row: ids2, below: null, nodes: nd2, links: lk2, ptr: { L: 'H', p: ids[p] } },
        [['i', i], ['j', j], ['p', name(p)], ['删除的元素', del]]);
      nd2[ids[p]].c = '';
      S(10, '删除完成，返回 OK：(' + (res.join(', ') || '空表') + ')。只改了一个指针；但要先顺链找第 i-1 个结点，时间复杂度 O(n)。',
        { type: 'llist', row: ids2, below: null, nodes: nd2, links: ids2.map(function (id, k) { return [id, k + 1 < ids2.length ? ids2[k + 1] : null, '']; }), ptr: { L: 'H' } },
        [['i', i], ['删除的元素', del], ['表长', res.length]]);
      return { steps: steps, result: { result: res, ok: true, deleted: del } };
    }
  };
})();
