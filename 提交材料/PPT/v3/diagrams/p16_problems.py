# 生成 p16_problems.html（问题 → 办法 → 结果 四行）；内容见 spec 第 16 页、报告 §7
rows = [("带工具 + 推理强度会报错", "改走 <span class=m>Responses API</span>", "工具调用稳定"),
        ("动画生成 <b>108～225 s</b>", "<span class=m>medium</span> 改 <span class=m>low</span>", "约 <b class=big>40 s</b>"),
        ("代理缓冲，流式卡住", "直接转发", "逐字推送"),
        ("小结夸到答错的题", "逐题对错进上下文", "按题目内容点评")]
W, H = 1452, 516
C = [(0, 470), (540, 912), (982, 1452)]     # 三栏 x 范围；栏间 70 px 放箭头
TOP, RH, GAP = 58, 100, 14
cells, wires = [], []
for j, head in enumerate(["问题", "办法", "结果"]):
    x0, x1 = C[j]
    cells.append(f'<div class="head" style="left:{x0+28}px;width:{x1-x0}px">{head}</div>')
for i, row in enumerate(rows):
    y = TOP + i * (RH + GAP)
    for j, txt in enumerate(row):
        x0, x1 = C[j]
        cls = ["prob", "paper how", "res"][j]
        cells.append(f'<div class="cell {cls}" style="left:{x0}px;top:{y}px;width:{x1-x0}px;height:{RH}px"><span>{txt}</span></div>')
    cy = y + RH / 2
    wires.append(f'<path class="wire" d="M{C[0][1]+14} {cy}H{C[1][0]-12}" marker-end="url(#ah)"/>')
    wires.append(f'<path class="wire" d="M{C[1][1]+14} {cy}H{C[2][0]-12}" marker-end="url(#ah)"/>')
    if i:
        ly = y - GAP / 2
        wires.append(f'<path d="M0 {ly}H{W}" stroke="#e3dacb" stroke-width="1.5"/>')
html = f'''<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>第 16 页 · 难题与解决</title>
<link rel="stylesheet" href="style.css">
<style>
  /* 12.1 × 4.3 in：{W} × {H} CSS px（1 px ≈ 0.6 pt）；本文件由 p16_problems.py 生成 */
  .canvas {{ width: {W}px; height: {H}px; }}
  .head {{ position: absolute; top: 8px; font: 700 23px var(--serif); color: var(--muted); letter-spacing: .12em; }}
  .cell {{ position: absolute; display: flex; align-items: center; padding: 0 26px; border-radius: 10px;
           font: 500 25px/1.35 var(--sans); }}
  .cell b {{ font-weight: 700; font-variant-numeric: tabular-nums; }}
  .cell .m {{ font-family: var(--mono); font-size: 25px; margin: 0 4px; }}
  .prob {{ background: var(--desk); color: var(--ink-2); }}
  .how  {{ padding: 0 26px !important; }}
  .res  {{ background: var(--glow-soft); border: 1.5px solid var(--glow); font-family: var(--serif); font-weight: 700; font-size: 26px; }}
  .res .big {{ font-family: var(--sans); font-size: 30px; }}
</style>
<body>
<div class="canvas" data-shot>
  <svg class="wires" viewBox="0 0 {W} {H}">
    <defs>
      <marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">
        <path d="M1 1L8 5L1 9" fill="none" stroke="#221e19" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
      </marker>
    </defs>
    {chr(10).join(wires)}
  </svg>
  {chr(10).join(cells)}
</div>
</body>
</html>
'''
open(__file__.replace(".py", ".html"), "w", encoding="utf-8").write(html)
