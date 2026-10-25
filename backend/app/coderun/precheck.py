"""编译前预检：代码大小 + 头文件 / 函数黑名单（C / C++），模块 / 内置函数黑名单（Python）。

不是安全沙盒（用户定了不做额外加固），只挡最常见的误用；兜底的是 Job Object（进程数 = 1 等）。
C / C++ 做法：先去掉注释（字符串保留，用来查 #include "x.h"），查头文件；再把字符串 / 字符字面量清空，查函数调用。
Python 做法（precheck_python）：ast 解析后遍历语法树查 import 与名字引用（字符串、注释里的不算）；
语法错误不在这里报，交给运行器的语法检查阶段（给行号）。
"""

from __future__ import annotations

import ast
import re

MAX_CODE_BYTES = 64 * 1024

# 头文件黑名单（小写比较；带不带路径前缀都算）
BANNED_HEADERS = {
    "windows.h", "windef.h", "winbase.h", "winuser.h", "winreg.h", "winsock.h", "winsock2.h", "ws2tcpip.h",
    "wininet.h", "winhttp.h", "urlmon.h", "process.h", "direct.h", "io.h", "shellapi.h", "shlobj.h",
    "tlhelp32.h", "psapi.h", "processthreadsapi.h", "libloaderapi.h", "conio.h", "dos.h",
    "unistd.h", "sys/socket.h", "netinet/in.h", "dlfcn.h", "spawn.h", "filesystem", "experimental/filesystem",
}

# 函数黑名单：名字 → 说明
_BANNED_FUNC_PATTERNS: list[tuple[str, str]] = [
    (r"_?w?system", "执行系统命令"),
    (r"_?w?popen", "执行系统命令"),
    (r"CreateProcess\w*", "创建新进程"),
    (r"CreateRemoteThread\w*", "操作其它进程"),
    (r"ShellExecute\w*", "执行外部程序"),
    (r"WinExec", "执行外部程序"),
    (r"LoadLibrary\w*", "加载动态库"),
    (r"GetProcAddress", "加载动态库"),
    (r"dlopen|dlsym", "加载动态库"),
    (r"fork|vfork", "创建新进程"),
    (r"_?w?exec(?:l|lp|le|lpe|v|vp|ve|vpe)", "执行外部程序"),
    (r"_?w?spawn(?:l|lp|le|lpe|v|vp|ve|vpe)", "执行外部程序"),
    (r"_?w?remove", "删除文件"),
    (r"_?w?unlink", "删除文件"),
    (r"_?w?rmdir", "删除目录"),
    (r"DeleteFile\w*|RemoveDirectory\w*", "删除文件"),
    (r"ExitWindows\w*|InitiateSystemShutdown\w*", "关机"),
]
# 成员调用（obj.remove(...) / p->remove(...)）不可能是 C 库函数，放行
_FUNC_RE = re.compile(r"(?<!\.)(?<!->)\b(" + "|".join(p for p, _ in _BANNED_FUNC_PATTERNS) + r")\s*\(")
_FUNC_REASONS = [(re.compile(rf"^(?:{p})$"), why) for p, why in _BANNED_FUNC_PATTERNS]
# 学生自己定义了同名函数（如链表的 remove）就不拦：只对这些"常见作自定义名"的放行
_USER_DEFINABLE = {"remove", "unlink"}

_INCLUDE_RE = re.compile(r"^[ \t]*#[ \t]*include[ \t]*[<\"]([^>\"\n]+)[>\"]", re.MULTILINE)
_INCLUDE_MACRO_RE = re.compile(r"^[ \t]*#[ \t]*include[ \t]*[A-Za-z_]", re.MULTILINE)
_TOKEN_PASTE_RE = re.compile(r"##")


def strip_comments(code: str, *, blank_strings: bool) -> str:
    """去掉 // 与 /* */ 注释（换成空格，保留换行以免行号错位）；blank_strings=True 时把字符串 / 字符字面量清空成 "" / ''。"""
    out: list[str] = []
    i, n = 0, len(code)
    while i < n:
        c = code[i]
        nxt = code[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = code.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
            continue
        if c == "/" and nxt == "*":
            j = code.find("*/", i + 2)
            seg = code[i : (n if j < 0 else j + 2)]
            out.append(" " + "\n" * seg.count("\n"))
            i = n if j < 0 else j + 2
            continue
        if c in "\"'":
            # 原始字符串 R"(...)" 简化处理：按普通字符串走，遇到转义跳过
            j = i + 1
            while j < n and code[j] != c and code[j] != "\n":
                j += 2 if code[j] == "\\" else 1
            lit = code[i : min(j + 1, n)]
            out.append(c + c if blank_strings else lit)
            i = j + 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _func_reason(name: str) -> str:
    for rx, why in _FUNC_REASONS:
        if rx.match(name):
            return why
    return "不允许使用"


def precheck(code: str) -> str | None:
    """通过返回 None；不通过返回中文原因（给学生看）。"""
    size = len(code.encode("utf-8"))
    if size > MAX_CODE_BYTES:
        return f"代码太长了（{size // 1024} KB），最多 {MAX_CODE_BYTES // 1024} KB。"
    if not code.strip():
        return "代码是空的。"

    no_comments = strip_comments(code, blank_strings=False)
    for m in _INCLUDE_RE.finditer(no_comments):
        header = m.group(1).strip().replace("\\", "/").lower()
        base = header.rsplit("/", 1)[-1]
        if header in BANNED_HEADERS or base in BANNED_HEADERS:
            return f"不允许包含头文件 <{m.group(1).strip()}>：练习只需要标准 C / C++ 库（stdio.h、stdlib.h、string.h、iostream 等）。"
    if _INCLUDE_MACRO_RE.search(no_comments):
        return "不允许用宏来写 #include，请直接写头文件名。"

    bare = strip_comments(code, blank_strings=True)
    if _TOKEN_PASTE_RE.search(bare):
        return "不允许使用 ## 拼接标识符。"
    for m in _FUNC_RE.finditer(bare):
        name = m.group(1)
        if name in _USER_DEFINABLE and _defines(bare, name):
            continue
        return f"不允许调用 {name}()（{_func_reason(name)}）：练习程序只能读标准输入、写标准输出。"
    return None


def _defines(code: str, name: str) -> bool:
    """代码里是否自己定义了函数 name（有函数体）。"""
    # 行首"返回类型 名字(参数) {"才算定义；if (remove(x)) { 这类调用不算
    pat = rf"(?m)^[ \t]*(?:[\w:*&<>]+[ \t*&]+)+{re.escape(name)}\s*\([^;{{}}()]*\)\s*(?:const\s*)?\{{"
    return re.search(pat, code) is not None


# ---------------------------------------------------------------- Python
# 禁止导入的模块（按顶层包名；import a.b / from a.b import c 都按 a 算）
BANNED_PY_MODULES = {
    "os", "subprocess", "socket", "ctypes", "shutil", "pathlib", "multiprocessing", "threading", "importlib",
    "signal", "winreg", "urllib", "http", "ssl", "ftplib", "smtplib", "tempfile", "glob", "webbrowser", "pty",
    "resource", "site", "code", "pdb", "asyncio",
    # 下面几个是上面模块的别名 / 底层实现，一并挡掉
    "nt", "posix", "_winapi", "_thread", "_socket", "_ctypes", "msvcrt", "_posixsubprocess",
}
# 禁止使用的内置函数（引用就拦，不只是调用：f = eval 也不行；学生自己定义了同名函数 / 变量的放行）
BANNED_PY_NAMES = {
    "open": "读写文件", "exec": "执行动态代码", "eval": "执行动态代码", "compile": "执行动态代码",
    "__import__": "动态导入模块", "breakpoint": "进入调试器", "globals": "访问解释器内部", "vars": "访问解释器内部",
}
# 禁止访问的属性（常见的"从对象爬到内置函数 / 模块"的路子）
BANNED_PY_ATTRS = {"__subclasses__", "__globals__", "__builtins__", "__code__", "__import__", "__loader__", "__spec__"}
_ATTR_FUNCS = {"getattr", "setattr", "delattr", "hasattr"}


def _py_user_names(tree: ast.AST) -> set[str]:
    """学生自己定义 / 赋值过的名字（函数、类、变量、参数）。"""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
    return names


def precheck_python(code: str) -> str | None:
    """Python 代码预检。通过返回 None；不通过返回中文原因（给学生看）。语法错误返回 None（交给语法检查阶段）。"""
    size = len(code.encode("utf-8"))
    if size > MAX_CODE_BYTES:
        return f"代码太长了（{size // 1024} KB），最多 {MAX_CODE_BYTES // 1024} KB。"
    if not code.strip():
        return "代码是空的。"
    try:
        tree = ast.parse(code, filename="main.py")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    tail = "：练习程序只能读标准输入、写标准输出（可以用 sys、math、collections、heapq 等标准库）。"
    user_names = _py_user_names(tree)
    for node in ast.walk(tree):
        mods: list[str] = []
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                return f"第 {node.lineno} 行：不允许相对导入（from . import …）{tail}"
            mods = [node.module or ""]
        for m in mods:
            root = m.split(".", 1)[0]
            if root in BANNED_PY_MODULES:
                return f"第 {node.lineno} 行：不允许导入模块 {m}{tail}"
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in BANNED_PY_NAMES and node.id not in user_names:
                return f"第 {node.lineno} 行：不允许使用 {node.id}()（{BANNED_PY_NAMES[node.id]}）{tail}"
        elif isinstance(node, ast.Attribute):
            if node.attr in BANNED_PY_ATTRS:
                return f"第 {node.lineno} 行：不允许访问 .{node.attr}（访问解释器内部）{tail}"
            if node.attr == "modules" and isinstance(node.value, ast.Name) and node.value.id == "sys":
                return f"第 {node.lineno} 行：不允许使用 sys.modules（访问解释器内部）{tail}"
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _ATTR_FUNCS:
            if len(node.args) >= 2:
                a = node.args[1]
                if not (isinstance(a, ast.Constant) and isinstance(a.value, str)):
                    if node.func.id != "hasattr" and node.func.id not in user_names:
                        return f"第 {node.lineno} 行：{node.func.id}() 的属性名只能写成字符串常量{tail}"
                elif a.value.startswith("__"):
                    return f"第 {node.lineno} 行：不允许用 {node.func.id}() 访问 {a.value}（访问解释器内部）{tail}"
    return None
