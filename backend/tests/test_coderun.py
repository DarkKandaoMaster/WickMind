"""C 运行器（backend/app/coderun/）与 /api/code/* 接口。找不到 gcc / g++ 时整组跳过。

不依赖具体课程包内容：建会话用 GET /api/pack 的 default_profile 与大纲里的第一个知识点。
"""

from __future__ import annotations

import signal
import sys
import time

import pytest

from app.coderun import precheck as pc
from app.coderun import runner
from app.config import CoderunConfig, load_raw_settings
from app.db import base as dbbase
from app.db.models import Message

needs_gcc = pytest.mark.skipif(not runner.available(), reason="找不到 gcc / g++（config [coderun] gcc_dir）")

HELLO_C = '#include <stdio.h>\nint main(void){ printf("hello\\n"); return 0; }\n'

# 教材算法 5.3 + 5.1：按先序序列（# 表示空树）建立二叉链表，输出中序序列（从标准输入读）
TEXTBOOK_53 = """#include <iostream>
using namespace std;
typedef struct BiNode { char data; struct BiNode *lchild, *rchild; } BiTNode, *BiTree;
void CreateBiTree(BiTree &T) {
    char ch; cin >> ch;
    if (ch == '#') T = NULL;
    else { T = new BiTNode; T->data = ch; CreateBiTree(T->lchild); CreateBiTree(T->rchild); }
}
void InOrderTraverse(BiTree T) {
    if (T) { InOrderTraverse(T->lchild); cout << T->data; InOrderTraverse(T->rchild); }
}
int main() { BiTree T; CreateBiTree(T); InOrderTraverse(T); cout << endl; return 0; }
"""
# 写错了：先序当中序
WRONG_53 = TEXTBOOK_53.replace(
    "InOrderTraverse(T->lchild); cout << T->data;", "cout << T->data; InOrderTraverse(T->lchild);"
)

TESTS_53 = [
    {"name": "教材例子", "stdin": "ABD##E##C#F##\n", "expected": "DBEACF\n"},
    {"name": "只有根", "stdin": "A##\n", "expected": "A\n"},
    {"name": "左斜树", "stdin": "ABC####\n", "expected": "CBA\n", "hidden": True},
]


# ---------------------------------------------------------------- 预检（不需要编译器）
def test_precheck_blacklist():
    assert pc.precheck(HELLO_C) is None
    assert "system" in pc.precheck('#include <stdlib.h>\nint main(){ system("dir"); }\n')
    assert "windows.h" in pc.precheck("#include <windows.h>\nint main(){}\n")
    assert "Windows.h" in pc.precheck('#include "Windows.h"\nint main(){}\n')
    assert pc.precheck('#include <stdio.h>\nint main(){ FILE*f=_popen("dir","r"); }\n')
    assert pc.precheck("int main(){ CreateProcessA(0,0,0,0,0,0,0,0,0,0); }\n")
    assert pc.precheck("int main(){ LoadLibraryW(0); }\n")
    assert pc.precheck('#include <stdio.h>\nint main(){ remove("a.txt"); }\n')
    # 注释、字符串里的名字不算
    assert pc.precheck('#include <stdio.h>\n// system("dir")\n/* #include <windows.h> */\nint main(){ puts("system(x)"); }\n') is None
    # 自己定义的 remove（链表删除）放行；成员调用放行
    own = "int remove(int *a, int i) { return a[i]; }\nint main(){ int a[2]={1,2}; return remove(a, 1); }\n"
    assert pc.precheck(own) is None
    assert pc.precheck("#include <list>\nint main(){ std::list<int> l; l.remove(3); }\n") is None
    # if (remove(...)) { 不是定义
    assert pc.precheck('#include <stdio.h>\nint main(){ if (remove("a")) { return 1; } }\n')
    # 大小与空代码
    assert "太长" in pc.precheck("x" * (64 * 1024 + 1))
    assert pc.precheck("   \n") == "代码是空的。"


def test_strip_comments_keeps_line_numbers():
    code = 'int a; /* x\ny */ int b; // c\nchar *s = "q//w";\n'
    out = pc.strip_comments(code, blank_strings=True)
    assert out.count("\n") == code.count("\n")
    assert "q//w" not in out and "int b;" in out


def test_compare_modes():
    assert runner.outputs_match("DBEACF\r\n", "DBEACF\n", "trim")
    assert runner.outputs_match("1 2  \n\n\n", "1 2\n", "trim")
    assert not runner.outputs_match("1 2  \n", "1 2\n", "exact")
    assert runner.outputs_match("1\n2   3", "1 2 3\n", "tokens")
    assert not runner.outputs_match("1 2", "1 3", "tokens")


def test_local_settings_override(tmp_path):
    (tmp_path / "settings.toml").write_text('active_pack = "x"\n[coderun]\ngcc_dir = ""\nmemory_mb = 256\n', encoding="utf-8")
    gcc_dir = (tmp_path / "gcc/bin").as_posix()
    (tmp_path / "settings.local.toml").write_text(f'[coderun]\ngcc_dir = "{gcc_dir}"\n', encoding="utf-8")
    raw = load_raw_settings(tmp_path)
    assert raw["active_pack"] == "x"
    assert raw["coderun"] == {"gcc_dir": gcc_dir, "memory_mb": 256}


def test_clean_compile_output():
    out = runner.clean_compile_output(
        "C:/Users/x/AppData/Local/Temp/ccAbc.o:main.cpp:(.text+0x1a): undefined reference to `f()'\n"
        "D:/Program Files/gcc/bin/../lib/gcc/x86_64-w64-mingw32/16.2.0/../../../../x86_64-w64-mingw32/bin/ld.exe: oops\n"
        "main.cpp:3:5: error: 'x' was not declared in this scope; a/b/c\n"
    )
    assert "Users" not in out and "ccAbc.o:main.cpp" in out
    assert out.splitlines()[1].startswith("ld.exe: oops")
    assert "a/b/c" in out
    many = "\n".join(f"line {i}" for i in range(100))
    assert len(runner.clean_compile_output(many).splitlines()) == runner.MAX_COMPILE_LINES + 1


# ---------------------------------------------------------------- 编译运行
@needs_gcc
def test_hello_c():
    r = runner.run(HELLO_C, "c", "")
    assert r.status == "ok", r
    assert r.stdout == "hello\n" and r.exit_code == 0 and not r.truncated


@needs_gcc
def test_textbook_53_inorder():
    r = runner.run(TEXTBOOK_53, "cpp", "ABD##E##C#F##\n")
    assert r.status == "ok", r
    assert r.stdout.strip() == "DBEACF"


@needs_gcc
def test_chinese_output():
    r = runner.run('#include <iostream>\nint main(){ std::cout << "中序遍历：DBEACF" << std::endl; }\n', "cpp", "")
    assert r.status == "ok" and r.stdout == "中序遍历：DBEACF\n"


@needs_gcc
def test_c_vs_cpp_malloc_cast():
    code = "#include <stdlib.h>\nint main(void){ int *p = malloc(sizeof(int) * 4); p[0] = 1; free(p); return 0; }\n"
    assert runner.run(code, "c", "").status == "ok"
    r = runner.run(code, "cpp", "")
    assert r.status == "compile_error" and 2 in r.error_lines


@needs_gcc
def test_compile_error_line_number():
    code = "#include <stdio.h>\nint main(void){\n    int a = 1\n    printf(\"%d\\n\", a);\n    return 0;\n}\n"
    r = runner.run(code, "c", "")
    assert r.status == "compile_error"
    assert "main.c:3" in r.compile_output or "main.c:4" in r.compile_output
    assert set(r.error_lines) & {3, 4}
    assert "第" in r.message and "行" in r.message
    assert "coderun" not in r.compile_output and ":\\" not in r.compile_output


@needs_gcc
def test_stdin_eof_does_not_hang():
    code = "#include <stdio.h>\nint main(void){ int c, n = 0; while ((c = getchar()) != EOF) n++; printf(\"%d\\n\", n); return 0; }\n"
    r = runner.run(code, "c", "abc\n")
    assert r.status == "ok" and r.stdout.strip() == "4"
    r = runner.run("#include <stdio.h>\nint main(void){ int x; scanf(\"%d\", &x); return 0; }\n", "c", "")
    assert r.status == "ok"


@needs_gcc
def test_infinite_loop_timeout():
    t0 = time.monotonic()
    r = runner.run("int main(void){ volatile unsigned long x = 0; for(;;) x++; }\n", "c", "")
    assert r.status == "timeout", r
    assert "超时" in r.message
    assert time.monotonic() - t0 < 15


@needs_gcc
def test_null_pointer_segfault():
    t0 = time.monotonic()
    r = runner.run('#include <stdio.h>\nint main(void){ puts("before"); fflush(stdout); *(volatile int*)0 = 1; return 0; }\n', "c", "")
    assert r.status == "runtime_error", r
    if sys.platform == "win32":
        assert r.exit_code == 0xC0000005
    else:  # Linux / macOS：被 SIGSEGV（macOS 有时是 SIGBUS）结束，退出码为负的信号值
        assert r.exit_code in (-signal.SIGSEGV, -getattr(signal, "SIGBUS", signal.SIGSEGV))
    assert "段错误" in r.message
    assert r.stdout == "before\n"
    assert time.monotonic() - t0 < 10  # 没有被崩溃对话框挂住


@needs_gcc
def test_stack_overflow():
    code = "#include <stdio.h>\nint f(int n){ volatile char b[64]; b[0]=(char)n; return n==0?0:f(n-1)+b[0]; }\nint main(void){ printf(\"%d\\n\", f(1000000)); return 0; }\n"
    r = runner.run(code, "c", "")
    assert r.status == "runtime_error" and "栈溢出" in r.message


@needs_gcc
def test_memory_limit():
    code = (
        "#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n"
        "int main(void){ int mb; scanf(\"%d\", &mb); size_t n = (size_t)mb << 20; char *p = (char*)malloc(n);"
        " memset(p, 1, n); printf(\"%d\\n\", p[n / 2]); return 0; }\n"
    )
    r = runner.run(code, "c", "1024\n")
    assert r.status == "memory_limit", r
    assert "内存" in r.message
    assert runner.run(code, "c", "16\n").status == "ok"  # 16 MB 没问题


@needs_gcc
def test_output_limit():
    code = "#include <stdio.h>\nint main(void){ for (int i = 0; i < 1000000; i++) puts(\"0123456789abcde\"); return 0; }\n"
    r = runner.run(code, "c", "")
    assert r.status == "output_limit" and r.truncated
    assert len(r.stdout.encode()) <= 64 * 1024


@needs_gcc
def test_rejected_by_precheck():
    r = runner.run('#include <stdlib.h>\nint main(void){ system("dir"); return 0; }\n', "c", "")
    assert r.status == "rejected" and "system" in r.message and r.compile_output == ""


@needs_gcc
def test_judge_with_hidden_cases():
    jr = runner.judge(TEXTBOOK_53, "cpp", TESTS_53, "trim")
    assert jr.status == "ok" and jr.passed == jr.total == 3
    d = jr.to_dict()
    visible, hidden = d["cases"][0], d["cases"][2]
    assert visible["got"].strip() == "DBEACF" and visible["expected"] == "DBEACF\n" and visible["stdin"]
    assert hidden["hidden"] is True and hidden["ok"] is True
    assert "stdin" not in hidden and "expected" not in hidden and "got" not in hidden

    bad = runner.judge(WRONG_53, "cpp", TESTS_53, "trim")
    assert bad.status == "ok" and bad.passed == 1 and bad.total == 3  # 只有根的那个碰巧对
    assert bad.cases[0].ok is False and bad.cases[0].message == "输出与期望不一致。"

    ce = runner.judge("int main( {", "cpp", TESTS_53)
    assert ce.status == "compile_error" and ce.passed == 0 and ce.total == 3 and ce.cases == []


@needs_gcc
def test_expected_outputs_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "CACHE_FILE", tmp_path / "cache.json")
    tests = [{"name": "a", "stdin": "ABD##E##C#F##\n"}, {"name": "b", "stdin": "A##\n"}]
    assert runner.expected_outputs(TEXTBOOK_53, "cpp", tests) == ["DBEACF\n", "A\n"]

    def boom(*_a, **_k):
        raise AssertionError("命中缓存时不应再编译")

    monkeypatch.setattr(runner, "_compile_unlocked", boom)
    assert runner.expected_outputs(TEXTBOOK_53, "cpp", tests) == ["DBEACF\n", "A\n"]


@needs_gcc
def test_expected_outputs_bad_solution(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "CACHE_FILE", tmp_path / "cache.json")
    with pytest.raises(runner.CodeRunError, match="编译"):
        runner.expected_outputs("int main( {", "cpp", [{"stdin": ""}])
    crash = "int main(){ *(volatile int*)0 = 1; }\n"
    with pytest.raises(runner.CodeRunError, match="运行失败"):
        runner.expected_outputs(crash, "cpp", [{"name": "x", "stdin": ""}])


@needs_gcc
def test_busy_when_queue_full(monkeypatch):
    cfg = runner._cfg().model_copy(update={"max_concurrency": 1, "queue_timeout_s": 0.2})
    monkeypatch.setattr(runner, "_cfg", lambda: cfg)
    sem = runner._semaphore()
    assert sem.acquire(timeout=1)
    try:
        r = runner.run(HELLO_C, "c", "")
        assert r.status == "busy" and "稍后" in r.message
        assert runner.judge(HELLO_C, "c", [{"stdin": ""}]).status == "busy"
    finally:
        sem.release()
    assert runner.run(HELLO_C, "c", "").status == "ok"


def test_unavailable_without_compiler(monkeypatch, tmp_path):
    cfg = CoderunConfig(gcc_dir=str(tmp_path / "missing"))
    monkeypatch.setattr(runner, "_cfg", lambda: cfg)
    assert runner.available() is False
    r = runner.run(HELLO_C, "c", "")
    assert r.status == "unavailable"


# ---------------------------------------------------------------- 接口
@needs_gcc
def test_api_code_run(client):
    r = client.post("/api/code/run", json={"code": TEXTBOOK_53, "lang": "cpp", "stdin": "ABD##E##C#F##\n"})
    assert r.status_code == 200
    d = r.json()
    for k in ("status", "exit_code", "stdout", "stderr", "time_ms", "truncated", "message", "compile_output"):
        assert k in d
    assert d["status"] == "ok" and d["stdout"].strip() == "DBEACF"
    assert client.post("/api/code/run", json={"code": HELLO_C, "lang": "java"}).status_code == 422
    info = client.get("/api/code/info").json()
    assert info["available"] is True and info["version"]


def _first_topic(client) -> tuple[str, str]:
    profile = client.get("/api/pack").json()["default_profile"]
    chapters = client.get(f"/api/pack/syllabus/{profile}").json()
    return profile, chapters[0]["topics"][0]["id"]


def _add_lab_artifact(session_id: str, art: dict) -> None:
    db = dbbase.get_session_factory()()
    try:
        db.add(Message(session_id=session_id, seq=5, role="assistant", content="右边是编程题。", artifacts=[art]))
        db.commit()
    finally:
        db.close()


@needs_gcc
def test_api_code_submit(client, fake_llm):
    profile, topic = _first_topic(client)
    s = client.post("/api/sessions", json={"profile_id": profile, "topic_id": topic}).json()
    lab = {
        "id": "lab00001",
        "kind": "html",
        "title": "补全中序遍历",
        "html": "<p>lab</p>",
        "meta": {"modality": "codelab", "topic_id": topic},
        "data": {
            "lab_id": "inorder-complete",
            "lang": "cpp",
            "private": {"tests": TESTS_53, "compare": "trim"},
        },
    }
    _add_lab_artifact(s["id"], lab)
    _add_lab_artifact(s["id"], {"id": "quiz0001", "kind": "html", "title": "练习", "meta": {"modality": "game"}})

    r = client.post("/api/code/submit", json={"session_id": s["id"], "artifact_id": "lab00001", "code": TEXTBOOK_53})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["passed"] == d["total"] == 3 and d["status"] == "ok"
    assert "stdin" not in d["cases"][2] and d["cases"][2]["hidden"] is True
    assert d["mastery"]["after"] > d["mastery"]["before"]
    assert "lesson" in d and d["lesson"] is not None

    # 错误答案：通过 1 / 3，也记事件
    d2 = client.post("/api/code/submit", json={"session_id": s["id"], "artifact_id": "lab00001", "code": WRONG_53}).json()
    assert d2["passed"] == 1 and d2["total"] == 3
    # 编译不过：不记事件
    d3 = client.post("/api/code/submit", json={"session_id": s["id"], "artifact_id": "lab00001", "code": "int main( {"}).json()
    assert d3["status"] == "compile_error" and d3["mastery"] is None and "event_id" not in d3

    events = [e for e in client.get("/api/learner/events").json() if e["kind"] == "code_result"]
    assert len(events) == 2
    payloads = sorted((e["payload"]["passed"], e["payload"]["total"]) for e in events)
    assert payloads == [(1, 3), (3, 3)]
    assert all(e["payload"]["lab_id"] == "inorder-complete" and e["topic_id"] == topic for e in events)

    # 不是编程题 / 不存在 / 别人的会话
    assert client.post("/api/code/submit", json={"session_id": s["id"], "artifact_id": "quiz0001", "code": "x"}).status_code == 404
    assert client.post("/api/code/submit", json={"session_id": s["id"], "artifact_id": "nope", "code": "x"}).status_code == 404
    assert client.post("/api/code/submit", json={"session_id": "nope", "artifact_id": "lab00001", "code": "x"}).status_code == 404
