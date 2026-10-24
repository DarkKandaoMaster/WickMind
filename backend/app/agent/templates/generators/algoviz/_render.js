/* algoviz 渲染器：读 widget-config → 追踪器跑出步骤 → SVG 树 + 面板 + 代码高亮 + 控制条。
 * 与父页面的约定（同 quiz.html）：
 *   WIDGET_PROGRESS {widget:'algoviz', text:'7 / 15'}
 *   WIDGET_STATE    {widget:'algoviz', summary:'第 7 / 15 步：…', detail:{…}}
 *   WIDGET_EVENT    {widget:'algoviz', event:'demo_done', topicId, algo, params, steps}  —— 第一次播到最后一步时发（每组输入一次）
 *   收 SET_WIDGET_STATE {state:{restart:true}} 回到第一步；HIGHLIGHT_ELEMENT {target} 闪一下元素。
 */
(function () {
  var cfg = {};
  try { cfg = JSON.parse(document.getElementById('widget-config').textContent) || {}; } catch (e) { cfg = {}; }
  var $ = function (id) { return document.getElementById(id); };
  var SVGNS = 'http://www.w3.org/2000/svg';
  var tracer = AV.tracers[cfg.algo];
  var params = null, code = [], steps = [], idx = 0, timer = null, speed = 1, doneKeys = {}, lastState = '';
  var lastRoots = null, nodeEls = {}, edgeEls = [], threadLayer = null, noteLayer = null, posMap = {};
  var ICON_PLAY = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15l13-7.5z"/></svg>';
  var ICON_PAUSE = '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4.5" width="4" height="15" rx="1"/><rect x="14" y="4.5" width="4" height="15" rx="1"/></svg>';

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
      if (f.type === 'select') { var o = (f.options || []).filter(function (x) { return x[0] === v; })[0]; v = o ? o[1] : v; }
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
    // 小树不放大太多：viewBox 宽至少 = 容器宽 / 1.25（最多放大 1.25 倍）
    var boxW = ($('tree').clientWidth || 480) / 1.25;
    var vbW = Math.max(natW, 360, boxW), vbH = Math.max(natH, 150), offX = (vbW - natW) / 2 + PAD + 20, offY = (vbH - natH) / 2 + top;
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
        pb.hint.textContent = r.pos >= 0 ? '读到第 ' + (r.pos + 1) + ' / ' + r.items.length + ' 个字符' : '还没开始读';
        body.appendChild(rr);
      } else if (d.kind === 'vars') {
        var dl = el('dl', 'vars');
        (v || []).forEach(function (kv) { dl.appendChild(el('dt', null, kv[0])); dl.appendChild(el('dd', null, kv[1] === '' ? '—' : kv[1])); });
        if (!(v || []).length) { body.appendChild(el('div', 'none', '—')); return; }
        body.appendChild(dl);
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
    if (d.kind === 'read') return v.items.join('') + (v.pos >= 0 ? '，读到第 ' + (v.pos + 1) + ' 个字符「' + v.items[v.pos] + '」' : '');
    if (d.kind === 'vars') return v.map(function (kv) { return kv[0] + '=' + (kv[1] === '' ? '—' : kv[1]); }).join('，');
    if (d.kind === 'table') return [(v.head || []).join(' | ')].concat((v.rows || []).map(function (r) { return r.join(' | '); })).join('\n');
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
    var on = lis[line - 1], box = $('code');
    if (on && box.scrollHeight > box.clientHeight) box.scrollTop = on.offsetTop - box.clientHeight / 2;
  }

  // ---------------------------------------------------------------- 图例（只列出用得到的）
  function buildLegend() {
    var lg = $('legend'); lg.innerHTML = '';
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
    paintTree(s.tree);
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
        inp.placeholder = { tree: '例如 ABD##E##C#F##', weights: '例如 5, 29, 7, 8, 14, 23, 3, 11', symbols: '例如 a b c d（可不填）' }[d.type] || '';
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
        fields[d.key].value = v == null ? '' : Array.isArray(v) ? v.join(d.type === 'weights' ? ', ' : ' ') : String(v);
      });
      msg.textContent = '';
    }
    cancel.onclick = function () { f.hidden = true; };
    f.onsubmit = function (e) {
      e.preventDefault();
      var p = {};
      tracer.inputs.forEach(function (d) { p[d.key] = fields[d.key].value; });
      try { tracer.normalize(p); } catch (err) { msg.textContent = err.message || String(err); return; }
      load(p);
      f.hidden = true;
    };
    $('edit').onclick = function () {
      if (f.hidden) { fill(); f.hidden = false; var first = f.querySelector('input,select'); if (first) first.focus(); }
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
  document.addEventListener('keydown', function (e) {
    var t = e.target && e.target.tagName;
    if (t === 'INPUT' || t === 'SELECT' || t === 'TEXTAREA' || !steps.length) return;
    if (e.key === 'ArrowRight') { stop(); show(idx + 1); e.preventDefault(); }
    else if (e.key === 'ArrowLeft') { stop(); show(idx - 1); e.preventDefault(); }
    else if (e.key === ' ') { toggle(); e.preventDefault(); }
  });
  window.addEventListener('message', function (event) {
    var d = event.data || {};
    if (d.type === 'SET_WIDGET_STATE' && d.state && d.state.restart) { stop(); show(0); }
    else if (d.type === 'HIGHLIGHT_ELEMENT' && d.target) {
      var h = document.querySelector(d.target);
      if (h) { h.style.outline = '3px solid var(--glow)'; setTimeout(function () { h.style.outline = ''; }, 3000); }
    }
  });

  // 容器宽度变了（工作区拖宽 / 窄屏）：重画树
  var resizeTimer = null;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { if (steps.length) { lastRoots = null; paintTree(steps[idx].tree); } }, 150);
  });

  try { if (window.parent !== window) document.body.classList.add('embedded'); } catch (e) {}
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
