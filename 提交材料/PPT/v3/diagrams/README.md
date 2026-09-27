# 示意图规范（答辩 PPT v3）

示意图 = 自包含 HTML（内联 SVG / 绝对定位的 div）+ `style.css`，用 `../build/svg2png.py` 截成 PNG 再插进 PPT。

```powershell
& $PY ..\build\svg2png.py sample_architecture.html --dpr 3 --transparent   # 输出同名 .png
```

## 画风
- **扁平纸片 + 细墨线**：纸片 `.paper`（纸色 `#FFFDF8` + 2.5 px 墨线描边 + 向下 4 px 的平面"纸厚"，圆角 10）；次要纸片 `.paper.soft`（细边无投影）；分区底 `.paper.desk`（桌面色 `#ECE5D8`，无边）。
- **墨线**：SVG `class="wire"`，2～3 px、圆角端点；`dash` 虚线（弱关系 / 回程）、`soft` 次级墨、`glow` 暖光（数据流 / 高亮路径，一张图最多一条）。箭头用开口折线 marker（示范图里的 `#ah` / `#ahg`）。
- **颜色语义**：墨色是默认；**暖光 `#F5AE39` 只表示"高亮 / 当前 / 数据流"**，一张图 ≤ 1～2 处；**学段色只表示学段或状态**（`.st-p1`～`.st-p4`），不当装饰。
- **字体**：标题 `.title` / `.h` 衬线（Noto Serif SC）；标签 `.label` 与说明 `.sub` 黑体（Noto Sans SC）；数字、接口名 `.mono` 等宽。字体全部来自 `C:/Windows/Fonts` 的变量字体（file:// 引用），**不引 CDN、不用 Google Fonts**。
- **字少**：一张图 ≤ 25 个标签；每个框最多"一个名字 + 一行说明"。

## 尺寸
- 画布写在 `.canvas` 上（`data-shot` 标记截图范围），**满宽图画布宽 1460 px**（对应 PPT 内容区 12.13 in，1 px ≈ 0.6 pt）。所以：标签 ≥ 22 px（≈ 13 pt）、说明 ≥ 17 px（≈ 10 pt）、标题 27～34 px。半宽图可以把画布设成 ~720 px，字号不变。
- `--dpr 3` 出图（满宽约 4400 px 宽），`--transparent` 透明底，直接叠在暖纸内页上；要自带纸色底就给画布加 `.on-paper`。
- 插入 PPT：`image(slide, png, x, y, w=box.w, frame=False, shadow=False)`。

## 文件
- `style.css`：变量与构件（与 `frontend/src/app/globals.css` 同步的色值）。
- `sample_architecture.html/.png`：示范图（总体架构：浏览器 ⇄ FastAPI 编排器四步 ⇄ OpenAI，下挂 MySQL / 向量索引 / 课程包）。
- 吉祥物可以直接 `<img src="../assets/mascot_p2.svg">`。
