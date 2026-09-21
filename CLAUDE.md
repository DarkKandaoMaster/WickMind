# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

与用户交流请用简体中文。只考虑 Windows 环境。

## 项目是什么

**WickMind**（wick 灯芯 + mind）——为「中国移动杯·第二届浙江省大学生人工智能竞赛」揭榜挂帅赛 **JBGS-2026-02「多模态K12人工智能通识课教学助手对话智能体」** 从零编写的参赛作品。赛题细则、评分标准、匿名要求、截止时间已整理成纯文本放在 **`docs/赛题/`**（01 细则、02 评审标准、03 材料提交与匿名要求、04 截止时间延后通知），直接读它们；原始 docx/PDF 与报告/PPT 模板在 `通知/`。

- **材料提交截止 2026-10-09 24:00**：报告 PDF + PPT + ≤5 分钟演示视频（各 <100 MB）；决赛现场演示。**不需要公网部署**，一切以"本机能跑出好看的演示"为准。
- 评分权重：智能体设计合理性 25% / 多模态交互质量 25% / 教育适配性 20% / 用户体验 15% / 创新性 15%。
- 提交材料必须匿名：不得出现学校、队伍、队员身份信息。
- 赛后计划把它改成只服务大学《数据结构》课程的助教，所以**课程内容必须整体可替换**（见"课程包"）。

**开发进度与下一步在 `docs/进度.md`，每次会话开始先读、结束前更新。**

## 用户定下的硬约束

**环境与工作方式**
- Python 一律用 `D:\Programs\DevEnvironments\Anaconda\anaconda3\envs\myenv\python.exe`（该 conda 环境里有 openai、python-dotenv、python-docx、python-pptx（2026-09-20 补装）、pypdf、PIL、numpy、funasr；ffmpeg、poppler 在 `…\envs\myenv\Library\bin\`）。`officecli` 可用。
- PDF 里有图片的页用 `pdftoppm` 渲染对应页再看，不要忽略图片内容。
- 允许联网查询、联网寻找 skill；必要时允许 computer-use。
- 需要删除文件时，把文件移动到某个目录下，让用户手动删除，不要直接删。
- 回答用简体中文。PowerShell 读写文件显式 UTF-8；Git Bash 里打印中文可先写到文件再 Read。

**项目约束**
- 不参考/魔改别人的项目整体，自己写；`reference/` 里的项目只当资料看（已 gitignore）。
- **不做**资料上传、API 配置这类管理界面，全部本地配好，用户只管使用。
- 密钥在 `config/.env`（gitignore）。**不要 cat/Read 这个文件**，用户不希望 key 进入对话上下文；需要改它就用 sed/追加，输出时脱敏。

## 架构（2026-09-20 定稿）

**方案：FastAPI 是大脑，Next.js 只做 UI + 代理。** 两个进程，双击 `start.bat` 一起拉起。

```
浏览器 (Next.js :3000) ──rewrites /api/* ──▶ FastAPI (:8000, myenv) ──▶ OpenAI (Responses API)
                                                 ├─ MySQL 8.0 (本机 :3306, 库 wickmind)  会话、消息、学习记录、知识点掌握度；SQLAlchemy 2.0，连接串 DATABASE_URL 在 config/.env
                                                 ├─ 向量索引 data/index/       numpy 矩阵 + 元数据，进程内余弦检索
                                                 └─ 课程包  packs/<pack>/      知识文档、学段配置、提示词、题库
```

### 后端 `backend/`（Python 3.12 + FastAPI）
- `agent/orchestrator`：主对话循环。学段人设系统提示词 + function calling，决定直接回答 / 检索 / 调生成器 / 出练习。
- `agent/generators/`：每种模态一个生成器，独立提示词与输出 schema：`animation`（动画讲解）、`quiz`（游戏化练习）、`codelab`（编程环境，Pyodide）、`storybook`（绘本）、`material`（PPT/Word）。动画/游戏/编程三种生成器的输出契约统一为 **自包含 HTML + `<script type="application/json" id="widget-config">`**，前端只需一个 iframe 渲染器。
- `rag/`：`ingest.py` 把课程包文档切块、向量化、写索引，chunk 元数据必须带 **来源文件 + 页码**（数据结构版要靠它对齐教材页码）；`retriever.py` 检索。
- `learner/`：学习画像，按知识点记掌握度，供编排器做"下一步建议"和主动发起对话（个性化学习路径）。
- `packs/`：课程包加载器。`api/`：`/chat`（SSE 流式；事件流里除文字 token 外还有 `artifact` 事件驱动前端工作区）、`/session`、`/learner`、`/pack`。
- 不引 LangChain 之类框架；不装 ES/Milvus/Redis。关系数据走本机 MySQL（启动时自动建库建表），向量索引不进 MySQL。

### 前端 `frontend/`（Next.js 15 App Router + TypeScript + Tailwind v4 + shadcn/ui，pnpm）
- 正常模式运行（不做静态导出）；`next.config.ts` 用 `rewrites` 把 `/api/*` 代理到 8000。Route Handlers 基本不用，逻辑不放 Node 侧。
- 布局：左侧 ChatGPT 式对话流，**右侧"工作区"面板**承载动画 / 练习 / 代码沙盒 / 绘本（类似 Claude Artifacts）。首屏选学段 → 智能体主动打招呼并推荐学习点。
- 库：zustand（状态）、原生 fetch + ReadableStream 读 SSE、react-markdown + remark-gfm + remark-math + rehype-katex、shiki（按需加载）、CodeMirror 6、Pyodide（CDN 懒加载）、motion、lucide-react。
- 视觉走中性风格，学段切换只换主题色/吉祥物表情；样式细节留给之后的 `/design`。
- 教训：上一版项目里 DOMPurify 把 `<stdio.h>` 当标签删掉了——代码块走 shiki 高亮，不走 HTML 注入。

### 课程包 `packs/`
```
packs/k12-ai/
  pack.yaml       # 名称、学段列表，每个学段的人设/语气/难度/开放哪些模态
  syllabus.yaml   # 章节 → 知识点树（学习画像与路径推荐的坐标）
  docs/           # 知识文档（md/pdf/pptx），ingest 时切块并记录页码
  prompts/        # 该课程专属提示词片段
  quiz_bank/      # 可选人工题库
```
代码里**不得出现"小学/初中/高中"字面量**，学段只是 `pack.yaml` 的 profile。将来的数据结构版 = 新增 `packs/data-structures/`（单一"大学本科"profile）+ 改 `config/settings.toml` 的 `active_pack`。

### 多模态优先级
1 对话问答（RAG + 学段自适应）→ 2 动画讲解 → 3 编程环境（Pyodide）→ 4 游戏化练习（保底四种）→ 5 绘本（已确认生图可用）→ 6 教学资料 PPT/Word（最后做）。低年级语音：ASR 用本地 funasr，TTS 用 `gpt-4o-mini-tts`。

## 模型（2026-09-19 实测）

- 只用 `OPENAI_API_KEY`（直连 api.openai.com，全功能）。**gpt-5.x 带工具必须走 Responses API**，`chat.completions` 里 `tools + reasoning_effort` 会 400。
- 分工：编排器/日常问答 `gpt-5.4-mini`（流式首字 1.0 s）；写大段 HTML 的生成器 `gpt-5.4`（**reasoning 必须 low**：medium 写一个动画 100～200 s，low 约 40 s）；embedding `text-embedding-3-small`（1536 维）；绘本配图 `gpt-image-1-mini`（quality=low 并行 5 张约 15 s，定稿可换 `gpt-image-2`）；TTS `gpt-4o-mini-tts`。
- `ARK_API_KEY`（火山方舟）只开通了 Seedance 视频模型，豆包对话/embedding/生图全部 `ModelNotOpen`，**不要用它做对话**。

## 目录约定

```
backend/(app/ tests/ scripts/ingest.py)   frontend/   packs/   config/settings.toml   config/.env(密钥与 DATABASE_URL, gitignore)   data/(运行产物, gitignore)   start.bat   tools/(起停、截图、命令行对话、离线 mock)   _待删除/(待用户手动删除的文件, gitignore)
reference/ 参考项目与资料（gitignore）   通知/ 赛事文件   提示词.txt 用户历史提示词（gitignore）
```

## `reference/` 里可搬用的东西

- **OpenMAIC-1.0.3**（清华 THU-MAIC，MIT）：`packages/@openmaic/generation/templates/` 有 4.5k 行生成提示词——`simulation-content`→动画、`game-content`→游戏化练习（"GAMES, NOT QUIZZES"）、`code-content`→Pyodide 编程环境（含 stdout 捕获等坑）、`quiz-content`→题目 JSON schema、`slide-content`/`diagram-content`→教学资料。改写成中文 + 注入学段变量后直接当我们的生成器提示词。`lib/prompts/` 的 markdown 模板 + `{{变量}}` / `{{snippet:}}` / `{{#if}}` 加载器模式在 Python 里照搬。`lib/quiz/grading.ts`、`lib/rag/types.ts`（带 pageNumber 的定位器）作设计参考。
- **NextChat-2.16.1**：`app/components/artifacts.tsx`（`srcdoc + sandbox` iframe 渲染 HTML）、`markdown.tsx`（KaTeX/mermaid/代码块）。
- 不搬：LibreChat（多用户/多 provider 管理，太重）、open-notebook（绑 SurrealDB + LangChain）、两个 ragflow（旧方向，已放弃）。
- `reference/数据结构资料/` 与两本《数据结构（C语言版）第3版》PDF 是将来数据结构课程包的素材。

## 常用命令

`PY` 指 `D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/python.exe`。后端所有命令在 `backend/` 目录下执行，或用 `--app-dir backend`。

```powershell
# 后端测试（内存 SQLite + 假 LLM，不碰 MySQL / OpenAI）
cd backend; & $PY -m pytest -q
& $PY -m pytest -q tests/test_api.py::test_session_lifecycle_and_chat   # 单个用例

# 后端开发服务（启动时自动建库建表）
& $PY -m uvicorn app.main:app --app-dir backend --reload --port 8000

# 前端（frontend/ 目录下）
pnpm dev                       # http://localhost:3000，/api/* 代理到 8000
pnpm exec tsc --noEmit; pnpm lint

# 一键起两个服务（各开一个窗口）
.\start.bat
```

## 前端代码地图

- `src/lib/api.ts`：与后端的类型契约 + `api.*` 请求封装 + `streamChat()`（fetch + ReadableStream 解析 `data: {json}\n\n`）。`ChatEvent` 里已预留 `artifact` / `citation` 形状。
- `src/store/chat.ts`：zustand，`load(sessionId)`（会话没有消息时自动 `send(null)` 触发开场）、`send(text)`、`stop()`；artifact 事件同时进消息和右侧工作区。
- `src/app/page.tsx` 选学段（读 `/api/pack`，列最近会话）；`src/app/chat/[sessionId]/page.tsx` 左对话流 + 右工作区，`data-theme={profile.theme}` 切主题色。
- `src/app/api/chat/route.ts`：**唯一的 Route Handler**，只把 `/api/chat` 的 SSE 流原样管道到后端——rewrites 代理会把 SSE 整段缓冲（实测首字 = 全部生成完），其它接口仍走 `next.config.ts` rewrites。
- `src/components/chat/`：`markdown.tsx`（react-markdown + gfm + math + katex，`skipHtml`；围栏代码块交给 `code-block.tsx` = shiki `bundle/web` 动态 import + 语言条 + 复制，高亮前先原生显示）、`message-list.tsx`（含 status 转圈行）、`citations.tsx`（引用胶囊）、`composer.tsx`（Enter 发送，IME 组合中不触发）。`src/components/workspace/workspace-panel.tsx`：artifact 标签页 + `srcDoc` sandbox iframe（html 类）/ `MaterialView`（material 类）；监听 iframe `message` 的 `WIDGET_EVENT` 并回调 `store.reportWidgetEvent` 写 `/api/learner/events`。
- `src/components/mascot.tsx`：SVG 吉祥物「小灯」（`Mascot` / `AssistantAvatar`），不再用 emoji。`src/lib/theme.ts`：工作区模态的标签 / 图标 / 示例句 + 生成器名 → 模态对照。设计 token（中性色、暖光、四主题的主色 / 圆角 / 字号）**以 `globals.css` 为唯一事实来源**（原 `design/` 设计稿目录已删除），后端 `generators/base.py` 的 `THEME_COLORS` 是它的 hex 副本，两边要同步改；暖光只用 `glow-ring / glow-button` 等 utility，别手写阴影。
- 语音：`src/lib/speech.ts`（`Recorder` = MediaRecorder 录音；`useSpeech` zustand = 朗读状态，`speak()` 先 `POST /api/speech/tts` 拿流式 mp3 URL 交给 `<audio>`，`tts_fallback_seconds` 内没出声或出错就退回浏览器 `speechSynthesis`；`plainForSpeech` 与后端 `to_speech_text` 同一套 markdown 清洗）。`composer.tsx` 的麦克风只在 profile 含 `voice` 时出现：点一下录、再点一下 → `/api/speech/asr` → 识别文本直接 `send(text, {voice:true})`，store 在 `done` 时自动朗读该回答；`message-list.tsx` 的 `SpeakButton`“读给我听”。`src/app/api/speech/tts/[file]/route.ts` 是第二个透传 Route Handler（chunked mp3 经 rewrites 会被整段缓冲）。
- 等待态：`src/components/chat/status-card.tsx` + `src/lib/waiting.ts`（预计时长 = localStorage 最近 5 次中位数，否则后端 `expected_seconds`；进度封顶 90%；60 s 超时给重试）。store 里 `status` 是 `WaitingStatus` 对象，挂在 `messageId` 对应的助手消息下。
- shadcn 走 Base UI（`components.json` style `base-nova`）：Button 没有 `asChild`，用 `render={<Link/>}` + `nativeButton={false}`。字体用系统字体栈，不拉 Google Fonts。

## 后端代码地图

- `backend/app/config.py`：`ROOT/PACKS_DIR/DATA_DIR/ENV_FILE` 都从文件位置推算，不依赖 cwd；`get_settings()` 读 `config/settings.toml` + `config/.env`。
- `db/base.py`：`DATABASE_URL` 为空时退回 `data/wickmind.db`（SQLite）；`reset_for_tests()` 供测试切内存库。
- `packs/loader.py`：`Pack.topics_for(profile_id)` 按 `topic.profiles` 裁剪；`syllabus_outline()` 生成给模型看的清单；`prompt_snippet(name)` 读 `packs/<id>/prompts/<name>.md`。
- `agent/prompts.py`：模板引擎（`{{var}}` / `{{a.b}}` / `{{snippet:x}}` / `{{#if x}}`），模板在 `agent/templates/`，片段在 `templates/snippets/`。
- `agent/orchestrator.py`：`retrieval_query()` 追问（≤12 字或含指代词）检索时拼上最近 2 句用户话 + 上一轮引用标题。`respond(db, session, pack, user_text)` 是唯一入口，`user_text=None` 表示主动开场（用 `packs/<id>/prompts/kickoff.md`，不检索、不给工具）；开场时写入的 user 消息内容是 `KICKOFF_MARKER`，历史和接口输出都会过滤掉它。事件顺序：`citation*` → `delta*` → （`status` → `artifact` → `status""` → `delta*`）→ `done`；`error` 随时可能出现。工具调用走 Responses API：第一轮带 `tools`，有 `tool_call` 就跑生成器，再用 `previous_response_id` + `function_call_output` 让模型收尾。
- `agent/generators/`：`base.Generator`（`tool_spec()` + `run(args, ctx) -> Artifact`），注册表 `generators_for(profile)` 按 `profile.modalities` 过滤。animation 由模型直接写 HTML（提示词里用 `palette_brief(profile)` 约束配色）；codelab / quiz / storybook 是**固定 HTML 模板 + 模型只写 JSON 配置**（`templates/generators/*.html`，`__CONFIG__` 占位，`__THEME__` 由 `base.theme_css(profile)` 注入学段主色变量，模板里别再写死颜色）；material 产出 pptx/docx 文件。`base.THEME_COLORS` 的 hex 必须与 `frontend/src/app/globals.css` 的主题变量一致。运行器通过 `postMessage` 发 `WIDGET_EVENT`，前端 `workspace-panel.tsx` 转成学习事件。
- `rag/`：`chunker`（md 按 `## <profile>` / `###` 切块）、`index`（numpy 余弦 + 词法加权重排）、`retriever.retrieve(pack_id, query, profile_id)`；索引在 `data/index/<pack>/`，`cd backend; python -m scripts.ingest [--force] [--query 问题 --profile p2]`。
- `learner/service.py`：`record_event` 更新 `mastery`（指数平滑），`summary()` 生成给模型的学习记录摘要（每轮注入系统提示）。**掌握度按 (pack, profile, topic) 隔离**：`all_mastery / reset / recent_events / summary` 都带 `profile_id`；接口 `GET|DELETE /api/learner/mastery?profile_id=`；`db/base._migrate()` 启动时给老表补 `profile_id` 列。
- `speech/`：`asr.py` = 本地 funasr `iic/SenseVoiceSmall`（+fsmn-vad，`asr_device=auto` 有 CUDA 用 GPU；`preload()` 启动时后台加载，模型缓存在 `~/.cache/modelscope`；浏览器录音用 ffmpeg 转 16k wav；实测 10 s 音频 0.6 s）；`tts.py` = gpt-4o-mini-tts **分段并行 + 流式**（本机网络首字节 6～19 s、约 1× 实时生成，所以按句切 ≤`tts_chunk_chars` 段、3 路并行，`GET /api/speech/tts/{job}.mp3` chunked 边合成边发，完成后落 `data/media/tts/<sha1>.mp3` 按文本缓存）；配置在 `settings.toml [speech]`，`tts_engine=browser` 可整体改用浏览器朗读。
- 生成器产出的文件（绘本图/音频、pptx/docx）在 `data/media/<artifact-id>/`，`main.py` 挂载为 `/api/media`。
- `api/routes.py`：`POST /api/chat` 返回 SSE（`data: {json}` + 空行），异常在流里以 `error` 事件发出；`DELETE /api/learner/mastery` 清空学习记录。
- 等待态：`status` 事件带 `modality / expected_seconds（config [expected_seconds]）/ stages`；生成器在后台任务里跑，`ctx.report(stage, index, detail)` 经队列转成带 `stage / index / detail` 的 status 事件（绘本已接：写故事 → 画插图 k/n → 配音 → 装订）；失败发 `status {text:"", failed:true}`。
- **没有 API 额度 / 离线时**用 `python tools/mock_server.py [--fast]` 代替后端（真实 app + 假模型 + SQLite），关键词"动画 / 考 / 编程 / 故事 / PPT"触发对应生成器。
- `tools/dev-up.ps1 -Mock [-Fast]` 起 mock 后端 + 前端；mock 里语音是假的（ASR 固定返回一句话、TTS 用 ffmpeg 合成提示音，缓存在 `media/tts-mock`）。
- 测试用 `fake_llm` fixture（`tests/conftest.py`）替换 `orchestrator.llm.stream_text`，并记录模型收到的 `instructions`/`input`，可以断言提示词内容。
