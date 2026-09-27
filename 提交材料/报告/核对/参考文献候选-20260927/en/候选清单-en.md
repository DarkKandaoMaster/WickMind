# 英文候选参考文献清单（2026-09-27）

- 检索截止：2026-09-27；方法：verified-web-research 研究模式。证据目录 `web-evidence/`（`ledger.json`、`links*.json`、`pages/S01–S25.md`、`raw/crossref-metadata.jsonl`、`raw/arxiv-api.xml`、`sources-table.md`）；`ledger.py validate`：0 ERROR，3 WARNING（C01/C04/C09 可信度为“高”但只有 1 个独立组，已在 note 中说明：论断就是书目信息，出版社页 / Crossref / Europe PMC 属权威一手来源）。
- 书目字段（作者、题名、年、卷期、页码 / 文章号、DOI）均以 Crossref API 或 arXiv API 为准，并与出版社页 / arXiv 摘要页交叉核对；两处不一致时以 Crossref 为准并在“待核”列注明。
- 本文件只列候选，没有改动报告的任何文件。

## 1. 候选表

年份：期刊、会议论文按卷期年份 / 会议年份；预印本按 arXiv v1 日期。18 条全部发表于 2025 或 2026 年。

| 序号 | GB/T 7714-2015 条目 | 年份 | 类型 | 线 | 建议插入的报告节与那句话 | 能支撑 / 不能支撑 | 证据 S 号 | 可信度 | 待核字段 |
|---|---|---|---|---|---|---|---|---|---|
| E1 | ALFARWAN A. Generative AI use in K-12 education: a systematic review[J]. Frontiers in Education, 2025, 10: 1647573. DOI: 10.3389/feduc.2025.1647573. | 2025 | 期刊综述 | A | §1 第1段“然而，师资供给不足、教学资源适配性有限与自主学习支持薄弱等问题，仍制约着课程开展”句末 | 能支撑：K-12 生成式 AI 研究集中在高中与 STEM，90% 的文献强调教师专业发展需求。不能支撑：中国师资短缺的具体数据 | S06 | 中 | 无 |
| E2 | LÉTOURNEAU A, DESLANDES MARTINEAU M, CHARLAND P, et al. A systematic review of AI-driven intelligent tutoring systems (ITS) in K-12 education[J]. npj Science of Learning, 2025, 10(1): 29. DOI: 10.1038/s41539-025-00320-7. | 2025 | 期刊综述 | A | §1 第2段开头（“针对上述需求……”之前），或第1段末尾，作为“智能导学在 K-12 中总体有正向作用”的依据 | 能支撑：28 项研究、4597 名学生，K-12 ITS 对学习总体为正向效应。不能支撑：大模型导学的效果（综述对象是一般 ITS，而且与非智能系统相比效应减弱） | S22 | 中 | 无 |
| E3 | BASTANI H, BASTANI O, SUNGU A, et al. Generative AI without guardrails can harm learning: evidence from high school mathematics[J]. Proceedings of the National Academy of Sciences of the United States of America, 2025, 122(26): e2422633122. DOI: 10.1073/pnas.2422633122. | 2025 | 期刊实证 | G（兼 A、B） | §3.2 第72行“提示词同时规定分级支架策略：练习未交卷时首次求助仅提供引导……”句末 | 能支撑：高中近千人现场实验，不加护栏的 GPT-4 在撤除后使成绩下降 17%，带教学护栏的 GPT Tutor 基本消除了这一负面效应，可以作为“先引导、后给答案”的依据。不能支撑：WickMind 这种三次阈值具体有效 | S21（S05 出版社页 403） | 高 | 无（PNAS 另有一篇更正 10.1073/pnas.2518204122，引用时不影响） |
| E4 | KESTIN G, MILLER K, KLALES A, et al. AI tutoring outperforms in-class active learning: an RCT introducing a novel research-based design in an authentic educational setting[J]. Scientific Reports, 2025, 15(1): 17458. DOI: 10.1038/s41598-025-97652-6. | 2025 | 期刊实证（RCT） | B | §1 第2段“使教学支持从单次问答延伸至持续的学习过程”句末，或 §3.2 开头，作为“按教学法设计的 AI 导师有效”的依据 | 能支撑：按教学法设计的 AI 导师在 RCT 中学得更多、用时更少。不能支撑：K-12 场景（被试为哈佛大学生） | S03 | 中 | 无 |
| E5 | LearnLM Team, Eedi, WANG A, et al. AI tutoring can safely and effectively support students: an exploratory RCT in UK classrooms[EB/OL]. (2025-12-29)[2026-09-27]. https://arxiv.org/abs/2512.23633. | 2025 | 预印本（RCT） | B | §1 第2段同上，或 §3.2 分级支架句后作为“苏格拉底式提问”的佐证 | 能支撑：英国 5 所中学 165 名学生，教师监督下的 LearnLM 辅导不劣于人类导师，教师称赞它善于提出苏格拉底式问题。不能支撑：无人监督的 AI 辅导（研究中每条消息都经教师审核） | S04 | 中 | 作者署名格式（团体作者 + 个人作者，arXiv 列 “LearnLM Team, Eedi, Albert Wang…”）；尚未正式发表 |
| E6 | YU J F, ZHANG-LI D, ZHANG Z Y, et al. From MOOC to MAIC: reimagine online teaching and learning through LLM-driven agents[J]. Journal of Computer Science and Technology, 2026, 41(1): 394-414. DOI: 10.1007/s11390-025-6000-0. | 2026 | 期刊 | C | §3.2 第74行“动画由模型生成自包含HTML……练习、编程、绘本与教学资料采用固定模板和结构化输出”处加一句“动画、练习与编程生成器的提示词改写自 MAIC 开源实现 OpenMAIC 的生成模板[x]” | 能支撑：MAIC 用 LLM 驱动的多智能体构建 AI 增强课堂；OpenMAIC 官方 README 要求引用这篇 JCST 论文。不能支撑：OpenMAIC 模板的具体内容（论文不描述那些模板） | S01, S02, S24, S25 | 高 | 无。注意：DOI 带 2025，但 Crossref 记为 2026 年 1 月第 41 卷第 1 期，2026-04-10 在线，年份应写 2026；arXiv 版 2409.03512（2024）题名是 “Reshaping…”，与期刊版不同 |
| E7 | KU M, CHONG C H, LEUNG J, et al. TheoremExplainAgent: towards video-based multimodal explanations for LLM theorem understanding[C]//CHE W X, NABENDE J, SHUTOVA E, et al. Proceedings of the 63rd Annual Meeting of the Association for Computational Linguistics (Volume 1: Long Papers). [出版地待核]: Association for Computational Linguistics, 2025: 6663-6684. DOI: 10.18653/v1/2025.acl-long.332. | 2025 | 会议 | C | §4.2 第169行“动画采用自包含HTML，页内JSON配置声明演示步骤及可调变量”句末 | 能支撑：LLM 智能体可以写 Manim 代码生成讲解动画，需要智能体规划，布局问题也常见。不能支撑：HTML 交互动画的效果（它生成的是视频） | S08 | 中 | 出版地（ACL Anthology 页只写会议地点 Vienna, Austria，没有出版者所在地）；编者 Che Wanxiang 名首字母按 GB/T 写作 CHE W X 需确认 |
| E8 | CHU Z D, WANG S, XIE J, et al. LLM agents for education: advances and applications[C]//CHRISTODOULOPOULOS C, CHAKRABORTY T, ROSE C, et al. Findings of the Association for Computational Linguistics: EMNLP 2025. [出版地待核]: Association for Computational Linguistics, 2025: 13782-13810. DOI: 10.18653/v1/2025.findings-emnlp.743. | 2025 | 会议综述 | C（兼 A、D） | §1 第3段“由编排器依据当前教学步骤动态限定可调用的生成工具”处，或 §2.2 架构段开头 | 能支撑：LLM 智能体在教育中的应用、技术，以及幻觉、过度依赖等挑战的系统综述。不能支撑：具体设计的有效性 | S09 | 中 | 出版地；第一作者名 Zhendong 缩写 CHU Z D 需确认 |
| E9 | QU C L, DAI S H, WEI X C, et al. Tool learning with large language models: a survey[J]. Frontiers of Computer Science, 2025, 19(8): 198343. DOI: 10.1007/s11704-024-40678-2. | 2025 | 期刊综述 | D | §3.2 第70行“工具调用权限由教学状态确定，以限制与当前步骤无关的内容生成”句末 | 能支撑：工具学习的四阶段（任务规划、工具选择、工具调用、回答生成），可以说明“按步骤限定可用工具”属于工具选择环节的约束。不能支撑：OpenAI Responses API 的细节（仍然引 [7][8]） | S10 | 高 | 无（DOI 中的 2024 是编号年份，卷期为 2025） |
| E10 | XU W K, HUANG C R, GAO S, et al. LLM-based agents for tool learning: a survey[J]. Data Science and Engineering, 2025, 10(4): 533-563. DOI: 10.1007/s41019-025-00296-9. | 2025 | 期刊综述 | D | 同 E9，作为第二篇 | 能支撑：工具学习智能体的架构、工具检索（训练型与非训练型）和任务规划。不能支撑：同 E9 | S11 | 中 | 作者名缩写（Weikai→W K、Chengrui→C R） |
| E11 | LUO J Y, ZHANG W Z, YUAN Y, et al. Large language model agent: a survey on methodology, applications and challenges[EB/OL]. (2025-03-27)[2026-09-27]. https://arxiv.org/abs/2503.21460. | 2025 | 预印本综述 | D | §3.2 开头“编排器将会话、学段画像……映射为事件序列”句末 | 能支撑：LLM 智能体的构建、协作、演化，以及工具应用的总体分类（329 篇）。不能支撑：工具调用的细节；它是预印本，优先用 E9、E10 | S12 | 中 | 是否已正式发表（arXiv 页没有 journal-ref） |
| E12 | ZHAO P H, ZHANG H L, YU Q H, et al. Retrieval-augmented generation for AI-generated content: a survey[J]. Data Science and Engineering, 2026, 11(1): 1-29. DOI: 10.1007/s41019-025-00335-5. | 2026 | 期刊综述 | E | §5 第189行“为检索增强生成[6]提供可追溯的依据”处，与 [6] 并引 | 能支撑：RAG 按“检索器如何增强生成器”的分类，以及增强方法与基准。不能支撑：词法加权重排的具体公式 | S13 | 中 | 无 |
| E13 | ATEYA T, NDUM NDUM Z, FU J C, et al. CHSR-RRF: a curriculum-gated hybrid retrieval framework with reciprocal rank fusion and leakage-aware benchmarking for educational RAG[EB/OL]. (2026-07-14)[2026-09-27]. https://arxiv.org/abs/2609.02913. | 2026 | 预印本 | E | §5 第189行“检索采用混合检索（hybrid retrieval）策略”句末，或式（5）学段 / 知识点过滤处 | 能支撑：教育 RAG 要先按课程元数据（学科、学段）门控再做稀疏 + 稠密混合检索，检索前门控使“课程泄漏”降低 4.6 倍，和 WickMind 的学段 / 知识点过滤思路一致。不能支撑：WickMind 的加权公式；样本小（61 例试点） | S14 | 中 | 发布日期：arXiv 页 v1 为 2026-07-14，但编号 2609 对应 2026 年 9 月，可能审核积压，需复核；尚未正式发表 |
| E14 | MALA C S, GEZICI G, GIANNOTTI F. Hybrid retrieval for hallucination mitigation in large language models: a comparative analysis[EB/OL]. (2025-02-28)[2026-09-27]. https://arxiv.org/abs/2504.05324. | 2025 | 预印本 | E | 同 E13（二选一） | 能支撑：BM25 + 稠密检索的混合检索在相关性、幻觉率上都优于单一检索。不能支撑：中文短查询场景 | S20 | 中 | 是否已正式发表；作者名缩写 |
| E15 | HOOSHYAR D, YANG Y, ŠÍŘ G, et al. Problems with large language models for learner modelling: why LLMs alone fall short for responsible tutoring in K-12 education[EB/OL]. (2025-12-28)[2026-09-27]. https://arxiv.org/abs/2512.23036. | 2025 | 预印本 | F | §3.3 第105行“依掌握学习思想，系统以达标为进阶条件[9]，为每个（账号，学段，知识点）维护掌握度”句末，说明为何掌握度由显式模型计算、不交给 LLM 判断 | 能支撑：K-12 学习者建模中，DKT（AUC 0.83）优于零样本和微调 LLM，LLM 的掌握度更新会出现方向错误，可以论证“掌握度用确定性公式、不让模型打分”。不能支撑：EMA 本身的优劣（论文比较的是 DKT） | S15 | 中 | 尚未正式发表 |
| E16 | PARK S, KIM H. A comprehensive survey and taxonomy on large language model-based knowledge tracing[C]//GRAF S, MARKOS A. Generative Systems and Intelligent Tutoring Systems: ITS 2025. Cham: Springer, 2026: 246-258. DOI: 10.1007/978-3-031-98281-1_20. | 2025/2026 | 会议（LNCS 15723） | F | §3.3 第105行同句，与 [11] Corbett & Anderson 并引，或放在第7节展望“后续可引入 LLM 增强的知识追踪” | 能支撑：把 LLM 在知识追踪中的角色分为 enhanced、integrated、standalone 三类，并讨论实时性、可解释性等挑战。不能支撑：阈值 0.6 这类具体参数 | S16 | 中 | 年份：2025-07-29 在线，Springer 引文与 Crossref 印刷年都为 2026；GB/T 条目写 2026，文中若按“2025 年文献”统计请注意这一点。丛书名“Lecture Notes in Computer Science: 15723”是否写进条目待定 |
| E17 | DINUCU-JIANU D, MACINA J, DAHEIM N, et al. From problem-solving to teaching problem-solving: aligning LLMs with pedagogy using reinforcement learning[C]//CHRISTODOULOPOULOS C, CHAKRABORTY T, ROSE C, et al. Proceedings of the 2025 Conference on Empirical Methods in Natural Language Processing. [出版地待核]: Association for Computational Linguistics, 2025: 272-292. DOI: 10.18653/v1/2025.emnlp-main.15. | 2025 | 会议 | G | §3.2 第72行分级支架句末，与 E3 并引 | 能支撑：好的教学要“策略性地保留答案”，而为直接答题优化的 LLM 会削弱这一点。不能支撑：提示词方案（论文用的是 RL 训练，不是提示词） | S17 | 中 | 出版地 |
| E18 | MACINA J, DAHEIM N, HAKIMI I, et al. MathTutorBench: a benchmark for measuring open-ended pedagogical capabilities of LLM tutors[C]//CHRISTODOULOPOULOS C, CHAKRABORTY T, ROSE C, et al. Proceedings of the 2025 Conference on Empirical Methods in Natural Language Processing. [出版地待核]: Association for Computational Linguistics, 2025: 204-221. DOI: 10.18653/v1/2025.emnlp-main.11. | 2025 | 会议 | G | §3.2 第72行，或 §7 “教学实测暴露了……”处，说明“会解题 ≠ 会教学” | 能支撑：解题能力不会直接转化为教学能力，二者之间有权衡，长对话中简单提问策略会失效。不能支撑：K-12 学段适配 | S18 | 中 | 出版地 |

可选附加（软件条目，不计入学术文献）：THU-MAIC. OpenMAIC: open multi-agent interactive classroom[CP/OL]. [2026-09-27]. https://github.com/THU-MAIC/OpenMAIC.（S25，README 注明 MIT 许可并要求引用 E6。）

关于 ACL 会议条目的出版地：ACL Anthology 页只写了会议举办地（Vienna / Suzhou），我没有查到出版者所在地，所以没有填，写成 [出版地待核]。可以补查论文集 PDF 的版权页，或者按 GB/T 7714-2015 规定写 “[S.l.]”。

## 2. 内容摘要（逐条，都依据实际读过的正文 / 摘要）

- **E1 Alfarwan 2025**：检索 Scopus、WoS 并滚雪球，纳入 30 篇 K-12 生成式 AI 研究。研究多集中在高中和职前教师，学科以 STEM 为主，准实验设计最常见；90% 的文献强调教师专业发展需求。
- **E2 Létourneau 2025**：系统综述 28 项 K-12 智能导学研究（4597 名学生）。总体效应为正，但与非智能系统相比效应减弱；作者呼吁开展更长周期、更大样本的研究。
- **E3 Bastani 2025 PNAS**：近千名高中数学学生的现场实验。GPT Base 使练习成绩提升 48%，撤除后考试成绩下降 17%；带护栏的 GPT Tutor 提升 127%，负面效应基本被消除。
- **E4 Kestin 2025**：哈佛物理课 194 人交叉 RCT。按教学法设计的 AI 导师与课堂主动学习相比，学生学得更多、用时更少，投入感和动机也更高。
- **E5 LearnLM/Eedi 2025**：英国 5 所中学 165 人 RCT。教师监督 LearnLM 起草的消息，76.4% 几乎不用改；学生效果不劣于人类导师，新题解决率高 5.5 个百分点。
- **E6 MAIC（JCST 2026）**：提出 MAIC（Massive AI-empowered Course），用 LLM 驱动的多智能体构建 AI 增强课堂，分为备课与课堂互动两条流程；在清华 500 多名学生中收集 10 万多条学习记录。OpenMAIC 仓库指定引用这篇论文。
- **E7 TheoremExplainAgent**：智能体用 Manim 生成 5 分钟以上的定理讲解视频，并提出 240 个定理的 TheoremExplainBench；o3-mini 成功率 93.8%，但画面布局问题常见。
- **E8 Chu 2025**：综述 LLM 智能体在教育中的应用，包括反馈生成、课程设计，以及数据集、基准、框架，并讨论幻觉、过度依赖、与现有教育生态整合等挑战。
- **E9 Qu 2025**：工具学习综述，从“为什么”（六方面收益）和“怎么做”（任务规划、工具选择、工具调用、回答生成四阶段）两方面梳理，并汇总评测基准。
- **E10 Xu 2025**：综述工具学习智能体的定义与典型架构，把工具检索分为训练型和非训练型两类，并讨论任务分解与规划。
- **E11 Luo 2025**：以方法为中心的 LLM 智能体综述，按构建、协作、演化分类，覆盖评测、工具应用与挑战，共 329 篇文献。
- **E12 Zhao 2026**：RAG for AIGC 综述，按检索器增强生成器的方式给 RAG 基础分类，总结增强方法、各场景应用与基准。
- **E13 CHSR-RRF 2026**：提出“课程泄漏”概念，指检索到的内容相关但学科或学段不对。方法是检索前做元数据硬门控，再用 BM25 与稠密检索做 RRF 融合；在 61 例试点上泄漏降低 4.6 倍，而检索后再过滤会使召回降为零。
- **E14 Mala 2025**：在 HaluBench 上比较 BM25、稠密检索和动态加权 RRF 混合检索。混合检索相关性最高、幻觉率最低。
- **E15 Hooshyar 2025**：比较 DKT 与零样本 / 微调 LLM 的 K-12 学习者建模。DKT 的 AUC 为 0.83，最好；LLM 的掌握度更新不稳定，还会出现方向错误，微调耗时约 198 小时。
- **E16 Park & Kim**：综述近三年 LLM 与知识追踪结合的研究，把 LLM 的角色分为 enhanced、integrated、standalone 三类，并讨论特征融合、实时输入、提示设计、可解释性等挑战。
- **E17 Dinucu-Jianu 2025**：用模拟学生的在线强化学习把 7B 模型对齐为导师，奖励中强调不直接泄露答案；效果接近 LearnLM，并能在“教学质量”与“学生解题正确率”之间权衡。
- **E18 MathTutorBench 2025**：数学导师教学能力基准，覆盖 3 类教师技能、7 项任务，用奖励模型给开放式回应打分。结论是解题能力不等于教学能力，长对话中简单提问策略会失效。

## 3. 落选的候选与原因

| 候选 | 原因 |
|---|---|
| WANG R E, RIBEIRO A T, ROBINSON C D, et al. Tutor CoPilot（arXiv 2410.03017；EdWorkingPaper 24-1054；Research Square 10.21203/rs.3.rs-5363154/v1） | 已核实存在（S19），摘要中“教师更少直接给答案”也和 G 线贴合。落选原因：v1 发布于 2024-10-03（v2 在 2025-01-26），Crossref 只查到 2024 年的预印本记录，没有找到正式发表版本，不满足“2025 年后”的要求。如果不计年份，可以作为 G 线的补充 |
| SHI Y H, YU K, DONG Y F, et al. Large language models in education: a systematic review of empirical applications, benefits, and challenges. Computers and Education: Artificial Intelligence, 2026, 10: 100529. DOI: 10.1016/j.caeai.2025.100529 | 书目信息已由 Crossref 和 Semantic Scholar 核实（S23），但 ScienceDirect 对脚本、浏览器和截图都弹出验证码（S07），正文和摘要都没能读到，按规矩不引用。另外 Crossref 显示卷 10 年份为 2026，与卷号的一般年份不一致，也需要复核 |
| MAIC arXiv 版 2409.03512（2024） | 与 E6 是同一研究，正式版已发表在 JCST，改引期刊版（E6） |
| “Rethinking Scaffolding in LLM Tutors”（arXiv 2606.15766）、“Teaching a Large Language Model Tutor to Withhold the Answer”（arXiv 2608.12292）、SocraticAI（arXiv 2512.03501）、“Mitigating Scaffolding Collapse…”（arXiv 2607.19371） | 只在搜索结果里看到，没有抓取正文，未核验；都是预印本，而 G 线已有两篇 EMNLP 正式论文加 PNAS，不再需要 |
| SHARMA C. Retrieval-augmented generation: a comprehensive survey of architectures…（arXiv 2506.00054） | 只看到搜索摘要，未抓正文；单作者预印本。E 线已有正式期刊综述 E12 |
| A Systematic Review of Knowledge Tracing and LLMs in Education（2024，ResearchGate） | 年份不符（2024），且只有 ResearchGate 页面，没有 DOI 页 |
| LLM-KT（arXiv 2502.02945）、TutorLLM（arXiv 2502.15709） | 只看到搜索摘要；是具体模型论文，F 线用综述（E16）加 K-12 实证（E15）更贴切 |
| Simulating Classroom Education with LLM-Empowered Agents（SimClass，NAACL 2025） | 同属 THU-MAIC 团队，但讲的是模拟课堂互动，不是生成交互内容；C 线已由 E6 和 E7 覆盖，没有进一步核验 |

## 4. 检索范围说明

- **时间范围**：2025-01-01 至 2026-09-27（C 线的 MAIC 不限年份）。
- **关键词（WebSearch，共 20 组）**：From MOOC to MAIC；OpenMAIC Tsinghua；Tutor CoPilot（两组）；systematic review LLM K-12 education 2025；AI tutoring RCT Scientific Reports Kestin；Generative AI without guardrails PNAS Bastani；LLM tutor Socratic scaffolding withhold answers；MathTutorBench；From Problem-Solving to Teaching Problem-Solving；survey LLM agents tool learning function calling 2025；knowledge tracing LLM survey 2025；RAG survey 2025 hybrid sparse dense；hybrid retrieval BM25 dense fusion 2025；Problems With LLMs for Learner Modelling；LLM-based KT survey ITS 2025；TheoremExplainAgent Manim；LLM generate interactive educational simulations；Tool learning survey FCS；LLM agent survey methodology；LearnLM Eedi RCT；CHSR-RRF；RAG for AIGC DSE；LLM Agents for Education；AI-driven ITS K-12 review npj。
- **元数据接口**：Crossref（按 DOI 查 14 条，按题名查 3 组）、arXiv API（5 条）、Europe PMC（1 条）、Semantic Scholar（1 条）。
- **来源数**：登记 25 个来源（S01–S25），读到正文或摘要的 23 个；未读取的 2 个是 S05（PNAS 403，改用 Europe PMC 的 S21）和 S07（ScienceDirect 验证码）。
- **反证检索**：Bastani 一文存在一篇 PNAS 更正（10.1073/pnas.2518204122），只在搜索结果中看到，未读正文，不影响引用主文；其余条目在本次检索范围内没有看到撤稿或更正。
