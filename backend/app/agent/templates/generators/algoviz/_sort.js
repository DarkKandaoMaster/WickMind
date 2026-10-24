/* algoviz 排序公共件（第 8 章）：关键字校验、记录（区分相同关键字）、数组视图行。
 * 只被排序追踪器用到；algo_demo.py 按 ALGOS[algo].lib 在 _core.js 之后内联本文件。
 * 规则与 backend/app/ds/sorting.py 一致（改一边要改另一边，node tools/algoviz_check.mjs 对拍）。
 *
 * 数组视图（步骤里的 main）：{type:'array', rows:[行], spanRoom?}
 *   行：{label, base, bars?, cells:[{t, v, m?, c?, p?, d?}], spans?:[{from, to, text, alt?}]}
 *   t 显示文字、v 数值（画条形高度）、m 角标（第二个 49 记 49*）、c 样式（cmp/key/sorted/pivot/grp/dim/empty/sent）、
 *   p 指针名数组（画在下标下面）、d 要突出的数位（基数排序）。
 */
var AV = typeof AV !== 'undefined' ? AV : {};
AV.S = {};

// 教材例子（与 ds/sorting.py 的 DEFAULTS 一致）
AV.S.BOOK = [49, 38, 65, 97, 76, 13, 27, 49];          // 例 8.1 / 8.3 / 8.4 / 8.6 / 8.7
AV.S.SHELL = [49, 38, 65, 97, 76, 13, 27, 49, 55, 4]; // 例 8.2
AV.S.SELECT = [49, 38, 65, 97, 49, 13, 27, 76];        // 例 8.5
AV.S.MERGE = [49, 38, 65, 97, 76, 13, 27];             // 例 8.8
AV.S.RADIX = [278, 109, 63, 930, 589, 184, 505, 269, 8, 83];  // 图 8.15

// 关键字校验：数组或字符串（逗号 / 空格 / 顿号分隔）；空 → 默认例子
AV.S.check = function (raw, opt) {
  opt = opt || {};
  var lo = opt.lo == null ? 1 : opt.lo, hi = opt.hi || 99, maxN = opt.maxN || 16;
  if (raw == null || raw === '' || (Array.isArray(raw) && !raw.length)) return (opt.def || AV.S.BOOK).slice();
  var arr = Array.isArray(raw) ? raw : String(raw).split(/[\s,，、;；]+/).filter(function (x) { return x !== ''; });
  var out = arr.map(function (x) {
    var s = String(x).trim();
    if (!/^\d+$/.test(s)) throw new Error('关键字要是整数：「' + s + '」不行');
    return parseInt(s, 10);
  });
  if (out.length < 2) throw new Error('至少要 2 个关键字');
  if (out.length > maxN) throw new Error('关键字最多 ' + maxN + ' 个（现在 ' + out.length + ' 个）');
  out.forEach(function (v) { if (v < lo || v > hi) throw new Error('关键字要在 ' + lo + '～' + hi + ' 之间：' + v + ' 不行'); });
  return out;
};

// 记录：{v, id, m}；相同关键字第 2 次出现记 *，第 3 次 **（教材在第二个 49 上加横线，这里用 * 表示）
AV.S.recs = function (arr) {
  var seen = {};
  return arr.map(function (v, i) {
    seen[v] = (seen[v] || 0) + 1;
    return { v: v, id: i, m: seen[v] > 1 ? new Array(seen[v]).join('*') : '' };
  });
};
AV.S.txt = function (r, pad) {
  if (!r) return '空';
  var s = String(r.v);
  if (pad) while (s.length < pad) s = '0' + s;
  return s + (r.m || '');
};
AV.S.seq = function (r, from, to, pad) {
  var out = [];
  for (var k = from; k <= to; k++) out.push(AV.S.txt(r[k], pad));
  return out.join(' ');
};
AV.S.vals = function (r, from, to) { var out = []; for (var k = from; k <= to; k++) out.push(r[k].v); return out; };
AV.S.ids = function (r, from, to) { var out = []; for (var k = from; k <= to; k++) out.push(r[k].id); return out; };

// 一行：r 是记录数组（r[k] 对应下标 base+k），cls / ptr 以「下标」为键
AV.S.row = function (label, r, base, opt) {
  opt = opt || {};
  var cls = opt.cls || {}, ptr = opt.ptr || {}, cells = [];
  for (var k = 0; k < r.length; k++) {
    var ix = base + k, rec = r[k], c = cls[ix] || '';
    if (opt.sent && ix === 0) c = (c ? c + ' ' : '') + 'sent';
    cells.push({ t: rec ? AV.S.txt(rec, opt.pad).replace(/\*+$/, '') : '', v: rec ? rec.v : null, m: rec ? rec.m : '', c: rec ? c : (c ? c + ' ' : '') + 'empty', p: ptr[ix] || null, d: opt.digit == null ? null : opt.digit });
  }
  var row = { label: label, base: base, bars: !!opt.bars, cells: cells };
  if (opt.spans) row.spans = opt.spans;
  return row;
};
// AV.S.cls(下标, 样式, 下标, 样式, …) → {下标: 样式}；同一下标后写的覆盖先写的
AV.S.cls = function () { var c = {}; for (var i = 0; i + 1 < arguments.length; i += 2) if (arguments[i] != null) c[arguments[i]] = arguments[i + 1]; return c; };
// AV.S.ptr(名字, 下标, 名字, 下标, …) → {下标: [名字…]}；下标为 null 的跳过
AV.S.ptr = function () { var q = {}; for (var i = 0; i + 1 < arguments.length; i += 2) { var k = arguments[i + 1]; if (k == null) continue; (q[k] = q[k] || []).push(arguments[i]); } return q; };
// 下标区间 → 统一样式的 cls 表
AV.S.range = function (cls, from, to, name) { for (var k = from; k <= to; k++) if (!cls[k]) cls[k] = name; return cls; };

AV.S.IN = {
  key: 'arr', type: 'nums', label: '待排序的关键字（2～16 个 1～99 的整数，逗号或空格分隔）',
  placeholder: '例如 49, 38, 65, 97, 76, 13, 27, 49',
  format: function (v) { return Array.isArray(v) ? v.join(', ') : String(v == null ? '' : v); }
};
AV.S.LEGEND_SORTED = [['cmp', '正在比较'], ['key', '正在移动 / 待插入'], ['sorted', '已到最终位置']];
