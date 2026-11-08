"""按路线上课：课程包步骤与节号、上课会话、本节进度、小结、地图 / 首页三卡、lesson_hint。

全部基于测试小课程包 mini-ds（tests/packs/mini-ds）：单 profile undergrad，五步
预习讲解 → 算法演示 → 练习 → 编程 → 小结；第 5 章 tree-basics(5.1) / traversal-recursive(5.5)，
第 7 章 binary-search(7.3，不写 steps = 全部五步、无 demos) / red-black-tree(7.7，选学)。
上课流程用 binary-search：它五步全有、没有默认演示配置，后续"演示直出"改动不影响这里的流程。
"""

import json

import pytest

from app.agent.generators.algo_demo import AlgoDemoGenerator
from app.agent.generators.animation import AnimationGenerator
from app.agent.generators.base import Artifact
from app.agent.generators.codelab import CodelabGenerator
from app.agent.generators.quiz import QuizGenerator, render_html
from app.agent.generators.stage_demo import StageDemoGenerator
from app.db import base as dbbase
from app.db.models import SUMMARY_MARKER, LearnerEvent, Message
from app.packs.loader import get_active_pack

PID = "undergrad"
LESSON_TOPIC = "binary-search"


def _events(resp):
    return [json.loads(line[len("data: ") :]) for line in resp.text.splitlines() if line.startswith("data: ")]


QUIZ_CFG = {
    "title": "折半查找",
    "intro": "来试试",
    "items": [
        {"type": "choice", "question": "折半查找要求线性表采用哪种存储？", "options": ["有序的顺序表", "任意单链表"], "answer": 0, "explanation": "要能随机存取且有序。"},
        {"type": "truefalse", "statement": "折半查找可以直接用在单链表上。", "answer": False, "explanation": "单链表不能随机存取中间元素。"},
    ],
}


@pytest.fixture
def lesson_llm(monkeypatch):
    """脚本化的假模型：给了工具就调用第一个工具（topic_id 故意填错，验证上课时被纠正为本节）；收尾轮说一句话。"""
    calls: list[dict] = []

    async def _fake(**kw):
        calls.append(kw)
        if kw.get("previous_response_id"):
            yield {"type": "delta", "text": "看完跟我说一声。"}
            yield {"type": "done", "text": "看完跟我说一声。", "usage": {"input": 1, "output": 1}, "response_id": "r2"}
            return
        tools = kw.get("tools") or []
        yield {"type": "delta", "text": "我们开始吧。"}
        if tools:
            args = {"topic_id": "tree-basics", "title": "x", "focus": "x", "concept_overview": "x", "key_points": ["a"], "design_idea": "y"}
            yield {"type": "tool_call", "call_id": "c1", "name": tools[0]["name"], "arguments": json.dumps(args)}
        yield {"type": "done", "text": "我们开始吧。", "usage": {"input": 1, "output": 1}, "response_id": "r1"}

    async def fake_run(self, args, ctx):
        cfg = {**QUIZ_CFG, "topicId": args.get("topic_id")}
        html = render_html(cfg) if self.modality == "game" else "<!DOCTYPE html><html><body>ok</body></html>"
        return Artifact(kind="html", title=f"{self.modality}:{args.get('topic_id')}", html=html,
                        meta={"generator": self.name, "topic_id": args.get("topic_id")})

    for cls in (StageDemoGenerator, AlgoDemoGenerator, AnimationGenerator, QuizGenerator, CodelabGenerator):
        monkeypatch.setattr(cls, "run", fake_run)
    monkeypatch.setattr("app.agent.orchestrator.llm.stream_text", _fake)
    return calls


@pytest.fixture
def rag_calls(monkeypatch):
    """记录检索参数；默认不返回结果，用例可以往 hits 里塞。"""
    rec = {"calls": [], "hits": []}

    async def fake_retrieve(pack_id, query, **kw):
        rec["calls"].append({"query": query, **kw})
        return list(rec["hits"])

    monkeypatch.setattr("app.agent.orchestrator.retriever.retrieve", fake_retrieve)
    return rec


def _hit(topic_id, title, profile=None):
    from app.rag.chunker import Chunk
    from app.rag.index import Hit

    return Hit(Chunk(id="x", source=f"{topic_id}.md", topic_id=topic_id, title=title, heading="要点", text="资料正文", profile=profile), 0.8)


# ---------------------------------------------------------------- 课程包
def test_lesson_steps_and_numbers(client):
    pack = get_active_pack()
    prof = pack.profile(PID)
    assert [s.kind for s in prof.lesson_steps] == ["explain", "animation", "game", "codelab", "summary"]
    assert [s.label for s in prof.lesson_steps] == ["预习讲解", "算法演示", "练习", "编程", "小结"]

    nums = pack.topic_numbers(PID)
    assert nums["tree-basics"] == (5, "5.1") and nums["traversal-recursive"] == (5, "5.5") and nums["binary-search"] == (7, "7.3")
    assert pack.next_topic_for(PID, "tree-basics").id == "traversal-recursive"
    assert pack.next_topic_for(PID, "traversal-recursive").id == "binary-search"
    assert pack.next_topic_for(PID, "binary-search") is None  # 后面只剩选学节
    assert pack.chapter_of("binary-search")[0] == 2
    assert pack.topic_ref(PID, "binary-search") == {
        "id": "binary-search", "title": "折半查找与判定树", "number": "7.3", "optional": False,
        "chapter_index": 2, "chapter_number": 7, "chapter_title": "查找",
    }

    out = client.get("/api/pack").json()
    p = next(p for p in out["profiles"] if p["id"] == PID)
    assert [s["id"] for s in p["lesson_steps"]] == ["preview", "demo", "quiz", "code", "summary"]
    syl = client.get(f"/api/pack/syllabus/{PID}").json()
    assert syl[0]["index"] == 1 and [t["number"] for t in syl[0]["topics"]] == ["5.1", "5.5"]
    tr = next(t for ch in syl for t in ch["topics"] if t["id"] == "traversal-recursive")
    assert tr["prerequisites"] == ["tree-basics"]


def test_profile_default_steps_and_validation():
    from app.packs.loader import Profile

    p = Profile(id="x", name="x", modalities=["chat", "game"])
    assert [s.kind for s in p.lesson_steps] == ["explain", "game", "summary"]
    with pytest.raises(ValueError):
        Profile(id="y", name="y", modalities=["chat"], lesson_steps=[{"id": "a", "label": "a", "kind": "animation"}])


# ---------------------------------------------------------------- 会话
def test_lesson_session_idempotent(client, fake_llm):
    a = client.post("/api/sessions", json={"profile_id": PID, "topic_id": "traversal-recursive"}).json()
    b = client.post("/api/sessions", json={"profile_id": PID, "topic_id": "traversal-recursive"}).json()
    assert a["id"] == b["id"]
    assert a["topic_id"] == "traversal-recursive" and a["title"] == "遍历二叉树：先序、中序、后序（递归）"
    assert a["topic"]["number"] == "5.5" and a["topic"]["chapter_title"] == "树和二叉树"
    # 不存在的知识点 / profile
    assert client.post("/api/sessions", json={"profile_id": PID, "topic_id": "nope"}).status_code == 400
    assert client.post("/api/sessions", json={"profile_id": "nope", "topic_id": "traversal-recursive"}).status_code == 400
    # 自由提问照旧每次新建
    f1 = client.post("/api/sessions", json={"profile_id": PID}).json()
    f2 = client.post("/api/sessions", json={"profile_id": PID}).json()
    assert f1["id"] != f2["id"] and f1["topic_id"] is None and f1["topic"] is None

    # 上课会话开过场就进列表（自由提问仍要有真实用户消息）
    assert client.get("/api/sessions").json()["items"] == []
    client.post("/api/chat", json={"session_id": a["id"], "text": None})
    client.post("/api/chat", json={"session_id": f1["id"], "text": None})
    items = client.get("/api/sessions").json()["items"]
    assert [it["id"] for it in items] == [a["id"]] and items[0]["topic"]["number"] == "5.5"

    detail = client.get(f"/api/sessions/{a['id']}").json()
    assert detail["lesson"]["topic"]["id"] == "traversal-recursive"
    assert client.get(f"/api/sessions/{f1['id']}").json()["lesson"] is None
    # 改名后仍带 topic
    assert client.patch(f"/api/sessions/{a['id']}", json={"title": "新名字"}).json()["topic"]["id"] == "traversal-recursive"


# ---------------------------------------------------------------- 上课流程
def test_lesson_flow(client, lesson_llm, rag_calls):
    s = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()
    sid = s["id"]

    # 1. 开场：预习讲解（不给工具），用 lesson_kickoff；检索限定本节、不设分数下限
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": None}))
    assert [e["type"] for e in evs][-2:] == ["lesson", "done"]
    call = lesson_llm[-1]
    assert call["tools"] is None
    assert "【上课】" in call["instructions"] and "当前步骤：预习讲解（explain）" in call["instructions"]
    assert LESSON_TOPIC in call["instructions"] and "当前步骤之后：算法演示" in call["instructions"]
    assert "以教材为准" in call["instructions"]  # 课程包 prompts/course.md
    kick = call["input"][-1]["content"]
    assert "直接开始第一步" in kick and "预习讲解 → 算法演示 → 练习 → 编程 → 小结" in kick
    assert rag_calls["calls"][-1]["topic_id"] == LESSON_TOPIC and rag_calls["calls"][-1]["min_score"] == 0.0
    lesson = evs[-2]
    assert [x["state"] for x in lesson["steps"]] == ["done", "current", "todo", "todo", "todo"]
    assert lesson["current"]["kind"] == "animation" and lesson["next_topic"] is None  # 后面只剩选学节
    assert lesson["next_unlocked"] is False and lesson["summary"] is None
    assert [t["number"] for t in lesson["chapter_topics"]] == ["7.3", "7.7"] and lesson["chapter_topics"][0]["current"]

    # 2. "继续" → 只给演示类工具（本节没配 demos，由模型选：算法演示优先，兜底动画）；产物记在本节知识点上（模型填错的 topic_id 被纠正）
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": "继续"}))
    first = lesson_llm[-2]
    assert [t["name"] for t in first["tools"]] == ["create_stage_demo", "create_algo_demo", "create_animation"]
    # 学生的话先在本节资料里找，找不到再全库找
    assert rag_calls["calls"][-2]["topic_id"] == LESSON_TOPIC and "topic_id" not in rag_calls["calls"][-1]
    art = next(e for e in evs if e["type"] == "artifact")["artifact"]
    assert art["meta"]["modality"] == "animation" and art["meta"]["topic_id"] == LESSON_TOPIC
    # 收尾轮的工具结果里提示引出下一步
    assert "引出下一步「练习」" in lesson_llm[-1]["input"][0]["output"]
    lesson = [e for e in evs if e["type"] == "lesson"][-1]
    assert [x["state"] for x in lesson["steps"]] == ["done", "done", "current", "todo", "todo"]

    # 3. "继续" → 只给练习工具；出了题但还没做，game 仍是 current
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": "继续"}))
    assert [t["name"] for t in lesson_llm[-2]["tools"]] == ["create_quiz"]
    quiz = next(e for e in evs if e["type"] == "artifact")["artifact"]
    assert "引出下一步「编程」" in lesson_llm[-1]["input"][0]["output"]
    assert [e for e in evs if e["type"] == "lesson"][-1]["current"]["kind"] == "game"

    # 4. 练习结算：上课练习 α=0.8，5/6 → 0.667 掌握；返回 lesson 且 current = 编程
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": LESSON_TOPIC,
        "payload": {"correct": 5, "total": 6, "artifact_id": quiz["id"],
                    "items": [{"i": 0, "type": "choice", "correct": True}, {"i": 1, "type": "truefalse", "correct": False, "mistakes": 1}]},
    }).json()
    assert r["mastery"]["before"] == 0 and abs(r["mastery"]["after"] - 0.6667) < 1e-3
    assert r["mastery"]["topic_id"] == LESSON_TOPIC and r["mastery"]["attempts"] == 1
    assert r["lesson"]["current"]["kind"] == "codelab" and r["lesson"]["next_unlocked"] is True

    # 5. "继续" → 只给编程工具；出了题还没提交，编程仍是 current；提交（code_result）后 current = 小结
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": "继续"}))
    assert [t["name"] for t in lesson_llm[-2]["tools"]] == ["create_codelab"]
    code = next(e for e in evs if e["type"] == "artifact")["artifact"]
    assert code["meta"]["modality"] == "codelab" and code["meta"]["topic_id"] == LESSON_TOPIC
    assert "做完之后结果会自动记下来" in lesson_llm[-1]["input"][0]["output"]
    assert [e for e in evs if e["type"] == "lesson"][-1]["current"]["kind"] == "codelab"
    r = _code_done(client, sid)
    assert r["lesson"]["current"]["kind"] == "summary"

    # 6. 小结：不给工具；小结请求里有成绩和错题（从练习产物里取题干与答案）
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": None, "intent": "summary"}))
    call = lesson_llm[-1]
    assert call["tools"] is None and "这一轮是本节的「小结」" in call["instructions"]
    req = call["input"][-1]["content"]
    assert "【小结】" in req and "答对 5 / 6" in req and "从 0% 变成了 67%" in req
    assert "本节编程题：通过 2 / 3 个测试用例" in req
    assert "折半查找可以直接用在单链表上" in req and "正确答案：错" in req
    assert "课程路线已经走到最后一节了" in req  # 后面没有必修节
    # 答对的题也列出来（表扬要落在真答对的题上），且不带答案 / 解析
    right = req[req.index("答对的题：") : req.index("答错的题")]
    assert "- 第 1 题（选择题）" in right and "正确答案" not in right and "第 2 题" not in right
    types = [e["type"] for e in evs]
    assert types[-2:] == ["lesson", "done"] and "citation" not in types
    lesson = evs[-2]
    assert lesson["current"] is None and all(x["state"] == "done" for x in lesson["steps"])
    assert lesson["summary"] == {"before": 0.0, "after": 0.6667, "mastered": True, "correct": 5, "total": 6}
    assert lesson["next_unlocked"] is True

    with dbbase.get_session_factory()() as db:
        kinds = [e.kind for e in db.query(LearnerEvent).filter(LearnerEvent.session_id == sid).all()]
        assert kinds.count("lesson_summary") == 1
        assert db.query(Message).filter(Message.session_id == sid, Message.content == SUMMARY_MARKER).count() == 1
    detail = client.get(f"/api/sessions/{sid}").json()
    assert all(m["content"] != SUMMARY_MARKER for m in detail["messages"])
    assert detail["lesson"]["summary"]["mastered"] is True
    # 历史里不带小结标记
    assert all(m.get("content") != SUMMARY_MARKER for m in call["input"])

    # 7. 全部完成后继续聊：所有工具都给，不再强制推进
    client.post("/api/chat", json={"session_id": sid, "text": "判定树的深度怎么算？"})
    assert len(lesson_llm[-2]["tools"] or lesson_llm[-1]["tools"] or []) >= 3


def test_summary_intent_only_for_lesson(client, fake_llm):
    f = client.post("/api/sessions", json={"profile_id": PID}).json()
    assert client.post("/api/chat", json={"session_id": f["id"], "text": None, "intent": "summary"}).status_code == 400
    assert client.post("/api/chat", json={"session_id": f["id"], "text": "hi", "intent": "bogus"}).status_code == 422


def test_free_chat_has_no_lesson_event(client, fake_llm):
    f = client.post("/api/sessions", json={"profile_id": PID}).json()
    evs = _events(client.post("/api/chat", json={"session_id": f["id"], "text": "什么是折半查找？"}))
    assert "lesson" not in [e["type"] for e in evs]


# ---------------------------------------------------------------- lesson_hint
def test_lesson_hint_only_in_free_chat(client, fake_llm, rag_calls):
    rag_calls["hits"] = [_hit(LESSON_TOPIC, "折半查找与判定树")]
    f = client.post("/api/sessions", json={"profile_id": PID}).json()
    evs = _events(client.post("/api/chat", json={"session_id": f["id"], "text": "折半查找怎么做？"}))
    types = [e["type"] for e in evs]
    assert types[:2] == ["citation", "lesson_hint"] and types[2] == "delta"
    hint = evs[1]
    assert hint["topic"]["number"] == "7.3" and hint["steps_count"] == 5
    assert hint["session_id"] is None and hint["mastery"] == 0.0

    # 已有这一节的上课会话 → 带上它的 id
    lesson = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()
    evs = _events(client.post("/api/chat", json={"session_id": f["id"], "text": "折半查找的判定树是什么？"}))
    assert next(e for e in evs if e["type"] == "lesson_hint")["session_id"] == lesson["id"]

    # 上课会话里不发
    evs = _events(client.post("/api/chat", json={"session_id": lesson["id"], "text": "折半查找怎么做？"}))
    assert "lesson_hint" not in [e["type"] for e in evs] and "citation" in [e["type"] for e in evs]

    # 命中的知识点不在课程包里 → 不发
    rag_calls["hits"] = [_hit("nope-topic", "别的课")]
    evs = _events(client.post("/api/chat", json={"session_id": f["id"], "text": "这是别的课的内容吗？"}))
    assert "lesson_hint" not in [e["type"] for e in evs]


# ---------------------------------------------------------------- 地图与首页
def _event(client, sid, topic, correct, total):
    return client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": topic, "payload": {"correct": correct, "total": total},
    }).json()


def test_map_states_and_overview(client):
    # 空记录：没有继续 / 复习，下一节是第一节；不锁节：没掌握前置的节也是 ready，只给"建议先学"的节号
    o0 = client.get("/api/learner/overview", params={"profile_id": PID}).json()
    assert o0["mastered"] == 0 and o0["total"] == 4
    assert o0["cards"]["continue"] is None and o0["cards"]["review"] is None
    assert o0["cards"]["next"]["topic"]["number"] == "5.1"
    m0 = client.get("/api/learner/map", params={"profile_id": PID}).json()
    st0 = {t["id"]: (t["status"], t["prereq_hint"]) for ch in m0["chapters"] for t in ch["topics"]}
    assert st0 == {"tree-basics": ("next", None), "traversal-recursive": ("ready", "5.1"),
                   "binary-search": ("ready", None), "red-black-tree": ("ready", "7.3")}
    assert "blocked" not in {t["status"] for ch in m0["chapters"] for t in ch["topics"]}
    # 章带显示章号与教材页码，节带选学标记
    assert [(ch["number"], ch["book_pages"]) for ch in m0["chapters"]] == [(5, [137, 183]), (7, [230, 288])]
    assert {t["id"]: t["optional"] for ch in m0["chapters"] for t in ch["topics"]} == {
        "tree-basics": False, "traversal-recursive": False, "binary-search": False, "red-black-tree": True}

    free = client.post("/api/sessions", json={"profile_id": PID}).json()["id"]
    # tree-basics：两次全对 → 0.75 已掌握；red-black-tree：3/5 → 0.3 学习中且薄弱
    _event(client, free, "tree-basics", 1, 1)
    _event(client, free, "tree-basics", 1, 1)
    _event(client, free, "red-black-tree", 3, 5)
    # 在上 binary-search（未掌握）；之后又开了已掌握的 tree-basics（更新，但不算"当前"）
    cur = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()["id"]
    client.post("/api/sessions", json={"profile_id": PID, "topic_id": "tree-basics"})

    m = client.get("/api/learner/map", params={"profile_id": PID}).json()
    assert m["profile_id"] == PID and m["course_title"] == "数据结构（测试）"
    topics = {t["id"]: t for ch in m["chapters"] for t in ch["topics"]}
    assert m["totals"]["topics"] == len(topics) == len(get_active_pack().topics_for(PID)) == 4
    assert m["totals"]["chapters"] == len(m["chapters"]) == 2
    st = {tid: t["status"] for tid, t in topics.items()}
    assert st["tree-basics"] == "mastered"
    assert st[LESSON_TOPIC] == "current" and topics[LESSON_TOPIC]["session_id"] == cur
    assert st["traversal-recursive"] == "next"
    assert st["red-black-tree"] == "learning" and topics["red-black-tree"]["attempts"] == 1
    assert m["totals"]["mastered"] == 1 and m["totals"]["learning"] == 2
    ch1 = m["chapters"][0]
    assert ch1["index"] == 1 and ch1["progress"] == 0.5 and [t["number"] for t in ch1["topics"]] == ["5.1", "5.5"]
    assert [s["kind"] for s in m["suggestions"]] == ["continue", "next", "review"]
    assert m["suggestions"][0]["session_id"] == cur and m["suggestions"][2]["topic"]["id"] == "red-black-tree"
    assert m["recent"][0]["topic"]["id"] == "red-black-tree" and m["recent"][0]["label"] == "练习"
    assert m["recent"][0]["detail"] == "答对 3 / 5 · 掌握度 +30%"
    assert len(m["recent"]) == 3

    o = client.get("/api/learner/overview", params={"profile_id": PID}).json()
    assert o["mastered"] == 1 and o["total"] == len(topics)
    assert o["cards"]["continue"]["topic"]["id"] == LESSON_TOPIC and o["cards"]["continue"]["session_id"] == cur
    assert o["cards"]["continue"]["detail"] == "接下来：预习讲解 · 第 1 / 5 步"
    assert o["cards"]["next"]["topic"]["id"] == "traversal-recursive" and o["cards"]["next"]["session_id"] is None
    assert o["cards"]["review"]["topic"]["id"] == "red-black-tree" and abs(o["cards"]["review"]["mastery"] - 0.3) < 1e-6

    assert client.get("/api/learner/map", params={"profile_id": "nope"}).status_code == 404


def test_event_defaults_to_lesson_topic(client):
    """上课会话里没带 topic_id 的事件记到本节；自由会话的练习仍用默认 α=0.5。"""
    s = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()
    r = client.post("/api/learner/events", json={"session_id": s["id"], "kind": "quiz_result", "payload": {"correct": 1, "total": 1}}).json()
    assert r["mastery"]["topic_id"] == LESSON_TOPIC and abs(r["mastery"]["after"] - 0.8) < 1e-6
    f = client.post("/api/sessions", json={"profile_id": PID}).json()
    r2 = _event(client, f["id"], "tree-basics", 1, 1)
    assert abs(r2["mastery"]["after"] - 0.5) < 1e-6 and r2["lesson"] is None


def test_migrate_adds_topic_id(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    eng = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE chat_sessions (id VARCHAR(32) PRIMARY KEY, pack_id VARCHAR(64), profile_id VARCHAR(64), title VARCHAR(200), created_at DATETIME, updated_at DATETIME)"))
    dbbase._migrate(eng)
    dbbase._migrate(eng)  # 幂等
    cols = {c["name"] for c in inspect(eng).get_columns("chat_sessions")}
    assert {"topic_id", "user_id"} <= cols


# ---------------------------------------------------------------- 审查修复（2026-09-24）
def _code_done(client, sid, passed=2, total=3):
    """编程步骤完成 = 有本节的 code_result 事件（/api/code/submit 会记；这里直接写事件，不用编译器）。
    默认 2/3：观测 0.667 与练习 5/6 后的掌握度相同，掌握度不变，后面的断言数字不受影响。"""
    return client.post("/api/learner/events", json={
        "session_id": sid, "kind": "code_result", "topic_id": LESSON_TOPIC,
        "payload": {"lab_id": "inorder-complete", "passed": passed, "total": total},
    }).json()


def _to_summary_step(client, correct=5, total=6):
    """上课会话走到"当前步骤 = 小结"：开场预习讲解 → 继续（演示）→ 练习结算 → 继续（编程）→ 提交编程。返回会话 id。"""
    sid = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()["id"]
    client.post("/api/chat", json={"session_id": sid, "text": None})
    client.post("/api/chat", json={"session_id": sid, "text": "继续"})
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": LESSON_TOPIC, "payload": {"correct": correct, "total": total},
    }).json()
    assert r["lesson"]["current"]["kind"] == "codelab"
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": "继续"}))
    assert [e for e in evs if e["type"] == "lesson"][-1]["current"]["kind"] == "codelab"
    assert _code_done(client, sid)["lesson"]["current"]["kind"] == "summary"
    return sid


def _summary_counts(sid):
    """(lesson_summary 事件数, 小结标记消息数, 消息总数)"""
    with dbbase.get_session_factory()() as db:
        n_ev = db.query(LearnerEvent).filter(LearnerEvent.session_id == sid, LearnerEvent.kind == "lesson_summary").count()
        n_marker = db.query(Message).filter(Message.session_id == sid, Message.content == SUMMARY_MARKER).count()
        n_msgs = db.query(Message).filter(Message.session_id == sid).count()
    return n_ev, n_marker, n_msgs


def test_summary_refused_before_practice(client, lesson_llm, rag_calls):
    """还没做练习就发 intent=summary：不写标记、不调模型、不落库，只回 lesson + done。"""
    sid = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()["id"]
    client.post("/api/chat", json={"session_id": sid, "text": None})
    n_calls, before = len(lesson_llm), _summary_counts(sid)
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": None, "intent": "summary"}))
    assert [e["type"] for e in evs] == ["lesson", "done"]
    assert evs[-1]["message_id"] is None
    assert evs[0]["current"]["kind"] == "animation" and evs[0]["summary"] is None
    assert len(lesson_llm) == n_calls  # 没调模型
    assert before[:2] == (0, 0) and _summary_counts(sid) == before


def test_summary_is_idempotent(client, lesson_llm, rag_calls):
    """小结只做一次：第二次 intent=summary 不再调模型、不再记 lesson_summary、不再写标记。"""
    sid = _to_summary_step(client)
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": None, "intent": "summary"}))
    assert evs[-1]["message_id"] is not None and evs[-2]["summary"]["mastered"] is True
    first = _summary_counts(sid)
    assert first[:2] == (1, 1)
    n_calls = len(lesson_llm)
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": None, "intent": "summary"}))
    assert [e["type"] for e in evs] == ["lesson", "done"] and evs[-1]["message_id"] is None
    assert evs[0]["summary"]["after"] == pytest.approx(0.6667, abs=1e-3)
    assert len(lesson_llm) == n_calls and _summary_counts(sid) == first


def test_practice_again_after_summary_clears_summary(client, lesson_llm, rag_calls):
    """小结后又做了本节练习：LessonState.summary 置 None；步骤仍都算完成，不会再触发一次小结。"""
    sid = _to_summary_step(client)
    client.post("/api/chat", json={"session_id": sid, "text": None, "intent": "summary"})
    assert client.get(f"/api/sessions/{sid}").json()["lesson"]["summary"] is not None
    # 别的知识点的练习不算"本节又练了"
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": "tree-basics", "payload": {"correct": 2, "total": 2},
    }).json()
    assert r["lesson"]["summary"] is not None
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": LESSON_TOPIC, "payload": {"correct": 6, "total": 6},
    }).json()
    assert r["lesson"]["summary"] is None and r["lesson"]["current"] is None
    assert client.get(f"/api/sessions/{sid}").json()["lesson"]["summary"] is None
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": None, "intent": "summary"}))
    assert [e["type"] for e in evs] == ["lesson", "done"] and _summary_counts(sid)[:2] == (1, 1)


def test_other_topic_events_do_not_advance_lesson(client, lesson_llm, rag_calls):
    """上课会话里别的知识点的练习只记掌握度，不把本节"练习"标成完成，也不进小结卡 / 错题。"""
    sid = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()["id"]
    client.post("/api/chat", json={"session_id": sid, "text": None})
    client.post("/api/chat", json={"session_id": sid, "text": "继续"})
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": "tree-basics", "payload": {"correct": 4, "total": 4},
    }).json()
    assert r["mastery"]["topic_id"] == "tree-basics"
    assert {s["kind"]: s["state"] for s in r["lesson"]["steps"]}["game"] == "current"
    # 本节练习之后（再做完编程）小结：before 取本节第一次练习前的掌握度，成绩是本节的
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": LESSON_TOPIC, "payload": {"correct": 5, "total": 6},
    }).json()
    assert r["lesson"]["current"]["kind"] == "codelab"
    client.post("/api/chat", json={"session_id": sid, "text": "继续"})
    _code_done(client, sid)
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": None, "intent": "summary"}))
    assert evs[-2]["summary"] == {"before": 0.0, "after": 0.6667, "mastered": True, "correct": 5, "total": 6}
    assert "答对 5 / 6" in lesson_llm[-1]["input"][-1]["content"]


def test_lesson_event_topic_falls_back_to_lesson(client, lesson_llm, rag_calls):
    """上课会话：topic_id 不在课程包里、或与产物 meta 不符 → 记到本节知识点。"""
    sid = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()["id"]
    client.post("/api/chat", json={"session_id": sid, "text": None})
    evs = _events(client.post("/api/chat", json={"session_id": sid, "text": "继续"}))
    art = next(e for e in evs if e["type"] == "artifact")["artifact"]
    assert art["meta"]["topic_id"] == LESSON_TOPIC
    # 不存在的知识点：越界
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "animation_finished", "topic_id": "nope-topic", "payload": {},
    }).json()
    assert r["mastery"]["topic_id"] == LESSON_TOPIC and r["mastery"]["profile_id"] == PID
    # tree-basics 在课程包里，但事件指向的演示记在本节上：以本节为准
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": "tree-basics",
        "payload": {"correct": 1, "total": 2, "artifact_id": art["id"]},
    }).json()
    assert r["mastery"]["topic_id"] == LESSON_TOPIC
    with dbbase.get_session_factory()() as db:
        topics = {e.topic_id for e in db.query(LearnerEvent).filter(LearnerEvent.session_id == sid).all()}
    assert topics == {LESSON_TOPIC}


def test_free_session_event_topic_outside_pack_is_dropped(client):
    """自由会话：知识点不在课程包里 → topic 置 None，只记事件不动掌握度。"""
    sid = client.post("/api/sessions", json={"profile_id": PID}).json()["id"]
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": "nope-topic", "payload": {"correct": 1, "total": 1},
    }).json()
    assert r["ok"] and r["mastery"] is None
    assert client.get("/api/learner/mastery", params={"profile_id": PID}).json() == []
    # 课程包内的照常记
    r = client.post("/api/learner/events", json={
        "session_id": sid, "kind": "quiz_result", "topic_id": "tree-basics", "payload": {"correct": 1, "total": 1},
    }).json()
    assert r["mastery"]["topic_id"] == "tree-basics"


def _file_db(monkeypatch, tmp_path, name):
    """并发用例换成文件库（内存库 StaticPool 是单连接，复现不了真实并发）。"""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.models import Base

    eng = create_engine(f"sqlite:///{(tmp_path / name).as_posix()}", connect_args={"check_same_thread": False, "timeout": 10})
    Base.metadata.create_all(eng)
    monkeypatch.setattr(dbbase, "_engine", eng)
    monkeypatch.setattr(dbbase, "_SessionLocal", sessionmaker(bind=eng, expire_on_commit=False))
    return eng


def _run_threads(n, fn):
    import threading

    ts = [threading.Thread(target=fn) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()


def test_lesson_session_create_is_serialized(client, monkeypatch, tmp_path):
    """并发的"去上这一节"只建出一个上课会话（放慢查询，复现先查后插的竞态）。"""
    import time

    from app.db.models import ChatSession
    from app.learner import lesson as lessons

    eng = _file_db(monkeypatch, tmp_path, "race.db")
    from tests.authutil import register_ok

    register_ok(client, "racer")  # 换了新库，重新注册登录
    orig = lessons.find_lesson_session

    def slow(*a, **k):
        r = orig(*a, **k)
        time.sleep(0.2)
        return r

    monkeypatch.setattr(lessons, "find_lesson_session", slow)
    ids: list[str] = []
    _run_threads(3, lambda: ids.append(
        client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()["id"]))
    with dbbase.get_session_factory()() as db:
        assert db.query(ChatSession).filter_by(topic_id=LESSON_TOPIC).count() == 1
    assert len(ids) == 3 and len(set(ids)) == 1
    eng.dispose()


# ---------------------------------------------------------------- P1-9：按节裁剪步骤 / 不锁节 / 选学不推荐 / 新题型错题
def test_lesson_steps_cropped_per_topic(client, fake_llm):
    """概念节（tree-basics: preview / quiz / summary）的本节进度只有三步；lesson_hint 的步数也按节算。"""
    s = client.post("/api/sessions", json={"profile_id": PID, "topic_id": "tree-basics"}).json()
    lesson = client.get(f"/api/sessions/{s['id']}").json()["lesson"]
    assert [x["kind"] for x in lesson["steps"]] == ["explain", "game", "summary"]
    assert lesson["current"]["kind"] == "explain"
    full = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()
    lesson = client.get(f"/api/sessions/{full['id']}").json()["lesson"]
    assert len(lesson["steps"]) == 5  # binary-search 没写 steps = 全部五步

    from app.db.base import get_session_factory
    from app.learner import lesson as lessons

    with get_session_factory()() as db:
        assert lessons.lesson_hint(db, get_active_pack(), PID, "red-black-tree", client.user_id)["steps_count"] == 3
        assert lessons.lesson_hint(db, get_active_pack(), PID, "traversal-recursive", client.user_id)["steps_count"] == 5


def test_optional_topic_never_recommended(client):
    """选学节不进"下一节"推荐：前置 binary-search 掌握后，下一节推荐里也没有 red-black-tree。"""
    free = client.post("/api/sessions", json={"profile_id": PID}).json()["id"]
    for tid in ("tree-basics", "traversal-recursive", "binary-search"):
        _event(client, free, tid, 1, 1)
        _event(client, free, tid, 1, 1)
    m = client.get("/api/learner/map", params={"profile_id": PID}).json()
    st = {t["id"]: (t["status"], t["prereq_hint"]) for ch in m["chapters"] for t in ch["topics"]}
    assert st["red-black-tree"] == ("ready", None)  # 前置已掌握，选学节只是 ready，不是 next
    assert all(x["topic"]["id"] != "red-black-tree" for x in m["suggestions"])
    o = client.get("/api/learner/overview", params={"profile_id": PID}).json()
    assert o["cards"]["next"] is None

    from app.db.base import get_session_factory
    from app.learner import service

    with get_session_factory()() as db:
        assert "红黑树" not in service.summary(db, get_active_pack(), PID, user_id=client.user_id).split("按知识点树可以往下学的：")[-1]


def test_quiz_review_answer_text_new_types():
    """小结错题的正确答案支持新题型（fill / tree_order / steps）。"""
    from app.learner.lesson import _answer_text

    assert _answer_text({"type": "fill", "answers": ["DBEACF"]}) == "DBEACF"
    assert _answer_text({"type": "tree_order", "answer": ["D", "B", "E"]}) == "D B E"
    assert _answer_text({"type": "steps", "rows": [{"label": "先序", "answer": "ABD"}]}) == "先序：ABD"
    assert _answer_text({"type": "truefalse", "answer": False}) == "错"
    assert _answer_text({}) == ""


def test_profile_id_optional(client):
    """profile_id 缺省 = 课程包唯一的 profile；syllabus 章带章号 / 教材页码、节带选学。"""
    s = client.post("/api/sessions", json={"topic_id": "tree-basics"}).json()
    assert s["profile_id"] == PID and s["topic"]["chapter_number"] == 5 and s["topic"]["optional"] is False
    assert client.post("/api/sessions", json={}).json()["profile_id"] == PID
    for path in ("/api/learner/map", "/api/learner/overview", "/api/learner/report"):
        assert client.get(path).status_code == 200, path
    assert client.get("/api/learner/map", params={"profile_id": "nope"}).status_code == 404
    syl = client.get(f"/api/pack/syllabus/{PID}").json()
    assert [(c["number"], c["book_pages"]) for c in syl] == [(5, [137, 183]), (7, [230, 288])]
    assert [t["optional"] for c in syl for t in c["topics"]] == [False, False, False, True]


# ---------------------------------------------------------------- 点名模态覆盖步骤门控
def _state(kind, step_id):
    return {"current": {"id": step_id, "kind": kind, "label": step_id}}


def test_requested_modalities():
    from app.agent.orchestrator import requested_modalities

    assert requested_modalities("出几道练习") == {"game"}
    assert requested_modalities("考考我") == {"game"}
    assert requested_modalities("演示一下") == {"animation"}
    assert requested_modalities("放个动画看看") == {"animation"}
    assert requested_modalities("写一道编程练习") == {"codelab"}
    assert requested_modalities("给我一道代码题") == {"codelab"}
    # "参考代码 / 思考 / 参考答案"不是点名
    assert requested_modalities("请讲参考代码") == set()
    assert requested_modalities("我再思考一下") == set()
    assert requested_modalities("") == set() and requested_modalities(None) == set()
    # 比赛版：绘本与讲义 / 习题 / 课件
    assert requested_modalities("给我讲个故事") == {"storybook"} and requested_modalities("做一本绘本") == {"storybook"}
    assert requested_modalities("做份讲义") == {"material"} and requested_modalities("做个PPT课件") == {"material"}
    assert requested_modalities("出一份习题") == {"material"}  # "习题"是资料，不算练习
    assert requested_modalities("出几道练习题考考我") == {"game"}  # "练习题"是练习，不是资料
    assert requested_modalities("导出 Word 学习单") == {"material"}


def test_named_quiz_overrides_code_step():
    """当前步骤是编程、学生说"出几道练习" → 工具集含 create_quiz（编程工具仍在）。"""
    from app.agent.orchestrator import lesson_generators

    p = get_active_pack().profile(PID)
    names = {g.name for g in lesson_generators(p, _state("codelab", "code"), user_text="出几道练习")}
    assert "create_quiz" in names and "create_codelab" in names
    # 没点名时照旧只给本步骤的模态
    assert {g.name for g in lesson_generators(p, _state("codelab", "code"), user_text="好的")} == {"create_codelab"}


def test_named_demo_overrides_preview_and_summary_steps():
    """讲一讲步骤说"演示一下" → 含 create_stage_demo / create_algo_demo；小结步骤点名编程也给。"""
    from app.agent.orchestrator import lesson_generators

    p = get_active_pack().profile(PID)
    assert lesson_generators(p, _state("explain", "preview"), user_text="继续") == []
    names = {g.name for g in lesson_generators(p, _state("explain", "preview"), user_text="演示一下")}
    assert {"create_stage_demo", "create_algo_demo"} <= names and "create_quiz" not in names
    names = {g.name for g in lesson_generators(p, _state("summary", "summary"), user_text="再来一道编程题")}
    assert names == {"create_quiz", "create_codelab"}


def test_named_quiz_in_lesson_chat(client, lesson_llm, rag_calls):
    """端到端：上课会话里点名练习，模型这一轮拿到的工具含 create_quiz。"""
    sid = client.post("/api/sessions", json={"profile_id": PID, "topic_id": LESSON_TOPIC}).json()["id"]
    lesson_llm.clear()
    client.post("/api/chat", json={"session_id": sid, "text": "出几道练习"})
    first = [c for c in lesson_llm if not c.get("previous_response_id")][0]
    assert "create_quiz" in {t["name"] for t in first.get("tools") or []}


def test_topic_notes_endpoint(anon_client):
    """GET /api/pack/topics/{id}/notes：免登录，读 docs/<id>.md 原文；不存在的节 / 没讲义 → 404。"""
    r = anon_client.get("/api/pack/topics/tree-basics/notes")
    assert r.status_code == 200
    body = r.json()
    assert body["topic_id"] == "tree-basics" and body["title"] and body["markdown"].strip()
    assert anon_client.get("/api/pack/topics/nope/notes").status_code == 404
    assert anon_client.get("/api/pack/topics/binary-search/notes").status_code == 404
