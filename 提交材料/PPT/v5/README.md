# WickMind 决赛答辩 PPT v5

从 spec.md 修改页面文字、讲稿、截图来源和裁切。build/deck.py 复用 v4 的版式工具和现有赛事素材。build/build_v5.py 负责逐页布局、生成 PPTX、调用 Windows PowerPoint 另存和导出逐页 PNG、清理作者信息和检查硬指标。

在仓库根目录运行以下 PowerShell 命令。

```powershell
& 'D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/python.exe' -B '提交材料/PPT/v5/build/build_v5.py'
```

输出为本目录的 WickMind-决赛答辩PPT-v5.pptx、讲稿.md 及 build/_render_pptx/ 下的 12 张 1920×1080 PNG 和 montage.png。PowerPoint 另存前的构建文件留在仓库的 _待删除/PPT-v5-核对/。日常重建需要 PowerPoint、python-pptx、Pillow、pywin32 和 segno。

正文统计逐个计入可见字符，标点和数字逐字符计入，排除空白、截图和页码。主视觉面积按截图实际矩形计，第 7 页另含放大的教材出处卡。讲稿按汉字和连续英数串计数。

<!-- 构建统计 -->

| 页 | 内容 | 可见字数 | 主句字数 | 主视觉面积 |
| --- | --- | ---: | ---: | ---: |
| 02 | 为什么做 | 69 | 17 | 免检 |
| 03 | 我们的答案 | 42 | 8 | 55.2% |
| 04 | 学段自适应 | 51 | 17 | 56.6% |
| 05 | 场景课 | 32 | 12 | 71.2% |
| 06 | 六种模态 | 75 | 12 | 55.0% |
| 07 | 问小灯 | 69 | 13 | 58.3% |
| 08 | 个性化路径 | 58 | 17 | 56.4% |
| 09 | 智能体架构 | 112 | 15 | 免检 |
| 10 | 调用策略 | 95 | 16 | 免检 |
| 11 | 创新点 | 61 | 4 | 免检 |
