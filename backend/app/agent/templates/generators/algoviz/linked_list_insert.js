/* linked_list_insert：单链表的插入（教材算法 2.9，带头结点；p 从头结点出发找第 i-1 个结点）。params {list, i, e} */
(function () {
  AV.tracers.linked_list_insert = {
    name: '单链表的插入（算法 2.9）',
    legendItems: [['cur', 'p 指向的结点'], ['new', '新结点 *s / 新接上的指针'], ['ehl', '正在看的指针']],
    title: function () { return '单链表的插入'; },
    inputs: [
      { key: 'list', type: 'text', label: '单链表的元素（1～8 个，空格或逗号分隔，每个 1～4 个字符）', placeholder: '例如 a b c d e', format: function (v) { return Array.isArray(v) ? v.join(' ') : String(v); } },
      { key: 'i', type: 'text', label: '插入位置 i（合法范围 1～n+1）', placeholder: '例如 3' },
      { key: 'e', type: 'text', label: '插入的元素 e（1～4 个字符）', placeholder: '例如 x' }
    ],
    panels: function () { return [{ key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }]; },
    normalize: function (p) {
      p = p || {};
      var lst = AV.L.list(p.list), n = lst.length;
      var i = AV.L.empty(p.i) ? Math.min(3, n + 1) : AV.L.int(p.i, 0, 20, '位置 i');
      var e = AV.L.empty(p.e) ? 'x' : AV.L.item(String(p.e).trim(), '插入的元素 e');
      return { list: lst, i: i, e: e };
    },
    code: function () {
      return [
        'Status ListInsert(LinkList &L,int i,ElemType e)',
        '{// 在带头结点的单链表 L 中第 i 个位置插入值为 e 的新结点',
        '  p=L;j=0;',
        '  while(p && (j<i-1))',
        '    {p=p->next;++j;}               // 查找第 i-1 个结点，p 指向该结点',
        '  if(!p||j>i-1) return ERROR;      // i>n+1 或者 i<1',
        '  s=new LNode;                     // 生成新结点 *s',
        '  s->data=e;                       // 将结点 *s 的数据域置为 e',
        '  s->next=p->next;                 // 将结点 *s 的指针域指向结点 ai',
        '  p->next=s;                       // 将结点 *p 的指针域指向结点 *s',
        '  return OK;',
        '}'
      ];
    },
    run: function (pr) {
      var lst = pr.list, n = lst.length, i = pr.i, e = pr.e, steps = [];
      var ids = ['H'].concat(lst.map(function (_, k) { return 'n' + (k + 1); }));
      var nodes = { H: { head: true } };
      lst.forEach(function (v, k) { nodes['n' + (k + 1)] = { t: v }; });
      function name(k) { return k === 0 ? '头结点' : k > n ? '∧' : '第 ' + k + ' 个结点 ' + lst[k - 1]; }
      var p = 0, j = 0;   // p 用位置表示：0 = 头结点，k = 第 k 个结点，n+1 = NULL
      function chain(extra) {
        var links = [];
        for (var k = 0; k < ids.length; k++) links.push([ids[k], k + 1 < ids.length ? ids[k + 1] : null, (extra && extra[k]) || '']);
        return links;
      }
      function S(line, say, main, vars) {
        steps.push({ line: line, say: say, main: main, panels: { vars: vars || [['i', i], ['j', j], ['p', p <= n ? name(p) : 'NULL'], ['e', e]] } });
      }
      function base(curK, hl) {
        var nd = JSON.parse(JSON.stringify(nodes));
        if (curK != null && curK <= n) nd[ids[curK]].c = 'cur';
        var ex = {}; if (hl != null) ex[hl] = 'hl';
        return { type: 'llist', row: ids.slice(), below: null, nodes: nd, links: chain(ex), ptr: curK != null && curK <= n ? { L: 'H', p: ids[curK] } : { L: 'H' } };
      }
      S(1, '在带头结点的单链表 (' + lst.join(', ') + ') 的第 ' + i + ' 个位置插入 ' + e + '。插入位置合法范围是 1～' + (n + 1) + '；新结点要接在第 i-1 个结点后面，所以先找到第 i-1 个结点。', base(null), [['i', i], ['e', e], ['表长 n', n]]);
      S(3, 'p=L：p 指向头结点，计数器 j=0（头结点可以看成第 0 个结点）。', base(0));
      while (p <= n && j < i - 1) {
        S(4, 'p 非空，且 j=' + j + ' < i-1=' + (i - 1) + '，继续向后找。', base(p, p));
        p++; j++;
        S(5, 'p=p->next，++j：p 移到' + (p <= n ? name(p) : '空指针 NULL（已经走过表尾）') + '，j=' + j + '。', base(p));
      }
      if (p > n) {
        S(4, 'p 为空，循环结束。', base(null));
        S(6, '!p 成立：第 i-1 个结点不存在（i=' + i + ' > n+1=' + (n + 1) + '），插入位置不合理，返回 ERROR，链表不变。', base(null));
        return { steps: steps, result: { result: lst.slice(), ok: false } };
      }
      S(4, j >= i - 1 ? (i - 1 >= 0 ? 'j=' + j + ' 已经等于 i-1，循环结束，p 指向' + name(p) + '（第 i-1 个结点）。' : 'j=0 不小于 i-1=' + (i - 1) + '，一次也不循环。') : '', base(p));
      if (j > i - 1) {
        S(6, 'j=' + j + ' > i-1=' + (i - 1) + '：i<1，插入位置不合理，返回 ERROR，链表不变。', base(p));
        return { steps: steps, result: { result: lst.slice(), ok: false } };
      }
      S(6, 'p 非空且 j 不大于 i-1，位置合法，可以插入。', base(p));
      var at = p + 0.5;   // 新结点画在 p 与 p->next 之间的下方
      function withS(sNode, sLink, pLink, line, say) {
        var m = base(p);
        m.nodes.s = sNode; m.below = { id: 's', at: at };
        m.ptr.s = 's';
        if (pLink) m.links[p] = pLink;
        if (sLink) m.links.push(sLink);
        S(line, say, m);
      }
      withS({ t: '', c: 'new' }, null, null, 7, 's=new LNode：生成一个新结点 *s（数据域、指针域都还没赋值）。');
      withS({ t: e, c: 'new' }, null, null, 8, 's->data=e：新结点的数据域置为 ' + e + '。');
      var nextId = p + 1 <= n ? ids[p + 1] : null;
      withS({ t: e, c: 'new' }, ['s', nextId, 'new'], [ids[p], nextId, 'hl'], 9, 's->next=p->next：新结点的指针域指向' + (nextId ? '结点 ' + lst[p] + '（原来的第 i 个结点 ai）' : 'NULL（p 是尾结点，新结点将成为新的尾结点）') + '。先接后面，原链不会断。');
      withS({ t: e, c: 'new' }, ['s', nextId, ''], [ids[p], 's', 'new'], 10, 'p->next=s：' + name(p) + ' 的指针域改为指向新结点 *s。这两句顺序不能反：先改 p->next 就找不到 ai 了。');
      var res = lst.slice(0, p).concat([e], lst.slice(p));
      var ids2 = ['H'].concat(res.map(function (_, k) { return 'm' + (k + 1); }));
      var nd2 = { H: { head: true } };
      res.forEach(function (v, k) { nd2['m' + (k + 1)] = { t: v, c: k === p ? 'new' : '' }; });
      var lk2 = ids2.map(function (id, k) { return [id, k + 1 < ids2.length ? ids2[k + 1] : null, k === p || k === p + 1 ? 'new' : '']; });
      S(11, '插入完成，返回 OK：(' + res.join(', ') + ')。没有移动任何元素，只改了两个指针；但要先顺链找到第 i-1 个结点，所以时间复杂度仍是 O(n)。',
        { type: 'llist', row: ids2, below: null, nodes: nd2, links: lk2, ptr: { L: 'H' } }, [['i', i], ['e', e], ['表长', res.length]]);
      return { steps: steps, result: { result: res, ok: true } };
    }
  };
})();
