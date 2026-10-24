/* huffman_code：根据哈夫曼树求哈夫曼编码（教材算法 5.11）——从叶子向上回溯，左 0 右 1。params {weights: [...], symbols?: [...]} */
(function () {
  AV.tracers.huffman_code = {
    name: '求哈夫曼编码',
    legend: { cur: '当前 c', vis: '已求出编码的叶子', hl: '回溯经过的结点' },
    title: function () { return '根据哈夫曼树求哈夫曼编码'; },
    inputs: [AV.IN.weights, AV.IN.symbols],
    view: { edgeLabels: true, speed: 800 },
    panels: function () {
      return [
        { key: 'vars', title: '变量', kind: 'vars', place: 'side' },
        { key: 'table', title: '编码表 HC', kind: 'table', place: 'side' }
      ];
    },
    normalize: function (p) {
      p = p || {};
      var w = AV.checkWeights(p.weights);
      var out = { weights: w };
      var sym = AV.checkSymbols(p.symbols, w.length);
      if (sym) out.symbols = sym;
      return out;
    },
    code: function () {
      return [
        'void CreateHuffmanCode(HuffmanTree HT,HuffmanCode &HC,int n)',
        '{// 从叶子到根逆向求每个字符的哈夫曼编码',
        '  HC=new char*[n+1];          // 编码表',
        '  cd=new char[n];             // 临时存放一个字符的编码',
        '  cd[n-1]=\'\\0\';              // 编码结束符',
        '  for(i=1;i<=n;++i)           // 逐个字符求编码',
        '  {',
        '    start=n-1;                // start 指向最后',
        '    c=i;f=HT[i].parent;       // f 指向 c 的双亲',
        '    while(f!=0)               // 向上回溯，直到根',
        '    {',
        '      --start;',
        '      if(HT[f].lchild==c) cd[start]=\'0\';  // c 是左孩子',
        '      else cd[start]=\'1\';                 // c 是右孩子',
        '      c=f;f=HT[f].parent;     // 继续向上',
        '    }',
        '    HC[i]=new char[n-start];',
        '    strcpy(HC[i],&cd[start]); // 复制到编码表',
        '  }',
        '  delete cd;',
        '}'
      ];
    },
    run: function (p) {
      var w = p.weights, n = w.length, m = 2 * n - 1, sym = p.symbols || null;
      var res = AV.huffman(w), ht = [[0, 0, 0, 0]].concat(res.ht);
      var roots = AV.huffForest(ht, n, m, sym);
      var names = []; for (var i = 1; i <= n; i++) names.push(sym ? sym[i - 1] : String(i));
      var codes = {}, steps = [], done = [];
      function table(cur) {
        return { head: [sym ? '字符' : 'i', '权值', '编码'],
          rows: names.map(function (s, k) { return [s, String(w[k]), codes[s] != null ? codes[s] : (k + 1 === cur.i ? cur.partial : '')]; }),
          hl: cur.i ? [cur.i - 1] : [] };
      }
      function snap(line, say, cur, path, vars, curRow) {
        steps.push({ line: line, say: say,
          tree: { roots: roots, current: cur || null, visited: done.slice(), highlight: path || [] },
          panels: { table: table(curRow || {}), vars: vars || [] } });
      }
      snap(5, '先按算法 5.10 建好哈夫曼树（结点下方小字是它在 HT 中的下标' + (sym ? '，叶子还标了字符' : '') + '），约定左分支记 0、右分支记 1。准备好长度为 n=' + n + ' 的临时数组 cd，cd[' + (n - 1) + ']=\'\\0\'。', null);
      for (i = 1; i <= n; i++) {
        var s = names[i - 1], start = n - 1, c = i, f = ht[i][1], cd = [], path = ['h' + i];
        snap(9, '求 ' + s + '（权 ' + w[i - 1] + '）的编码：从叶子 ' + i + ' 出发，c=' + i + '，f=HT[' + i + '].parent=' + f + '。', 'h' + i, path.slice(),
          [['i', String(i)], ['c', String(c)], ['f', String(f)], ['start', String(start)], ['cd', '']], { i: i, partial: '' });
        while (f !== 0) {
          start--;
          var left = ht[f][2] === c, bit = left ? '0' : '1';
          cd.unshift(bit);
          path.push('h' + f);
          var oldC = c;
          c = f; f = ht[f][1];
          snap(left ? 13 : 14, '结点 ' + oldC + ' 是结点 ' + c + ' 的' + (left ? '左' : '右') + '孩子 → cd[' + start + ']=\'' + bit + '\'。编码从右往左填，现在是 ' + cd.join('') + '；' + (f ? '继续向上，c=' + c + '，f=' + f + '。' : '到根了。'),
            'h' + c, path.slice(), [['i', String(i)], ['c', String(c)], ['f', String(f)], ['start', String(start)], ['cd', cd.join('')]], { i: i, partial: cd.join('') + '…' });
        }
        codes[s] = cd.join('');
        done.push('h' + i);
        snap(18, '把 &cd[' + start + '] 复制到 HC[' + i + ']：' + s + ' 的编码是 ' + codes[s] + '（长度 ' + codes[s].length + ' = 叶子到根的路径长度）。', 'h' + i, path.slice(),
          [['i', String(i)], ['start', String(start)], ['HC[' + i + ']', codes[s]]], { i: i });
      }
      var bits = 0; for (i = 0; i < n; i++) bits += w[i] * codes[names[i]].length;
      snap(20, '全部编码求完。任一编码都不是别的编码的前缀（前缀编码），权值大的编码短。按权值加权的总长 Σw·l = ' + bits + '，正好是 WPL。', null, [], [], {});
      return { steps: steps, result: { codes: codes } };
    }
  };
})();
