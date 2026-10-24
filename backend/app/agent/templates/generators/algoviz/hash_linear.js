/* hash_linear：除留余数法 + 线性探测法建散列表、算平均查找长度，可再查找一个关键字（教材例 7.3、算法 7.10）。
 * params {keys, m, p, key?} */
(function () {
  AV.tracers.hash_linear = {
    name: '散列表：线性探测法处理冲突（例 7.3、算法 7.10）',
    legendItems: [['sorted', '已存放的关键字'], ['cmp', '正在探测的单元'], ['grp', '本次探测过（冲突）'], ['key', '刚放入 / 找到']],
    title: function (p) { return p.key != null ? '散列表的查找（线性探测法）' : '用线性探测法构造散列表'; },
    inputs: [
      { key: 'keys', type: 'text', label: '关键字（1～15 个互不相同的 1～999 的整数，个数要小于表长）', placeholder: '例如 19, 14, 23, 1, 68, 20, 84, 27, 55, 11, 10, 79',
        format: function (v) { return Array.isArray(v) ? v.join(', ') : String(v); } },
      { key: 'm', type: 'text', label: '表长 m（5～20）', placeholder: '例如 16' },
      { key: 'p', type: 'text', label: '除数 p（H(key)=key%p，2～m，不填 = 不大于 m 的最大质数）', placeholder: '例如 13' },
      { key: 'key', type: 'text', label: '建好后再查找的关键字（可不填）', placeholder: '例如 79' }
    ],
    panels: function () {
      return [
        { key: 'read', title: '依次插入的关键字', kind: 'read', place: 'bottom' },
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' },
        { key: 'table', title: '散列表与比较次数（同教材表 7.4）', kind: 'table', place: 'bottom' }
      ];
    },
    normalize: function (p) {
      p = p || {};
      var keys = AV.L.empty(p.keys) ? AV.L.DEF.hash.slice() : AV.L.ints(p.keys, 1, 999, AV.L.MAX_HASH, '关键字', true);
      var m = AV.L.empty(p.m) ? 16 : AV.L.int(p.m, 5, 20, '表长 m');
      var pp = AV.L.empty(p.p) ? AV.L.maxPrime(m) : AV.L.int(p.p, 2, m, '除数 p');
      if (keys.length >= m) throw new Error('关键字个数（' + keys.length + '）要小于表长 m（' + m + '），表里至少留一个空单元');
      var out = { keys: keys, m: m, p: pp };
      if (!AV.L.empty(p.key)) out.key = AV.L.int(p.key, 1, 999, '要查找的关键字');
      return out;
    },
    code: function (p) {
      return [
        ('#define m ' + p.m + '                                  ').slice(0, 42) + '// 散列表的表长',
        '#define NULLKEY 0                         // 单元为空的标记（关键字都 ≥ 1）',
        'int SearchHash(HashTable HT,KeyType key)',
        '{// 在散列表 HT 中查找关键字为 key 的元素，成功返回单元标号，否则返回 -1',
        '  H0=H(key);                              // H(key)=key%' + p.p + '，计算散列地址',
        '  if(HT[H0].key==NULLKEY) return -1;      // 若单元 H0 为空，则所查元素不存在',
        '  else if(HT[H0].key==key) return H0;     // 若单元 H0 中元素的关键字为 key，则查找成功',
        '  else',
        '  {',
        '    for(i=1;i<m;++i)',
        '    {',
        '      Hi=(H0+i)%m;                        // 按照线性探测法计算下一个散列地址 Hi',
        '      if(HT[Hi].key==NULLKEY) return -1;  // 若单元 Hi 为空，则所查元素不存在',
        '      else if(HT[Hi].key==key) return Hi; // 若单元 Hi 中元素的关键字为 key，则查找成功',
        '    }',
        '    return -1;',
        '  }',
        '}',
        '// 建表：每个关键字按上面同样的探测序列找，遇到空单元（第 6 / 13 行）就放进去；',
        '// 放置时比较的次数 = 以后查找它时比较的次数'
      ];
    },
    run: function (pr) {
      var keys = pr.keys, M = pr.m, P = pr.p, HT = [], cnt = [], steps = [], pos = -1, cmps = [];
      for (var k = 0; k < M; k++) { HT.push(null); cnt.push(null); }
      var vars = [];
      function S(line, say, mark, ptrs, extraRow, hlCol) {
        mark = mark || {};
        var cells = [];
        for (var x = 0; x < M; x++) {
          var c = HT[x] != null ? 'sorted' : 'empty';
          if (mark[x]) c = mark[x];
          var pp = ptrs && ptrs[x] ? [ptrs[x]] : null;
          cells.push({ t: HT[x] == null ? '' : String(HT[x]), v: null, c: c, p: pp });
        }
        var head = ['散列地址'], rk = ['关键字'], rc = ['比较次数'];
        for (var y = 0; y < M; y++) { head.push(String(y)); rk.push(HT[y] == null ? '' : String(HT[y])); rc.push(cnt[y] == null ? '' : String(cnt[y])); }
        var rows = [rk, rc];
        if (extraRow) rows.push(extraRow);
        steps.push({ line: line, say: say, main: { type: 'array', rows: [{ label: 'HT', base: 0, cells: cells }] },
          panels: { read: { items: keys.map(String), pos: pos, unit: '关键字', verb: '插入到', done: '插入完' }, vars: vars.slice(), table: { head: head, rows: rows, hlCells: hlCol != null ? [[0, hlCol + 1], [1, hlCol + 1]] : [] } } });
      }
      S(1, '把 ' + keys.length + ' 个关键字依次放进表长 m=' + M + ' 的散列表：散列函数 H(key)=key%' + P + '（除留余数法），冲突时用线性探测 Hi=(H0+i)%' + M + '，依次看下一个单元，直到找到空单元。');
      keys.forEach(function (key, idx) {
        pos = idx;
        var h0 = key % P, mark = {}, ptr = {};
        for (var i = 0; i < M; i++) {
          var hi = (h0 + i) % M, nm = 'H' + i;
          vars = [['key', key], ['H(key)', key + '%' + P + '=' + h0], ['i', i], [nm, hi], ['比较次数', i + 1]];
          ptr = {}; ptr[hi] = nm;
          if (HT[hi] == null) {
            HT[hi] = key; cnt[hi] = i + 1; cmps.push(i + 1);
            mark[hi] = 'key';
            S(i ? 13 : 6, (i ? 'H' + i + '=(' + h0 + '+' + i + ')%' + M + '=' + hi : 'H(' + key + ')=' + key + '%' + P + '=' + h0) + '，HT[' + hi + '] 为空：' + key + ' 放进 ' + hi + ' 号单元' + (i ? '，一共探测了 ' + (i + 1) + ' 个单元（比较 ' + (i + 1) + ' 次）。' : '，没有冲突，比较 1 次。'), mark, ptr, null, hi);
            return;
          }
          mark[hi] = 'cmp';
          S(i ? 14 : 7, (i ? 'H' + i + '=(' + h0 + '+' + i + ')%' + M + '=' + hi : 'H(' + key + ')=' + key + '%' + P + '=' + h0) + '，HT[' + hi + ']=' + HT[hi] + ' 已被占用，冲突，' + (i ? '继续' : '用线性探测法') + '看下一个单元。', mark, ptr, null, hi);
          mark[hi] = 'grp';
        }
      });
      pos = keys.length;
      // 平均查找长度（例 7.3 的口径）
      var groups = {}, total = 0;
      cmps.forEach(function (c) { groups[c] = (groups[c] || 0) + 1; total += c; });
      var terms = Object.keys(groups).map(Number).sort(function (a, b) { return a - b; }).map(function (c) { return groups[c] > 1 ? c + '×' + groups[c] : String(c); });
      var un = [], ut = 0;
      for (var h = 0; h < P; h++) {
        var c = 1, x = h;
        while (HT[x] != null && c < M) { c++; x = (x + 1) % M; }
        un.push(c); ut += c;
      }
      function fr(a, b) { var v = a / b; return a + '/' + b + ' = ' + (Math.round(v * 100) / 100); }
      vars = [['ASL成功', fr(total, keys.length)], ['ASL失败', fr(ut, P)], ['装填因子 α', keys.length + '/' + M]];
      S(20, '表建好了。查找每个关键字的比较次数 = 放置它时的比较次数（表格第二行）。等概率下 ASL成功 = (' + terms.join(' + ') + ')/' + keys.length + ' = ' + (Math.round(total / keys.length * 100) / 100) + '。');
      var ur = ['失败查找长度'];
      for (var z = 0; z < M; z++) ur.push(z < P ? String(un[z]) : '');
      S(20, '查找失败：H(key) 只可能是 0～' + (P - 1) + '，共 ' + P + ' 个入口；从每个入口一直探测到空单元为止（碰到空单元也算一次比较），次数见表格第三行。ASL失败 = (' + un.join(' + ') + ')/' + P + ' = ' + (Math.round(ut / P * 100) / 100) + '。线性探测容易让地址不同的关键字争夺同一单元（“二次聚集”），所以失败查找特别长。', null, null, ur);
      var out = { table: HT.slice(), cmps: cmps, succ: [total, keys.length], unsucc: [ut, P] };
      if (pr.key != null) {
        var key = pr.key, h0 = key % P, mark = {}, found = -1, n = 0;
        for (var i = 0; i < M; i++) {
          var hi = (h0 + i) % M, nm = 'H' + i, ptr = {};
          n = i + 1; ptr[hi] = nm;
          vars = [['key', key], ['H(key)', key + '%' + P + '=' + h0], ['i', i], [nm, hi], ['比较次数', n]];
          var head = i ? 'H' + i + '=(' + h0 + '+' + i + ')%' + M + '=' + hi : '查找 ' + key + '：H0=H(' + key + ')=' + key + '%' + P + '=' + h0;
          if (HT[hi] == null) {
            mark[hi] = 'cmp';
            S(i ? 13 : 6, head + '，HT[' + hi + '] 为空：表中没有 ' + key + '，返回 -1（查找失败），比较了 ' + n + ' 次。', mark, ptr, ur, hi);
            break;
          }
          if (HT[hi] === key) {
            mark[hi] = 'key'; found = hi;
            S(i ? 14 : 7, head + '，HT[' + hi + ']=' + key + '：查找成功，返回 ' + hi + '，比较了 ' + n + ' 次。', mark, ptr, ur, hi);
            break;
          }
          mark[hi] = 'cmp';
          S(i ? 14 : 7, head + '，HT[' + hi + ']=' + HT[hi] + ' ≠ ' + key + '，继续探测下一个地址。', mark, ptr, ur, hi);
          mark[hi] = 'grp';
          if (i === M - 1) S(16, '探测完整张表都没找到，返回 -1。', mark, null, ur);
        }
        out.search = { pos: found, cmps: n };
      }
      return { steps: steps, result: out };
    }
  };
})();
