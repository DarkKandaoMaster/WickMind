"""C / C++ / Python 运行器：预检 → 编译（Python = 语法检查）→ 受限运行 → 判题（方案 §6.3、三语言契约 §2）。

所有对外函数都是同步阻塞的，FastAPI 路由里用 asyncio.to_thread 调。

    compile_source(code, lang) -> CompileResult       编译到 data/coderun/<uuid>/prog.exe（Python：写 main.py + 语法检查）；
                                                      结果的 argv 是运行命令，调用方负责 cleanup(result.workdir)
    run_program(cr | exe | argv, stdin, limits=None) -> RunResult  在 Job Object 里跑一次
    run(code, lang, stdin) -> RunResult                预检 + 编译 + 运行 + 清理（/api/code/run）
    judge(code, lang, tests, compare) -> JudgeResult   编译一次，逐个用例运行比较（/api/code/submit）
    expected_outputs(solution, lang, tests) -> list[str]  参考答案跑出期望输出（带缓存，编程生成器 / verify_labs 用）
    available(lang=None) / gcc_version() / python_exe() / python_version() / info()

语言 id：c / cpp / py（norm_lang 另接受 c++ / python / python3 等写法）。
Python：解释器 = settings [coderun] python_exe（空 = 后端自己的解释器）；"编译"= 子进程里 compile() 做语法检查；
运行 = python -I -B -u -X utf8 main.py（-I 隔离模式会忽略 PYTHON* 环境变量，所以 UTF-8 靠 -X utf8），
时间上限 = C 的 × python_time_factor；traceback 里的绝对路径清洗成 main.py，error_lines 取自 traceback。

status ∈ ok | compile_error | runtime_error | timeout | memory_limit | output_limit | rejected | busy | unavailable
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path, PureWindowsPath

from ..config import DATA_DIR, CoderunConfig, get_settings
from . import messages
from .precheck import precheck, precheck_python
from .winjob import IS_WINDOWS, Limits, RawRun, run_limited

WORK_ROOT = DATA_DIR / "coderun"
CACHE_FILE = DATA_DIR / "coderun-cache.json"
MAX_COMPILE_LINES = 60
CASE_FIELD_LIMIT = 2048  # 非隐藏用例回包里 stdin / expected / got 各截 2 KB
EXE_NAME = "prog.exe" if IS_WINDOWS else "prog"
_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0

COMPARE_MODES = ("exact", "trim", "tokens")
LANGS = ("c", "cpp", "py")
PY_SOURCE = "main.py"
# Python 运行参数：-I 隔离（不加脚本目录 / 用户 site-packages，忽略 PYTHON* 环境变量）、-B 不写 .pyc、
# -u 不缓冲（崩溃 / 超时前的输出不丢）、-X utf8 标准输入输出用 UTF-8
PY_FLAGS = ["-I", "-B", "-u", "-X", "utf8"]
PY_ENV = {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
# 语法检查：子进程里 compile()（比 ast.parse 多查 return / break 位置等），失败把 SyntaxError 的标准格式写到 stdout
_PY_SYNTAX_CHECK = (
    "import sys, traceback\n"
    "src = open('main.py', 'rb').read()\n"
    "try:\n"
    "    compile(src, 'main.py', 'exec', dont_inherit=True)\n"
    "except SyntaxError as e:\n"
    "    sys.stdout.write(''.join(traceback.format_exception_only(type(e), e)))\n"
    "    sys.exit(1)\n"
    "except (ValueError, RecursionError, MemoryError, OverflowError) as e:\n"
    "    sys.stdout.write('SyntaxError: %s: %s\\n' % (type(e).__name__, e))\n"
    "    sys.exit(1)\n"
)


class CodeRunError(RuntimeError):
    """参考答案跑不通 / 编译器不可用等（expected_outputs 用）。"""


class BusyError(RuntimeError):
    pass


# ---------------------------------------------------------------- 结果数据类
@dataclass
class CompileResult:
    status: str                    # ok | compile_error | rejected | unavailable | busy
    output: str = ""               # 编译器输出 / Python 语法检查输出（已清洗路径、最多 60 行）
    message: str = ""
    time_ms: int = 0
    exe: str | None = None         # C / C++：prog.exe；Python：main.py
    workdir: str | None = None
    error_lines: list[int] = field(default_factory=list)
    argv: list[str] = field(default_factory=list)   # 运行命令：C/C++ = [exe]；Python = [python, -I, -B, -u, -X, utf8, main.py]
    lang: str = "cpp"

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("exe", "workdir", "argv"):
            d.pop(k, None)
        return d


@dataclass
class RunResult:
    status: str
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    time_ms: int = 0
    truncated: bool = False
    message: str = ""
    compile_output: str = ""
    compile_ms: int = 0
    error_lines: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CaseResult:
    name: str
    ok: bool
    status: str
    time_ms: int = 0
    hidden: bool = False
    message: str = ""
    stdin: str | None = None
    expected: str | None = None
    got: str | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        if self.hidden:
            for k in ("stdin", "expected", "got"):
                d.pop(k, None)
        return d


@dataclass
class JudgeResult:
    passed: int
    total: int
    cases: list[CaseResult] = field(default_factory=list)
    compile_output: str = ""
    status: str = "ok"             # ok（编译通过，已逐个判）| compile_error | rejected | busy | unavailable
    message: str = ""
    error_lines: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "total": self.total,
            "cases": [c.to_dict() for c in self.cases],
            "compile_output": self.compile_output,
            "status": self.status,
            "message": self.message,
            "error_lines": self.error_lines,
        }


# ---------------------------------------------------------------- 工具链
def _cfg() -> CoderunConfig:
    return get_settings().coderun


def norm_lang(lang: str | None) -> str:
    v = (lang or "cpp").strip().lower()
    if v in ("c",):
        return "c"
    if v in ("cpp", "c++", "cxx", "cc"):
        return "cpp"
    if v in ("py", "python", "python3", "py3"):
        return "py"
    raise ValueError(f"不支持的语言：{lang}（只支持 c / cpp / py）")


@lru_cache(maxsize=8)
def _toolchain(gcc_dir: str) -> dict | None:
    """{gcc, gxx, bin, major}；找不到返回 None。"""
    exe = ".exe" if IS_WINDOWS else ""
    if sys.platform == "darwin" and PureWindowsPath(gcc_dir).drive:
        gcc_dir = ""
    if gcc_dir:
        d = Path(gcc_dir)
        gcc, gxx = d / f"gcc{exe}", d / f"g++{exe}"
        if not (gcc.exists() and gxx.exists()):
            return None
        gcc_s, gxx_s = str(gcc), str(gxx)
    else:
        gcc_s, gxx_s = shutil.which("gcc"), shutil.which("g++")
        if not (gcc_s and gxx_s):
            return None
    try:
        out = subprocess.run(
            [gxx_s, "-dumpversion"], capture_output=True, text=True, timeout=20, creationflags=_NO_WINDOW
        ).stdout.strip()
        ver = subprocess.run(
            [gxx_s, "--version"], capture_output=True, text=True, timeout=20, creationflags=_NO_WINDOW
        ).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        major = int(out.split(".")[0])
    except ValueError:
        major = 0
    return {"gcc": gcc_s, "gxx": gxx_s, "bin": str(Path(gxx_s).parent), "major": major, "version": ver[0] if ver else out}


def toolchain() -> dict | None:
    return _toolchain(_cfg().gcc_dir)


def python_exe() -> str | None:
    """学生 Python 程序用的解释器路径；配置的文件不存在返回 None。

    空配置 = 后端自己的解释器。venv 里的 python.exe 是个转发器（会再起一个真解释器，过不了 Job 的"活动进程数 = 1"），
    所以优先用 sys._base_executable（conda / 普通安装时与 sys.executable 相同）。
    """
    cfg = (_cfg().python_exe or "").strip()
    if sys.platform == "darwin" and PureWindowsPath(cfg).drive:
        cfg = ""
    if cfg:
        return cfg if Path(cfg).is_file() else None
    exe = getattr(sys, "_base_executable", None) or sys.executable
    if not exe or not Path(exe).is_file():
        exe = sys.executable
    return exe if exe and Path(exe).is_file() else None


@lru_cache(maxsize=8)
def _python_version(exe: str) -> str | None:
    try:
        out = subprocess.run(
            [exe, "-I", "-c", "import sys; print(sys.version.split()[0])"],
            capture_output=True, text=True, timeout=20, creationflags=_NO_WINDOW,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return f"Python {out}" if out else None


def python_version() -> str | None:
    exe = python_exe()
    return _python_version(exe) if exe else None


def available(lang: str | None = None) -> bool:
    """不带参数 = C/C++ 编译器可用（兼容老调用）；带语言：py 看解释器在不在，c / cpp 看编译器。"""
    if lang is None:
        return toolchain() is not None
    try:
        lang = norm_lang(lang)
    except ValueError:
        return False
    if lang == "py":
        return python_exe() is not None
    return toolchain() is not None


def gcc_version() -> str | None:
    tc = toolchain()
    return tc["version"] if tc else None


def _diag_flags(major: int) -> list[str]:
    if major >= 11:
        return ["-fdiagnostics-plain-output", "-fno-diagnostics-color"]
    # GCC 10 及以前没有 -fdiagnostics-plain-output
    return ["-fno-diagnostics-show-caret", "-fdiagnostics-color=never"]


def compile_command(tc: dict, lang: str, link: str) -> list[str]:
    diag = (["-fno-caret-diagnostics", "-fno-color-diagnostics"]
            if "clang" in tc["version"].lower() else _diag_flags(tc["major"]))
    if lang == "c":
        cmd = [tc["gcc"], "-std=c11", "-O1", *diag]
        src = "main.c"
    else:
        cmd = [tc["gxx"], "-std=c++14", "-O1", *diag]
        src = "main.cpp"
    if link == "static" and sys.platform != "darwin":
        cmd.append("-static")
    cmd += ["-o", EXE_NAME, src]
    if lang == "c" and not IS_WINDOWS:
        cmd.append("-lm")
    return cmd


def _env_with_bin(bin_dir: str, extra: dict | None = None) -> dict:
    env = dict(os.environ)
    env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
    if extra:
        env.update(extra)
    return env


# ---------------------------------------------------------------- 并发
_SEM_LOCK = threading.Lock()
_SEM: tuple[int, threading.BoundedSemaphore] | None = None


def _semaphore() -> threading.BoundedSemaphore:
    global _SEM
    n = max(1, int(_cfg().max_concurrency))
    with _SEM_LOCK:
        if _SEM is None or _SEM[0] != n:
            _SEM = (n, threading.BoundedSemaphore(n))
        return _SEM[1]


@contextmanager
def _slot():
    sem = _semaphore()
    if not sem.acquire(timeout=float(_cfg().queue_timeout_s)):
        raise BusyError(messages.STATUS_MESSAGES["busy"])
    try:
        yield
    finally:
        sem.release()


# ---------------------------------------------------------------- 编译
# 绝对路径的目录部分（行首或空白 / 引号 / 括号之后才算路径开头，免得误伤 a/b/c 这类表达式）
_ABS_DIR_RE = re.compile(r"(?<![^\s'\"`(])(?:[A-Za-z]:)?[\\/](?:[^\\/\s:'\"`]+[\\/])+")


def clean_compile_output(text: str, workdir: str | None = None) -> str:
    """去掉绝对路径（工作目录、编译器安装目录、临时 .o），最多 60 行。"""
    roots = [workdir] if workdir else []
    tc = toolchain()
    if tc:
        roots.append(str(Path(tc["bin"]).parent))  # 编译器安装目录（可能带空格、逗号，正则切不干净，先整段替换）
    for root in roots:
        for w in {root, root.replace("\\", "/")}:
            text = re.sub(re.escape(w) + r"[\\/]?", "", text, flags=re.IGNORECASE)
    # bin/../lib/gcc/…/bin/ld.exe: → ld.exe:
    text = re.sub(
        r"(?<![^\s'\"`(])(?:[A-Za-z]:)?[^:'\"`\n]*?[\\/]((?:ld|collect2|as|cc1plus|cc1)(?:\.exe)?)(?=:)", r"\1", text
    )
    text = _ABS_DIR_RE.sub("", text)
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) > MAX_COMPILE_LINES:
        more = len(lines) - MAX_COMPILE_LINES
        lines = lines[:MAX_COMPILE_LINES] + [f"……（还有 {more} 行，已省略）"]
    return "\n".join(lines)


def clean_python_text(text: str, workdir: str | None = None) -> str:
    """Python 的 traceback / 语法检查输出：工作目录前缀去掉（File "…\\main.py" → File "main.py"），
    解释器安装目录去掉（标准库路径只剩 Lib\\xxx.py），不暴露服务器目录结构。"""
    roots = [workdir] if workdir else []
    exe = python_exe()
    if exe:
        roots.append(str(Path(exe).parent))
    for root in roots:
        for w in {root, root.replace("\\", "/")}:
            text = re.sub(re.escape(w) + r"[\\/]?", "", text, flags=re.IGNORECASE)
    return text


def _new_workdir() -> Path:
    d = WORK_ROOT / uuid.uuid4().hex
    d.mkdir(parents=True, exist_ok=False)
    return d


def cleanup(workdir: str | Path | None) -> None:
    """删掉一次运行的工作目录（产品运行时行为；keep_workdirs=true 时保留）。exe 可能还被杀毒软件占着，重试几次。"""
    if not workdir or _cfg().keep_workdirs:
        return
    p = Path(workdir)
    if p.parent != WORK_ROOT:  # 只删自己建的 data/coderun/<uuid>/
        return
    for _ in range(5):
        shutil.rmtree(p, ignore_errors=True)
        if not p.exists():
            return
        time.sleep(0.2)


def _kill_tree(pid: int) -> None:
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, creationflags=_NO_WINDOW)
    else:  # pragma: no cover
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def _py_env(workdir: Path | str | None = None) -> dict:
    env = dict(os.environ)
    for k in [k for k in env if k.upper().startswith("PYTHON")]:
        env.pop(k)  # 后端自己的 PYTHONPATH 等不传给学生程序（-I 本来也忽略）
    env.update(PY_ENV)
    if workdir:
        env.update({"TMP": str(workdir), "TEMP": str(workdir)})
    return env


def _python_check_unlocked(code: str) -> CompileResult:
    """Python 的"编译"：预检 + 写 main.py + 子进程语法检查。"""
    reason = precheck_python(code)
    if reason:
        return CompileResult(status="rejected", message=reason, lang="py")
    exe = python_exe()
    if exe is None:
        return CompileResult(status="unavailable", message=messages.UNAVAILABLE_PY, lang="py")
    cfg = _cfg()
    wd = _new_workdir()
    src = wd / PY_SOURCE
    src.write_text(code, encoding="utf-8")
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        [exe, *PY_FLAGS, "-c", _PY_SYNTAX_CHECK], cwd=str(wd), env=_py_env(wd),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=_NO_WINDOW,
    )
    try:
        out, _ = proc.communicate(timeout=float(cfg.compile_timeout_s))
        timed_out = False
    except subprocess.TimeoutExpired:
        _kill_tree(proc.pid)
        out, _ = proc.communicate()
        timed_out = True
    ms = int((time.perf_counter() - t0) * 1000)
    text = clean_compile_output(clean_python_text(out.decode("utf-8", "replace"), str(wd)))
    if timed_out:
        return CompileResult(
            status="compile_error", output=text, time_ms=ms, workdir=str(wd), lang="py",
            message=f"语法检查超时（超过 {cfg.compile_timeout_s:g} 秒）：代码可能太复杂了。",
        )
    if proc.returncode != 0:
        return CompileResult(
            status="compile_error", output=text, time_ms=ms, workdir=str(wd), lang="py",
            message=messages.py_syntax_summary(text), error_lines=messages.py_error_lines(text),
        )
    return CompileResult(
        status="ok", output=text, time_ms=ms, exe=str(src), workdir=str(wd), lang="py",
        argv=[exe, *PY_FLAGS, PY_SOURCE],
    )


def _compile_unlocked(code: str, lang: str) -> CompileResult:
    if lang == "py":
        return _python_check_unlocked(code)
    reason = precheck(code)
    if reason:
        return CompileResult(status="rejected", message=reason, lang=lang)
    tc = toolchain()
    if tc is None:
        return CompileResult(status="unavailable", message=messages.STATUS_MESSAGES["unavailable"], lang=lang)
    cfg = _cfg()
    wd = _new_workdir()
    src = wd / ("main.c" if lang == "c" else "main.cpp")
    src.write_text(code, encoding="utf-8")
    cmd = compile_command(tc, lang, cfg.link)
    env = _env_with_bin(tc["bin"], {"TMP": str(wd), "TEMP": str(wd), "LC_ALL": "C", "LANG": "C"})
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        cmd, cwd=str(wd), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=_NO_WINDOW
    )
    try:
        out, _ = proc.communicate(timeout=float(cfg.compile_timeout_s))
        timed_out = False
    except subprocess.TimeoutExpired:
        _kill_tree(proc.pid)
        out, _ = proc.communicate()
        timed_out = True
    ms = int((time.perf_counter() - t0) * 1000)
    text = clean_compile_output(out.decode("utf-8", "replace"), str(wd))
    exe = wd / EXE_NAME
    if timed_out:
        return CompileResult(
            status="compile_error", output=text, time_ms=ms, workdir=str(wd), lang=lang,
            message=f"编译超时（超过 {cfg.compile_timeout_s:g} 秒）：代码可能太复杂了。",
        )
    if proc.returncode != 0 or not exe.exists():
        return CompileResult(
            status="compile_error", output=text, time_ms=ms, workdir=str(wd), lang=lang,
            message=messages.compile_summary(text), error_lines=messages.error_lines(text),
        )
    return CompileResult(
        status="ok", output=text, time_ms=ms, exe=str(exe), workdir=str(wd), lang=lang, argv=[str(exe)]
    )


def compile_source(code: str, lang: str = "cpp") -> CompileResult:
    """预检 + 编译（占一个并发名额）。成功时 exe / workdir 有值，用完调 cleanup(result.workdir)。"""
    lang = norm_lang(lang)
    try:
        with _slot():
            return _compile_unlocked(code, lang)
    except BusyError as e:
        return CompileResult(status="busy", message=str(e), lang=lang)


# ---------------------------------------------------------------- 运行
def _time_factor(lang: str) -> float:
    if lang != "py":
        return 1.0
    return max(1.0, float(_cfg().python_time_factor or 1.0))


def default_limits(wall_s: float | None = None, lang: str = "cpp") -> Limits:
    """运行限制。wall_s 是 C 口径的墙钟（None = 配置值）；lang=py 时墙钟与 CPU 都乘 python_time_factor。"""
    cfg = _cfg()
    lang = norm_lang(lang)
    env = None
    if lang == "py":
        env = _py_env()
    elif cfg.link != "static":
        tc = toolchain()
        if tc:
            env = _env_with_bin(tc["bin"])
    f = _time_factor(lang)
    return Limits(
        wall_s=float(wall_s if wall_s is not None else cfg.run_timeout_s) * f,
        cpu_s=float(cfg.cpu_time_s) * f,
        memory_mb=int(cfg.memory_mb),
        output_kb=int(cfg.output_kb),
        env=env,
    )


def limits_for(lang: str, time_limit_ms: int | None = None) -> Limits:
    """判题 / 期望输出用的限制：题目 time_limit_ms（不超过配置墙钟）× 语言系数。"""
    return default_limits(_wall_for(time_limit_ms), lang)


def _decode(b: bytes) -> str:
    return b.decode("utf-8", "replace").replace("\r\n", "\n")


def classify(raw: RawRun, limits: Limits) -> RunResult:
    """把原始运行结果翻译成 status + 中文说明。"""
    res = RunResult(
        status="ok",
        exit_code=raw.exit_code,
        stdout=_decode(raw.stdout),
        stderr=_decode(raw.stderr),
        time_ms=raw.time_ms,
        truncated=raw.output_hit,
    )
    code = (raw.exit_code or 0) & 0xFFFFFFFF
    notes: list[str] = []
    if raw.process_limit_hit:
        notes.append("程序试图启动别的程序，已被阻止。")
    if raw.start_error:
        res.status, res.message = "runtime_error", raw.start_error
        return res
    if raw.output_hit:
        res.status = "output_limit"
        res.message = f"输出超过 {limits.output_kb} KB，已截断并结束程序：检查循环是否在不停地打印。"
    elif raw.wall_timeout or raw.cpu_timeout or code == messages.CPU_QUOTA_EXIT_CODE:
        res.status = "timeout"
        res.message = f"运行超时（超过 {limits.wall_s:g} 秒）：程序可能陷入了死循环，或者在等待更多输入。"
    elif raw.memory_hit and code != 0:
        res.status = "memory_limit"
        res.message = f"内存超限：程序申请的内存超过了 {limits.memory_mb} MB（申请失败后{messages.exit_code_message(raw.exit_code)}）"
    elif code != 0:
        res.status = "runtime_error"
        res.message = messages.exit_code_message(raw.exit_code)
    else:
        res.message = messages.STATUS_MESSAGES["ok"]
        if raw.memory_hit:
            notes.append(f"注意：程序有一次申请内存超过了 {limits.memory_mb} MB，被拒绝了。")
    if notes:
        res.message = (res.message + " " + " ".join(notes)).strip()
    return res


def _python_runtime(res: RunResult, workdir: str | None) -> RunResult:
    """Python 运行结果的后处理：stderr 里的路径清洗；运行时报错用 traceback 给行号与中文说明。"""
    res.stderr = clean_python_text(res.stderr, workdir)
    if res.status == "runtime_error":
        res.error_lines = messages.py_error_lines(res.stderr, last_first=True)
        res.message = messages.py_runtime_summary(res.stderr, res.exit_code)
    elif res.status == "memory_limit":
        res.error_lines = messages.py_error_lines(res.stderr, last_first=True)
        res.message = (
            f"内存超限：程序申请的内存超过了上限（MemoryError）"
            + (f"，出错在第 {res.error_lines[0]} 行。" if res.error_lines else "。")
        )
    return res


def run_program(
    exe: "str | list[str] | CompileResult",
    stdin: str = "",
    limits: Limits | None = None,
    *,
    cwd: str | None = None,
    lang: str | None = None,
) -> RunResult:
    """在限制下跑一次已编译好的程序（不占并发名额，调用方自己控制）。

    exe 可以是 compile_source 的结果（推荐：按它的 argv / workdir / lang 跑，Python 也行）、
    exe 路径（C / C++ 老写法），或 argv 列表（cwd 默认 argv[0] 所在目录）。
    limits 为 None 时按语言取默认限制（Python 乘时间系数）。
    """
    if isinstance(exe, CompileResult):
        argv = list(exe.argv) or ([exe.exe] if exe.exe else [])
        cwd = cwd or exe.workdir
        lang = lang or exe.lang
    elif isinstance(exe, (list, tuple)):
        argv = [str(x) for x in exe]
    else:
        argv = [str(exe)]
    if not argv:
        return RunResult(status="runtime_error", message="没有可运行的程序。")
    lang = norm_lang(lang or "cpp")
    cwd = cwd or str(Path(argv[0]).parent)
    limits = limits or default_limits(lang=lang)
    data = (stdin or "").encode("utf-8")
    raw = run_limited(argv, data, limits, cwd=cwd)
    res = classify(raw, limits)
    if lang == "py":
        res = _python_runtime(res, cwd)
    return res


def _compile_failed_run(cr: CompileResult) -> RunResult:
    return RunResult(
        status=cr.status,
        message=cr.message or messages.STATUS_MESSAGES.get(cr.status, ""),
        compile_output=cr.output,
        compile_ms=cr.time_ms,
        error_lines=cr.error_lines,
    )


def run(code: str, lang: str = "cpp", stdin: str = "") -> RunResult:
    """/api/code/run：预检 + 编译 + 运行 + 清理。"""
    lang = norm_lang(lang)
    try:
        with _slot():
            cr = _compile_unlocked(code, lang)
            try:
                if not cr.ok:
                    return _compile_failed_run(cr)
                res = run_program(cr, stdin)
                res.compile_output = cr.output  # 警告也带回去
                res.compile_ms = cr.time_ms
                return res
            finally:
                cleanup(cr.workdir)
    except BusyError as e:
        return RunResult(status="busy", message=str(e))


# ---------------------------------------------------------------- 判题
def normalize_output(s: str, compare: str = "trim") -> str | list[str]:
    s = (s or "").replace("\r\n", "\n")
    if compare == "exact":
        return s
    if compare == "tokens":
        return s.split()
    lines = [ln.rstrip() for ln in s.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def outputs_match(got: str, expected: str, compare: str = "trim") -> bool:
    if compare not in COMPARE_MODES:
        compare = "trim"
    return normalize_output(got, compare) == normalize_output(expected, compare)


def _clip(s: str | None) -> str | None:
    if s is None:
        return None
    return s if len(s) <= CASE_FIELD_LIMIT else s[:CASE_FIELD_LIMIT] + "\n……（已截断）"


def _wall_for(time_limit_ms: int | None) -> float:
    cfg_wall = float(_cfg().run_timeout_s)
    if not time_limit_ms:
        return cfg_wall
    return min(cfg_wall, max(0.5, time_limit_ms / 1000))


def judge(
    code: str,
    lang: str,
    tests: list[dict],
    compare: str = "trim",
    time_limit_ms: int | None = None,
) -> JudgeResult:
    """编译一次，逐个用例运行比较。tests 元素：{name, stdin, expected, hidden?}。"""
    lang = norm_lang(lang)
    total = len(tests)
    try:
        with _slot():
            cr = _compile_unlocked(code, lang)
            try:
                if not cr.ok:
                    return JudgeResult(
                        passed=0, total=total, compile_output=cr.output, status=cr.status,
                        message=cr.message, error_lines=cr.error_lines,
                    )
                limits = limits_for(lang, time_limit_ms)
                cases: list[CaseResult] = []
                for i, t in enumerate(tests):
                    stdin = str(t.get("stdin") or "")
                    expected = str(t.get("expected") or "")
                    hidden = bool(t.get("hidden"))
                    r = run_program(cr, stdin, limits)
                    ok = r.status == "ok" and outputs_match(r.stdout, expected, compare)
                    msg = r.message if r.status != "ok" else ("" if ok else "输出与期望不一致。")
                    cases.append(
                        CaseResult(
                            name=str(t.get("name") or f"用例 {i + 1}"),
                            ok=ok,
                            status=r.status,
                            time_ms=r.time_ms,
                            hidden=hidden,
                            message=msg,
                            stdin=None if hidden else _clip(stdin),
                            expected=None if hidden else _clip(expected),
                            got=None if hidden else _clip(r.stdout),
                        )
                    )
                passed = sum(1 for c in cases if c.ok)
                return JudgeResult(
                    passed=passed, total=total, cases=cases, compile_output=cr.output, status="ok",
                    message=f"通过 {passed} / {total} 个用例。",
                )
            finally:
                cleanup(cr.workdir)
    except BusyError as e:
        return JudgeResult(passed=0, total=total, status="busy", message=str(e))


# ---------------------------------------------------------------- 期望输出（参考答案跑出来，带缓存）
_CACHE_LOCK = threading.Lock()


def _cache_key(lang: str, solution: str, stdin: str) -> str:
    return hashlib.sha1(f"{lang}\0{solution}\0{stdin}".encode("utf-8")).hexdigest()


def _load_cache() -> dict:
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(cache: dict) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_FILE.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, CACHE_FILE)


def expected_outputs(solution: str, lang: str, tests: list[dict], time_limit_ms: int | None = None) -> list[str]:
    """用参考答案跑出每个用例的期望输出（按 sha1(lang+solution+stdin) 缓存在 data/coderun-cache.json）。

    任何一个用例没跑通（编译失败 / 运行出错 / 超时 …）就抛 CodeRunError（带中文原因），不给学生一道坏题。
    """
    lang = norm_lang(lang)
    stdins = [str(t.get("stdin") or "") for t in tests]
    keys = [_cache_key(lang, solution, s) for s in stdins]
    with _CACHE_LOCK:
        cache = _load_cache()
    results: list[str | None] = [cache.get(k) for k in keys]
    if all(r is not None for r in results):
        return [r for r in results if r is not None]
    try:
        with _slot():
            cr = _compile_unlocked(solution, lang)
            try:
                if not cr.ok:
                    raise CodeRunError(f"参考答案没有通过编译（{cr.status}）：{cr.message}\n{cr.output}".strip())
                limits = limits_for(lang, time_limit_ms)
                for i, t in enumerate(tests):
                    if results[i] is not None:
                        continue
                    r = run_program(cr, stdins[i], limits)
                    if r.status != "ok":
                        name = t.get("name") or f"用例 {i + 1}"
                        raise CodeRunError(f"参考答案在用例「{name}」上运行失败（{r.status}）：{r.message}")
                    results[i] = r.stdout
            finally:
                cleanup(cr.workdir)
    except BusyError as e:
        raise CodeRunError(str(e)) from e
    with _CACHE_LOCK:
        cache = _load_cache()
        for k, r in zip(keys, results):
            cache[k] = r
        _save_cache(cache)
    return [r or "" for r in results]


def info() -> dict:
    """诊断信息（/api/code/info）。"""
    tc = toolchain()
    cfg = _cfg()
    py = python_exe()
    return {
        "available": tc is not None,       # C / C++ 编译器（老字段，含义不变）
        "version": tc["version"] if tc else None,
        "link": cfg.link,
        "langs": [lang for lang in LANGS if available(lang)],
        "python": {
            "available": py is not None,
            "version": _python_version(py) if py else None,
            "path": Path(py).name if py else None,   # 只给文件名，/api/code/info 不需要登录，不暴露绝对路径
            "time_factor": _time_factor("py"),
        },
        "limits": {
            "run_timeout_s": cfg.run_timeout_s,
            "cpu_time_s": cfg.cpu_time_s,
            "memory_mb": cfg.memory_mb,
            "output_kb": cfg.output_kb,
            "max_concurrency": cfg.max_concurrency,
        },
        "platform": sys.platform,
    }
