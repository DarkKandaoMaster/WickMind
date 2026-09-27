"""4 页样张：封面 / 截图型 / 图示型 / 大数字型 → sample.pptx + sample_montage.png。
数字只是样张占位。  python build/sample.py"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from deck import *  # noqa: E402,F403
from render import render  # noqa: E402

HERE = Path(__file__).parent
SHOTS = ROOT / "提交材料" / "截图"

d = Deck()

# 1 封面
d.cover("WickMind", "多模态 K12 人工智能通识课教学助手", "赛题编号 JBGS-2026-02 · 揭榜挂帅赛")

# 2 截图型：左文右图（截图贴满内容区高度，说明放左栏底部）
s, box = d.page("按路线上一节课", kicker="03 · 教育适配")
im = image(s, SHOTS / "lesson-end.png", box.x, box.y - 0.05, w=box.w, h=box.h + 0.1, align="right", valign="top",
           radius=True, crop=(0.19, 0, 1, 1))  # 去掉侧边栏，只看对话 + 工作区
L = Box(box.x, box.y, im.x - box.x - 0.55, box.h)
text(s, L.x, L.y + 0.1, L.w, 0.5, "一节课，四步走", size=22, serif=True, bold=True)
text(s, L.x, L.y + 0.68, L.w, 0.4, "讲一讲 → 看动画 → 练习 → 小结", size=15, color="muted")
bullets(s, L.x, L.y + 1.5, L.w, [
    ("步骤决定工具", "当前步骤只开放对应的生成器"),
    ("练完就记账", "答题结果写入掌握度"),
    ("≥ 60% 解锁下一节", "没掌握就再练一次"),
], size=16, gap=0.36)
pill(s, L.x, L.b - 0.72, "小学高年级 · 1.2 身边的人工智能", color="p2_deep", fill="p2_soft")
caption(s, L.x, L.b - 0.32, L.w, "右图：小结页，本节掌握度 0% → 64% · 真实生成", align="left")
notes(s, "这一页讲按路线上课：每一节固定四步，步骤决定模型能调用哪个工具。")

# 3 图示型
s, box = d.page("总体架构：编排器每轮四步", kicker="02 · 智能体设计")
text(s, box.x, box.y, box.w, 0.45, "浏览器只做界面；FastAPI 是大脑，一轮对话 = 检索 → 组装 → 调模型 → 跑生成器。",
     size=18, color="ink2")
im = image(s, V3 / "diagrams" / "sample_architecture.png", box.x, box.y + 0.7, w=box.w, h=box.h - 0.7,
           frame=False, shadow=False, valign="middle")
notes(s, "架构示意图（diagrams/sample_architecture.html 渲染）。")

# 4 大数字型
s, box = d.page("等多久：可预期的生成耗时", kicker="05 · 用户体验")
text(s, box.x, box.y, box.w, 0.45, "每种产物都先给骨架与进度，再给成品；数字是本机实测区间。", size=18, color="ink2")
cols = Box(box.x, box.y + 0.95, box.w, 2.35).cols(4, gap=0.35)
data = [("3–5", "s", "首字", "流式输出，先说一句再调工具", "p1"),
        ("47–51", "s", "动画讲解", "gpt-6-sol · reasoning low", "p2"),
        ("14–22", "s", "闯关练习", "模型只写 JSON，模板固定", "p3"),
        ("29–33", "s", "绘本 5 页", "插图并行 + 配音", "p4")]
for c, (v, u, lab, sub, pid) in zip(cols, data):
    card(s, c.x, c.y, c.w, c.h, shadow=True)
    bignum(s, c.x + 0.3, c.y + 0.35, v, u, lab, w=c.w - 0.5, size=44, accent=pid, sub=sub)
ny = cols[0].b + 0.5
card(s, box.x, ny, box.w, 0.8, fill="glow_soft", line=None)
mascot(s, box.x + 0.25, ny + 0.1, 0.6, "p2")
text(s, box.x + 1.05, ny, box.w - 1.3, 0.8,
     "等待时显示预计时长（最近 5 次的中位数）与分阶段进度，==超过 60 秒给重试==。", size=15, anchor="middle")

out = d.save(HERE / "sample.pptx")
pngs, m = render(out, dpi=110, cols=2, montage_path=HERE / "sample_montage.png")
print("MONTAGE", m)
