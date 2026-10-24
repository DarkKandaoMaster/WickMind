/* circular_queue：循环队列的入队、出队（教材算法 3.11～3.14；少用一个元素空间区分队空与队满）。params {size, ops} */
(function () {
  AV.tracers.circular_queue = {
    name: '循环队列（算法 3.11～3.14）',
    legendItems: [['sorted', '队列中的元素'], ['key', '刚入队'], ['cmp', '刚出队'], ['empty', '空单元']],
    title: function () { return '循环队列的入队和出队'; },
    inputs: [
      { key: 'size', type: 'text', label: '队列的最大长度 MAXQSIZE（3～10）', placeholder: '例如 6' },
      { key: 'ops', type: 'text', label: '操作序列（逗号分隔：enq X / deq，最多 24 个）', placeholder: '例如 enq A, enq B, deq',
        format: function (v) { return Array.isArray(v) ? v.join(', ') : String(v); } }
    ],
    panels: function () {
      return [
        { key: 'ops', title: '操作序列', kind: 'read', place: 'bottom' },
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' },
        { key: 'out', title: '出队得到的元素', kind: 'seq', place: 'bottom' }
      ];
    },
    normalize: function (p) {
      p = p || {};
      return {
        size: AV.L.empty(p.size) ? 6 : AV.L.int(p.size, 3, 10, 'MAXQSIZE'),
        ops: AV.L.empty(p.ops) ? AV.L.DEF.queue.slice() : AV.L.ops(p.ops, 'queue')
      };
    },
    code: function (p) {
      return [
        'Status InitQueue(SqQueue &Q)',
        '{// 构造一个空队列 Q（MAXQSIZE=' + p.size + '）',
        '  Q.base=new QElemType[MAXQSIZE];    // 分配 MAXQSIZE 个单元的数组空间',
        '  Q.front=Q.rear=0;                  // 头指针和尾指针置为 0，队列为空',
        '}',
        'int QueueLength(SqQueue Q)',
        '{// 返回 Q 的元素个数，即队列的长度',
        '  return (Q.rear-Q.front+MAXQSIZE)%MAXQSIZE;',
        '}',
        'Status EnQueue(SqQueue &Q,QElemType e)',
        '{// 插入元素 e 为 Q 的新的队尾元素',
        '  if((Q.rear+1)%MAXQSIZE==Q.front)   // 尾指针在循环意义上加 1 后等于头指针，队满',
        '    return ERROR;',
        '  Q.base[Q.rear]=e;                  // 新元素插入队尾',
        '  Q.rear=(Q.rear+1)%MAXQSIZE;        // 队尾指针加 1',
        '  return OK;',
        '}',
        'Status DeQueue(SqQueue &Q,QElemType &e)',
        '{// 删除 Q 的队头元素，用 e 返回其值',
        '  if(Q.front==Q.rear) return ERROR;  // 队空',
        '  e=Q.base[Q.front];                 // 保存队头元素',
        '  Q.front=(Q.front+1)%MAXQSIZE;      // 队头指针加 1',
        '  return OK;',
        '}'
      ];
    },
    run: function (p) {
      var M = p.size, base = [], front = 0, rear = 0, out = [], res = [], steps = [], pos = -1, e = '';
      for (var k = 0; k < M; k++) base.push(null);
      function len() { return (rear - front + M) % M; }
      function S(line, say, mark) {
        mark = mark || {};
        var cells = [];
        for (var x = 0; x < M; x++) {
          var has = base[x] != null, c = has ? 'sorted' : 'empty', t = has ? base[x] : '';
          if (mark[x]) { c = mark[x][0]; if (mark[x][1] != null) t = mark[x][1]; }
          var ptr = [];
          if (x === front) ptr.push('front');
          if (x === rear) ptr.push('rear');
          cells.push({ t: t, v: null, c: c, p: ptr.length ? ptr : null });
        }
        steps.push({ line: line, say: say, main: { type: 'array', rows: [{ label: 'Q', base: 0, cells: cells }] },
          panels: { ops: { items: p.ops, pos: pos, unit: '操作', verb: '执行到', done: '执行完' }, out: out.slice(),
            vars: [['front', front], ['rear', rear], ['长度 (rear-front+' + M + ')%' + M, len()], ['(rear+1)%' + M, (rear + 1) % M], ['e', e]] } });
      }
      S(4, '初始化：Q.base 指向能放 ' + M + ' 个元素的数组，front=rear=0 表示空队列。front 指向队头元素，rear 指向队尾元素的下一个位置。');
      p.ops.forEach(function (op, k) {
        pos = k;
        var t = op.split(' '), mk = {};
        if (t[0] === 'enq') {
          if ((rear + 1) % M === front) {
            S(12, 'EnQueue(' + t[1] + ')：(rear+1)%' + M + '=' + ((rear + 1) % M) + ' 等于 front=' + front + '，队满，返回 ERROR。这时还空着一个单元 [' + rear + ']，是故意少用的：如果它也放满，就会出现 front==rear，和队空分不清。');
            res.push('ERROR'); return;
          }
          S(12, 'EnQueue(' + t[1] + ')：(rear+1)%' + M + '=' + ((rear + 1) % M) + '，不等于 front=' + front + '，队不满。');
          base[rear] = t[1]; mk[rear] = ['key'];
          var old = rear;
          S(14, 'Q.base[rear]=e：' + t[1] + ' 放进 [' + old + ']。', mk);
          rear = (rear + 1) % M;
          S(15, 'rear=(rear+1)%' + M + '=' + rear + (old === M - 1 ? '：rear 从最后一个单元绕回到 0，这就是“循环”。' : '。') + '队长 ' + len() + '。', mk);
          res.push('OK');
        } else {
          if (front === rear) {
            S(20, 'DeQueue()：front==rear=' + front + '，队空，返回 ERROR。');
            res.push('ERROR'); return;
          }
          S(20, 'DeQueue()：front=' + front + '，rear=' + rear + '，不相等，队不空。');
          var v = base[front]; e = v; out.push(v); mk[front] = ['cmp'];
          S(21, 'e=Q.base[front]：取出队头元素 ' + v + '。', mk);
          base[front] = null; mk[front] = ['cmp', v];
          var of = front;
          front = (front + 1) % M;
          S(22, 'front=(front+1)%' + M + '=' + front + (of === M - 1 ? '：front 绕回到 0。' : '。') + '[' + of + '] 空了出来，队长 ' + len() + '。', mk);
          res.push(v);
        }
      });
      pos = p.ops.length;
      e = '';
      var q = [];
      for (var x = front; x !== rear; x = (x + 1) % M) q.push(base[x]);
      S(8, '操作全部完成。front=' + front + '，rear=' + rear + '，QueueLength=(rear-front+' + M + ')%' + M + '=' + len() + '，队列（队头→队尾）：' + (q.length ? q.join(' ') : '空') + '。队空：front==rear；队满：(rear+1)%MAXQSIZE==front。');
      return { steps: steps, result: { queue: q, front: front, rear: rear, results: res } };
    }
  };
})();
