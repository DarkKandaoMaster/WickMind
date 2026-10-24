/* seq_stack：顺序栈的入栈、出栈、取栈顶（教材算法 3.1～3.4；top 指向栈顶元素的上一个位置）。params {size, ops} */
(function () {
  var CN = { push: '入栈', pop: '出栈', top: '取栈顶元素' };
  AV.tracers.seq_stack = {
    name: '顺序栈（算法 3.1～3.4）',
    legendItems: [['sorted', '栈中的元素'], ['key', '刚入栈'], ['cmp', '出栈 / 取到的元素'], ['dim', 'top 越过的位置']],
    title: function () { return '顺序栈的入栈和出栈'; },
    inputs: [
      { key: 'size', type: 'text', label: '栈的最大容量 MAXSIZE（2～10）', placeholder: '例如 5' },
      { key: 'ops', type: 'text', label: '操作序列（逗号分隔：push X / pop / top，最多 24 个）', placeholder: '例如 push 1, push 2, pop, top',
        format: function (v) { return Array.isArray(v) ? v.join(', ') : String(v); } }
    ],
    panels: function () {
      return [
        { key: 'ops', title: '操作序列', kind: 'read', place: 'bottom' },
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' },
        { key: 'out', title: '出栈 / 取栈顶得到的元素', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) {
      p = p || {};
      return {
        size: AV.L.empty(p.size) ? 5 : AV.L.int(p.size, 2, 10, '最大容量'),
        ops: AV.L.empty(p.ops) ? AV.L.DEF.stack.slice() : AV.L.ops(p.ops, 'stack')
      };
    },
    code: function (p) {
      return [
        'Status InitStack(SqStack &S)',
        '{// 构造一个空栈 S（MAXSIZE=' + p.size + '）',
        '  S.base=new SElemType[MAXSIZE];   // 分配 MAXSIZE 个单元的数组空间',
        '  S.top=S.base;                    // top 初始为 base，空栈',
        '  S.stacksize=MAXSIZE;             // stacksize 置为栈的最大容量',
        '}',
        'Status Push(SqStack &S,SElemType e)',
        '{// 插入元素 e 为新的栈顶元素',
        '  if(S.top-S.base==S.stacksize) return ERROR;  // 栈满',
        '  *S.top++=e;                      // 元素 e 压入栈顶，栈顶指针加 1',
        '  return OK;',
        '}',
        'Status Pop(SqStack &S,SElemType &e)',
        '{// 删除 S 的栈顶元素，用 e 返回其值',
        '  if(S.top==S.base) return ERROR;  // 栈空',
        '  e=*--S.top;                      // 栈顶指针减 1，将栈顶元素赋给 e',
        '  return OK;',
        '}',
        'SElemType GetTop(SqStack S)',
        '{// 返回 S 的栈顶元素，不修改栈顶指针',
        '  if(S.top!=S.base)                // 栈非空',
        '    return *(S.top-1);             // 返回栈顶元素的值，栈顶指针不变',
        '}'
      ];
    },
    run: function (p) {
      var size = p.size, st = [], out = [], res = [], steps = [], pos = -1, e = '';
      function S(line, say, mark) {
        mark = mark || {};
        var cells = [];
        for (var k = 0; k < size; k++) {
          var has = k < st.length, c = has ? 'sorted' : 'empty', t = has ? st[k] : '';
          if (mark[k]) { c = mark[k][0]; if (mark[k][1] != null) t = mark[k][1]; }
          cells.push({ t: t, v: null, c: c, p: null });
        }
        if (st.length === size) cells.push({ t: '', v: null, c: 'empty dim', p: null });
        var ptr = {}; ptr[0] = ['base'];
        (ptr[st.length] = ptr[st.length] || []).push('top');
        cells.forEach(function (c, k) { c.p = ptr[k] || null; });
        steps.push({ line: line, say: say, main: { type: 'array', rows: [{ label: 'S', base: 0, cells: cells }] },
          panels: { ops: { items: p.ops, pos: pos, unit: '操作', verb: '执行到', done: '执行完' }, vars: [['S.top-S.base', st.length], ['stacksize', size], ['e', e]], out: out.slice() } });
      }
      S(4, '初始化：S.base 指向一块能放 ' + size + ' 个元素的数组，S.top=S.base 表示空栈（top 总是指向栈顶元素的上一个位置）。');
      p.ops.forEach(function (op, k) {
        pos = k;
        var t = op.split(' '), mk = {};
        if (t[0] === 'push') {
          if (st.length === size) {
            S(9, 'Push(' + t[1] + ')：S.top-S.base=' + st.length + ' 等于 stacksize=' + size + '，栈满，返回 ERROR（上溢），' + t[1] + ' 没有入栈。');
            res.push('ERROR'); return;
          }
          S(9, 'Push(' + t[1] + ')：S.top-S.base=' + st.length + ' < stacksize=' + size + '，栈不满。');
          st.push(t[1]); mk[st.length - 1] = ['key'];
          S(10, '*S.top++=e：' + t[1] + ' 存进 top 指的单元 [' + (st.length - 1) + ']，然后 top 加 1 指向 [' + st.length + ']。栈里现在 ' + st.length + ' 个元素。', mk);
          res.push('OK');
        } else if (t[0] === 'pop') {
          if (!st.length) {
            S(15, 'Pop()：S.top==S.base，栈空，返回 ERROR（下溢）。');
            res.push('ERROR'); return;
          }
          S(15, 'Pop()：S.top≠S.base，栈不空。');
          var v = st.pop(); e = v; out.push(v); mk[st.length] = ['cmp', v];
          S(16, 'e=*--S.top：top 先减 1 指向 [' + st.length + ']，把栈顶元素 ' + v + ' 赋给 e。这个单元里的值还在，但已经在 top 之上，不再属于栈。', mk);
          res.push(v);
        } else {
          if (!st.length) {
            S(21, 'GetTop()：S.top==S.base，栈空，没有栈顶元素可取。');
            res.push('ERROR'); return;
          }
          var tv = st[st.length - 1]; e = tv; out.push(tv); mk[st.length - 1] = ['cmp'];
          S(22, 'GetTop()：栈非空，返回 *(S.top-1)=' + tv + '。只读不删，top 不变。', mk);
          res.push(tv);
        }
      });
      pos = p.ops.length;
      e = '';
      S(23, '操作全部完成。栈里（栈底→栈顶）：' + (st.length ? st.join(' ') : '空') + '，S.top-S.base=' + st.length + '。入栈、出栈都只动栈顶，时间复杂度 O(1)；先进后出。');
      return { steps: steps, result: { stack: st.slice(), results: res } };
    }
  };
})();
