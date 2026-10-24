/* kmp_match：串的模式匹配（教材算法 4.1 BF / 算法 4.2 KMP，pos=1）。params {text, pattern, mode: kmp|bf, nextval} */
(function () {
  AV.tracers.kmp_match = {
    name: '串的模式匹配（BF 算法 4.1 / KMP 算法 4.2）',
    legendItems: [['ok', '已匹配'], ['cmp', '相等'], ['bad', '失配']],
    title: function (p) { return p.mode === 'bf' ? 'BF 模式匹配算法' : 'KMP 模式匹配算法'; },
    inputs: [
      { key: 'mode', type: 'select', label: '算法', options: [['kmp', 'KMP 算法'], ['bf', 'BF 算法']] },
      { key: 'text', type: 'text', label: '主串 S（1～24 个字符）', placeholder: '例如 abaabaabcde' },
      { key: 'pattern', type: 'text', label: '模式串 T（1～10 个字符）', placeholder: '例如 abaabc' },
      { key: 'nextval', type: 'select', label: 'KMP 用哪个函数（BF 不用）', options: [['false', 'next'], ['true', 'nextval']] }
    ],
    panels: function (p) {
      var out = [{ key: 'vars', title: '变量', kind: 'kv', place: 'bottom' }];
      if (p && p.mode === 'kmp') out.unshift({ key: 'table', title: '模式串的 ' + (p.nextval ? 'nextval' : 'next') + ' 函数值', kind: 'table', place: 'bottom' });
      return out;
    },
    normalize: function (p) {
      p = p || {};
      var mode = AV.L.empty(p.mode) ? 'kmp' : String(p.mode).trim().toLowerCase();
      if (mode !== 'kmp' && mode !== 'bf') throw new Error('mode 只能是 kmp 或 bf');
      return {
        text: AV.L.empty(p.text) ? 'abaabaabcde' : AV.L.text(p.text, 24, '主串'),
        pattern: AV.L.empty(p.pattern) ? 'abaabc' : AV.L.text(p.pattern, 10, '模式串'),
        mode: mode,
        nextval: mode === 'kmp' && AV.L.bool(p.nextval, 'nextval ')
      };
    },
    code: function (p) {
      if (p.mode === 'bf') {
        return [
          'int Index_BF(SString S,SString T,int pos)',
          '{// 返回模式 T 在主串 S 中第 pos 个字符开始第一次出现的位置，不存在则返回 0',
          '  i=pos; j=1;                           // 初始化',
          '  while(i<=S.length && j<=T.length)     // 两个串均未比较到串尾',
          '  {',
          '    if(S.ch[i]==T.ch[j]){++i;++j;}      // 继续比较后继字符',
          '    else{i=i-j+2;j=1;}                  // 指针后退，重新开始匹配',
          '  }',
          '  if(j>T.length) return i-T.length;     // 匹配成功',
          '  else return 0;                        // 匹配失败',
          '}'
        ];
      }
      var nm = p.nextval ? 'nextval' : 'next';
      return [
        'int Index_KMP(SString S,SString T,int pos)',
        '{// 利用模式串 T 的 ' + nm + ' 函数求 T 在主串 S 中第 pos 个字符之后的位置',
        '  i=pos;j=1;',
        '  while(i<=S.length && j<=T.length)     // 两个串均未比较到串尾',
        '  {',
        '    if(j==0||S.ch[i]==T.ch[j]){++i;++j;}// 继续比较后继字符',
        '    else j=' + nm + '[j];' + new Array(Math.max(1, 26 - nm.length)).join(' ') + '// 模式串向右移动',
        '  }',
        '  if(j>T.length) return i-T.length;     // 匹配成功',
        '  else return 0;                        // 匹配失败',
        '}'
      ];
    },
    run: function (p) {
      var s = p.text, t = p.pattern, n = s.length, m = t.length, S0 = ' ' + s, T = ' ' + t, KMP = p.mode === 'kmp', steps = [];
      var nx = KMP ? [0].concat(p.nextval ? AV.L.getNextval(t) : AV.L.getNext(t)) : null, nm = p.nextval ? 'nextval' : 'next';
      var i = 1, j = 1, cmp = 0, trip = 1;
      function main(state, done) {
        var a = [], b = [];
        for (var x = 1; x <= n; x++) {
          var c = '';
          if (done) c = x >= done && x < done + m ? 'ok' : '';
          else {
            if (j >= 1 && x >= i - j + 1 && x < i) c = 'ok';
            if (x === i && state) c = state;
          }
          a.push({ t: S0[x], c: c, p: !done && x === i ? 'i' : null });
        }
        var off = done ? done - 1 : i - j;
        for (var y = 1; y <= m; y++) {
          var cb = '';
          if (done) cb = 'ok';
          else {
            if (y < j) cb = 'ok';
            if (y === j && state) cb = state;
            if (j === 0) cb = 'dim';
          }
          b.push({ t: T[y], c: cb, p: !done && y === j ? 'j' : null });
        }
        return { type: 'strmatch', rows: [{ label: 'S', off: 0, idx: 1, cells: a }, { label: 'T', off: off, cells: b, under: true }] };
      }
      function table(hl) {
        if (!KMP) return undefined;
        var head = ['j'], rt = ['T[j]'], rn = [nm + '[j]'];
        for (var y = 1; y <= m; y++) { head.push(String(y)); rt.push(T[y]); rn.push(String(nx[y])); }
        return { head: head, rows: [rt, rn], hlCells: hl ? [[1, hl]] : [] };
      }
      function S(line, say, state, hl, done) {
        var vars = [['i', i], ['j', j], ['字符比较次数', cmp]];
        if (!KMP) vars.push(['趟', trip]);
        var pn = { vars: vars };
        if (KMP) pn.table = table(hl);
        steps.push({ line: line, say: say, main: main(state, done), panels: pn });
      }
      S(3, '在主串 S="' + s + '" 中找模式 T="' + t + '"，从 pos=1 开始：i=1 指主串，j=1 指模式。' + (KMP ? '失配时主串指针 i 不回溯，只让模式按 ' + nm + '[j] 向右滑动。' : '失配时 i 回到本趟起点的下一个字符（i-j+2），j 回到 1。'));
      while (i <= n && j <= m) {
        if (KMP && j === 0) {
          i++; j++;
          S(6, 'j=0：模式里没有可以对齐的前缀了，i、j 都加 1——主串往后走一个字符，模式从第 1 个字符重新比。');
          continue;
        }
        cmp++;
        if (S0[i] === T[j]) {
          S(6, '比较 S[' + i + ']=' + S0[i] + ' 与 T[' + j + ']=' + T[j] + '：相等，++i、++j 继续比较后继字符。', 'cmp');
          i++; j++;
        } else {
          S(6, '比较 S[' + i + ']=' + S0[i] + ' 与 T[' + j + ']=' + T[j] + '：不相等，失配。', 'bad');
          if (KMP) {
            var oj = j;
            j = nx[j];
            S(7, 'j=' + nm + '[' + oj + ']=' + j + '：i=' + i + ' 不动，模式向右滑动，' + (j ? '让 T[' + j + '] 对准 S[' + i + '] 继续比较（T 前 ' + (j - 1) + ' 个字符已和主串对上，不用再比）。' : 'j 变成 0，下一步 i、j 一起加 1。'), null, oj);
          } else {
            var oi = i;
            i = i - j + 2; j = 1; trip++;
            S(7, 'i=i-j+2=' + i + '，j=1：主串指针从 ' + oi + ' 回溯到本趟起点的下一个字符，开始第 ' + trip + ' 趟匹配。');
          }
        }
      }
      var pos = j > m ? i - m : 0;
      if (pos) S(9, 'j=' + j + ' > T.length=' + m + '：匹配成功，返回 i-T.length=' + i + '-' + m + '=' + pos + '。共比较字符 ' + cmp + ' 次。' + (KMP ? 'KMP 的主串指针从不回退，时间复杂度 O(n+m)。' : 'BF 最坏要 O(n×m) 次比较。'), null, null, pos);
      else S(10, 'i=' + i + ' 已超出主串长度 ' + n + '，模式没比完：匹配失败，返回 0。共比较字符 ' + cmp + ' 次。');
      return { steps: steps, result: { pos: pos, compares: cmp } };
    }
  };
})();
