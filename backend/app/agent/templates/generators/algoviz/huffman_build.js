/* huffman_build：构造哈夫曼树（教材算法 5.10）——HT 表 + 森林逐步合并。params {weights: [...]} */
(function () {

  AV.tracers.huffman_build = {
    name: '构造哈夫曼树',
    legend: { cur: '新生成的结点', hl: '本轮选中的 s1、s2' },
    title: function () { return '构造哈夫曼树'; },
    inputs: [AV.IN.weights],
    panels: function () { return [{ key: 'table', title: 'HT 表（0 号单元不用）', kind: 'table', place: 'side' }]; },
    normalize: function (p) { p = p || {}; return { weights: AV.checkWeights(p.weights) }; },
    code: function () {
      return [
        'void CreateHuffmanTree(HuffmanTree &HT,int n)',
        '{// 构造哈夫曼树 HT',
        '  if(n<=1) return;',
        '  m=2*n-1;',
        '  HT=new HTNode[m+1];       // 0 号单元未用，HT[m] 是根',
        '  for(i=1;i<=m;++i)         // 双亲、左右孩子都置 0',
        '    {HT[i].parent=0;HT[i].lchild=0;HT[i].rchild=0;}',
        '  for(i=1;i<=n;++i)         // 输入前 n 个叶子的权值',
        '    cin>>HT[i].weight;',
        '  for(i=n+1;i<=m;++i)',
        '  {// n-1 次选择、删除、合并',
        '    Select(HT,i-1,s1,s2);   // 选双亲为 0、权值最小的两个',
        '    HT[s1].parent=i;HT[s2].parent=i;',
        '    HT[i].lchild=s1;HT[i].rchild=s2;',
        '    HT[i].weight=HT[s1].weight+HT[s2].weight;',
        '  }',
        '}'
      ];
    },
    run: function (p) {
      var w = p.weights, n = w.length, m = 2 * n - 1, res = AV.huffman(w);
      var ht = [[0, 0, 0, 0]], k;
      for (k = 1; k <= m; k++) ht.push([k <= n ? w[k - 1] : 0, 0, 0, 0]);
      var steps = [];
      function snap(line, say, upto, hlNodes, cur, hlRows, hlCells) {
        steps.push({ line: line, say: say,
          tree: { roots: AV.huffForest(ht, n, upto, null), current: cur || null, visited: [], highlight: hlNodes || [] },
          panels: { table: AV.huffTable(ht, n, upto, hlRows, hlCells) } });
      }
      snap(9, 'n = ' + n + ' 个权值，m = 2n−1 = ' + m + '。HT 前 ' + n + ' 行放叶子的权值，parent / lchild / rchild 都是 0：现在是 ' + n + ' 棵只有根的树组成的森林。', n);
      res.steps.forEach(function (s, idx) {
        var i = s.i, s1 = s.s1, s2 = s.s2;
        snap(12, '第 ' + (idx + 1) + ' 次合并（i=' + i + '）：在 HT[1..' + (i - 1) + '] 中选双亲为 0、权值最小的两个：s1=' + s1 + '（权 ' + ht[s1][0] + '）、s2=' + s2 + '（权 ' + ht[s2][0] + '）' + (ht[s1][0] === ht[s2][0] ? '，权值相同取下标小的作 s1' : '') + '。',
          i - 1, ['h' + s1, 'h' + s2], null, [s1 - 1, s2 - 1]);
        ht[s1][1] = i; ht[s2][1] = i; ht[i][2] = s1; ht[i][3] = s2; ht[i][0] = ht[s1][0] + ht[s2][0];
        snap(15, '新结点 ' + i + '：权值 ' + ht[s1][0] + '+' + ht[s2][0] + '=' + ht[i][0] + '，lchild=' + s1 + '、rchild=' + s2 + '；HT[' + s1 + ']、HT[' + s2 + '] 的 parent 改为 ' + i + '，它们从森林里“删除”。' + (i === m ? '' : '森林里还剩 ' + (m - i) + ' 棵树。'),
          i, ['h' + s1, 'h' + s2], 'h' + i, [i - 1], [[s1 - 1, 2], [s2 - 1, 2], [i - 1, 1], [i - 1, 3], [i - 1, 4]]);
      });
      // WPL：各叶子权值 × 路径长度
      var terms = [];
      for (k = 1; k <= n; k++) { var d = 0, c = k; while (ht[c][1]) { d++; c = ht[c][1]; } terms.push(w[k - 1] + '×' + d); }
      snap(16, '只剩一棵树，HT[' + m + '] 是根，哈夫曼树建成。WPL = ' + terms.join(' + ') + ' = ' + res.wpl + '（也等于所有新结点权值之和）。', m, [], 'h' + m);
      return { steps: steps, result: { ht: res.ht, wpl: res.wpl } };
    }
  };
})();
