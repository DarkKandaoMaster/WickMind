# 答辩 PPT 生成脚本（2026-09-26 报告改稿后同步）

- `build.py`：从上一版 PPT（`_待删除/WickMind-答辩PPT-v2.pptx`，即改稿前的 20 页版本）出发，用 python-pptx 逐页改写文案 / 图片 / 讲者备注，输出 `提交材料/PPT/WickMind-答辩PPT.pptx`。脚本里 `S` 指向会话暂存目录，重跑时改成本目录即可（公式图与裁好的架构图已复制在这里）。
- `script_text.py`：20 页讲稿文本（同 `../讲稿.md`），`build.py` 把它写进每页备注。
- `formula.py`：用 matplotlib mathtext 把式 (9)(4)(6)(7) 渲染成透明 PNG（`f_retrieval.png` / `f_lesson.png` / `f_mastery.png`），分别放在第 13 / 14 / 15 页。
- `architecture_crop.png`：`提交材料/截图/architecture.png` 裁掉顶部标题后的版本，第 3 页用。
- 渲染核对用 LibreOffice：`soffice --headless --convert-to pdf`，不要用 PowerPoint COM（本机会挂死）。
