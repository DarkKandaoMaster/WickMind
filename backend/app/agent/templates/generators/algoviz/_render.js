/* algoviz 渲染器：读 widget-config → 追踪器跑出步骤 → 合并成"拍" → 共享播放器 WMPlayer（_player/wm_player.js）自动讲解。
 * 画面：SVG 树 / 数组 / 图 + 栈 / 队列 / 序列 / 表格面板 + 代码逐行高亮；字幕在舞台上方、控件条在底部（都由 WMPlayer 管）。
 * 动效：每个小步之间"按 key 复用元素"补间（WMPlayer.snap → 静态重画 → WMPlayer.morph）——数组格按记录对上
 *   （交换沿弧线换位、复制从源格飞过去、新元素从上方落入），图 / 树结点按 id、指针按名字、栈 / 队列格按位置对齐，
 *   颜色与文字变化做渐变；跳步时直接画静态快照。
 * 合并节拍（AV.beats，只看步骤里已有的字段，不改追踪器）：每步先判断"做"（数据变了：数组记录、树结构、链表、
 *   串的对齐、栈 / 队列 / 序列面板）还是"看"（只换高亮 / 变量），再贪心合并：看 + 做（比较 + 交换）、看 + 做 + 做
 *   （暂存 + 后移）、同一行的连续两次看、同一行的连续两次做；个别追踪器的"趟开始"行并进下一步（AV.BEAT_LEAD）。
 *   一拍最多 3 小步、字幕合计不超过 110 字；第一步（介绍）和最后一步（总结）永远单独成拍。
 * 字幕精简（AV.SHORT / AV.beatCaption）：同一代码行第一次出现讲全，之后按原文里的数字改成短句（"97 比 76 大，交换"），
 *   只对列出的追踪器 + 行号生效，对不上就用原文；给小灯的 WIDGET_STATE 仍是原文。
 * 与父页面的约定（同 quiz.html；朗读 / 可见性见 wm_player.js 顶部）：
 *   WIDGET_PROGRESS {widget:'algoviz', text:'7 / 15'}（播放器发，按拍计）
 *   WIDGET_STATE    {widget:'algoviz', summary:'第 7 / 15 步：…', detail:{…}}
 *   WIDGET_EVENT    {widget:'algoviz', event:'demo_done', topicId, algo, params, steps}  —— 第一次播完最后一拍时发（每组输入一次）
 *   收 SET_WIDGET_STATE {state:{restart:true}} 重播、{state:{projector:true|false}} 开关投影模式；HIGHLIGHT_ELEMENT {target} 闪一下元素。
 * 投影模式：控制条「投影」按钮 / P 键 / 地址栏 #proj，字号与结点放大 1.4 倍；#step=N 直接停在第 N 拍（截图用），#autoplay=0 不自动播。
 */
var AV = typeof AV !== 'undefined' ? AV : {};

// ---------------------------------------------------------------- 合并节拍（不碰 DOM，node 里也能跑）
AV.BEAT = { MAXC: 110, MAXN: 3 };
// "趟开始"这类说明行：并进紧跟的第一次比较（追踪器 → 代码行号）
AV.BEAT_LEAD = { bubble_sort: [6], selection_sort: [4] };
AV.dataSig = function (s, dataPanels) {
  var m = s.main, out = '';
  if (m && m.type === 'array') out = (m.rows || []).map(function (r) { return r.cells.map(function (c) { return String(c.t == null ? '' : c.t) + (c.m || ''); }).join(','); }).join('/');
  else if (m && m.type === 'llist') out = JSON.stringify([m.row, m.below, (m.links || []).map(function (l) { return [l[0], l[1]]; })]);
  else if (m && m.type === 'strmatch') out = (m.rows || []).map(function (r) { return (r.off || 0) + ':' + r.cells.map(function (c) { return c.t; }).join(''); }).join('/');
  else if (!m && s.tree) out = (s.tree.roots || []).map(function w(n) { return n ? n.id + n.label + '(' + w(n.l) + ',' + w(n.r) + ')' : ''; }).join(';');
  (dataPanels || []).forEach(function (k) { var v = (s.panels || {})[k]; out += '|' + (v == null ? '' : JSON.stringify(v)); });
  return out;
};
// steps → [[步下标…] 每拍]
AV.beats = function (steps, algo, panelDefs) {
  var n = steps.length, B = AV.BEAT, lead = AV.BEAT_LEAD[algo] || [];
  var dp = (panelDefs || []).filter(function (d) { return d.kind === 'stack' || d.kind === 'queue' || d.kind === 'seq'; }).map(function (d) { return d.key; });
  var sig = steps.map(function (s) { return AV.dataSig(s, dp); });
  var act = sig.map(function (x, i) { return i > 0 && x !== sig[i - 1]; });
  function len(k) { return String(steps[k].say || '').length; }
  function capLen(b) { var t = 0; b.forEach(function (k) { t += len(k); }); return t; }
  function canJoin(b, k) {
    if (k === n - 1 || b[0] === 0 || b.length >= B.MAXN) return false;
    if (capLen(b) + len(k) > B.MAXC) return false;
    var last = b[b.length - 1], hasAct = b.some(function (x) { return act[x]; });
    var sameLine = steps[k].line === steps[last].line;
    if (!sameLine && !(steps[k].line > steps[last].line)) return false;   // 代码行往回跳 = 进了下一轮循环，另起一拍
    if (act[k]) {
      if (!act[last]) return !hasAct;                       // 看 → 做（比较 + 交换）
      if (b.length === 1) return sameLine;                  // 同一行连着两个动作（连着两个进队）
      return b.length === 2 && !act[b[0]] && !sameLine;     // 看 → 做 → 做（暂存 + 后移）
    }
    if (act[last]) return false;                            // 做完之后的"看"另起一拍
    if (b.length === 1 && lead.indexOf(steps[last].line) >= 0) return true;   // 趟开始 + 第一次比较
    if (!sameLine || hasAct) return false;
    if (k + 1 < n - 1 && act[k + 1] && b.length + 2 > B.MAXN) return false;   // 给紧跟的"做"留位置
    return true;
  }
  var out = [], cur = null;
  for (var i = 0; i < n; i++) {
    if (cur && canJoin(cur, i)) cur.push(i);
    else { cur = [i]; out.push(cur); }
  }
  return out;
};

// ---------------------------------------------------------------- 字幕精简（只在播放层做，不改追踪器）
// 同一代码行的步骤第一次出现时照原文讲全；之后再出现，按原文里已有的数字 / 名字改成短句（第一次说全、之后说短）。
// 只给下面列出的追踪器 + 行号写了规则；正则对不上原文（或原文里有"稳定""监视哨"这类关键概念）就返回 null = 不精简，
// 返回 '' = 这一小步在拍内不单独说（比如"交换后 …"已经在前面的"比较 …，交换"里说过）。
AV.SHORT = {
  bubble_sort: {
    6: function (t) { var m = /^第 (\d+) 趟/.exec(t); return m ? '第 ' + m[1] + ' 趟' : null; },
    8: function (t) {
      if (/稳定/.test(t)) return null;
      var m = /^比较 r\[\d+\]=(\S+) 和 r\[\d+\]=(\S+)：(.*)$/.exec(t);
      if (!m) return null;
      return /要交换/.test(m[3]) ? m[1] + ' 比 ' + m[2] + ' 大，交换' : m[1] + '、' + m[2] + ' 不用换';
    },
    11: function (t) { return /^交换后 /.test(t) ? '' : null; },
    13: function (t) {
      if (/一次交换都没有/.test(t)) return null;
      var m = /^第 (\d+) 趟结束：.*?r\[\d+\]=(\S+) 到了最终位置/.exec(t);
      return m ? '第 ' + m[1] + ' 趟结束，' + m[2] + ' 到了最终位置' : null;
    }
  },
  selection_sort: {
    4: function (t) { var m = /^第 (\d+) 趟：.*先假设 k=i=\d+（r\[k\]=(\S+?)）/.exec(t); return m ? '第 ' + m[1] + ' 趟，先设 ' + m[2] + ' 最小' : null; },
    6: function (t) {
      var m = /^比较 r\[\d+\]=(\S+) 和当前最小 r\[\d+\]=(\S+)：(不更小|更小)/.exec(t);
      if (!m) return null;
      if (m[3] === '不更小') return m[1] + ' 不比 ' + m[2] + ' 小';
      var k = /k=(\d+)。/.exec(t);
      return m[1] + ' 更小' + (k ? '，k=' + k[1] : '');
    },
    7: function (t) { var m = /最小的 (\S+) 本来就在/.exec(t); return m ? m[1] + ' 已在原位，不用换' : null; },
    8: function (t) { var m = /交换 r\[\d+\]=(\S+) 和 r\[\d+\]=(\S+?)。/.exec(t); return m ? '交换 ' + m[1] + ' 和 ' + m[2] : null; }
  },
  insertion_sort: {
    4: function (t) {
      var m = /^第 (\d+) 趟（i=\d+）：比较 r\[\d+\]=(\S+) 和有序区最后一个 r\[\d+\]=(\S+)：(.*)$/.exec(t);
      if (!m) return null;
      return /更小/.test(m[4]) ? '第 ' + m[1] + ' 趟：' + m[2] + ' 比 ' + m[3] + ' 小，要往前插' : '第 ' + m[1] + ' 趟：' + m[2] + ' 不小于 ' + m[3] + '，不用动';
    },
    6: function (t) { var m = /^把 r\[\d+\]=(\S+) 暂存到监视哨/.exec(t); return m ? m[1] + ' 存进 r[0]' : null; },
    7: function (t) { var m = /先把 r\[\d+\]=(\S+) 后移到/.exec(t); return m ? m[1] + ' 后移' : null; },
    8: function (t) {
      if (/监视哨自己/.test(t)) return '碰到监视哨，停';
      var m = /^j=\d+：比较 r\[0\]=(\S+) 和 r\[\d+\]=(\S+)：(.*)$/.exec(t);
      if (!m) return null;
      if (/还更小/.test(m[3])) return m[1] + ' 比 ' + m[2] + ' 小';
      var k = /j\+1=(\d+)/.exec(m[3]);
      return k ? m[1] + ' 不小于 ' + m[2] + '，插在 r[' + k[1] + ']' : null;
    },
    9: function (t) { var m = /^r\[\d+\]=(\S+) 后移到/.exec(t); return m ? m[1] + ' 后移' : null; },
    10: function (t) { var m = /^把 r\[0\]=(\S+) 放进 (r\[\d+\])/.exec(t); return m ? m[1] + ' 放进 ' + m[2] : null; }
  },
  graph_bfs: {
    8: function (t) { var m = /^队头 (\S+) 出队，u=\S+，依次检查它的邻接点：(.+)。$/.exec(t); return m ? m[1] + ' 出队，检查 ' + m[2] : null; },
    10: function (t) { var m = /^(\S+) 已经访问过，跳过。$/.exec(t); return m ? m[1] + ' 访问过了' : null; },
    13: function (t) { var m = /^(\S+) 还没访问：访问它/.exec(t); return m ? '访问 ' + m[1] + ' 并进队' : null; }
  },
  seq_stack: {
    9: function (t) { var m = /^Push\((\S+?)\)：.*栈不满。$/.exec(t); return m ? 'Push(' + m[1] + ')：栈不满' : null; },
    10: function (t) { var m = /^\*S\.top\+\+=e：(\S+) 存进 top 指的单元 \[\d+\]，然后 top 加 1 指向 \[(\d+)\]/.exec(t); return m ? m[1] + ' 入栈，top 指向 [' + m[2] + ']' : null; },
    15: function (t) { return /^Pop\(\)：S\.top≠S\.base，栈不空。$/.test(t) ? 'Pop()：栈不空' : null; },
    16: function (t) { var m = /^e=\*--S\.top：top 先减 1 指向 \[(\d+)\]，把栈顶元素 (\S+) 赋给 e/.exec(t); return m ? 'top 减到 [' + m[1] + ']，弹出 ' + m[2] : null; }
  }
};
// 一拍的字幕：短句之间用逗号连成一句，原文照原样；全部小步都被省掉时退回原文
AV.beatCaption = function (steps, beat, algo) {
  var rules = AV.SHORT[algo] || {}, parts = [], buf = [];
  if (!steps._firstLine) {
    var seen = {};
    steps._firstLine = steps.map(function (s) { var f = !seen[s.line]; seen[s.line] = 1; return f; });
  }
  function flush() { if (buf.length) { parts.push(buf.join('，') + '。'); buf = []; } }
  beat.forEach(function (k) {
    var s = steps[k], full = String(s.say || ''), fn = rules[s.line], short = null;
    if (fn && !steps._firstLine[k]) { try { short = fn(full); } catch (e) { short = null; } }
    if (short == null) { flush(); parts.push(full); }
    else if (short) buf.push(short);
  });
  flush();
  var text = parts.join(' ');
  return text || beat.map(function (k) { return steps[k].say || ''; }).join(' ');
};

(function () {
  if (typeof document === 'undefined') return;   // node 对拍只用上面的 AV.beats
  var cfg = {};
  try { cfg = JSON.parse(document.getElementById('widget-config').textContent) || {}; } catch (e) { cfg = {}; }
  var $ = function (id) { return document.getElementById(id); };
  var SVGNS = 'http://www.w3.org/2000/svg';
  var kid = document.documentElement.dataset.style === 'kid';
  var WM = window.WMPlayer;
  var tracer = AV.tracers[cfg.algo];
  var params = null, code = [], steps = [], beats = [], cur = 0, doneKeys = {}, lastState = '', player = null;
  var lastRoots = null, nodeEls = {}, edgeEls = [], threadLayer = null, noteLayer = null, posMap = {};
  var SUB_MS = 460, GAP_MS = 180;   // 一拍里每个小步的补间时长、小步之间的停顿（1× 名义毫秒）
  var READ_CPS = 7;                 // 没有配音时的默读速度（数据结构课的学生；有配音时以朗读为准）

  // 颜色表：全部指向 algoviz.html 里的 --av-* 变量（它们又取自注入的主题变量），渲染器里别处不再写颜色
  var C = {
    bg: 'var(--av-bg)', panel: 'var(--av-panel)', line: 'var(--av-line)', lineSoft: 'var(--av-line-soft)',
    ink: 'var(--av-ink)', ink2: 'var(--av-ink-2)', btnLine: 'var(--av-btn-line)', chip: 'var(--av-chip)',
    amber: 'var(--av-amber)', amberSoft: 'var(--av-amber-soft)', amberDeep: 'var(--av-amber-deep)', rej: 'var(--av-rej)'
  };
  var K = 1;   // 投影模式 1.4：树 / 数组的放大上限跟着乘

  // 数组 / 图 / 桶 / 键值面板的样式（第 2～8 章追踪器用）。语义：比较中 = 琥珀浅底、关键 / 当前 = 琥珀实心、
  // 已就位 / 已访问 = 墨色描边、枢轴 / 完成 = 墨色实心、舍弃 = 灰色虚线
  (function injectCss() {
    var css = [
      '.acell .box{fill:' + C.panel + ';stroke:' + C.ink2 + ';stroke-width:1.4;transition:fill .2s,stroke .2s}',
      '.acell .bar{fill:' + C.line + ';transition:fill .2s}',
      '.acell .v{font-family:var(--mono);font-size:15px;font-weight:700;fill:' + C.ink + ';text-anchor:middle;dominant-baseline:central}',
      '.acell .v.small{font-size:12.5px}',
      '.acell .mk{font-size:11px;font-weight:700}',
      '.acell .dg{fill:' + C.amberDeep + ';font-weight:800;text-decoration:underline}',
      '.acell.cmp .box{fill:' + C.amberSoft + ';stroke:' + C.amber + ';stroke-width:2.2}.acell.cmp .bar{fill:' + C.amber + '}',
      '.acell.key .box{fill:' + C.amber + ';stroke:' + C.amberDeep + ';stroke-width:2.4}.acell.key .bar{fill:' + C.amberDeep + '}',
      '.acell.sorted .box{fill:' + C.chip + ';stroke:' + C.ink + ';stroke-width:2}.acell.sorted .bar{fill:' + C.ink + ';fill-opacity:.45}',
      '.acell.pivot .box{fill:' + C.ink + ';stroke:' + C.ink + ';stroke-width:2.2}.acell.pivot .v{fill:' + C.panel + '}.acell.pivot .bar{fill:' + C.ink + '}',
      '.acell.grp .box{stroke:' + C.ink + ';stroke-width:2.4}.acell.grp .bar{fill:' + C.chip + ';stroke:' + C.ink + '}',
      '.acell.dim{opacity:.35}',
      '.acell.empty .box,.acell.sent .box{stroke-dasharray:4 3}.acell.empty .box{fill:none;stroke:' + C.ink2 + '}',
      '.aidx{font-family:var(--mono);font-size:10.5px;fill:' + C.ink2 + ';text-anchor:middle}',
      '.aptr{font-family:var(--mono);font-size:11.5px;font-weight:700;fill:' + C.amberDeep + ';text-anchor:middle}',
      '.alab{font-family:var(--mono);font-size:12px;fill:' + C.ink2 + ';text-anchor:end;dominant-baseline:central}',
      '.aspan path{fill:none;stroke:' + C.ink + ';stroke-width:1.4}.aspan text{font-family:var(--mono);font-size:11px;fill:' + C.ink + ';text-anchor:middle}',
      '.aspan.alt path{stroke:' + C.amberDeep + '}.aspan.alt text{fill:' + C.amberDeep + '}',
      '.gedge{stroke:' + C.btnLine + ';stroke-width:1.8;fill:none}',
      '.gedge.cur{stroke:' + C.amber + ';stroke-width:3.4}',
      '.gedge.tree{stroke:' + C.ink + ';stroke-width:3.2}',
      '.gedge.hl{stroke:' + C.amber + ';stroke-opacity:.7;stroke-width:2.4}',
      '.gedge.dim{stroke-opacity:.3}',
      '.gedge.bad{stroke:' + C.rej + ';stroke-dasharray:5 4;stroke-width:2}',
      '.gw rect{fill:' + C.panel + '}.gw text{font-family:var(--mono);font-size:12px;fill:' + C.ink2 + ';text-anchor:middle;dominant-baseline:central}',
      '.gw.cur text{fill:' + C.amberDeep + ';font-weight:700}.gw.tree text{fill:' + C.ink + ';font-weight:700}.gw.dim{opacity:.3}.gw.bad text{fill:' + C.rej + ';text-decoration:line-through}',
      '.gm{fill:' + C.btnLine + '}.gm.dim{fill-opacity:.3}.gm.cur{fill:' + C.amber + '}.gm.tree{fill:' + C.ink + '}.gm.hl{fill:' + C.amber + '}.gm.bad{fill:' + C.rej + '}',
      '.gnode circle{fill:' + C.panel + ';stroke:' + C.ink2 + ';stroke-width:1.8}',
      '.gnode text{font-family:var(--mono);font-size:14px;font-weight:700;fill:' + C.ink + ';text-anchor:middle;dominant-baseline:central}',
      '.gnode.vis circle{fill:' + C.chip + ';stroke:' + C.ink + ';stroke-width:2.4}',
      '.gnode.hl circle{fill:' + C.amberSoft + ';stroke:' + C.amber + ';stroke-width:2.2}',
      '.gnode.cur circle{fill:' + C.amber + ';stroke:' + C.amberDeep + ';stroke-width:2.6}',
      '.gnode.done circle{fill:' + C.ink + ';stroke:' + C.ink + '}.gnode.done text{fill:' + C.panel + '}',
      '.gnode.dim{opacity:.35}',
      '.gnote rect{fill:' + C.chip + ';stroke:' + C.line + ';stroke-width:1}.gnote text{font-family:var(--mono);font-size:11px;fill:' + C.ink + ';text-anchor:middle;dominant-baseline:central}',
      '.bk{display:grid;grid-template-columns:repeat(10,minmax(0,1fr));gap:4px}',
      '.bk .col{display:flex;flex-direction:column;gap:3px;min-width:0}',
      '.bk .h{font-family:var(--mono);font-size:calc(11.5px * var(--k));color:' + C.ink2 + ';text-align:center;border-bottom:1px solid ' + C.lineSoft + ';padding-bottom:2px}',
      '.bk .col.on .h{color:' + C.amberDeep + ';font-weight:700}',
      '.bk .cell{text-align:center;padding:3px 1px;font-size:calc(12px * var(--k))}',
      '.bk .cell.new{background:' + C.amber + ';border-color:' + C.amberDeep + ';color:' + C.ink + ';font-weight:700}',
      '.kv{display:flex;flex-wrap:wrap;gap:6px 16px;font-family:var(--mono);font-size:calc(13px * var(--k))}',
      '.kv span b{color:' + C.ink2 + ';font-weight:500;margin-right:5px}',
      '.kv span.on{color:' + C.amberDeep + ';font-weight:700}',
      '.apanel{display:block;width:100%;height:auto}',
      '.legend i.sw{border-radius:3px}',
      '.legend i.sw-cmp{background:' + C.amberSoft + ';border-color:' + C.amber + '}',
      '.legend i.sw-key,.legend i.sw-cur{background:' + C.amber + ';border-color:' + C.amberDeep + '}',
      '.legend i.sw-sorted,.legend i.sw-vis{background:' + C.chip + ';border-color:' + C.ink + ';border-width:2px}',
      '.legend i.sw-pivot,.legend i.sw-done{background:' + C.ink + ';border-color:' + C.ink + '}',
      '.legend i.sw-grp{background:' + C.panel + ';border-color:' + C.ink + ';border-width:2.4px}',
      '.legend i.sw-hl{background:' + C.amberSoft + ';border-color:' + C.amber + '}',
      '.legend i.sw-dim{opacity:.35}',
      '.legend i.sw-cur,.legend i.sw-vis,.legend i.sw-done,.legend i.sw-hl{border-radius:999px}',
      '.legend i.sw-etree,.legend i.sw-ecur,.legend i.sw-ebad,.legend i.sw-ehl,.legend i.sw-edim{width:18px;height:0;border-radius:0;border-width:0;border-top-width:3px;border-top-style:solid;vertical-align:3px;background:none}',
      '.legend i.sw-ehl{border-top-color:' + C.amber + ';opacity:.7}.legend i.sw-edim{border-top-color:' + C.btnLine + ';opacity:.5}.legend i.sw-etree{border-top-color:' + C.ink + '}.legend i.sw-ecur{border-top-color:' + C.amber + '}.legend i.sw-ebad{border-top-color:' + C.rej + ';border-top-style:dashed;border-top-width:2px}'
    ].join('\n');
    var st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  })();

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function sv(tag, attrs, text) {
    var e = document.createElementNS(SVGNS, tag);
    for (var k in attrs || {}) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    return e;
  }
  function tr(x, y) { return 'translate(' + (+x).toFixed(2) + ' ' + (+y).toFixed(2) + ')'; }
  function post(msg) { try { window.parent.postMessage(msg, '*'); } catch (e) {} }
  var svgSeq = 0;
  function svgId(svg) { if (!svg._avId) svg._avId = 'g' + (++svgSeq) + '-'; return svg._avId; }

  // ---------------------------------------------------------------- 输入描述
  function inputText(p) {
    if (!tracer || !p) return '';
    return tracer.inputs.map(function (f) {
      var v = p[f.key];
      if (v == null || v === '') return '';
      if (f.type === 'select') { var o = (f.options || []).filter(function (x) { return x[0] === String(v); })[0]; v = o ? o[1] : v; }
      else if (f.format) v = f.format(v, p);
      else if (Array.isArray(v)) v = v.join(', ');
      return v;
    }).filter(Boolean).join(' · ');
  }

  // ---------------------------------------------------------------- 树：中序位置定 x、深度定 y；森林逐棵往右排
  var UX = 46, UY = 60, PAD = 28;
  function layout(roots) {
    var pos = {}, x = 0, maxD = 0, hasCap = false, hasSub = false;
    roots.forEach(function (root, ti) {
      if (ti > 0) x += 0.6;
      if (root.cap) hasCap = true;
      (function walk(n, d) {
        if (!n) return;
        walk(n.l, d + 1);
        pos[n.id] = { x: x, d: d, n: n };
        if (n.sub != null) hasSub = true;
        x += 1; if (d > maxD) maxD = d;
        walk(n.r, d + 1);
      })(root, 0);
    });
    var top = PAD + (hasCap ? 18 : 0), uy = UY + (hasSub ? 6 : 0);
    var natW = Math.max(x - 1, 0) * UX + PAD * 2 + 40, natH = maxD * uy + top + PAD + (hasSub ? 16 : 0);
    // 小树不放大太多：viewBox 宽至少 = 容器宽 / 1.25（最多放大 1.25 倍；投影模式再 × 1.4）
    var boxW = ($('tree').clientWidth || 480) / (1.25 * K);
    var vbW = Math.max(natW, 360 / K, boxW), vbH = Math.max(natH, 150), offX = (vbW - natW) / 2 + PAD + 20, offY = (vbH - natH) / 2 + top;
    for (var id in pos) { pos[id].cx = offX + pos[id].x * UX; pos[id].cy = offY + pos[id].d * uy; }
    return { pos: pos, w: vbW, h: vbH };
  }

  // 元素 key：T 前缀（树只画在主视图里）。结点 / 小注按 translate 定位，结构变了按 id 挪过去；连线前半程旧的淡出、后半程新的淡入
  function buildTree(roots) {
    var svg = $('tree');
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    nodeEls = {}; edgeEls = [];
    if (!roots || !roots.length) {
      svg.setAttribute('viewBox', '0 0 360 120');
      svg.appendChild(sv('text', { x: 180, y: 64, 'class': 'empty-tree', 'data-k': 'T-empty' }, '（还没有结点）'));
      posMap = {};
      return;
    }
    var L = layout(roots), pos = L.pos;
    posMap = pos;
    svg.setAttribute('viewBox', '0 0 ' + L.w + ' ' + L.h);
    svg.style.maxWidth = ''; svg.style.margin = '';
    svg.setAttribute('aria-label', '树的示意图');
    var defs = sv('defs');
    var mk = sv('marker', { id: 'arr', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' });
    mk.appendChild(sv('path', { d: 'M0 0L10 5L0 10z', 'class': 'arrowhead' }));
    defs.appendChild(mk); svg.appendChild(defs);
    var gE = sv('g'), gN = sv('g');
    threadLayer = sv('g'); noteLayer = sv('g');
    svg.appendChild(gE); svg.appendChild(threadLayer); svg.appendChild(gN); svg.appendChild(noteLayer);
    var edgeLabels = tracer && tracer.view && tracer.view.edgeLabels;
    roots.forEach(function (root) {
      if (root.cap) gN.appendChild(sv('text', { transform: tr(pos[root.id].cx, pos[root.id].cy - 28), 'class': 'cap', 'data-k': 'T-cap-' + root.id, 'data-arc': 0 }, root.cap));
      (function walk(n) {
        if (!n) return;
        [['l', n.l], ['r', n.r]].forEach(function (pair) {
          var c = pair[1]; if (!c) return;
          var a = pos[n.id], b = pos[c.id];
          var dx = b.cx - a.cx, dy = b.cy - a.cy, len = Math.sqrt(dx * dx + dy * dy) || 1;
          var r1 = 18, r2 = c.nul ? 9 : 18;
          var line = sv('line', { x1: a.cx + dx / len * r1, y1: a.cy + dy / len * r1, x2: b.cx - dx / len * r2, y2: b.cy - dy / len * r2, 'class': 'edge', 'data-k': 'T-e-' + n.id + '-' + c.id, 'data-late': '' });
          gE.appendChild(line);
          edgeEls.push({ el: line, from: n.id, to: c.id });
          if (edgeLabels && !c.nul) {
            var mx = (a.cx + b.cx) / 2 + (pair[0] === 'l' ? -9 : 9), my = (a.cy + b.cy) / 2 - 3;
            gE.appendChild(sv('text', { x: mx, y: my, 'class': 'elab', 'text-anchor': 'middle', 'data-k': 'T-el-' + c.id, 'data-late': '' }, pair[0] === 'l' ? '0' : '1'));
          }
          walk(c);
        });
      })(root);
    });
    Object.keys(pos).forEach(function (id) {
      var p = pos[id], n = p.n;
      var g = sv('g', { 'class': 'node' + (n.nul ? ' nul' : ''), 'data-id': id, 'data-k': 'T-n-' + id, 'data-arc': 0, transform: tr(p.cx, p.cy), 'data-enter': '0,-14' });
      if (!n.nul) g.appendChild(sv('circle', { cx: 0, cy: 0, r: 17 }));
      var lb = String(n.label);
      g.appendChild(sv('text', { x: 0, y: 0.5, 'class': 'lb' + (lb.length > 2 ? ' small' : '') }, lb));
      if (n.sub != null) g.appendChild(sv('text', { x: 0, y: 31, 'class': 'sub' }, n.sub));
      gN.appendChild(g);
      nodeEls[id] = g;
    });
  }

  function paintTree(t) {
    t = t || {};
    var roots = t.roots || [];
    if (roots !== lastRoots) { buildTree(roots); lastRoots = roots; }
    var vis = {}, hl = {};
    (t.visited || []).forEach(function (id) { vis[id] = 1; });
    (t.highlight || []).forEach(function (id) { hl[id] = 1; });
    for (var id in nodeEls) {
      var g = nodeEls[id];
      g.classList.toggle('visited', !!vis[id]);
      g.classList.toggle('hl', !!hl[id] && id !== t.current);
      g.classList.toggle('cur', id === t.current);
    }
    // 两端都在高亮集合（或是当前结点）里的边一起高亮：回溯路径、栈里相邻的结点
    edgeEls.forEach(function (e) { e.el.classList.toggle('hl', !!((hl[e.from] || e.from === t.current) && (hl[e.to] || e.to === t.current))); });
    // 线索：{from, to, kind}（虚线弧 + 箭头）
    if (threadLayer) {
      while (threadLayer.firstChild) threadLayer.removeChild(threadLayer.firstChild);
      (t.threads || []).forEach(function (th) {
        var a = posMap[th.from], b = posMap[th.to];
        if (!a || !b) return;
        var mx = (a.cx + b.cx) / 2, my = Math.min(a.cy, b.cy) - 26 - Math.abs(a.cx - b.cx) * 0.08;
        // 起点、终点都在结点上方偏一侧，避开树枝；终点留出箭头的位置
        var sx = a.cx + (b.cx < a.cx ? -8 : 8), ex = b.cx + (a.cx < b.cx ? -7 : 7);
        threadLayer.appendChild(sv('path', { d: 'M' + sx + ' ' + (a.cy - 16) + ' Q' + mx + ' ' + my + ' ' + ex + ' ' + (b.cy - 19), 'class': 'thread' + (th.hl ? ' hl' : ''), 'marker-end': 'url(#arr)', 'data-k': 'T-th-' + th.from + '-' + th.to, 'data-late': '' }));
      });
    }
    // 结点旁的小注（返回值、编号）
    if (noteLayer) {
      while (noteLayer.firstChild) noteLayer.removeChild(noteLayer.firstChild);
      var notes = t.notes || {};
      Object.keys(notes).forEach(function (id) {
        var p = posMap[id]; if (!p) return;
        var text = String(notes[id]), w = 10 + text.length * 7.2;
        for (var i = 0; i < text.length; i++) if (text.charCodeAt(i) > 255) w += 4;
        // 放在结点正右侧：同层结点在中序里至少隔一个（它们的公共祖先），右侧不会撞到别的结点
        var g = sv('g', { 'class': 'note', transform: tr(p.cx + 21, p.cy - 8.5), 'data-k': 'T-nt-' + id, 'data-arc': 0, 'data-enter': '-8,0' });
        g.appendChild(sv('rect', { x: 0, y: 0, width: w, height: 17, rx: 8.5 }));
        g.appendChild(sv('text', { x: 5, y: 9 }, text));
        noteLayer.appendChild(g);
      });
    }
  }

  // ---------------------------------------------------------------- 数组视图（排序 / 栈 / 队列 / 散列）：{type:'array', rows, spanRoom}
  // 格子按"记录"（显示文字 + 角标）对上一画：同一位置 → 同一个；否则找最近的同记录 → 挪过去（交换走弧线）；
  // 旧的那个还在原处（复制，如 r[0]=r[i]）→ 新格从它那里飞过来；都没有 → 从上方落入。空格按位置固定。
  var CW = 44, CH = 34, BH = 84;
  function cellText(c, x, y) {
    var t = sv('text', { 'class': 'v' + (String(c.t).length > 3 ? ' small' : ''), x: x, y: y });
    var s = String(c.t);
    if (c.d != null && c.d >= 0 && c.d < s.length) {
      var k = s.length - 1 - c.d;   // d = 从个位数起第几位
      if (k > 0) t.appendChild(sv('tspan', {}, s.slice(0, k)));
      t.appendChild(sv('tspan', { 'class': 'dg' }, s[k]));
      if (k < s.length - 1) t.appendChild(sv('tspan', {}, s.slice(k + 1)));
    } else t.appendChild(document.createTextNode(s));
    if (c.m) t.appendChild(sv('tspan', { 'class': 'mk', dy: -6 }, c.m));
    return t;
  }
  function assignCells(svg, list) {
    var prev = svg._avCells || [], taken = {}, pre = svgId(svg);
    svg._avN = svg._avN || 0;
    function dist(a, b) { return Math.abs(a.row - b.row) * 100 + Math.abs(a.k - b.k); }
    list.forEach(function (nc) {   // 1. 同一位置同一记录
      if (!nc.bk) { nc.uid = pre + 'e' + nc.row + '-' + nc.k; return; }
      for (var j = 0; j < prev.length; j++) {
        var p = prev[j];
        if (!taken[j] && p.bk === nc.bk && p.row === nc.row && p.k === nc.k) { nc.uid = p.uid; taken[j] = 1; return; }
      }
    });
    list.forEach(function (nc) {   // 2. 最近的同记录（没被占用的）→ 挪过去
      if (nc.uid) return;
      var best = -1;
      prev.forEach(function (p, j) { if (!taken[j] && p.bk === nc.bk && (best < 0 || dist(p, nc) < dist(prev[best], nc))) best = j; });
      if (best >= 0) { nc.uid = prev[best].uid; taken[best] = 1; }
    });
    list.forEach(function (nc) {   // 3. 复制品：从最近的同记录飞过来；否则新元素
      if (nc.uid) return;
      nc.uid = pre + 'c' + (++svg._avN);
      var best = null;
      prev.forEach(function (p) { if (p.bk === nc.bk && (!best || dist(p, nc) < dist(best, nc))) best = p; });
      if (best) nc.from = best.uid;
    });
    svg._avCells = list.filter(function (nc) { return nc.bk; }).map(function (nc) { return { bk: nc.bk, row: nc.row, k: nc.k, uid: nc.uid }; });
  }
  function drawArray(svg, a) {
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    var rows = a.rows || [], hasLab = rows.some(function (r) { return r.label; }), pre = svgId(svg);
    var lw = hasLab ? 46 : 6, maxC = 1, maxV = a.maxV || 1;
    rows.forEach(function (r) {
      maxC = Math.max(maxC, r.cells.length);
      r.cells.forEach(function (c) { if (typeof c.v === 'number' && c.v > maxV) maxV = c.v; });
    });
    var y = 6, list = [], gStatic = sv('g'), gCells = sv('g'), gPtr = sv('g');
    svg.appendChild(gStatic); svg.appendChild(gCells); svg.appendChild(gPtr);
    rows.forEach(function (r, ri) {
      var cy = y + (r.bars ? BH : 0), x0 = lw;
      if (r.label) gStatic.appendChild(sv('text', { x: lw - 8, y: cy + CH / 2, 'class': 'alab' }, r.label));
      r.cells.forEach(function (c, k) {
        var x = x0 + k * CW, empty = c.t === '' || c.t == null;
        list.push({ row: ri, k: k, bk: empty ? '' : String(c.t) + '|' + (c.m || ''), c: c, r: r, x: x, cy: cy });
        gStatic.appendChild(sv('text', { x: x + CW / 2, y: cy + CH + 13, 'class': 'aidx' }, String(r.base + k)));
        if (c.p && c.p.length) {   // 指针按名字对上一画：换位置时平移过去
          gPtr.appendChild(sv('text', { transform: tr(x + CW / 2, cy + CH + 27), 'class': 'aptr', 'data-k': pre + 'p' + ri + '-' + c.p[0], 'data-arc': 0 }, '↑' + c.p[0]));
          if (c.p.length > 1) {
            var rest = c.p.slice(1), widths = rest.map(function (nm) { return String(nm).length * 7 + 5; });
            var tot = widths.reduce(function (s, w) { return s + w; }, 0), xx = x + CW / 2 - tot / 2;
            rest.forEach(function (nm, q) {
              gPtr.appendChild(sv('text', { transform: tr(xx + widths[q] / 2, cy + CH + 40), 'class': 'aptr', 'data-k': pre + 'p' + ri + '-' + nm, 'data-arc': 0 }, String(nm)));
              xx += widths[q];
            });
          }
        }
      });
      var sy = cy + CH + 46;
      (r.spans || []).forEach(function (s, si) {
        var xa = x0 + (s.from - r.base) * CW + 4, xb = x0 + (s.to - r.base + 1) * CW - 4;
        var g = sv('g', { 'class': 'aspan' + (s.alt ? ' alt' : ''), 'data-k': pre + 's' + ri + '-' + s.from + '-' + s.to + '-' + si });
        g.appendChild(sv('path', { d: 'M' + xa + ' ' + sy + 'v5H' + xb + 'v-5' }));
        if (s.text) g.appendChild(sv('text', { x: (xa + xb) / 2, y: sy + 17 }, s.text));
        gStatic.appendChild(g);
      });
      y = cy + CH + 46 + (a.spanRoom ? 24 : 0) + 6;
    });
    assignCells(svg, list);
    list.forEach(function (it) {
      var c = it.c, g = sv('g', { 'class': 'acell ' + (c.c || ''), 'data-k': it.uid, transform: tr(it.x, it.cy), 'data-arc': it.bk ? 20 : 0,
        'data-from': it.from || null, 'data-enter': it.bk ? '0,-18' : null, 'data-exit': it.bk ? '0,-12' : null });
      if (it.r.bars && typeof c.v === 'number') {
        var h = 6 + (c.v / maxV) * (BH - 14);
        g.appendChild(sv('rect', { 'class': 'bar', x: 9, y: -4 - h, width: CW - 18, height: h, rx: 3 }));
      }
      g.appendChild(sv('rect', { 'class': 'box', x: 2, y: 0, width: CW - 4, height: CH, rx: 6 }));
      if (it.bk) g.appendChild(cellText(c, CW / 2, CH / 2 + 0.5));
      gCells.appendChild(g);
    });
    var w = lw + maxC * CW + 8;
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + y);
    svg.style.maxWidth = Math.round(w * 1.2 * K) + 'px';   // 元素少时不放得太大（投影模式 × 1.4）
    svg.style.margin = '0 auto';
    svg.setAttribute('aria-label', '数组示意图');
  }

  // ---------------------------------------------------------------- 图视图：{type:'graph', g:{names, edges[[u,v,w]], directed, pos}, node{}, edge{}, notes{}}
  var GW = 460, GH = 310, GR = 18, gLayout = null;
  function graphLayout(g) {
    if (gLayout && gLayout.g === g) return gLayout;
    var n = g.names.length, pts = [], P = 40, i;
    if (g.pos) {
      var xs = g.names.map(function (nm) { return g.pos[nm][0]; }), ys = g.names.map(function (nm) { return g.pos[nm][1]; });
      var mnx = Math.min.apply(null, xs), mxx = Math.max.apply(null, xs), mny = Math.min.apply(null, ys), mxy = Math.max.apply(null, ys);
      var sx = mxx > mnx ? (GW - 2 * P) / (mxx - mnx) : Infinity, sy = mxy > mny ? (GH - 2 * P) / (mxy - mny) : Infinity;
      var sc = Math.min(sx, sy); if (!isFinite(sc)) sc = 1;
      var offx = (GW - (mxx - mnx) * sc) / 2, offy = (GH - (mxy - mny) * sc) / 2;
      for (i = 0; i < n; i++) pts.push({ x: offx + (xs[i] - mnx) * sc, y: offy + (ys[i] - mny) * sc });
    } else {
      var R = Math.min(GW, GH) / 2 - P + 4;
      for (i = 0; i < n; i++) { var ang = -Math.PI / 2 + 2 * Math.PI * i / n; pts.push({ x: GW / 2 + R * Math.cos(ang), y: GH / 2 + R * Math.sin(ang) }); }
    }
    var has = {};
    g.edges.forEach(function (e) { has[e[0] + '>' + e[1]] = 1; });
    var geo = g.edges.map(function (e) {
      var a = pts[e[0]], b = pts[e[1]], dx = b.x - a.x, dy = b.y - a.y, len = Math.sqrt(dx * dx + dy * dy) || 1;
      var bend = g.directed && has[e[1] + '>' + e[0]] ? 22 : 0;
      var nx = -dy / len, ny = dx / len;
      var cx = (a.x + b.x) / 2 + nx * bend, cy = (a.y + b.y) / 2 + ny * bend;
      function trim(p, q, r) { var ex = q.x - p.x, ey = q.y - p.y, l = Math.sqrt(ex * ex + ey * ey) || 1; return { x: p.x + ex / l * r, y: p.y + ey / l * r }; }
      var c = { x: cx, y: cy }, s = trim(a, bend ? c : b, GR + 1), t = trim(b, bend ? c : a, GR + (g.directed ? 3 : 1));
      var d = bend ? 'M' + s.x + ' ' + s.y + ' Q' + cx + ' ' + cy + ' ' + t.x + ' ' + t.y : 'M' + s.x + ' ' + s.y + ' L' + t.x + ' ' + t.y;
      var mx = bend ? 0.25 * a.x + 0.5 * cx + 0.25 * b.x : (a.x + b.x) / 2, my = bend ? 0.25 * a.y + 0.5 * cy + 0.25 * b.y : (a.y + b.y) / 2;
      if (g.directed && !bend) { mx = a.x + dx * 0.42; my = a.y + dy * 0.42; }   // 有向边的权值放在靠起点一侧，离箭头远一点
      return { d: d, mx: mx, my: my };
    });
    gLayout = { g: g, pts: pts, geo: geo };
    return gLayout;
  }
  function drawGraph(svg, m) {
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    var g = m.g, L = graphLayout(g), node = m.node || {}, edge = m.edge || {}, notes = m.notes || {}, pre = svgId(svg);
    svg.setAttribute('viewBox', '0 0 ' + GW + ' ' + GH);
    svg.style.maxWidth = ''; svg.style.margin = '';
    svg.setAttribute('aria-label', '图的示意图');
    if (g.directed) {
      var defs = sv('defs');
      ['', 'cur', 'tree', 'hl', 'bad', 'dim'].forEach(function (k) {
        var mk = sv('marker', { id: 'ga' + k, viewBox: '0 0 10 10', refX: 8.5, refY: 5, markerWidth: 9, markerHeight: 9, markerUnits: 'userSpaceOnUse', orient: 'auto' });
        mk.appendChild(sv('path', { d: 'M0 0L10 5L0 10z', 'class': 'gm ' + k }));
        defs.appendChild(mk);
      });
      svg.appendChild(defs);
    }
    var gE = sv('g'), gW = sv('g'), gN = sv('g');
    svg.appendChild(gE); svg.appendChild(gW); svg.appendChild(gN);
    g.edges.forEach(function (e, k) {
      var c = edge[k] || '', geo = L.geo[k];
      var at = { d: geo.d, 'class': 'gedge ' + c, 'data-k': pre + 'e' + k };
      if (g.directed) at['marker-end'] = 'url(#ga' + c + ')';
      gE.appendChild(sv('path', at));
      if (e[2] != null) {
        var txt = String(e[2]), w = 8 + txt.length * 7.4, wg = sv('g', { 'class': 'gw ' + c, transform: tr(geo.mx, geo.my), 'data-k': pre + 'w' + k });
        wg.appendChild(sv('rect', { x: -w / 2, y: -8, width: w, height: 16, rx: 4 }));
        wg.appendChild(sv('text', { x: 0, y: 0.5 }, txt));
        gW.appendChild(wg);
      }
    });
    g.names.forEach(function (nm, i) {
      var p = L.pts[i], gg = sv('g', { 'class': 'gnode ' + (node[i] || ''), transform: tr(p.x, p.y), 'data-k': pre + 'n' + i });
      gg.appendChild(sv('circle', { cx: 0, cy: 0, r: GR }));
      gg.appendChild(sv('text', { x: 0, y: 0.5 }, nm));
      gN.appendChild(gg);
      if (notes[i] != null && notes[i] !== '') {
        var t = String(notes[i]), w = 10 + t.length * 7;
        for (var q = 0; q < t.length; q++) if (t.charCodeAt(q) > 255) w += 5;
        var ny = p.y + GR + 11 > GH - 8 ? p.y - GR - 11 : p.y + GR + 11;
        var ng = sv('g', { 'class': 'gnote', transform: tr(p.x, ny), 'data-k': pre + 'gn' + i, 'data-enter': '0,-6' });
        ng.appendChild(sv('rect', { x: -w / 2, y: -8.5, width: w, height: 17, rx: 8.5 }));
        ng.appendChild(sv('text', { x: 0, y: 0.5 }, t));
        gN.appendChild(ng);
      }
    });
  }
  // 主视图：步骤有 main 就画数组 / 图，否则画树
  function paintStage(s) {
    var m = s && s.main;
    if (m && m.type === 'array') { drawArray($('tree'), m); lastRoots = null; }
    else if (m && m.type === 'graph') { drawGraph($('tree'), m); lastRoots = null; }
    else if (m && AV.views && AV.views[m.type]) { AV.views[m.type].draw($('tree'), m); lastRoots = null; }   // 公共件自带的视图（_linear.js：llist / strmatch）
    else paintTree(s && s.tree);
  }
  function arrayText(a) {
    return (a.rows || []).map(function (r) {
      return (r.label ? r.label + '：' : '') + r.cells.map(function (c, k) { return (r.base + k) + ':' + (c.t === '' || c.t == null ? '空' : c.t + (c.m || '')); }).join(' ');
    }).join('\n');
  }

  // ---------------------------------------------------------------- 面板
  var panelDefs = [], panelBodies = {};
  function buildPanels() {
    var side = $('side'), bottom = $('bottom');
    side.innerHTML = ''; bottom.innerHTML = ''; panelBodies = {};
    panelDefs = tracer ? tracer.panels(params) : [];
    panelDefs.forEach(function (d) {
      var box = el('div', 'panel'); box.id = 'panel-' + d.key;
      var ph = el('div', 'ph'); ph.appendChild(el('span', null, d.title));
      var hint = el('span'); ph.appendChild(hint);
      box.appendChild(ph);
      var body = el('div'); box.appendChild(body);
      (d.place === 'side' ? side : bottom).appendChild(box);
      panelBodies[d.key] = { body: body, hint: hint, def: d, vals: [], keys: [], n: 0, svg: null };
    });
    $('stage').classList.toggle('has-side', panelDefs.some(function (d) { return d.place === 'side'; }));
    $('stage').classList.toggle('wide-side', panelDefs.some(function (d) { return d.place === 'side' && d.kind === 'table'; }));
  }
  // 栈 / 序列按最长公共前缀、队列按"队头出掉几个"对齐，对上的元素沿用 key（挪位置），其余是新进 / 离开的
  function seqKeys(pb, vals, mode) {
    var prev = pb.vals || [], pk = pb.keys || [], keys = [], i, s = -1;
    vals = vals.map(String);
    if (mode === 'shift') {
      for (var sh = 0; sh <= prev.length && s < 0; sh++) {
        var ov = Math.min(prev.length - sh, vals.length), ok = true;
        for (i = 0; i < ov; i++) if (prev[sh + i] !== vals[i]) { ok = false; break; }
        if (ok) s = sh;
      }
      for (i = 0; i < vals.length; i++) keys.push(s >= 0 && s + i < prev.length ? pk[s + i] : 'q' + (++pb.n));
    } else {
      var lcp = 0;
      while (lcp < prev.length && lcp < vals.length && prev[lcp] === vals[lcp]) lcp++;
      for (i = 0; i < vals.length; i++) keys.push(i < lcp ? pk[i] : 'q' + (++pb.n));
    }
    pb.vals = vals; pb.keys = keys;
    return keys;
  }
  function kcell(tag, cls, text, key, enter, exit) {
    var c = el(tag, cls, text);
    c.setAttribute('data-k', key);
    if (enter) c.setAttribute('data-enter', enter);
    if (exit) c.setAttribute('data-exit', exit);
    return c;
  }
  function paintPanels(pn, prev) {
    pn = pn || {}; prev = prev || {};
    panelDefs.forEach(function (d) {
      var pb = panelBodies[d.key], body = pb.body, v = pn[d.key], pre = 'P' + d.key + '-';
      pb.hint.textContent = '';
      if (d.kind === 'array' || d.kind === 'graph') {   // 面板里的 SVG 保留同一个元素，格子 / 结点才能按 key 补间
        if (!v) { body.innerHTML = ''; body.appendChild(el('div', 'none', '—')); return; }
        if (!pb.svg) { pb.svg = document.createElementNS(SVGNS, 'svg'); pb.svg.setAttribute('class', 'apanel'); }
        if (pb.svg.parentNode !== body || body.childNodes.length !== 1) { body.innerHTML = ''; body.appendChild(pb.svg); }
        if (d.kind === 'array') drawArray(pb.svg, v); else drawGraph(pb.svg, v);
        return;
      }
      body.innerHTML = '';
      if (d.kind === 'stack') {
        var arr = v || [], sk = seqKeys(pb, arr, 'prefix');
        pb.hint.textContent = arr.length ? '栈顶在上 · ' + arr.length + ' 个' : '';
        if (!arr.length) { body.appendChild(el('div', 'none', '（空）')); return; }
        var st = el('div', 'stack'), extra = 0, from = arr.length - 1, to = 0;
        if (arr.length > 8) { extra = arr.length - 7; to = arr.length - 7; }
        for (var q = from; q >= to; q--) st.appendChild(kcell('div', 'cell' + (q === arr.length - 1 ? ' top' : ''), String(arr[q]), pre + sk[q], '0,-16', '0,-16'));
        if (extra) st.appendChild(el('div', 'none', '……下面还有 ' + extra + ' 帧'));
        body.appendChild(st);
      } else if (d.kind === 'queue' || d.kind === 'seq') {
        var a = v || [], row = el('div', 'row'), qk = seqKeys(pb, a, d.kind === 'queue' ? 'shift' : 'prefix');
        if (!a.length) { body.appendChild(el('div', 'none', '（空）')); return; }
        if (d.kind === 'queue') row.appendChild(el('span', 'tip', '队头'));
        var grew = d.kind === 'seq' && a.length > (prev[d.key] || []).length;
        a.forEach(function (x, i) {
          var cls = d.kind === 'queue' ? (i === 0 ? 'cell front' : 'cell') : (grew && i === a.length - 1 ? 'cell new' : 'cell');
          row.appendChild(kcell('span', cls, String(x), pre + qk[i], '18,0', d.kind === 'queue' ? '-18,0' : '0,-10'));
        });
        if (d.kind === 'queue') row.appendChild(el('span', 'tip', '队尾'));
        body.appendChild(row);
      } else if (d.kind === 'read') {
        var r = v || { items: [], pos: -1 }, rr = el('div', 'row');
        r.items.forEach(function (x, i) { rr.appendChild(kcell('span', 'cell' + (i < r.pos ? ' done' : i === r.pos ? ' at' : ''), String(x), pre + i)); });
        pb.hint.textContent = r.pos >= r.items.length ? '全部' + (r.done || '读完') : r.pos >= 0 ? (r.verb || '读到') + '第 ' + (r.pos + 1) + ' / ' + r.items.length + ' 个' + (r.unit || '字符') : '还没开始' + (r.verb ? '' : '读');
        body.appendChild(rr);
      } else if (d.kind === 'vars') {
        var dl = el('dl', 'vars');
        (v || []).forEach(function (kv) { dl.appendChild(el('dt', null, kv[0])); dl.appendChild(kcell('dd', null, kv[1] === '' ? '—' : kv[1], pre + kv[0])); });
        if (!(v || []).length) { body.appendChild(el('div', 'none', '—')); return; }
        body.appendChild(dl);
      } else if (d.kind === 'kv') {
        var kvs = el('div', 'kv');
        (v || []).forEach(function (kv) {
          var sp = kcell('span', kv[2] ? 'on' : null, null, pre + kv[0]);
          sp.appendChild(el('b', null, kv[0])); sp.appendChild(document.createTextNode(kv[1] === '' || kv[1] == null ? '—' : String(kv[1])));
          kvs.appendChild(sp);
        });
        if (!(v || []).length) { body.appendChild(el('div', 'none', '—')); return; }
        body.appendChild(kvs);
      } else if (d.kind === 'buckets') {
        // {heads:['0'..'9'], cols:[[...], ...], on: 列号, fresh: [列号, 行号]}
        if (!v) { body.appendChild(el('div', 'none', '—')); return; }
        var bk = el('div', 'bk');
        (v.cols || []).forEach(function (col, j) {
          var cd = el('div', 'col' + (v.on === j ? ' on' : ''));
          cd.appendChild(el('div', 'h', (v.heads || [])[j] != null ? v.heads[j] : String(j)));
          col.forEach(function (x, r2) { cd.appendChild(kcell('span', 'cell' + (v.fresh && v.fresh[0] === j && v.fresh[1] === r2 ? ' new' : ''), String(x), pre + j + '-' + r2 + '-' + x, '0,-14', '0,-10')); });
          bk.appendChild(cd);
        });
        body.appendChild(bk);
        if (v.hint) pb.hint.textContent = v.hint;
      } else if (d.kind === 'table') {
        if (!v) { body.appendChild(el('div', 'none', '—')); return; }
        var wrap = el('div', 'tbl-wrap'), tb = el('table', 'tbl' + (d.place === 'bottom' ? ' h' : ''));
        var hlCells = {}, dim = {};
        (v.hlCells || []).forEach(function (c) { hlCells[c[0] + ',' + c[1]] = 1; });
        (v.dimCells || []).forEach(function (c) { dim[c[0] + ',' + c[1]] = 1; });
        var thead = el('tr'); (v.head || []).forEach(function (h) { thead.appendChild(el('th', null, h)); }); tb.appendChild(thead);
        (v.rows || []).forEach(function (rw, ri) {
          var trr = el('tr'); if ((v.hl || []).indexOf(ri) >= 0) trr.className = 'hl';
          rw.forEach(function (c, ci) {
            var td = kcell('td', null, c == null ? '' : String(c), pre + ri + '-' + ci);
            if (hlCells[ri + ',' + ci]) td.className = 'hc'; else if (dim[ri + ',' + ci]) td.className = 'dim';
            trr.appendChild(td);
          });
          tb.appendChild(trr);
        });
        wrap.appendChild(tb); body.appendChild(wrap);
        var hc = tb.querySelector('.hc') || tb.querySelector('tr.hl');
        if (hc && wrap.scrollWidth > wrap.clientWidth) wrap.scrollLeft = Math.max(0, hc.offsetLeft - wrap.clientWidth / 2);
      }
    });
  }
  function panelText(d, v) {
    if (v == null) return '';
    if (d.kind === 'stack') return v.length ? v.join(' → ') + '（右边是栈顶）' : '空';
    if (d.kind === 'queue') return v.length ? v.join(' ') + '（左边是队头）' : '空';
    if (d.kind === 'seq') return v.length ? v.join(' ') : '空';
    if (d.kind === 'read') return v.items.join(v.unit ? '，' : '') + (v.pos >= 0 && v.pos < v.items.length ? '，' + (v.verb || '读到') + '第 ' + (v.pos + 1) + ' 个' + (v.unit || '字符') + '「' + v.items[v.pos] + '」' : v.pos >= v.items.length ? '，全部' + (v.done || '读完') : '');
    if (d.kind === 'vars') return v.map(function (kv) { return kv[0] + '=' + (kv[1] === '' ? '—' : kv[1]); }).join('，');
    if (d.kind === 'table') return [(v.head || []).join(' | ')].concat((v.rows || []).map(function (r) { return r.join(' | '); })).join('\n');
    if (d.kind === 'array') return arrayText(v);
    if (d.kind === 'kv') return v.map(function (kv) { return kv[0] + '=' + (kv[1] === '' || kv[1] == null ? '—' : kv[1]); }).join('，');
    if (d.kind === 'buckets') return (v.cols || []).map(function (c, j) { return ((v.heads || [])[j] != null ? v.heads[j] : j) + ':[' + c.join(' ') + ']'; }).join(' ');
    return '';
  }

  // ---------------------------------------------------------------- 代码
  function buildCode() {
    var ol = $('code'); ol.innerHTML = '';
    code.forEach(function (line) { ol.appendChild(el('li', null, line)); });
  }
  function paintCode(line) {
    var lis = $('code').children;
    for (var i = 0; i < lis.length; i++) lis[i].classList.toggle('on', i + 1 === line);
    $('lineinfo').textContent = line ? '第 ' + line + ' 行' : '';
    // 高亮行滚进代码框可视范围（相当于 scrollIntoView({block:'nearest'})，只滚 #code 自己，不连带滚整页 / 父页面）
    var on = lis[line - 1], box = $('code');
    if (!on || box.scrollHeight <= box.clientHeight + 1) return;
    var top = on.offsetTop, bot = top + on.offsetHeight, pad = on.offsetHeight, to = null;
    if (top < box.scrollTop) to = Math.max(0, top - pad);
    else if (bot > box.scrollTop + box.clientHeight) to = bot - box.clientHeight + pad;
    if (to != null) box.scrollTop = to;
  }

  // ---------------------------------------------------------------- 图例（只列出用得到的）
  function buildLegend() {
    var lg = $('legend'); lg.innerHTML = '';
    var items = typeof tracer.legendItems === 'function' ? tracer.legendItems(params) : tracer.legendItems;
    if (kid && tracer.kidLegend) items = tracer.kidLegend;
    if (items) {   // 数组 / 图追踪器自己列图例：[[样式名, 文字], …]
      items.forEach(function (it) { var s = el('span'); s.appendChild(el('i', 'sw sw-' + it[0])); s.appendChild(document.createTextNode(it[1])); lg.appendChild(s); });
      return;
    }
    var used = { cur: false, vis: false, hl: false };
    steps.forEach(function (s) { var t = s.tree || {}; if (t.current) used.cur = true; if ((t.visited || []).length) used.vis = true; if ((t.highlight || []).length) used.hl = true; });
    var custom = typeof tracer.legend === 'function' ? tracer.legend(params) : tracer.legend;
    var names = Object.assign({ cur: '当前结点', vis: '已访问', hl: '高亮' }, custom || {});
    ['cur', 'vis', 'hl'].forEach(function (k) {
      if (!used[k]) return;
      var s = el('span'); s.appendChild(el('i', k)); s.appendChild(document.createTextNode(names[k])); lg.appendChild(s);
    });
  }

  // ---------------------------------------------------------------- 一小步 / 一拍
  function paintStep(k) {
    if (!steps.length) return;
    cur = Math.max(0, Math.min(steps.length - 1, k));
    var s = steps[cur];
    paintStage(s);
    paintPanels(s.panels, cur > 0 ? steps[cur - 1].panels : null);
    paintCode(s.line);
  }
  function animateStep(k) {
    var snap = WM.snap($('app'));
    paintStep(k);
    return WM.morph(snap, { ms: SUB_MS });
  }
  function renderBeat(bi, ctx) {
    var b = beats[bi];
    if (!b) return null;
    if (!ctx.animate) { paintStep(b[b.length - 1]); return null; }
    var p = Promise.resolve();
    b.forEach(function (k, j) {
      p = p.then(function () { return ctx.alive() && j ? WM.wait(GAP_MS) : null; })
        .then(function () { return ctx.alive() ? animateStep(k) : null; });
    });
    return p;
  }
  function beatCaption(bi) {
    if (!beats[bi]) return '';
    if (kid && steps[beats[bi][0]].kidSay) {
      return beats[bi].map(function (k) { return steps[k].kidSay; }).join(' ');
    }
    return AV.beatCaption(steps, beats[bi], cfg.algo);
  }
  function beatFull(bi) { return (beats[bi] || []).map(function (k) { return steps[k].say || ''; }).join(' '); }
  function beatMotion(bi) { var n = (beats[bi] || []).length; return n * SUB_MS + Math.max(0, n - 1) * GAP_MS; }
  function emitState(bi) {
    var b = beats[bi]; if (!b) return;
    var s = steps[b[b.length - 1]], title = $('title').textContent, say = beatFull(bi);   // 给小灯的是原文（字幕可能是精简过的）
    var summary = '第 ' + (bi + 1) + ' / ' + beats.length + ' 步：' + say;
    var detail = { '演示': title + '（' + tracer.name + '）', '输入': inputText(params), '这一步的解说': say };
    if (s.line && code[s.line - 1]) detail['高亮的代码行'] = '第 ' + s.line + ' 行：' + code[s.line - 1].trim();
    if (s.main && s.main.type === 'array') detail['数组（下标:关键字）'] = arrayText(s.main);
    else if (s.main && AV.views && AV.views[s.main.type] && AV.views[s.main.type].text) detail['示意图'] = AV.views[s.main.type].text(s.main);
    panelDefs.forEach(function (d) { var t = panelText(d, (s.panels || {})[d.key]); if (t) detail[d.title] = t; });
    if (bi === beats.length - 1) detail['进度'] = '已播放到最后一步';
    var msg = { type: 'WIDGET_STATE', widget: 'algoviz', summary: AV.clip(summary, 60), detail: detail };
    var key = JSON.stringify(msg);
    if (key === lastState) return;
    lastState = key;
    post(msg);
  }

  // 投影模式（同 stage.html）：字号、结点、面板放大 1.4 倍；树 / 数组按新的放大上限重画
  function setProj(on) {
    K = on ? 1.4 : 1;
    document.body.classList.toggle('proj', on);
    $('proj').setAttribute('aria-pressed', on ? 'true' : 'false');
    if (steps.length) { lastRoots = null; paintStage(steps[cur]); }
  }
  function toggleProj() { setProj(!document.body.classList.contains('proj')); }

  // ---------------------------------------------------------------- 装载 / 换输入
  function load(p, play) {
    params = tracer.normalize(p);
    code = tracer.code(params);
    var out = tracer.run(params, kid);
    steps = out.steps;
    lastRoots = null; gLayout = null;
    $('title').textContent = (p === cfg.params && cfg.title) ? cfg.title : tracer.title(params);
    document.title = $('title').textContent;
    buildPanels(); buildCode(); buildLegend();
    beats = AV.beats(steps, cfg.algo, panelDefs);
    var meta = $('meta'); meta.innerHTML = '';
    meta.appendChild(el('span', null, tracer.name));
    var inp = el('span', null, '输入 '); inp.appendChild(el('code', null, inputText(params))); meta.appendChild(inp);
    meta.appendChild(el('span', null, '共 ' + beats.length + ' 步'));
    $('codebox').hidden = false;
    var key = JSON.stringify(params);
    var common = {
      count: beats.length, caption: beatCaption, render: renderBeat, motionMs: beatMotion,
      donePayload: function () {
        doneKeys[JSON.stringify(params)] = true;
        return { topicId: cfg.topicId || null, algo: cfg.algo, params: params, steps: steps.length };
      }
    };
    if (!player) {
      $('say').className = 'say';
      player = WM.create(Object.assign({
        captionHost: $('say'), controlsHost: $('bar'), extraControls: [$('edit'), $('proj')],
        widget: 'algoviz', doneEvent: 'demo_done', onStep: emitState, emitted: !!doneKeys[key], cps: READ_CPS, overlap: true
      }, common));
    } else player.reset(Object.assign(common, { play: !!play, emitted: !!doneKeys[key] }));
  }

  function buildForm() {
    var f = $('form'); f.innerHTML = '';
    var fields = {};
    tracer.inputs.forEach(function (d) {
      var lab = el('label', null, d.label), inp;
      if (d.type === 'select') {
        inp = el('select');
        d.options.forEach(function (o) { var op = el('option', null, o[1] + '（' + o[0] + '）'); op.value = o[0]; inp.appendChild(op); });
      } else {
        inp = el('input'); inp.type = 'text'; inp.autocomplete = 'off'; inp.spellcheck = false;
        inp.placeholder = d.placeholder || { tree: '例如 ABD##E##C#F##', weights: '例如 5, 29, 7, 8, 14, 23, 3, 11', symbols: '例如 a b c d（可不填）' }[d.type] || '';
      }
      lab.appendChild(inp); f.appendChild(lab); fields[d.key] = inp;
    });
    var acts = el('div', 'acts'), msg = el('div', 'msg');
    var ok = el('button', 'btn', '重新演示'); ok.type = 'submit';
    var cancel = el('button', 'btn ghost', '取消'); cancel.type = 'button';
    acts.appendChild(msg); acts.appendChild(cancel); acts.appendChild(ok); f.appendChild(acts);
    function fill() {
      tracer.inputs.forEach(function (d) {
        var v = params ? params[d.key] : (cfg.params || {})[d.key];
        fields[d.key].value = v == null ? '' : d.format ? d.format(v, params || cfg.params || {}) : Array.isArray(v) ? v.join(d.type === 'weights' ? ', ' : ' ') : String(v);
      });
      msg.textContent = '';
    }
    cancel.onclick = function () { f.hidden = true; };
    f.onsubmit = function (e) {
      e.preventDefault();
      var p = {};
      tracer.inputs.forEach(function (d) { p[d.key] = fields[d.key].value; });
      // 表单里没有的参数（比如图的顶点坐标 pos）沿用当前的；顶点变了 normalize 会自动丢掉不匹配的 pos
      (tracer.keepOnEdit || []).forEach(function (k) { if (params && params[k] != null && p[k] == null) p[k] = params[k]; });
      try { tracer.normalize(p); } catch (err) { msg.textContent = err.message || String(err); return; }
      load(p, true);
      f.hidden = true;
    };
    $('edit').onclick = function () {
      if (f.hidden) {
        if (player) player.pause();
        fill(); f.hidden = false; var first = f.querySelector('input,select'); if (first) { try { first.focus({ preventScroll: true }); } catch (e) { first.focus(); } }
        // focus 不再自动滚动（跨源 iframe 里会连带滚父页面）：只滚 iframe 自己，让表单露在粘底控制条上方
        var bar = $('bar'), bh = bar ? bar.offsetHeight : 0, r = f.getBoundingClientRect(), d = r.bottom - ((window.innerHeight || 0) - bh) + 8;
        if (window.innerHeight && d > 0) window.scrollBy(0, Math.max(0, Math.min(d, r.top - 8)));
      }
      else f.hidden = true;
    };
  }

  function fail(text) {
    var say = $('say'); say.className = 'say err'; say.textContent = text;
    $('codebox').hidden = true;
  }

  // ---------------------------------------------------------------- 启动
  $('proj').onclick = toggleProj;
  document.addEventListener('keydown', function (e) {   // 空格 / ← / → 由播放器处理
    var t = e.target && e.target.tagName;
    if (t === 'INPUT' || t === 'SELECT' || t === 'TEXTAREA' || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'p' || e.key === 'P') { toggleProj(); e.preventDefault(); }
  });
  window.addEventListener('message', function (event) {
    var d = event.data || {};
    if (d.type === 'SET_WIDGET_STATE' && d.state && d.state.projector != null) setProj(!!d.state.projector);
    if (d.type === 'SET_WIDGET_STATE' && d.state && d.state.restart) { if (player) player.replay(); }
    else if (d.type === 'HIGHLIGHT_ELEMENT' && d.target) {
      var h = null;
      try { h = document.querySelector(d.target); } catch (e) { h = null; }
      if (h) { h.style.outline = '3px solid ' + C.amber; setTimeout(function () { h.style.outline = ''; }, 3000); }
    }
  });

  // 容器宽度变了（工作区拖宽 / 窄屏）：重画当前小步
  var resizeTimer = null;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { if (steps.length) { lastRoots = null; paintStage(steps[cur]); } }, 150);
  });

  try { if (window.parent !== window) document.body.classList.add('embedded'); } catch (e) {}
  // 地址栏 #proj（或 #projector）= 一打开就是投影模式
  try { if (/(^|&)proj(ector)?(=1)?($|&)/.test(location.hash.slice(1))) { K = 1.4; document.body.classList.add('proj'); $('proj').setAttribute('aria-pressed', 'true'); } } catch (e) {}
  if (cfg.intro || cfg.focus) {
    var intro = $('intro'); intro.hidden = false;
    intro.textContent = [cfg.intro, cfg.focus ? '重点看：' + cfg.focus : ''].filter(Boolean).join(' ');
  }
  if (!tracer) { $('title').textContent = cfg.title || '算法演示'; fail('暂时没有「' + (cfg.algo || '') + '」这个算法的演示。'); $('edit').disabled = true; return; }
  if (!WM) { fail('播放器没有加载，演示放不了。'); return; }
  buildForm();
  try { load(cfg.params || {}); }
  catch (err) {
    $('title').textContent = cfg.title || tracer.name;
    fail('输入有误：' + (err.message || err) + '。点右下角“换一个输入”改一下。');
    $('edit').click();
  }
})();
