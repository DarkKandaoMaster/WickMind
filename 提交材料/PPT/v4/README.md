# 决赛答辩 PPT 第 4 版（源文件）

12-05 决赛答辩用（讲 7 分钟 + 问 7 分钟，只放 PPT，16:9，< 100 MB）；12-01 前先交指导老师。游戏版界面、游戏风视觉。v3（初赛版）在 `../v3/`，原样不动。

**改动一律改本目录的源（`spec.md`、`diagrams/*.html`、`build/*.py`、`shots/`），再一条命令重建。**

## 目录

```
v4/
  spec.md                     13 页逐页规格（标题 / 主句 / 要点 / 视觉 / 截图 / 图中文字 / 数据来源 / 讲者备注）
                              + 评分项 ↔ 页码 + 追问与回答要点 17 条 + 匿名说明。页面文字与讲稿的唯一来源
  讲稿.md                      构建时从 spec 自动生成（每页字数、时长、累计时间 + 追问要点），别手改
  截图清单.md                  每张截图：文件名、用在哪页、画面、裁切，以及怎么截的（11-29 全部重截）
  待填数字.md                  已清零；定稿数字与来源
  WickMind-决赛答辩PPT-v4.pptx  构建产物
  shots/                      11-29 重截的 18 张（3200×1800）；extra/ 是没上页面的备用图（不入 git）
  assets/                     赛事模板抠出的封面底图与 logo、小灯（idle / cheer / speaking / listening）、星星（make_assets.py 生成）
  diagrams/                   示意图 pNN_xxx.html（+ style.css，游戏风）→ 同名 .png；缩略图引用 ../build/_cache/shots/
  build/
    build_v4.py               一条命令：解析截图 → 重渲染示意图 → 生成 pptx → 渲染 PNG → 检查（残留占位、匿名、讲稿字数）
    deck.py                   版式库（游戏风：奶油底、彩色页签、贴纸卡、照片白边、编号徽章、胶囊）
    shots.py                  截图登记表（文件名 → 占位来源、裁切比例）；单独跑可看哪些还是占位
    render.py                 LibreOffice → PDF → pdftoppm 逐页 PNG + 拼图（Mac / Windows 通用）
    svg2png.py                无头 Chrome（Mac）/ Edge（Windows）把 HTML / SVG 截成 PNG
    make_assets.py            生成 assets/
    _render/                  渲染输出：page-NN.png、v4_montage.png、PDF
    _fonts/  _cache/  _lo_profile/   本机缓存，不入 git（见 .gitignore）
```

## 在 Mac 上重建

在 `提交材料/PPT/v4/` 下，用 myenv 的 python（python-pptx、Pillow、lxml、websocket-client 都在）：

```bash
python build/build_v4.py                 # 全量：截图 + 示意图 + pptx + 渲染 + 检查（约 1 分钟）
python build/build_v4.py --no-diagrams   # 只改了 spec / build 脚本时，跳过示意图重渲染
python build/build_v4.py --no-render     # 不跑 LibreOffice 渲染
python build/shots.py                    # 只看哪些截图还是占位
python build/make_assets.py              # 重新生成 assets/（一般不用）
```

依赖：Google Chrome（`/Applications/Google Chrome.app`）、LibreOffice（Homebrew 的 `soffice`）、Poppler（`pdftoppm`）。

构建输出要看四行：`[shots] N 张已换新，M 张占位`、`[v4] 页面上残留占位`（交稿前必须 0）、`[v4] 匿名自查命中`（必须 0）、`[v4] 讲稿 N 字 ≈ x 分钟`（7 分钟以内）。`[deck] 可能溢出` 应为零；有就看对应页的渲染图。

## 字体

- 页面只用"微软雅黑"（评委机器 Windows + Office / WPS 一定有）。标题、主句、要点都是可编辑文字，老师可以直接在 PowerPoint 里改。
- Mac 没有微软雅黑：量字（防溢出）和 LibreOffice 渲染都用 `build/_fonts/msyh.ttc`、`msyhbd.ttc`（从 Windows 机器 `C:/Windows/Fonts/` 拷来，`scp -O win:C:/Windows/Fonts/msyh.ttc build/_fonts/`）。渲染时放进 LibreOffice 配置目录 `build/_lo_profile/user/fonts/`，不装到系统。字体有版权，**不入 git、不随 PPT 分发**。
- 示意图 PNG 里的字是 Chrome 用苹方渲染好的位图，不受评委机器字体影响。
- 小灯、星星是 PNG 图片。

## 已知的渲染差异（以 PowerPoint 为准）

- LibreOffice 里全角冒号"："后、"·"两侧会多出空隙，PowerPoint 正常。
- 卡片的实色"厚度"是叠了一个错位圆角矩形，PowerPoint 与 LibreOffice 一致；截图的圆角是烤进 PNG 的。
- 交稿前在 PowerPoint（或 WPS）里从头到尾放映一遍，确认第 4、5、8、11 页的截图与标注没错位；然后"另存为"一次（刷新 `docProps/app.xml` 的页数统计）。

## 交付流程

1. 改 `spec.md` / 示意图 / 截图 → `python build/build_v4.py`。
2. 看 `build/_render/v4_montage.png` 与逐页 PNG。
3. 定稿复制到 `提交材料/PPT/WickMind-决赛答辩PPT.pptx`，讲稿复制到 `提交材料/PPT/决赛讲稿.md`（11-29 已复制一次；再改要重新复制）。
4. 给老师前在 PowerPoint 里过一遍（见上"已知的渲染差异"），另存为一次；答辩用的那份 12-04 晚拷到答辩室电脑。
