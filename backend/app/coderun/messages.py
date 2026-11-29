"""运行结果 / 编译报错的中文说明（给学生看）。"""

from __future__ import annotations

import re

# Windows 异常码 → 中文说明（进程因未处理异常结束时，退出码就是异常码）
EXIT_CODE_MESSAGES: dict[int, str] = {
    0xC0000005: "段错误：访问了非法内存（空指针、野指针或数组越界）。",
    0xC00000FD: "栈溢出：递归太深（检查递归出口）或局部数组太大。",
    0xC0000094: "整数除以零。",
    0xC0000095: "整数运算溢出。",
    0xC000008E: "浮点数除以零。",
    0xC0000090: "浮点运算出错。",
    0xC000001D: "执行了非法指令（程序可能已经损坏了内存）。",
    0xC0000096: "执行了特权指令。",
    0xC0000374: "堆被破坏：重复 free / delete、越界写或释放了不是 malloc 来的指针。",
    0xC0000409: "检测到缓冲区溢出（数组越界写），程序被强制结束。",
    0xC0000417: "调用 C 库函数时参数非法（例如向 printf 传了空指针格式串）。",
    0xC0000135: "程序缺少运行所需的 DLL（服务器配置问题，请联系管理员）。",
    0xC0000142: "程序初始化失败（服务器配置问题，请联系管理员）。",
    3: "程序异常终止：调用了 abort()、断言 assert 失败，或者有没被捕获的 C++ 异常（如 new 失败的 bad_alloc）。",
}

# CPU 时间配额用完时，系统结束进程的退出码（STATUS_QUOTA_EXCEEDED）
CPU_QUOTA_EXIT_CODE = 0xC0000044

STATUS_MESSAGES: dict[str, str] = {
    "ok": "运行完成。",
    "compile_error": "编译没有通过，请根据报错修改代码。",
    "timeout": "运行超时：程序可能陷入了死循环，或者算法太慢。",
    "memory_limit": "内存超限：程序申请的内存超过了上限。",
    "output_limit": "输出太多了，已截断：检查循环是否在不停地打印。",
    "rejected": "代码没有通过检查。",
    "busy": "运行的人太多了，请稍后再试。",
    "unavailable": "服务器上没有可用的 C/C++ 编译器，请联系管理员。",
}
UNAVAILABLE_PY = "服务器上没有可用的 Python 解释器，请联系管理员。"


def _posix_signal_messages() -> dict[int, str]:
    import signal

    segv = "段错误：访问了非法内存（空指针、野指针或数组越界），也可能是递归太深导致栈溢出。"
    table = {
        "SIGSEGV": segv,
        "SIGBUS": segv,
        "SIGABRT": EXIT_CODE_MESSAGES[3],
        "SIGFPE": "整数除以零（或其它算术错误）。",
        "SIGILL": "执行了非法指令（程序可能已经损坏了内存）。",
        "SIGKILL": "程序被系统强制结束。",
        "SIGXCPU": "CPU 时间用完了，程序被结束：可能陷入了死循环。",
    }
    return {int(getattr(signal, k)): v for k, v in table.items() if hasattr(signal, k)}


def exit_code_message(code: int | None) -> str:
    if code is None:
        return "程序没有正常结束。"
    if code < 0:
        # Linux / macOS：subprocess 的负退出码 = 被信号 -code 结束（Windows 的退出码不会是负数）
        sig = -code
        msg = _posix_signal_messages().get(sig)
        return msg or f"程序崩溃了（被信号 {sig} 结束）。"
    code &= 0xFFFFFFFF
    if code in EXIT_CODE_MESSAGES:
        return EXIT_CODE_MESSAGES[code]
    if code >= 0xC0000000:
        return f"程序崩溃了（异常码 0x{code:08X}）。"
    return f"程序以非 0 的退出码 {code} 结束（main 函数返回值不是 0，或调用了 exit({code})）。"


# 常见 gcc 报错 → 一句中文提示（按顺序取第一个匹配）
_COMPILE_HINTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"expected ';'"), "少了分号 ;"),
    (re.compile(r"was not declared in this scope|undeclared"), "用到了没有声明的名字：检查拼写、是否少写了头文件或变量声明"),
    (re.compile(r"expected '\}' at end of input|expected declaration or statement at end of input"), "大括号 { } 不配对"),
    (re.compile(r"expected '\)'|expected '\('"), "括号不配对"),
    (re.compile(r"undefined reference to [`']WinMain"), "没有 main 函数"),
    (re.compile(r"undefined reference to"), "调用的函数只有声明没有实现（或者函数名拼错了）"),
    (re.compile(r"invalid conversion from 'void\*'"), "C++ 里 malloc 的返回值要强制类型转换，或者把语言切换成 C"),
    (re.compile(r"cannot convert"), "类型不匹配"),
    (re.compile(r"redefinition of|conflicting types"), "同一个名字定义了两次"),
    (re.compile(r"No such file or directory"), "头文件名写错了，或者这个头文件不存在"),
    (re.compile(r"too few arguments|too many arguments"), "函数调用的参数个数不对"),
    (re.compile(r"lvalue required"), "赋值号左边必须是变量"),
]

_LINE_RE = re.compile(r"^main\.(?:c|cpp):(\d+)(?::\d+)?:\s*(?:fatal )?error", re.MULTILINE)


def compile_summary(output: str) -> str:
    """编译失败的一句话说明："第 12 行：少了分号 ;"。"""
    m = _LINE_RE.search(output)
    hint = next((h for rx, h in _COMPILE_HINTS if rx.search(output)), "")
    if m and hint:
        return f"编译没有通过：第 {m.group(1)} 行附近，{hint}。"
    if m:
        return f"编译没有通过：第 {m.group(1)} 行附近有错误，请看下面的报错。"
    if hint:
        return f"编译没有通过：{hint}。"
    return STATUS_MESSAGES["compile_error"]


def error_lines(output: str) -> list[int]:
    """编译输出里所有 error 所在的行号（前端标红用）。"""
    return sorted({int(x) for x in _LINE_RE.findall(output)})


# ---------------------------------------------------------------- Python
# traceback / 语法检查输出里学生代码所在的行（文件名已被运行器清洗成 main.py）
_PY_LINE_RE = re.compile(r'File "(?:[^"\n]*[\\/])?main\.py", line (\d+)')
_PY_EXC_RE = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Warning)|StopIteration)(?::\s*(.*))?$")

# 常见语法错误 → 一句中文提示（按顺序取第一个匹配；匹配的是"SyntaxError: xxx"整行）
_PY_SYNTAX_HINTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^IndentationError: unexpected indent"), "多了缩进：这一行不该缩进"),
    (re.compile(r"^IndentationError: expected an indented block"), "少了缩进：冒号后面的代码块要缩进"),
    (re.compile(r"^IndentationError: unindent does not match"), "缩进对不齐：同一层的代码缩进要一样多"),
    (re.compile(r"^TabError"), "Tab 和空格混用了缩进，请统一用 4 个空格"),
    (re.compile(r"expected ':'"), "少了冒号 :，if / for / while / def 等语句末尾要有冒号"),
    (re.compile(r"was never closed|unmatched|does not match opening parenthesis"), "括号不配对"),
    (re.compile(r"unterminated string literal|unterminated triple-quoted string"), "字符串的引号没有配对"),
    (re.compile(r"Missing parentheses in call to 'print'"), "Python 3 的 print 要加括号：print(x)"),
    (re.compile(r"invalid character"), "有中文标点或全角字符（如中文括号、引号、冒号），请换成英文半角"),
    (re.compile(r"cannot assign to|Maybe you meant '==' "), "赋值号左边写错了（比较相等要用 ==）"),
    (re.compile(r"'return' outside function"), "return 只能写在函数里"),
    (re.compile(r"'break' outside loop|'continue' not properly in loop"), "break / continue 只能写在循环里"),
]

# 常见运行时异常 → 一句中文说明
PY_EXCEPTION_MESSAGES: dict[str, str] = {
    "ZeroDivisionError": "除以零了。",
    "IndexError": "下标越界：访问了列表 / 字符串不存在的位置。",
    "KeyError": "字典里没有这个键。",
    "ValueError": "值不合法：常见于 int() 转换了不是整数的输入（如空行、带空格的整行）。",
    "TypeError": "类型不对：比如字符串和数字直接相加、函数参数个数不对、对 None 做了运算。",
    "NameError": "用到了没有定义的名字：检查拼写，或者变量是不是在使用之后才赋值。",
    "UnboundLocalError": "函数里先用后赋值了局部变量（要改全局变量需要 global 声明）。",
    "AttributeError": "对象没有这个属性 / 方法：检查拼写，或者变量是不是 None。",
    "RecursionError": "递归太深：检查递归出口；确实需要很深的递归可以 sys.setrecursionlimit 调大。",
    "EOFError": "input() 读到了输入末尾：输入的行数比程序要读的少。",
    "MemoryError": "内存不够：程序申请的内存超过了上限。",
    "OverflowError": "数值太大，超出了范围。",
    "ModuleNotFoundError": "没有这个模块。",
    "ImportError": "导入失败。",
    "AssertionError": "断言 assert 失败。",
    "StopIteration": "迭代器已经没有元素了（next() 用多了）。",
    "UnicodeDecodeError": "输入里有无法识别的字符。",
}


def py_error_lines(text: str, *, last_first: bool = False) -> list[int]:
    """语法检查输出 / traceback 里学生代码（main.py）的行号。

    last_first=True（运行时 traceback）：最后一个（出错的那一行）放最前面，其余按出现顺序、去重；
    否则升序去重。
    """
    nums = [int(x) for x in _PY_LINE_RE.findall(text or "")]
    if not nums:
        return []
    if not last_first:
        return sorted(set(nums))
    out = [nums[-1]]
    for n in nums:
        if n not in out:
            out.append(n)
    return out


def _py_exception_line(text: str) -> tuple[str, str] | None:
    """traceback 最后一行"XxxError: 说明" → (类型, 说明)。"""
    for line in reversed([ln.strip() for ln in (text or "").splitlines() if ln.strip()]):
        m = _PY_EXC_RE.match(line)
        if m:
            return m.group(1), (m.group(2) or "").strip()
    return None


def py_syntax_summary(output: str) -> str:
    """语法检查失败的一句话说明："第 3 行有语法错误：少了冒号 :（SyntaxError: expected ':'）"。"""
    lines = py_error_lines(output)
    exc = _py_exception_line(output)
    raw = f"{exc[0]}: {exc[1]}".strip(": ") if exc else ""
    hint = next((h for rx, h in _PY_SYNTAX_HINTS if raw and rx.search(raw)), "")
    where = f"第 {lines[-1]} 行有语法错误" if lines else "有语法错误"
    if hint:
        return f"{where}：{hint}（{raw}）。"
    if raw:
        return f"{where}：{raw}"
    return f"{where}，请看下面的语法检查输出。"


def py_runtime_summary(stderr: str, exit_code: int | None) -> str:
    """运行时报错的一句话说明：traceback 最后一行 + 中文说明 + 出错行号。没有 traceback 就按退出码说明。"""
    exc = _py_exception_line(stderr)
    if exc is None:
        if exit_code is not None and (exit_code & 0xFFFFFFFF) >= 0xC0000000:
            return exit_code_message(exit_code)
        if exit_code is None:
            return "程序没有正常结束。"
        return f"程序以非 0 的退出码 {exit_code & 0xFFFFFFFF} 结束（调用了 sys.exit / exit 并给了非 0 的值或一段文字）。"
    name, detail = exc
    lines = py_error_lines(stderr, last_first=True)
    where = f"第 {lines[0]} 行出错：" if lines else "运行出错："
    base = name.rsplit(".", 1)[-1]
    cn = PY_EXCEPTION_MESSAGES.get(base, "")
    head = f"{base}: {detail}" if detail else base
    return f"{where}{head}" + (f"（{cn}）" if cn else "")
