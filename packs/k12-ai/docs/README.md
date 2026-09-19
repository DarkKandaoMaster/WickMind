# 知识文档

每个知识点一个 markdown 文件，文件名 = `syllabus.yaml` 里的 topic id（如 `sorting.md`）。

约定：
- 一级标题 `# ` 是知识点标题。
- 二级标题 `## <profile-id>` 划分学段小节（如 `## p2`），只写该学段要学的深度；检索时只命中当前学段和无学段标记的块。
- 三级标题 `### ` 是切块单位，每块尽量 200～800 字，自成一段。
- 也可以放 PDF（按页切块、记录页码）；PPTX 暂不支持。

索引：在 `backend/` 下执行 `python -m scripts.ingest`（增量：文件未变则跳过），产物在 `data/index/<pack-id>/`。
