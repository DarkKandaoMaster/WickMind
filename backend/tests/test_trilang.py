"""三语言编程题（C / C++ / Python，三语言契约 §1～§3）。

Python 用例不跳过（解释器就是后端自己的 sys.executable）；要 C/C++ 编译器的用例沿用 needs_gcc。
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time

import pytest

from app.agent import labbank, orchestrator
from app.agent.generators import codelab
from app.agent.generators.base import GenContext, widget_config
from app.coderun import messages
from app.coderun import precheck as pc
from app.coderun import runner
from app.db import base as dbbase
from app.db.models import ChatSession, Message
from app.packs.loader import get_active_pack

needs_gcc = pytest.mark.skipif(not runner.available(), reason="找不到 gcc / g++（config [coderun] gcc_dir）")

PID = "undergrad"
TOPIC = "traversal-recursive"

# 按扩展先序序列建树、输出中序序列（与 test_coderun 的教材算法 5.3 同一道题的 Python 版）
PY_INORDER = """import sys
sys.setrecursionlimit(10000)
s = sys.stdin.read().strip()
pos = 0

def build():
    global pos
    if pos >= len(s):
        return None
    c = s[pos]
    pos += 1
    if c == '#':
        return None
    left = build()
    right = build()
    return (c, left, right)

out = []

def inorder(t):
    if t:
        inorder(t[1])
        out.append(t[0])
        inorder(t[2])

inorder(build())
print(''.join(out))
"""
PY_PREORDER_WRONG = PY_INORDER.replace(
    "        inorder(t[1])\n        out.append(t[0])", "        out.append(t[0])\n        inorder(t[1])"
)
TESTS_53 = [
    {"name": "教材例子", "stdin": "ABD##E##C#F##\n", "expected": "DBEACF\n"},
    {"name": "只有根", "stdin": "A##\n", "expected": "A\n"},
    {"name": "左斜树", "stdin": "ABC####\n", "expected": "CBA\n", "hidden": True},
]


@pytest.fixture(autouse=True)
def _tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "CACHE_FILE", tmp_path / "coderun-cache.json")


# ---------------------------------------------------------------- 语言 id / 配置
def test_norm_lang_and_available():
    assert [runner.norm_lang(x) for x in ("py", "Python", "python3", "c", "C++", "cpp")] == ["py", "py", "py", "c", "cpp", "cpp"]
    with pytest.raises(ValueError):
        runner.norm_lang("java")
    assert runner.available("py") is True and runner.available("java") is False
    assert runner.available() == runner.available("cpp")  # 不带参数 = C/C++ 编译器
    info = runner.info()
    assert info["python"]["available"] is True and info["python"]["version"].startswith("Python 3")
    assert "py" in info["langs"]


def test_python_limits_use_time_factor(monkeypatch):
    cfg = runner._cfg().model_copy(update={"run_timeout_s": 2, "cpu_time_s": 1, "python_time_factor": 3.0})
    monkeypatch.setattr(runner, "_cfg", lambda: cfg)
    c, py = runner.default_limits(lang="c"), runner.default_limits(lang="py")
    assert (c.wall_s, c.cpu_s) == (2, 1) and (py.wall_s, py.cpu_s) == (6, 3)
    assert py.env["PYTHONIOENCODING"] == "utf-8" and "PYTHONPATH" not in py.env
    assert runner.limits_for("py", 1000).wall_s == 3.0 and runner.limits_for("cpp", 1000).wall_s == 1.0


def test_python_exe_config(monkeypatch, tmp_path):
    cfg = runner._cfg().model_copy(update={"python_exe": str(tmp_path / "missing")})
    monkeypatch.setattr(runner, "_cfg", lambda: cfg)
    assert runner.available("py") is False
    r = runner.run("print(1)\n", "py", "")
    assert r.status == "unavailable" and "Python" in r.message


# ---------------------------------------------------------------- Python 预检
@pytest.mark.parametrize(
    "code, word",
    [
        ("import os\nos.system('dir')\n", "os"),
        ("import os.path\n", "os.path"),
        ("from subprocess import run\n", "subprocess"),
        ("import ctypes, sys\n", "ctypes"),
        ("from urllib.request import urlopen\n", "urllib"),
        ("import socket as s\n", "socket"),
        ("import shutil\n", "shutil"),
        ("x = open('a.txt').read()\n", "open"),
        ("eval('1+1')\n", "eval"),
        ("f = exec\n", "exec"),
        ("__import__('os')\n", "__import__"),
        ("print(globals())\n", "globals"),
        ("getattr(print, '__self__')\n", "__self__"),
        ("().__class__.__base__.__subclasses__()\n", "__subclasses__"),
        ("import sys\nsys.modules['os']\n", "sys.modules"),
        ("from . import x\n", "相对导入"),
    ],
)
def test_precheck_python_blacklist(code, word):
    reason = pc.precheck_python(code)
    assert reason and word in reason, (code, reason)


def test_precheck_python_allows_normal_code():
    ok = [
        "import sys\nfor line in sys.stdin:\n    print(line.strip())\n",
        "n = int(input())\nprint(n * 2)\n",
        "from collections import deque\nimport heapq, math\nfrom sys import stdin\n",
        "print('import os; open(1); eval(2)')  # os.system open()\n",   # 字符串 / 注释里的不算
        "def open_tree(x):\n    return x\nprint(open_tree(1))\n",
        "def compile(s):\n    return s\nprint(compile('x'))\n",          # 自己定义的同名函数放行
        "x = (\n",                                                       # 语法错误交给语法检查阶段
    ]
    for code in ok:
        assert pc.precheck_python(code) is None, code
    assert "太长" in pc.precheck_python("x = 1\n" * 20000)
    assert pc.precheck_python("  \n") == "代码是空的。"


# ---------------------------------------------------------------- Python 运行
def test_python_hello_reads_stdin_and_utf8():
    r = runner.run("import sys\nfor line in sys.stdin:\n    print('读到', line.strip())\n", "py", "abc\n中文\n")
    assert r.status == "ok", r
    assert r.stdout == "读到 abc\n读到 中文\n" and r.exit_code == 0 and r.error_lines == []


def test_python_syntax_error_line_number():
    r = runner.run("x = 1\nif x > 0\n    print(x)\n", "py", "")
    assert r.status == "compile_error"
    assert r.error_lines == [2]
    assert "第 2 行" in r.message and "冒号" in r.message
    assert 'File "main.py", line 2' in r.compile_output and "SyntaxError" in r.compile_output
    assert "coderun" not in r.compile_output and ":\\" not in r.compile_output
    r2 = runner.run("for i in range(3):\nprint(i)\n", "py", "")
    assert r2.status == "compile_error" and r2.error_lines == [2] and "缩进" in r2.message
    # return 写在函数外：ast.parse 查不出来，compile 能
    assert runner.run("return 1\n", "py", "").status == "compile_error"


def test_python_runtime_traceback_lines():
    code = "def f(a):\n    return a / 0\n\nprint('before')\nprint(f(3))\n"
    r = runner.run(code, "py", "")
    assert r.status == "runtime_error", r
    assert r.error_lines[0] == 2 and 5 in r.error_lines
    assert "ZeroDivisionError" in r.message and "第 2 行" in r.message and "除以零" in r.message
    assert r.stdout == "before\n"
    assert 'File "main.py", line 2' in r.stderr and "coderun" not in r.stderr and ":\\" not in r.stderr
    eof = runner.run("a = input()\nb = input()\n", "py", "1\n")
    assert eof.status == "runtime_error" and eof.error_lines == [2] and "EOFError" in eof.message


def test_python_recursion_error_is_runtime_error():
    r = runner.run("def f(n):\n    return f(n + 1)\n\nf(0)\n", "py", "")
    assert r.status == "runtime_error" and "RecursionError" in r.message and r.error_lines[0] == 2
    # 调大递归上限后，10 万层递归能正常跑完（不会因 C 栈溢出崩溃）
    deep = "import sys\nsys.setrecursionlimit(10**6)\ndef f(n):\n    return 0 if n == 0 else f(n - 1) + 1\nprint(f(100000))\n"
    ok = runner.run(deep, "py", "")
    assert ok.status == "ok" and ok.stdout.strip() == "100000"


def test_python_infinite_loop_timeout(monkeypatch):
    cfg = runner._cfg().model_copy(update={"run_timeout_s": 0.5, "cpu_time_s": 0.5, "python_time_factor": 2.0})
    monkeypatch.setattr(runner, "_cfg", lambda: cfg)
    t0 = time.monotonic()
    r = runner.run("while True:\n    pass\n", "py", "")
    assert r.status == "timeout", r
    assert "超时" in r.message and "1 秒" in r.message   # 0.5 s × 系数 2
    assert time.monotonic() - t0 < 10


def test_python_output_limit():
    r = runner.run("print('x' * 100000)\n", "py", "")
    assert r.status == "output_limit" and r.truncated
    assert len(r.stdout.encode()) <= 64 * 1024


@pytest.mark.skipif(
    sys.platform == "darwin",
    reason="macOS 内核拒绝 RLIMIT_AS / RLIMIT_DATA，Python 拿不到 MemoryError；macOS 只靠轮询常驻内存杀进程（见 winjob._watch_memory_darwin），没有 traceback 行号",
)
def test_python_memory_limit():
    r = runner.run("a = bytearray(1024 * 1024 * 1024)\n", "py", "")
    assert r.status == "memory_limit" and "内存" in r.message and r.error_lines == [1]


def test_python_rejected_and_sys_exit():
    r = runner.run("import os\nos.system('dir')\n", "py", "")
    assert r.status == "rejected" and "os" in r.message and r.compile_output == ""
    ex = runner.run("import sys\nsys.exit(3)\n", "py", "")
    assert ex.status == "runtime_error" and ex.exit_code == 3 and "退出码 3" in ex.message


def test_py_messages_helpers():
    tb = 'Traceback (most recent call last):\n  File "main.py", line 9, in <module>\n    f()\n  File "main.py", line 3, in f\n    x[5]\nIndexError: list index out of range\n'
    assert messages.py_error_lines(tb, last_first=True) == [3, 9]
    assert messages.py_error_lines(tb) == [3, 9]
    msg = messages.py_runtime_summary(tb, 1)
    assert msg.startswith("第 3 行出错：IndexError: list index out of range") and "下标越界" in msg


def test_judge_python_with_hidden_cases():
    jr = runner.judge(PY_INORDER, "py", TESTS_53, "trim")
    assert jr.status == "ok" and jr.passed == jr.total == 3, jr
    d = jr.to_dict()
    assert d["cases"][0]["got"].strip() == "DBEACF"
    assert d["cases"][2]["hidden"] is True and "stdin" not in d["cases"][2]
    bad = runner.judge(PY_PREORDER_WRONG, "py", TESTS_53, "trim")
    assert bad.status == "ok" and bad.passed == 1 and bad.cases[0].message == "输出与期望不一致。"
    se = runner.judge("print(\n", "python", TESTS_53)
    assert se.status == "compile_error" and se.cases == [] and se.error_lines


def test_expected_outputs_python_cached(monkeypatch):
    tests = [{"name": "a", "stdin": "ABD##E##C#F##\n"}, {"name": "b", "stdin": "A##\n"}]
    assert runner.expected_outputs(PY_INORDER, "py", tests) == ["DBEACF\n", "A\n"]

    def boom(*_a, **_k):
        raise AssertionError("命中缓存时不应再运行")

    monkeypatch.setattr(runner, "_compile_unlocked", boom)
    assert runner.expected_outputs(PY_INORDER, "python", tests) == ["DBEACF\n", "A\n"]


@needs_gcc
def test_run_program_accepts_compile_result_for_c_and_py():
    for code, lang in [('#include <stdio.h>\nint main(void){ int a; scanf("%d", &a); printf("%d\\n", a * 2); return 0; }\n', "c"),
                       ("print(int(input()) * 2)\n", "py")]:
        cr = runner.compile_source(code, lang)
        try:
            assert cr.ok and cr.argv and cr.lang == lang
            assert "argv" not in cr.to_dict()
            r = runner.run_program(cr, "21\n")
            assert r.status == "ok" and r.stdout.strip() == "42"
        finally:
            runner.cleanup(cr.workdir)


# ---------------------------------------------------------------- labbank variants
BASE = {"id": "a-1", "topic": "t", "title": "x", "mode": "write", "lang": "cpp", "goal": "g",
        "starter": "s", "solution": "int main(){}", "tests": [{"name": "n", "stdin": ""}], "hints": ["顶层提示"]}


def test_lab_variants_ok_and_helpers():
    lab = labbank.validate_lab({**BASE, "variants": {
        "Python": {"starter": "ps", "solution": "pv", "hints": ["py 提示"]},
        "c": {"starter": "cs", "solution": "cv"},
    }})
    assert lab.langs() == ["cpp", "py", "c"]
    assert lab.variant("py") == {"starter": "ps", "solution": "pv", "hints": ["py 提示"]}
    assert lab.variant("c") == {"starter": "cs", "solution": "cv", "hints": ["顶层提示"]}  # 省略 = 顶层 hints
    assert lab.variant("cpp")["solution"] == "int main(){}" and lab.variant("python")["starter"] == "ps"
    assert labbank.validate_lab({**BASE, "lang": "python"}).lang == "py"
    assert labbank.validate_lab(BASE).langs() == ["cpp"] and labbank.validate_lab(BASE).variant("py") is None


@pytest.mark.parametrize(
    "variants, msg",
    [
        ({"py": {"starter": "a", "solution": "b"}, "python": {"starter": "a", "solution": "b"}}, "不止一次"),
        ({"cpp": {"starter": "a", "solution": "b"}}, "主语言"),
        ({"py": {"starter": "a"}}, "solution"),
        ({"py": {"solution": "a"}}, "starter"),
        ({"py": {"starter": "a", "solution": "  "}}, "solution"),
        ({"java": {"starter": "a", "solution": "b"}}, "java"),
        ({"py": {"starter": "a", "solution": "b", "hints": ["1", "2", "3"]}}, "hints"),
        ({"py": {"starter": "a", "solution": "b", "extra": 1}}, "extra"),
        (["py"], "variants"),
    ],
)
def test_lab_variants_errors(variants, msg):
    with pytest.raises(labbank.LabError, match=msg):
        labbank.validate_lab({**BASE, "variants": variants}, where="x.yaml")


def test_load_yaml_rejects_duplicate_keys(tmp_path):
    d = tmp_path / "labs" / "t1"
    d.mkdir(parents=True)
    (d / "dup.yaml").write_text(
        "id: dup\ntopic: t1\ntitle: x\nmode: write\nlang: cpp\ngoal: g\nstarter: s\nsolution: s\n"
        "tests: [{name: a, stdin: '1'}]\nvariants:\n  py: {starter: a, solution: b}\n  py: {starter: c, solution: d}\n",
        encoding="utf-8")
    with pytest.raises(labbank.LabError, match="重复"):
        labbank.load_file(d / "dup.yaml")
    assert labbank.load_labs(tmp_path, "t1") == []


def test_mini_pack_postorder_has_variants():
    lab = next(x for x in labbank.load_labs(get_active_pack().dir, TOPIC) if x.id == "postorder-write")
    assert lab.langs() == ["cpp", "c", "py"]
    assert "sys.stdin" in lab.variant("py")["solution"] and lab.variant("py")["hints"] != lab.hints
    assert lab.variant("c")["hints"] == lab.hints


# ---------------------------------------------------------------- 生成器
def _ctx(session_id: str = "") -> GenContext:
    pack = get_active_pack()
    return GenContext(pack=pack, profile=pack.profile(PID), topic=pack.topic(TOPIC), session_id=session_id)


@needs_gcc
def test_generator_artifact_has_langs_starters_and_solutions(monkeypatch):
    monkeypatch.setattr(codelab, "_passed_ids", lambda ctx, tid: set())
    art = asyncio.run(codelab.CodelabGenerator().run({"topic_id": TOPIC, "mode": "write"}, _ctx()))
    lab = next(x for x in labbank.load_labs(get_active_pack().dir, TOPIC) if x.id == "postorder-write")
    d = art.data
    assert d["lab_id"] == "postorder-write" and d["lang"] == "cpp" and d["langs"] == ["cpp", "c", "py"]
    sols = d["private"]["solutions"]
    assert set(sols) == {"cpp", "c", "py"} and sols["cpp"] == d["private"]["solution"] == lab.solution
    assert sols["py"] == lab.variant("py")["solution"]
    assert [t["expected"] for t in d["private"]["tests"]] == ["DEBFCA\n", "CBA\n"]
    cfg = widget_config(art.html)
    assert cfg["lang"] == "cpp" and cfg["langs"] == ["cpp", "c", "py"]
    assert cfg["starters"] == {"cpp": lab.starter, "c": lab.variant("c")["starter"], "py": lab.variant("py")["starter"]}
    assert cfg["hints_by_lang"] == {"py": lab.variant("py")["hints"]}   # c 用顶层 hints，不重复放
    assert art.meta["langs"] == ["cpp", "c", "py"]
    assert "可用语言：C++ / C / Python" in art.meta["brief"]
    for text in (art.html, art.meta["brief"]):
        assert "out.append(t[0])" not in text and "putchar(t->data)" not in text   # 各语言参考答案都不下发


def _lab_with_py_variant(py_solution: str, extra: dict | None = None) -> labbank.Lab:
    return labbank.validate_lab({
        "id": "ino-py", "topic": TOPIC, "title": "中序", "mode": "write", "lang": "cpp", "goal": "g",
        "starter": "int main(){}", "solution": "int main(){ /* 不会被编译 */ }",
        "tests": [{**t, "hidden": t.get("hidden", False)} for t in TESTS_53],
        "variants": {"py": {"starter": "print()", "solution": py_solution}, **(extra or {})},
    })


def test_variants_verified_with_python_when_no_compiler(monkeypatch, caplog):
    """编译器不可用：主语言用题库写的 expected；Python 版本仍真跑验证；C 版本没法验证 → 丢掉。"""
    monkeypatch.setattr(codelab.runner, "available", lambda lang=None: lang is not None and runner.norm_lang(lang) == "py")
    lab = _lab_with_py_variant(PY_INORDER, {"c": {"starter": "int main(){}", "solution": "int main(){}"}})
    with caplog.at_level(logging.WARNING, logger="wickmind.codelab"):
        tests, variants = codelab.prepare_lab(lab)
    assert [t["expected"] for t in tests] == ["DBEACF\n", "A\n", "CBA\n"]
    assert set(variants) == {"py"} and "C 版本没法验证" in caplog.text
    art = codelab.build_artifact(lab, tests, topic_id=TOPIC, theme="", origin="bank", variants=variants)
    assert art.data["langs"] == ["cpp", "py"] and set(art.data["private"]["solutions"]) == {"cpp", "py"}


def test_variant_with_different_output_is_dropped(monkeypatch, caplog):
    monkeypatch.setattr(codelab.runner, "available", lambda lang=None: lang is not None and runner.norm_lang(lang) == "py")
    for bad in (PY_PREORDER_WRONG, "print(1/0)\n"):
        lab = _lab_with_py_variant(bad)
        with caplog.at_level(logging.WARNING, logger="wickmind.codelab"):
            tests, variants = codelab.prepare_lab(lab)
        assert variants == {}
        cfg = codelab.widget_cfg(lab, tests, "aid", TOPIC, variants)
        assert cfg["langs"] == ["cpp"] and set(cfg["starters"]) == {"cpp"}
    assert "不一致" in caplog.text and "跑不通" in caplog.text


def test_model_lab_ignores_variants():
    raw = json.dumps({"title": "t", "mode": "write", "lang": "c", "goal": "g", "starter": "s", "solution": "x",
                      "tests": [{"name": "a", "stdin": "1"}], "variants": {"py": {"starter": "a", "solution": "b"}}})
    lab = codelab.parse_model_lab(raw, TOPIC)
    assert lab.variants == {} and lab.langs() == ["c"]


# ---------------------------------------------------------------- 编排器：按语言给参考答案
def test_solution_for_student_language():
    art = {
        "id": "code0002", "kind": "html", "title": "后序", "html": "<html></html>",
        "data": {"lab_id": "postorder-write", "lang": "cpp", "langs": ["cpp", "py"],
                 "private": {"tests": [], "solution": "CPP_SOL", "solutions": {"cpp": "CPP_SOL", "py": "PY_SOL"}}},
        "meta": {"generator": "create_codelab", "modality": "codelab", "brief": "编程题《后序》"},
    }
    s = ChatSession(pack_id="x", profile_id=PID, title="")
    s.messages = [Message(session_id="s", seq=0, role="assistant", content="", artifacts=[art])]

    def text(lang_label):
        detail = {"已请小灯讲参考答案": "是", **({"语言": lang_label} if lang_label else {})}
        return orchestrator.workspace_text(s, {"artifact_id": "code0002", "detail": detail}, "讲讲")

    assert "PY_SOL" in text("Python") and "CPP_SOL" not in text("Python")
    assert "CPP_SOL" in text("C++") and "PY_SOL" not in text("C++")
    assert "CPP_SOL" in text("C")      # 没有 C 版本 → 主语言
    assert "CPP_SOL" in text("")
    # 老产物没有 solutions
    old = {**art, "data": {**art["data"], "private": {"tests": [], "solution": "OLD_SOL"}}}
    s.messages = [Message(session_id="s", seq=0, role="assistant", content="", artifacts=[old])]
    assert "OLD_SOL" in text("Python")


# ---------------------------------------------------------------- 接口
def test_api_code_run_python(client):
    r = client.post("/api/code/run", json={"code": "print(sum(map(int, input().split())))\n", "lang": "py", "stdin": "1 2 3\n"})
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "ok" and d["stdout"] == "6\n"
    d = client.post("/api/code/run", json={"code": "import os\n", "lang": "py"}).json()
    assert d["status"] == "rejected"
    d = client.post("/api/code/run", json={"code": "x = 1\ny = x / 0\n", "lang": "py"}).json()
    assert d["status"] == "runtime_error" and d["error_lines"] == [2] and "ZeroDivisionError" in d["message"]
    assert client.post("/api/code/run", json={"code": "print(1)", "lang": "python"}).status_code == 422
    info = client.get("/api/code/info").json()
    assert info["python"]["available"] is True and "py" in info["langs"]


def test_api_code_submit_python(client, fake_llm):
    profile = client.get("/api/pack").json()["default_profile"]
    s = client.post("/api/sessions", json={"profile_id": profile, "topic_id": TOPIC}).json()
    art = {
        "id": "lab0py01", "kind": "html", "title": "中序", "html": "<p>lab</p>",
        "meta": {"modality": "codelab", "topic_id": TOPIC},
        "data": {"lab_id": "ino-py", "lang": "cpp", "langs": ["cpp", "py"],
                 "private": {"tests": TESTS_53, "compare": "trim", "solution": "x", "solutions": {"cpp": "x", "py": PY_INORDER}}},
    }
    db = dbbase.get_session_factory()()
    try:
        db.add(Message(session_id=s["id"], seq=5, role="assistant", content="右边是编程题。", artifacts=[art]))
        db.commit()
    finally:
        db.close()
    d = client.post("/api/code/submit", json={"session_id": s["id"], "artifact_id": "lab0py01", "code": PY_INORDER, "lang": "py"}).json()
    assert d["status"] == "ok" and d["passed"] == d["total"] == 3
    assert d["cases"][2]["hidden"] is True and "stdin" not in d["cases"][2]
    assert d["mastery"]["after"] > d["mastery"]["before"] and d["lesson"] is not None
    se = client.post("/api/code/submit", json={"session_id": s["id"], "artifact_id": "lab0py01", "code": "print(\n", "lang": "py"}).json()
    assert se["status"] == "compile_error" and se["mastery"] is None and se["error_lines"]
    events = [e for e in client.get("/api/learner/events").json() if e["kind"] == "code_result"]
    assert len(events) == 1 and events[0]["payload"]["passed"] == 3
