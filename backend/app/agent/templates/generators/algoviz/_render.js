/* algoviz 渲染器：读 widget-config → 追踪器跑出步骤 → SVG 树 + 面板 + 代码高亮 + 控制条。
 * 与父页面的约定（同 quiz.html）：
 *   WIDGET_PROGRESS {widget:'algoviz', text:'7 / 15'}
 *   WIDGET_STATE    {widget:'algoviz', summary:'第 7 / 15 步：…', detail:{…}}
 *   WIDGET_EVENT    {widget:'algoviz', event:'demo_done', topicId, algo, params, steps}  —— 第一次播到最后一步时发（每组输入一次）
 *   收 SET_WIDGET_STATE {state:{restart:true}} 回到第一步、{state:{projector:true|false}} 开关投影模式；HIGHLIGHT_ELEMENT {target} 闪一下元素。
 * 投影模式：控制条「投影」按钮 / P 键 / 地址栏 #proj，字号与结点放大 1.4 倍（同 stage.html）。
 */
(function () {
  var cfg = {};
  try { cfg = JSON.parse(document.getElementById('widget-config').textContent) || {}; } catch (e) { cfg = {}; }
  var $ = function (id) { return document.getElementById(id); };
  var SVGNS = 'http://www.w3.org/2000/svg';
  var tracer = AV.tracers[cfg.algo];
  var params = null, code = [], steps = [], idx = 0, timer = null, speed = 1, doneKeys = {}, lastState = '';
  var lastRoots = null, nodeEls = {}, edgeEls = [], threadLayer = null, noteLayer = null, posMap = {};
  var ICON_PLAY = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4.5v15l13-7.5z"/></svg>';
  var ICON_PAUSE = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="4.5" width="4" height="15" rx="1"/><rect x="14" y="4.5" width="4" height="15" rx="1"/></svg>';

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
      '.acell .bar{fill:' + C.line + ';transition:fill .2s,height .2s,y .2s}',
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
      '.gedge{stroke:' + C.btnLine + ';stroke-width:1.8;fill:none;transition:stroke .2s,stroke-width .2s}',
      '.gedge.cur{stroke:' + C.amber + ';stroke-width:3.4}',
      '.gedge.tree{stroke:' + C.ink + ';stroke-width:3.2}',
      '.gedge.hl{stroke:' + C.amber + ';stroke-opacity:.7;stroke-width:2.4}',
      '.gedge.dim{stroke-opacity:.3}',
      '.gedge.bad{stroke:' + C.rej + ';stroke-dasharray:5 4;stroke-width:2}',
      '.gw rect{fill:' + C.panel + '}.gw text{font-family:var(--mono);font-size:12px;fill:' + C.ink2 + ';text-anchor:middle;dominant-baseline:central}',
      '.gw.cur text{fill:' + C.amberDeep + ';font-weight:700}.gw.tree text{fill:' + C.ink + ';font-weight:700}.gw.dim{opacity:.3}.gw.bad text{fill:' + C.rej + ';text-decoration:line-through}',
      '.gm{fill:' + C.btnLine + '}.gm.dim{fill-opacity:.3}.gm.cur{fill:' + C.amber + '}.gm.tree{fill:' + C.ink + '}.gm.hl{fill:' + C.amber + '}.gm.bad{fill:' + C.rej + '}',
      '.gnode circle{fill:' + C.panel + ';stroke:' + C.ink2 + ';stroke-width:1.8;transition:fill .2s,stroke .2s}',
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
    for (var k in attrs || {}) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    return e;
  }
  function post(msg) { try { window.parent.postMessage(msg, '*'); } catch (e) {} }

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

  // ---------------------------------------------------------------- 布局：中序位置定 x、深度定 y；森林逐棵往右排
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

  function buildTree(roots) {
    var svg = $('tree');
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    nodeEls = {}; edgeEls = [];
    if (!roots || !roots.length) {
      svg.setAttribute('viewBox', '0 0 360 120');
      svg.appendChild(sv('text', { x: 180, y: 64, 'class': 'empty-tree' }, '（还没有结点）'));
      posMap = {};
      return;
    }
    var L = layout(roots), pos = L.pos;
    posMap = pos;
    svg.setAttribute('viewBox', '0 0 ' + L.w + ' ' + L.h);
    var defs = sv('defs');
    var mk = sv('marker', { id: 'arr', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' });
    mk.appendChild(sv('path', { d: 'M0 0L10 5L0 10z', 'class': 'arrowhead' }));
    defs.appendChild(mk); svg.appendChild(defs);
    var gE = sv('g'), gN = sv('g');
    threadLayer = sv('g'); noteLayer = sv('g');
    svg.appendChild(gE); svg.appendChild(threadLayer); svg.appendChild(gN); svg.appendChild(noteLayer);
    var edgeLabels = tracer && tracer.view && tracer.view.edgeLabels;
    roots.forEach(function (root) {
      if (root.cap) gN.appendChild(sv('text', { x: pos[root.id].cx, y: pos[root.id].cy - 28, 'class': 'cap' }, root.cap));
      (function walk(n) {
        if (!n) return;
        [['l', n.l], ['r', n.r]].forEach(function (pair) {
          var c = pair[1]; if (!c) return;
          var a = pos[n.id], b = pos[c.id];
          var dx = b.cx - a.cx, dy = b.cy - a.cy, len = Math.sqrt(dx * dx + dy * dy) || 1;
          var r1 = 18, r2 = c.nul ? 9 : 18;
          var line = sv('line', { x1: a.cx + dx / len * r1, y1: a.cy + dy / len * r1, x2: b.cx - dx / len * r2, y2: b.cy - dy / len * r2, 'class': 'edge' });
          gE.appendChild(line);
          edgeEls.push({ el: line, from: n.id, to: c.id });
          if (edgeLabels && !c.nul) {
            var mx = (a.cx + b.cx) / 2 + (pair[0] === 'l' ? -9 : 9), my = (a.cy + b.cy) / 2 - 3;
            gE.appendChild(sv('text', { x: mx, y: my, 'class': 'elab', 'text-anchor': 'middle' }, pair[0] === 'l' ? '0' : '1'));
          }
          walk(c);
        });
      })(root);
    });
    Object.keys(pos).forEach(function (id) {
      var p = pos[id], n = p.n;
      var g = sv('g', { 'class': 'node' + (n.nul ? ' nul' : ''), 'data-id': id });
      if (!n.nul) g.appendChild(sv('circle', { cx: p.cx, cy: p.cy, r: 17 }));
      var lb = String(n.label);
      g.appendChild(sv('text', { x: p.cx, y: p.cy + 0.5, 'class': 'lb' + (lb.length > 2 ? ' small' : '') }, lb));
      if (n.sub != null) g.appendChild(sv('text', { x: p.cx, y: p.cy + 31, 'class': 'sub' }, n.sub));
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
        threadLayer.appendChild(sv('path', { d: 'M' + sx + ' ' + (a.cy - 16) + ' Q' + mx + ' ' + my + ' ' + ex + ' ' + (b.cy - 19), 'class': 'thread' + (th.hl ? ' hl' : ''), 'marker-end': 'url(#arr)' }));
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
        var g = sv('g', { 'class': 'note' });
        // 放在结点正右侧：同层结点在中序里至少隔一个（它们的公共祖先），右侧不会撞到别的结点
        g.appendChild(sv('rect', { x: p.cx + 21, y: p.cy - 8.5, width: w, height: 17, rx: 8.5 }));
        g.appendChild(sv('text', { x: p.cx + 26, y: p.cy + 0.5 }, text));
        noteLayer.appendChild(g);
      });
    }
  }

  // ---------------------------------------------------------------- 数组视图（排序）：{type:'array', rows, spanRoom}
  var CW = 44, CH = 34, BH = 84;
  function cellText(c) {
    var t = sv('text', { 'class': 'v' + (String(c.t).length > 3 ? ' small' : '') });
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
  function drawArray(svg, a) {
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    var rows = a.rows || [], hasLab = rows.some(function (r) { return r.label; });
    var lw = hasLab ? 46 : 6, maxC = 1, maxV = a.maxV || 1;
    rows.forEach(function (r) {
      maxC = Math.max(maxC, r.cells.length);
      r.cells.forEach(function (c) { if (typeof c.v === 'number' && c.v > maxV) maxV = c.v; });
    });
    var y = 6;
    rows.forEach(function (r) {
      var cy = y + (r.bars ? BH : 0), x0 = lw;
      if (r.label) svg.appendChild(sv('text', { x: lw - 8, y: cy + CH / 2, 'class': 'alab' }, r.label));
      r.cells.forEach(function (c, k) {
        var x = x0 + k * CW, g = sv('g', { 'class': 'acell ' + (c.c || '') });
        if (r.bars && typeof c.v === 'number') {
          var h = 6 + (c.v / maxV) * (BH - 14);
          g.appendChild(sv('rect', { 'class': 'bar', x: x + 9, y: cy - 4 - h, width: CW - 18, height: h, rx: 3 }));
        }
        g.appendChild(sv('rect', { 'class': 'box', x: x + 2, y: cy, width: CW - 4, height: CH, rx: 6 }));
        if (c.t !== '' && c.t != null) { var t = cellText(c); t.setAttribute('x', x + CW / 2); t.setAttribute('y', cy + CH / 2 + 0.5); g.appendChild(t); }
        svg.appendChild(g);
        svg.appendChild(sv('text', { x: x + CW / 2, y: cy + CH + 13, 'class': 'aidx' }, String(r.base + k)));
        if (c.p && c.p.length) {
          svg.appendChild(sv('text', { x: x + CW / 2, y: cy + CH + 27, 'class': 'aptr' }, '↑' + c.p[0]));
          if (c.p.length > 1) svg.appendChild(sv('text', { x: x + CW / 2, y: cy + CH + 40, 'class': 'aptr' }, c.p.slice(1).join(',')));
        }
      });
      var sy = cy + CH + 46;
      (r.spans || []).forEach(function (s) {
        var xa = x0 + (s.from - r.base) * CW + 4, xb = x0 + (s.to - r.base + 1) * CW - 4;
        var g = sv('g', { 'class': 'aspan' + (s.alt ? ' alt' : '') });
        g.appendChild(sv('path', { d: 'M' + xa + ' ' + sy + 'v5H' + xb + 'v-5' }));
        if (s.text) g.appendChild(sv('text', { x: (xa + xb) / 2, y: sy + 17 }, s.text));
        svg.appendChild(g);
      });
      y = cy + CH + 46 + (a.spanRoom ? 24 : 0) + 6;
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
    var g = m.g, L = graphLayout(g), node = m.node || {}, edge = m.edge || {}, notes = m.notes || {};
    svg.setAttribute('viewBox', '0 0 ' + GW + ' ' + GH);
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
      var at = { d: geo.d, 'class': 'gedge ' + c };
      if (g.directed) at['marker-end'] = 'url(#ga' + c + ')';
      gE.appendChild(sv('path', at));
      if (e[2] != null) {
        var txt = String(e[2]), w = 8 + txt.length * 7.4, wg = sv('g', { 'class': 'gw ' + c });
        wg.appendChild(sv('rect', { x: geo.mx - w / 2, y: geo.my - 8, width: w, height: 16, rx: 4 }));
        wg.appendChild(sv('text', { x: geo.mx, y: geo.my + 0.5 }, txt));
        gW.appendChild(wg);
      }
    });
    g.names.forEach(function (nm, i) {
      var p = L.pts[i], gg = sv('g', { 'class': 'gnode ' + (node[i] || '') });
      gg.appendChild(sv('circle', { cx: p.x, cy: p.y, r: GR }));
      gg.appendChild(sv('text', { x: p.x, y: p.y + 0.5 }, nm));
      gN.appendChild(gg);
      if (notes[i] != null && notes[i] !== '') {
        var t = String(notes[i]), w = 10 + t.length * 7;
        for (var q = 0; q < t.length; q++) if (t.charCodeAt(q) > 255) w += 5;
        var ng = sv('g', { 'class': 'gnote' }), ny = p.y + GR + 11 > GH - 8 ? p.y - GR - 11 : p.y + GR + 11;
        ng.appendChild(sv('rect', { x: p.x - w / 2, y: ny - 8.5, width: w, height: 17, rx: 8.5 }));
        ng.appendChild(sv('text', { x: p.x, y: ny + 0.5 }, t));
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
  var panelDefs = [], panelBodies = {}, prevPanels = {};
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
      panelBodies[d.key] = { body: body, hint: hint, def: d };
    });
    $('stage').classList.toggle('has-side', panelDefs.some(function (d) { return d.place === 'side'; }));
    $('stage').classList.toggle('wide-side', panelDefs.some(function (d) { return d.place === 'side' && d.kind === 'table'; }));
  }
  function cells(row, items, clsOf) {
    items.forEach(function (x, i) { var c = el('span', 'cell', String(x)); var k = clsOf && clsOf(i); if (k) c.classList.add(k); row.appendChild(c); });
  }
  function paintPanels(pn, prev) {
    pn = pn || {}; prev = prev || {};
    panelDefs.forEach(function (d) {
      var pb = panelBodies[d.key], body = pb.body, v = pn[d.key];
      body.innerHTML = ''; pb.hint.textContent = '';
      if (d.kind === 'stack') {
        var arr = v || [];
        pb.hint.textContent = arr.length ? '栈顶在上 · ' + arr.length + ' 个' : '';
        if (!arr.length) { body.appendChild(el('div', 'none', '（空）')); return; }
        var st = el('div', 'stack'), shown = arr.slice().reverse(), extra = 0;
        if (shown.length > 8) { extra = shown.length - 7; shown = shown.slice(0, 7); }
        shown.forEach(function (x, i) { st.appendChild(el('div', 'cell' + (i === 0 ? ' top' : ''), String(x))); });
        if (extra) st.appendChild(el('div', 'none', '……下面还有 ' + extra + ' 帧'));
        body.appendChild(st);
      } else if (d.kind === 'queue' || d.kind === 'seq') {
        var a = v || [], row = el('div', 'row');
        if (!a.length) { body.appendChild(el('div', 'none', '（空）')); return; }
        if (d.kind === 'queue') {
          row.appendChild(el('span', 'tip', '队头'));
          cells(row, a, function (i) { return i === 0 ? 'front' : ''; });
          row.appendChild(el('span', 'tip', '队尾'));
        } else {
          var grew = a.length > (prev[d.key] || []).length;
          cells(row, a, function (i) { return grew && i === a.length - 1 ? 'new' : ''; });
        }
        body.appendChild(row);
      } else if (d.kind === 'read') {
        var r = v || { items: [], pos: -1 }, rr = el('div', 'row');
        cells(rr, r.items, function (i) { return i < r.pos ? 'done' : i === r.pos ? 'at' : ''; });
        pb.hint.textContent = r.pos >= r.items.length ? '全部' + (r.done || '读完') : r.pos >= 0 ? (r.verb || '读到') + '第 ' + (r.pos + 1) + ' / ' + r.items.length + ' 个' + (r.unit || '字符') : '还没开始' + (r.verb ? '' : '读');
        body.appendChild(rr);
      } else if (d.kind === 'vars') {
        var dl = el('dl', 'vars');
        (v || []).forEach(function (kv) { dl.appendChild(el('dt', null, kv[0])); dl.appendChild(el('dd', null, kv[1] === '' ? '—' : kv[1])); });
        if (!(v || []).length) { body.appendChild(el('div', 'none', '—')); return; }
        body.appendChild(dl);
      } else if (d.kind === 'array' || d.kind === 'graph') {
        if (!v) { body.appendChild(el('div', 'none', '—')); return; }
        var psv = document.createElementNS(SVGNS, 'svg'); psv.setAttribute('class', 'apanel');
        body.appendChild(psv);
        if (d.kind === 'array') drawArray(psv, v); else drawGraph(psv, v);
      } else if (d.kind === 'kv') {
        var kvs = el('div', 'kv');
        (v || []).forEach(function (kv) {
          var sp = el('span'); if (kv[2]) sp.className = 'on';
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
          col.forEach(function (x, r) { cd.appendChild(el('span', 'cell' + (v.fresh && v.fresh[0] === j && v.fresh[1] === r ? ' new' : ''), String(x))); });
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
          var tr = el('tr'); if ((v.hl || []).indexOf(ri) >= 0) tr.className = 'hl';
          rw.forEach(function (c, ci) {
            var td = el('td', null, c == null ? '' : String(c));
            if (hlCells[ri + ',' + ci]) td.className = 'hc'; else if (dim[ri + ',' + ci]) td.className = 'dim';
            tr.appendChild(td);
          });
          tb.appendChild(tr);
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

  // ---------------------------------------------------------------- 一步
  function show(i) {
    if (!steps.length) return;
    idx = Math.max(0, Math.min(steps.length - 1, i));
    var s = steps[idx];
    paintStage(s);
    paintPanels(s.panels, idx > 0 ? steps[idx - 1].panels : null);
    paintCode(s.line);
    var say = $('say'); say.className = 'say'; say.innerHTML = '';
    say.appendChild(el('span', 'no', String(idx + 1).padStart(2, '0')));
    say.appendChild(document.createTextNode(s.say || ''));
    $('seek').value = String(idx);
    $('count').textContent = (idx + 1) + ' / ' + steps.length;
    $('prev').disabled = idx === 0;
    $('next').disabled = idx === steps.length - 1;
    post({ type: 'WIDGET_PROGRESS', widget: 'algoviz', text: (idx + 1) + ' / ' + steps.length });
    emitState();
    if (idx === steps.length - 1) {
      stop();
      var key = JSON.stringify(params);
      if (!doneKeys[key]) {
        doneKeys[key] = true;
        post({ type: 'WIDGET_EVENT', widget: 'algoviz', event: 'demo_done', topicId: cfg.topicId || null,
          algo: cfg.algo, params: params, steps: steps.length });
      }
    }
  }
  function emitState() {
    var s = steps[idx], title = $('title').textContent;
    var summary = '第 ' + (idx + 1) + ' / ' + steps.length + ' 步：' + (s.say || '');
    var detail = { '演示': title + '（' + tracer.name + '）', '输入': inputText(params), '这一步的解说': s.say || '' };
    if (s.line && code[s.line - 1]) detail['高亮的代码行'] = '第 ' + s.line + ' 行：' + code[s.line - 1].trim();
    if (s.main && s.main.type === 'array') detail['数组（下标:关键字）'] = arrayText(s.main);
    else if (s.main && AV.views && AV.views[s.main.type] && AV.views[s.main.type].text) detail['示意图'] = AV.views[s.main.type].text(s.main);
    panelDefs.forEach(function (d) { var t = panelText(d, (s.panels || {})[d.key]); if (t) detail[d.title] = t; });
    if (idx === steps.length - 1) detail['进度'] = '已播放到最后一步';
    var msg = { type: 'WIDGET_STATE', widget: 'algoviz', summary: AV.clip(summary, 60), detail: detail };
    var key = JSON.stringify(msg);
    if (key === lastState) return;
    lastState = key;
    post(msg);
  }

  // ---------------------------------------------------------------- 播放
  function interval() { return ((tracer && tracer.view && tracer.view.speed) || 1100) / speed; }
  function setPlayIcon(playing) { $('play').innerHTML = (playing ? ICON_PAUSE + '暂停' : ICON_PLAY + (idx === steps.length - 1 && steps.length > 1 ? '重播' : '播放')); }
  function tick() {
    if (idx >= steps.length - 1) { stop(); return; }
    show(idx + 1);
    if (timer !== null) timer = setTimeout(tick, interval());
  }
  function play() {
    if (!steps.length) return;
    if (idx >= steps.length - 1) show(0);
    timer = setTimeout(tick, Math.min(500, interval()));
    setPlayIcon(true);
  }
  function stop() { if (timer !== null) { clearTimeout(timer); timer = null; } setPlayIcon(false); }
  function toggle() { if (timer !== null) stop(); else play(); }
  // 投影模式（同 stage.html）：字号、结点、面板放大 1.4 倍；树 / 数组按新的放大上限重画
  function setProj(on) {
    K = on ? 1.4 : 1;
    document.body.classList.toggle('proj', on);
    $('proj').setAttribute('aria-pressed', on ? 'true' : 'false');
    if (steps.length) { lastRoots = null; paintStage(steps[idx]); }
  }
  function toggleProj() { setProj(!document.body.classList.contains('proj')); }

  // ---------------------------------------------------------------- 装载 / 换输入
  function load(p) {
    params = tracer.normalize(p);
    code = tracer.code(params);
    var out = tracer.run(params);
    steps = out.steps;
    lastRoots = null;
    $('title').textContent = (p === cfg.params && cfg.title) ? cfg.title : tracer.title(params);
    document.title = $('title').textContent;
    var meta = $('meta'); meta.innerHTML = '';
    meta.appendChild(el('span', null, tracer.name));
    var inp = el('span', null, '输入 '); inp.appendChild(el('code', null, inputText(params))); meta.appendChild(inp);
    meta.appendChild(el('span', null, '共 ' + steps.length + ' 步'));
    ['prev', 'next', 'play', 'reset'].forEach(function (id) { $(id).disabled = false; });
    $('codebox').hidden = false;
    buildPanels(); buildCode(); buildLegend();
    $('seek').max = String(steps.length - 1);
    stop();
    show(0);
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
      load(p);
      f.hidden = true;
    };
    $('edit').onclick = function () {
      if (f.hidden) { fill(); f.hidden = false; var first = f.querySelector('input,select'); if (first) { try { first.focus({ preventScroll: true }); } catch (e) { first.focus(); } }
        // focus 不再自动滚动（跨源 iframe 里会连带滚父页面）：只滚 iframe 自己，让表单露在粘底控制条上方
        var bar = document.querySelector('.bar'), bh = bar ? bar.offsetHeight : 0, r = f.getBoundingClientRect(), d = r.bottom - ((window.innerHeight || 0) - bh) + 8;
        if (window.innerHeight && d > 0) window.scrollBy(0, Math.max(0, Math.min(d, r.top - 8)));
      }
      else f.hidden = true;
    };
  }

  function fail(text) {
    var say = $('say'); say.className = 'say err'; say.textContent = text;
    ['prev', 'next', 'play', 'reset'].forEach(function (id) { $(id).disabled = true; });
    $('codebox').hidden = true;
  }

  // ---------------------------------------------------------------- 启动
  $('prev').onclick = function () { stop(); show(idx - 1); };
  $('next').onclick = function () { stop(); show(idx + 1); };
  $('reset').onclick = function () { stop(); show(0); };
  $('play').onclick = toggle;
  $('seek').oninput = function () { stop(); show(parseInt(this.value, 10) || 0); };
  $('speed').onchange = function () { speed = parseFloat(this.value) || 1; };
  $('proj').onclick = toggleProj;
  document.addEventListener('keydown', function (e) {
    var t = e.target && e.target.tagName;
    if (t === 'INPUT' || t === 'SELECT' || t === 'TEXTAREA' || !steps.length || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'ArrowRight') { stop(); show(idx + 1); e.preventDefault(); }
    else if (e.key === 'ArrowLeft') { stop(); show(idx - 1); e.preventDefault(); }
    else if (e.key === ' ') { toggle(); e.preventDefault(); }
    else if (e.key === 'p' || e.key === 'P') { toggleProj(); e.preventDefault(); }
  });
  window.addEventListener('message', function (event) {
    var d = event.data || {};
    if (d.type === 'SET_WIDGET_STATE' && d.state && d.state.projector != null) setProj(!!d.state.projector);
    if (d.type === 'SET_WIDGET_STATE' && d.state && d.state.restart) { stop(); show(0); }
    else if (d.type === 'HIGHLIGHT_ELEMENT' && d.target) {
      var h = document.querySelector(d.target);
      if (h) { h.style.outline = '3px solid ' + C.amber; setTimeout(function () { h.style.outline = ''; }, 3000); }
    }
  });

  // 容器宽度变了（工作区拖宽 / 窄屏）：重画树
  var resizeTimer = null;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { if (steps.length) { lastRoots = null; paintStage(steps[idx]); } }, 150);
  });

  try { if (window.parent !== window) document.body.classList.add('embedded'); } catch (e) {}
  // 地址栏 #proj（或 #projector）= 一打开就是投影模式
  try { if (/(^|&)proj(ector)?(=1)?($|&)/.test(location.hash.slice(1))) { K = 1.4; document.body.classList.add('proj'); $('proj').setAttribute('aria-pressed', 'true'); } } catch (e) {}
  setPlayIcon(false);
  if (cfg.intro || cfg.focus) {
    var intro = $('intro'); intro.hidden = false;
    intro.textContent = [cfg.intro, cfg.focus ? '重点看：' + cfg.focus : ''].filter(Boolean).join(' ');
  }
  if (!tracer) { $('title').textContent = cfg.title || '算法演示'; fail('暂时没有「' + (cfg.algo || '') + '」这个算法的演示。'); $('edit').disabled = true; return; }
  buildForm();
  try { load(cfg.params || {}); }
  catch (err) {
    $('title').textContent = cfg.title || tracer.name;
    fail('输入有误：' + (err.message || err) + '。点右下角“换一个输入”改一下。');
    $('edit').click();
  }
})();
