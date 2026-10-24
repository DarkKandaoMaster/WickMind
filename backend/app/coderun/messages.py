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
    0xC0000135: "程序缺少运行所需的 DLL（服务器配置问题，请告诉老师）。",
    0xC0000142: "程序初始化失败（服务器配置问题，请告诉老师）。",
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
    "unavailable": "服务器上没有可用的 C/C++ 编译器，请告诉老师。",
}


def exit_code_message(code: int | None) -> str:
    if code is None:
        return "程序没有正常结束。"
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
