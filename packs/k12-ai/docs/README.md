# 知识文档

每个知识点一个 markdown 文件，文件名 = syllabus.yaml 里的 topic id（如 `sorting.md`）。
`scripts/ingest.py` 会把这里的文件切块、向量化写入 `data/index/`，chunk 元数据带文件名与标题，
PDF/PPTX 文件则带页码。第二步（RAG）时填充。
