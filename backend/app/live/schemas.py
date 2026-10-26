"""课堂接口的请求体与输出形状（前端 src/lib/api-live.ts 照抄这里的字段名）。

时间一律 ISO 8601 UTC 带 "Z"（如 "2026-10-29T02:03:04.123456Z"）；server_time 是服务端此刻，前端用它校正倒计时的时钟差。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

QuestionKind = Literal["choice", "truefalse", "fill"]


# ---------------------------------------------------------------- 请求体
class LiveCreate(BaseModel):
    class_id: str
    title: str | None = None


class QuestionCreate(BaseModel):
    kind: QuestionKind = "choice"
    stem: str
    options: list[str] | None = None        # choice 必填（2～6 个，不带 "A." 前缀；带了会去掉）
    answer: str                              # choice："A"～"F"（也接受选项序号 "0" 或选项原文）；truefalse："对" / "错"；fill：标准答案，多个用 | 分隔
    explanation: str | None = None
    source: Literal["teacher", "ai"] | None = None   # 缺省 teacher
    book_page: int | None = None


class QuestionPatch(BaseModel):
    """只能改 draft 状态的题；只改出现的字段。"""

    kind: QuestionKind | None = None
    stem: str | None = None
    options: list[str] | None = None
    answer: str | None = None
    explanation: str | None = None
    book_page: int | None = None


class QuestionGenerate(BaseModel):
    prompt: str | None = None                # 老师的一句话，如"出一道关于结点的度的选择题"
    context: str | None = None               # 课件页文本 / 当前节要点
    topic_id: str | None = None              # 可选：本节知识点（把节标题与要点拼进上下文）


class DemoCreate(BaseModel):
    """课堂快速演示：绕过编排器直接调 create_stage_demo（clean_args → 规则 → 模型兜底）。"""

    request: str = Field(..., min_length=1, max_length=500)   # 老师的原话，如"画一棵 8 个结点的树，把根、叶子、度和层次标出来"
    tree: str | None = None                  # 可选：扩展先序串 / 括号表示；不合法的丢掉（同 clean_args）
    order: str | None = None                 # 可选：pre / in / post / level；别的值丢掉
    session_id: str | None = None            # 老师课堂右栏正在用的会话；没有就新建一个普通会话


class QuestionOpen(BaseModel):
    seconds: int = Field(60, ge=10, le=600)  # 前端给 30 / 60 / 90 / 120


class QuizOpen(BaseModel):
    """课前小测：一组 draft 一次发出（同组 opened_at / closes_at 相同）。"""

    question_ids: list[str] = Field(..., min_length=2, max_length=8)   # 本课堂的 draft；组内题号按这里的顺序
    seconds: int = Field(300, ge=30, le=900)


class AnswerIn(BaseModel):
    answer: str


class TopicOpenPatch(BaseModel):
    open: bool


# ---------------------------------------------------------------- 输出
class QuestionOut(BaseModel):
    """老师看到的题（带答案）。status 是"有效状态"：open 但 closes_at 已过的按 closed 输出。"""

    id: str
    live_id: str
    ord: int
    kind: QuestionKind
    stem: str
    options: list[str] | None = None
    answer: str
    explanation: str = ""
    source: str = "teacher"
    status: Literal["draft", "open", "closed"]
    opened_at: str | None = None
    closes_at: str | None = None
    created_at: str | None = None
    book_page: int | None = None
    answered: int = 0                        # 已作答人数
    analysis: str | None = None              # closed 后小灯的一句分析（第一次老师 results 时生成）
    batch: str | None = None                 # 课前小测的组 id（单题发出 / draft 为 null）


class LiveOut(BaseModel):
    id: str
    class_id: str
    class_name: str = ""
    title: str
    status: Literal["open", "closed"]
    online: int = 0                          # 最近 60 s 内拉过 /api/live/current 的学生数
    question: QuestionOut | None = None      # 当前 open 的题；没有就是最后一道 closed 的题；都没有为 null
    questions: list[QuestionOut] = []        # 全部题（按 ord），含 draft
    batch: str | None = None                 # question 属于课前小测时 = 它的组 id（进行中或最近一组）；否则 null
    created_at: str | None = None
    closed_at: str | None = None
    server_time: str


class ResultsOut(BaseModel):
    question_id: str
    kind: QuestionKind
    stem: str
    options: list[str] | None = None
    status: Literal["open", "closed"]
    total_online: int
    answered: int
    # choice：{"A": 12, "B": 41, …}（每个选项都有键）；truefalse：{"对": n, "错": n}；fill：出现最多的前 8 个答案 → 人数
    counts: dict[str, int]
    correct_rate: float | None = None        # 0～1，没人作答为 null
    answer: str
    explanation: str = ""
    analysis: str | None = None              # 只在 closed 后有；生成中 / 失败时为 null
    my_answer: str | None = None             # 学生自己的答案（老师为 null）
    my_correct: bool | None = None


class CurrentLive(BaseModel):
    id: str
    title: str


class CurrentQuestion(BaseModel):
    """学生看到的正在作答的题（不带答案）。"""

    id: str
    kind: QuestionKind
    stem: str
    options: list[str] | None = None
    closes_at: str | None = None
    my_answer: str | None = None


class CurrentQuizQuestion(BaseModel):
    id: str
    index: int                               # 组内题号，1 起
    kind: QuestionKind
    stem: str
    options: list[str] | None = None
    my_answer: str | None = None
    # 下面三项只在小测收卷后（status = closed）给
    answer: str | None = None
    explanation: str | None = None
    my_correct: bool | None = None


class CurrentQuiz(BaseModel):
    batch: str
    status: Literal["open", "closed"]
    closes_at: str | None = None
    questions: list[CurrentQuizQuestion]


class CurrentOut(BaseModel):
    """最近发出的是单题：question（作答中）/ results（已收卷），quiz = null（行为与小测上线前一致）。
    最近发出的是课前小测：quiz 有值，question / results 为 null。"""

    live: CurrentLive | None = None
    question: CurrentQuestion | None = None
    results: ResultsOut | None = None        # 最后一道发过的题已 closed 时它的结果
    quiz: CurrentQuiz | None = None          # 课前小测（进行中，或收卷后到下一题 / 下一组发出前）
    server_time: str


class QuizQuestionResult(BaseModel):
    id: str
    index: int                               # 组内题号，1 起
    kind: QuestionKind
    stem: str
    options: list[str] | None = None
    answer: str
    explanation: str = ""
    answered: int
    correct: int
    correct_rate: float | None = None        # 0～1，没人作答为 null
    counts: dict[str, int]                   # 与单题 ResultsOut.counts 同形


class QuizResultsOut(BaseModel):
    batch: str
    status: Literal["open", "closed"]
    opened_at: str | None = None
    closes_at: str | None = None
    online: int
    students_answered: int                   # 至少答了一题的人数
    students_finished: int                   # 全部答完的人数
    questions: list[QuizQuestionResult]
    summary: str | None = None               # 只在 closed 后给；?summary=rule 只给规则句、不调模型
    summary_source: Literal["model", "rule"] | None = None
    server_time: str


class OverviewItem(BaseModel):
    id: str
    ord: int
    batch: str | None = None
    index_in_batch: int | None = None        # 小测里的组内题号（单题为 null）
    kind: QuestionKind
    stem: str
    answered: int
    correct: int
    correct_rate: float | None = None


class OverviewOut(BaseModel):
    live_id: str
    title: str
    items: list[OverviewItem]                # 本课所有已 closed 的题，按发出顺序
    students_seen: int                       # 本课作答过任意一题的学生数
    summary: str | None = None               # ?summary=1 模型句（按题目 + 正确率指纹缓存）/ rule 规则句 / 0 不给
    summary_source: Literal["model", "rule"] | None = None
    server_time: str


class DemoOut(BaseModel):
    artifact: dict                           # public_artifact（与 SSE artifact 事件同形）
    session_id: str
    message_id: str                          # 写进会话的那条 assistant 消息
    path: Literal["rule", "model"]           # rule = 规则命中的确定性剧本（不调模型）；model = 小灯现写的剧本
    seconds: float                           # 服务端生成耗时


class TopicOpenOut(BaseModel):
    topic_id: str
    open: bool
    number: str = ""
    title: str = ""
    chapter_id: str = ""
