# 生成 p15_latency.html（区间条形图）；数据见报告表 2、表 3
rows = [("问答首字", 3, 5, "流式出字"), ("小结", 5, 6, "流式出字"), ("练习", 14, 22, "纸面骨架"),
        ("编程", 15, 18, "纸面骨架"), ("绘本", 29, 33, "分阶段进度"), ("课件", 30, None, "纸面骨架"),
        ("动画", 47, 51, "草稿")]
W, H = 984, 612
X0, X1 = 150, 900            # 0 s 与 60 s 的 x
sx = lambda s: X0 + (X1 - X0) * s / 60
Y0, PITCH = 112, 64
parts = []
# 网格与刻度
axis_y = Y0 + PITCH * 7 - 14
for t in range(0, 61, 10):
    x = sx(t)
    parts.append(f'<line x1="{x}" y1="{Y0-30}" x2="{x}" y2="{axis_y}" stroke="#e3dacb" stroke-width="{2 if t==0 else 1.5}"/>')
    parts.append(f'<text class="tick" x="{x}" y="{axis_y+32}" text-anchor="middle">{t}</text>')
parts.append(f'<text class="tick" x="{sx(60)+30}" y="{axis_y+32}" text-anchor="start">s</text>')
parts.append(f'<line x1="{X0}" y1="{axis_y}" x2="{X1}" y2="{axis_y}" stroke="#221e19" stroke-width="2.5" stroke-linecap="round"/>')
for i, (name, a, b, note) in enumerate(rows):
    y = Y0 + i * PITCH + 12
    hot = name == "动画"
    col = "#f5ae39" if hot else "#221e19"
    parts.append(f'<text class="lab" x="{X0-24}" y="{y+8}" text-anchor="end">{name}</text>')
    if b is None:   # “约”值 = 圆点
        parts.append(f'<circle cx="{sx(a)}" cy="{y}" r="10" fill="{col}"/>')
        end = sx(a) + 10
    else:
        xa, xb = sx(a), sx(b)
        if xb - xa < 28:            # 太短的区间至少画成 28 px 的胶囊，居中
            m = (xa + xb) / 2; xa, xb = m - 14, m + 14
        parts.append(f'<rect x="{xa}" y="{y-10}" width="{xb-xa}" height="20" rx="10" fill="{col}"/>')
        end = xb
    parts.append(f'<text class="note{" hot" if hot else ""}" x="{end+16}" y="{y+7}">{note}</text>')
svg = "\n    ".join(parts)
html = f'''<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>第 15 页 · 响应速度</title>
<link rel="stylesheet" href="style.css">
<style>
  /* 8.2 × 5.1 in：984 × 612 CSS px（1 px ≈ 0.6 pt）；本文件由 p15_latency.py 生成 */
  .canvas {{ width: {W}px; height: {H}px; }}
  .lab  {{ font: 500 23px var(--sans); fill: var(--ink); }}
  .note {{ font: 400 19px var(--sans); fill: var(--muted); paint-order: stroke; stroke: #f7f3ec; stroke-width: 8px; stroke-linejoin: round; }}
  .note.hot {{ fill: var(--glow-deep); font-weight: 500; }}
  .tick {{ font: 400 19px var(--mono); fill: var(--muted); }}
  .badge {{ position: absolute; right: 2px; top: 2px; display: flex; align-items: center; gap: 14px;
           padding: 7px 16px; border: 1.5px solid var(--border); border-radius: 999px; background: var(--card); }}
  .badge span {{ font: 500 19px var(--serif); color: var(--ink-2); }}
  .badge i {{ display: inline-block; width: 13px; height: 13px; border-radius: 50%; margin-left: -6px; }}
</style>
<body>
<div class="canvas" data-shot>
  <svg class="wires" viewBox="0 0 {W} {H}">
    {svg}
  </svg>
  <div class="badge"><span>灯下书页 · 学段只换主色</span>
    <i style="background:var(--p1);margin-left:0"></i><i style="background:var(--p2);margin-left:0"></i><i style="background:var(--p3);margin-left:0"></i><i style="background:var(--p4);margin-left:0"></i></div>
</div>
</body>
</html>
'''
open(__file__.replace(".py", ".html"), "w", encoding="utf-8").write(html)
