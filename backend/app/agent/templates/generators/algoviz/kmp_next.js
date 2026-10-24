/* kmp_next：求模式串的 next 函数值（教材算法 4.3）/ next 函数修正值 nextval（算法 4.4）。params {pattern, nextval} */
(function () {
  AV.tracers.kmp_next = {
    name: '计算 next / nextval 函数值（算法 4.3、4.4）',
    legendItems: [['ok', '已相等的前后缀'], ['cmp', '正在比较 T[i] 与 T[j]'], ['bad', '不相等'], ['key', '刚求出的值']],
    title: function (p) { return p.nextval ? '计算 next 函数修正值 nextval' : '计算 next 函数值'; },
    inputs: [
      { key: 'pattern', type: 'text', label: '模式串 T（1～12 个字符）', placeholder: '例如 abaabcac' },
      { key: 'nextval', type: 'select', label: '求哪个', options: [['false', 'next（算法 4.3）'], ['true', 'nextval（算法 4.4）']] }
    ],
    panels: function () {
      return [
        { key: 'table', title: '函数值表（j 从 1 起）', kind: 'table', place: 'bottom' },
        { key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }
      ];
    },
    normalize: function (p) {
      p = p || {};
      return { pattern: AV.L.empty(p.pattern) ? 'abaabcac' : AV.L.text(p.pattern, 12, '模式串'), nextval: AV.L.bool(p.nextval, 'nextval ') };
    },
    code: function (p) {
      if (!p.nextval) {
        return [
          'void get_next(SString T,int next[])',
          '{// 求模式串 T 的 next 函数值并存入数组 next',
          '  i=1;next[1]=0;j=0;',
          '  while(i<T.length)',
          '  {',
          '    if(j==0||T.ch[i]==T.ch[j]){++i;++j;next[i]=j;}',
          '    else j=next[j];',
          '  }',
          '}'
        ];
      }
      return [
        'void get_nextval(SString T,int nextval[])',
        '{// 求模式串 T 的 next 函数修正值并存入数组 nextval',
        '  i=1;nextval[1]=0;j=0;',
        '  while(i<T.length)',
        '  {',
        '    if(j==0||T.ch[i]==T.ch[j])',
        '    {',
        '      ++i;++j;',
        '      if(T.ch[i]!=T.ch[j]) nextval[i]=j;',
        '      else nextval[i]=nextval[j];',
        '    }',
        '    else j=nextval[j];',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var t = p.pattern, m = t.length, T = ' ' + t, NV = p.nextval, steps = [];
      var full = AV.L.getNext(t), val = [], i = 1, j = 0, nm = NV ? 'nextval' : 'next';
      for (var k = 0; k <= m; k++) val.push(null);
      function main(state) {
        var a = [], b = [];
        for (var x = 1; x <= m; x++) {
          var ca = '', cb = '';
          if (j >= 1 && x >= i - j + 1 && x < i) ca = 'ok';
          if (x === i && state) ca = state;
          if (j >= 1 && x < j) cb = 'ok';
          if (x === j && state) cb = state;
          if (j >= 1 && x > j) cb = 'dim';
          if (j === 0) cb = 'dim';
          a.push({ t: T[x], c: ca, p: x === i ? 'i' : null });
          b.push({ t: T[x], c: cb, p: x === j ? 'j' : null });
        }
        return { type: 'strmatch', rows: [{ label: 'T', off: 0, idx: 1, cells: a }, { label: 'T', off: i - j, cells: b, under: true }] };
      }
      function table(hl) {
        var head = ['j'], rowT = ['模式串'], rowN = ['next[j]'], rowV = ['nextval[j]'];
        for (var x = 1; x <= m; x++) {
          head.push(String(x)); rowT.push(T[x]);
          rowN.push(NV ? String(full[x - 1]) : val[x] == null ? '' : String(val[x]));
          rowV.push(val[x] == null ? '' : String(val[x]));
        }
        var rows = NV ? [rowT, rowN, rowV] : [rowT, rowN], tr = NV ? 2 : 1;
        return { head: head, rows: rows, hlCells: (hl || []).map(function (c) { return [c[0] === 'n' && NV ? 1 : tr, c[1]]; }),
          dimCells: NV ? head.slice(1).map(function (_, x) { return [1, x + 1]; }) : [] };
      }
      function S(line, say, state, hl) {
        steps.push({ line: line, say: say, main: main(state), panels: { table: table(hl),
          vars: [['i', i], ['j', j], ['T[i]', i <= m ? T[i] : ''], ['T[j]', j >= 1 ? T[j] : '（j=0）']] } });
      }
      val[1] = 0;
      S(3, '初始化：i=1，' + nm + '[1]=0，j=0。i 指向“后缀”的末尾，j 指向“前缀”的末尾；' + (NV ? 'nextval 是对 next 的修正：若 T[j]=T[next[j]]，失配时再比 T[next[j]] 也必然失配，可以直接跳过。下面灰色一行是 next 值作参照。' : 'next[j] 表示 T[j] 失配时模式串应回退到的位置，等于 T[1..j-1] 相等前后缀的最大长度 + 1。'), null, [['v', 1]]);
      while (i < m) {
        if (j === 0) {
          i++; j++;
          if (!NV) {
            val[i] = j;
            S(6, 'j=0：说明找不到相等的前后缀了，++i、++j 得 i=' + i + '、j=' + j + '，next[' + i + ']=' + j + '（T[' + i + '] 失配时从模式第 1 个字符重新比）。', null, [['v', i]]);
          } else {
            val[i] = T[i] !== T[j] ? j : val[j];
            S(T[i] !== T[j] ? 9 : 10, 'j=0：++i、++j 得 i=' + i + '、j=' + j + '。' + (T[i] !== T[j] ? 'T[' + i + ']=' + T[i] + ' ≠ T[' + j + ']=' + T[j] + '，nextval[' + i + ']=j=' + j + '。' : 'T[' + i + ']=' + T[i] + ' = T[' + j + ']=' + T[j] + '，回退到 ' + j + ' 也必然失配，nextval[' + i + ']=nextval[' + j + ']=' + val[j] + '。'), null, [['v', i]]);
          }
          continue;
        }
        var eq = T[i] === T[j];
        S(6, '比较 T[i]=T[' + i + ']=' + T[i] + ' 与 T[j]=T[' + j + ']=' + T[j] + '：' + (eq ? '相等，前后缀匹配又长了一位。' : '不相等。'), eq ? 'ok' : 'bad');
        if (eq) {
          i++; j++;
          if (!NV) {
            val[i] = j;
            S(6, '++i、++j 得 i=' + i + '、j=' + j + '：T[1..' + (j - 1) + '] 与 T[' + (i - j + 1) + '..' + (i - 1) + '] 相等，next[' + i + ']=' + j + '。', null, [['v', i]]);
          } else {
            val[i] = T[i] !== T[j] ? j : val[j];
            S(T[i] !== T[j] ? 9 : 10, '++i、++j 得 i=' + i + '、j=' + j + '（next[' + i + ']=' + j + '）。' + (T[i] !== T[j] ? 'T[' + i + ']=' + T[i] + ' ≠ T[' + j + ']=' + T[j] + '，nextval[' + i + ']=j=' + j + '。' : 'T[' + i + ']=' + T[i] + ' = T[' + j + ']=' + T[j] + '，退到 ' + j + ' 也必然失配，nextval[' + i + ']=nextval[' + j + ']=' + val[j] + '。'), null, [['v', i]]);
          }
        } else {
          var oj = j;
          j = val[j];
          S(NV ? 12 : 7, 'j=' + nm + '[' + oj + ']=' + j + '：前缀退回到更短的相等前后缀，模式串（下面一行）向右滑动' + (j === 0 ? '；j=0 表示没有可用的前缀了。' : '，再拿 T[' + i + '] 和 T[' + j + '] 比。'), null, [['v', oj]]);
        }
      }
      var res = val.slice(1);
      S(4, 'i=' + i + ' 已不小于 T.length=' + m + '，循环结束。' + nm + ' = ' + res.join(' ') + '。算法只扫描模式串一遍，时间复杂度 O(m)。', null, []);
      var out = { next: NV ? full : res };
      if (NV) out.nextval = res;
      return { steps: steps, result: out };
    }
  };
})();
