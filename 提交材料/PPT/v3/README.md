# 答辩 PPT 第 3 版（源文件）

交付件：`WickMind-答辩PPT-v3.pptx`（18 页）与 `讲稿.md`，已复制为 `提交材料/PPT/WickMind-答辩PPT.pptx`、`提交材料/PPT/讲稿.md`，pptx 另有一份在 `提交材料/最终提交材料/`（gitignore）。**改动一律改本目录的源，再重建、再复制。**

## 目录

```
v3/
  spec.md                    18 页逐页规格：标题 / 主句 / 要点 / 视觉 / 讲者备注 + 讲稿全文 + 追问要点（页面文字的唯一来源）
  讲稿.md                    由 spec.md「讲稿全文」「可能的追问与回答要点」整理
  WickMind-答辩PPT-v3.pptx   构建产物
  assets/                    封面底图、赛事 logo、小灯 p1～p4（SVG + PNG）、火苗、暖纸底（make_assets.py 生成）
  diagrams/                  示意图：pNN_xxx.html（+ style.css）→ 同名 .png；p15 / p16 另有生成 HTML 的 .py；README.md 是画风规范
  build/
    deck.py                  版式库（Deck.cover / page / save，text / bullets / image / card / pill / notes …）
    build_v3.py              整本构建：从 spec.md 解析标题 / 主句 / 要点 / 备注，截图裁切与暖光标注，插示意图
    render.py                LibreOffice → PDF → pdftoppm 逐页 PNG + 拼图
    svg2png.py               无头浏览器把 HTML / SVG 截成 PNG
    make_assets.py           从赛事模板抠封面底图与 logo，生成小灯与暖纸底
    sample.py                早期 4 页样张（sample.pptx / sample_montage.png）
    _cache/                  裁切缩放后的图片缓存（可删，重建时自动生成）
    _render/                 build_v3.py 的渲染输出：page-NN.png、v3_montage.png、PDF
```

截图来自 `提交材料/截图/*.png`（2160×1350）；标注坐标在 `build_v3.py` 里按原图像素写，换截图后要重新对位。

## 重建

`PY` = `D:\Programs\DevEnvironments\Anaconda\anaconda3\envs\myenv\python.exe`，在 `v3/` 目录下执行：

```powershell
# 1. 示意图（改了某张 HTML 才需要；p15 / p16 先跑对应 .py 生成 HTML）
& $PY build\svg2png.py diagrams\p04_architecture.html --dpr 3 --transparent

# 2. 整本 pptx + 渲染（build/_render/page-NN.png 与 v3_montage.png）
& $PY build\build_v3.py            # 加 --no-render 只出 pptx

# 3. 单独渲染任意 pptx
& $PY build\render.py WickMind-答辩PPT-v3.pptx --dpi 110 --cols 3
```

构建时 `[deck] 可能溢出`、`[v3] 占位`、`[v3] 第 N 页文字区与图重叠` 都应为零。**不要用 PowerPoint COM 渲染（本机会挂死）。**

## 字体

- 标题 / 主句用 **华文中宋**（Office 中文版自带），界面文字微软雅黑，数字与代码 Consolas，公式 Cambria Math。评委机器若没装 Office，华文中宋会被替换。
- 最稳的做法：在 PowerPoint 里打开后「另存为」，勾选「文件 → 选项 → 保存 → 将字体嵌入文件」（选“嵌入所有字符”），再覆盖交付件。
- 示意图 PNG 里的字是 Noto Serif / Sans SC 渲染好的位图，不受评委机器字体影响。

## 已知的 LibreOffice 渲染差异（以 PowerPoint 为准）

- 行距略松、阴影模糊半径不同；衬线主句的换行位置可能与 PowerPoint 差一两个字。
- “～”在渲染 PNG 里显示为前后带空格的“~”（字体替换所致），PowerPoint 中正常。
- 第 13 页半透明公式卡的透明度、各截图上暖光标注框的位置，最终请在 PowerPoint 里目检一遍。
- `docProps/app.xml` 保留模板旧统计（页数等），PowerPoint 另存一次即刷新；作者、最后修改者已清空。
