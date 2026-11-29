"""在受限环境里跑一个学生程序（Windows：Job Object；其它系统：subprocess + 超时 + resource）。

只用 ctypes（老师机器的 Python 没有 pywin32）。流程：
  1. subprocess.Popen(CREATE_SUSPENDED | DETACHED_PROCESS)：管道与句柄白名单交给 CPython 处理
     （它用 PROC_THREAD_ATTRIBUTE_HANDLE_LIST，并发运行时子进程不会继承到别的运行的管道）；
     DETACHED_PROCESS = 不建控制台，也就不会多出一个 conhost 进程来占 Job 的进程名额。
  2. AssignProcessToJobObject 把挂起的进程放进 Job，再 NtResumeProcess 放行（Popen 不给线程句柄）。
  3. Job 限制：活动进程数 = 1（学生程序建不了子进程）、单进程提交内存上限、单进程用户态 CPU 时间、
     KILL_ON_JOB_CLOSE、DIE_ON_UNHANDLED_EXCEPTION（崩溃直接结束，不弹 Windows 错误对话框）。
  4. Job 绑定一个 IO 完成端口，用它收"内存超限 / CPU 时间到 / 试图建子进程"这些通知，据此判定状态。
  5. stdin 一次写完就关（getchar 读到 EOF，不会卡住）；stdout / stderr 各读到上限就杀进程并标 truncated；
     墙钟超时 TerminateJobObject。
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

IS_WINDOWS = sys.platform == "win32"
IS_DARWIN = sys.platform == "darwin"


@dataclass
class Limits:
    wall_s: float = 3.0          # 墙钟超时
    cpu_s: float = 2.0           # 用户态 CPU 时间
    memory_mb: int = 256         # 单进程提交内存
    output_kb: int = 64          # stdout / stderr 各自的上限
    env: dict | None = None      # 子进程环境变量（None = 继承）


@dataclass
class RawRun:
    exit_code: int | None = None
    stdout: bytes = b""
    stderr: bytes = b""
    time_ms: int = 0
    wall_timeout: bool = False
    cpu_timeout: bool = False
    memory_hit: bool = False
    process_limit_hit: bool = False   # 试图创建子进程被 Job 挡住
    output_hit: bool = False
    start_error: str = ""
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- Windows ctypes 声明
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")

    CREATE_SUSPENDED = 0x00000004
    DETACHED_PROCESS = 0x00000008
    CREATE_NO_WINDOW = 0x08000000

    JobObjectAssociateCompletionPortInformation = 7
    JobObjectExtendedLimitInformation = 9

    JOB_OBJECT_LIMIT_PROCESS_TIME = 0x00000002
    JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
    JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
    JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

    JOB_OBJECT_MSG_END_OF_JOB_TIME = 1
    JOB_OBJECT_MSG_END_OF_PROCESS_TIME = 2
    JOB_OBJECT_MSG_ACTIVE_PROCESS_LIMIT = 3
    JOB_OBJECT_MSG_ACTIVE_PROCESS_ZERO = 4
    JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT = 9

    SEM_FAILCRITICALERRORS = 0x0001
    SEM_NOGPFAULTERRORBOX = 0x0002
    SEM_NOOPENFILEERRORBOX = 0x8000

    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class JOBOBJECT_ASSOCIATE_COMPLETION_PORT(ctypes.Structure):
        _fields_ = [("CompletionKey", ctypes.c_void_p), ("CompletionPort", wintypes.HANDLE)]

    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.QueryInformationJobObject.restype = wintypes.BOOL
    kernel32.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)
    ]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.TerminateJobObject.restype = wintypes.BOOL
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CreateIoCompletionPort.restype = wintypes.HANDLE
    kernel32.CreateIoCompletionPort.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    kernel32.GetQueuedCompletionStatus.restype = wintypes.BOOL
    kernel32.GetQueuedCompletionStatus.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.DWORD,
    ]
    kernel32.SetErrorMode.restype = wintypes.UINT
    kernel32.SetErrorMode.argtypes = [wintypes.UINT]
    kernel32.GetErrorMode.restype = wintypes.UINT
    kernel32.GetErrorMode.argtypes = []
    ntdll.NtResumeProcess.restype = ctypes.c_long
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]

    _ERROR_MODE_SET = False
    _ERROR_MODE_LOCK = threading.Lock()

    def _ensure_error_mode() -> None:
        """子进程继承父进程的错误模式：关掉"程序已停止工作 / 找不到 DLL"这类对话框。

        这是进程级设置（只加不减），对后端自己也没坏处——服务进程本来就不该弹窗。
        """
        global _ERROR_MODE_SET
        with _ERROR_MODE_LOCK:
            if _ERROR_MODE_SET:
                return
            cur = kernel32.GetErrorMode()
            kernel32.SetErrorMode(cur | SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX)
            _ERROR_MODE_SET = True

    def _winerr(what: str) -> OSError:
        code = ctypes.get_last_error()
        return OSError(code, f"{what} 失败（Win32 错误 {code}）")

    class _Job:
        """一次运行一个 Job + 一个完成端口；close() 时 KILL_ON_JOB_CLOSE 兜底杀掉残留进程。"""

        def __init__(self, limits: Limits):
            self.handle = kernel32.CreateJobObjectW(None, None)
            if not self.handle:
                raise _winerr("CreateJobObject")
            self.port = None
            try:
                info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
                basic = info.BasicLimitInformation
                basic.LimitFlags = (
                    JOB_OBJECT_LIMIT_ACTIVE_PROCESS
                    | JOB_OBJECT_LIMIT_PROCESS_MEMORY
                    | JOB_OBJECT_LIMIT_PROCESS_TIME
                    | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                    | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
                )
                basic.ActiveProcessLimit = 1
                basic.PerProcessUserTimeLimit = int(limits.cpu_s * 10_000_000)  # 100 ns 为单位
                info.ProcessMemoryLimit = int(limits.memory_mb) * 1024 * 1024
                if not kernel32.SetInformationJobObject(
                    self.handle, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)
                ):
                    raise _winerr("SetInformationJobObject(限制)")
                self.port = kernel32.CreateIoCompletionPort(INVALID_HANDLE_VALUE, None, None, 1)
                if not self.port:
                    raise _winerr("CreateIoCompletionPort")
                assoc = JOBOBJECT_ASSOCIATE_COMPLETION_PORT(CompletionKey=None, CompletionPort=self.port)
                if not kernel32.SetInformationJobObject(
                    self.handle, JobObjectAssociateCompletionPortInformation, ctypes.byref(assoc), ctypes.sizeof(assoc)
                ):
                    raise _winerr("SetInformationJobObject(完成端口)")
            except Exception:
                self.close()
                raise

        def assign(self, process_handle: int) -> None:
            if not kernel32.AssignProcessToJobObject(self.handle, process_handle):
                raise _winerr("AssignProcessToJobObject")

        def terminate(self, code: int = 1) -> None:
            if self.handle:
                kernel32.TerminateJobObject(self.handle, code)

        def drain_messages(self, wait_ms: int = 300) -> set[int]:
            """收完成端口上的 Job 通知，直到看到"活动进程数归零"或等够 wait_ms。"""
            msgs: set[int] = set()
            deadline = time.monotonic() + wait_ms / 1000
            while True:
                left = max(0, int((deadline - time.monotonic()) * 1000))
                code = wintypes.DWORD()
                key = ctypes.c_void_p()
                ov = ctypes.c_void_p()
                ok = kernel32.GetQueuedCompletionStatus(
                    self.port, ctypes.byref(code), ctypes.byref(key), ctypes.byref(ov), left
                )
                if not ok:
                    break  # 超时
                msgs.add(int(code.value))
                if code.value == JOB_OBJECT_MSG_ACTIVE_PROCESS_ZERO:
                    break
            return msgs

        def close(self) -> None:
            if self.handle:
                kernel32.CloseHandle(self.handle)
                self.handle = None
            if self.port:
                kernel32.CloseHandle(self.port)
                self.port = None


# ---------------------------------------------------------------- 公共：读输出
def _reader(stream, limit: int, buf: bytearray, on_overflow) -> None:
    """读到 EOF 或超过 limit 字节（超过就回调 on_overflow 杀进程，只保留前 limit 字节）。"""
    try:
        while True:
            chunk = stream.read1(65536) if hasattr(stream, "read1") else stream.read(65536)
            if not chunk:
                break
            room = limit - len(buf)
            if len(chunk) > room:
                buf.extend(chunk[: max(room, 0)])
                on_overflow()
                break
            buf.extend(chunk)
    except (OSError, ValueError):
        pass


def _writer(stream, data: bytes) -> None:
    try:
        if data:
            stream.write(data)
            stream.flush()
    except (OSError, ValueError):
        pass  # 程序没读完就退出了（BrokenPipe），不算错
    finally:
        try:
            stream.close()
        except OSError:
            pass


def run_limited(argv: list[str], stdin: bytes, limits: Limits, cwd: str | None = None) -> RawRun:
    """在限制下运行 argv，返回原始结果（状态判定交给 runner）。"""
    if IS_WINDOWS:
        return _run_windows(argv, stdin, limits, cwd)
    return _run_posix(argv, stdin, limits, cwd)


def _collect(proc, stdin: bytes, limits: Limits, kill) -> tuple[RawRun, list[threading.Thread]]:
    """起读写线程。返回 (结果骨架, 线程列表)。"""
    res = RawRun()
    out_buf, err_buf = bytearray(), bytearray()
    limit = int(limits.output_kb) * 1024

    def overflow():
        res.output_hit = True
        kill()

    threads = [
        threading.Thread(target=_writer, args=(proc.stdin, stdin), daemon=True),
        threading.Thread(target=_reader, args=(proc.stdout, limit, out_buf, overflow), daemon=True),
        threading.Thread(target=_reader, args=(proc.stderr, limit, err_buf, overflow), daemon=True),
    ]
    res._out_buf = out_buf  # type: ignore[attr-defined]
    res._err_buf = err_buf  # type: ignore[attr-defined]
    return res, threads


def _finish_buffers(res: RawRun) -> None:
    res.stdout = bytes(res._out_buf)  # type: ignore[attr-defined]
    res.stderr = bytes(res._err_buf)  # type: ignore[attr-defined]
    del res._out_buf, res._err_buf  # type: ignore[attr-defined]


def _run_windows(argv: list[str], stdin: bytes, limits: Limits, cwd: str | None) -> RawRun:
    _ensure_error_mode()
    try:
        job = _Job(limits)
    except OSError as e:
        return RawRun(start_error=str(e))
    try:
        t_start = time.perf_counter()
        try:
            # 注意：新生成的 exe 第一次 CreateProcess 时杀毒软件（Defender）会先扫描 / 模拟执行，这一步可能要几秒，
            # 不计入 time_ms 与墙钟超时（记在 notes 的 start= 里）
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                env=limits.env,
                creationflags=CREATE_SUSPENDED | DETACHED_PROCESS,
            )
        except OSError as e:
            return RawRun(start_error=f"无法启动程序：{e}")
        try:
            job.assign(int(proc._handle))  # noqa: SLF001 —— Popen 的进程句柄
        except OSError as e:
            proc.kill()
            proc.wait()
            return RawRun(start_error=str(e))

        res, threads = _collect(proc, stdin, limits, lambda: job.terminate(1))
        t0 = time.perf_counter()
        status = ntdll.NtResumeProcess(int(proc._handle))  # noqa: SLF001
        if status != 0:
            job.terminate(1)
            proc.wait()
            return RawRun(start_error=f"NtResumeProcess 失败（NTSTATUS 0x{status & 0xFFFFFFFF:08X}）")
        for t in threads:
            t.start()
        try:
            proc.wait(timeout=limits.wall_s)
        except subprocess.TimeoutExpired:
            res.wall_timeout = True
            job.terminate(1)
            proc.wait()
        res.time_ms = int((time.perf_counter() - t0) * 1000)
        t1 = time.perf_counter()
        for t in threads:
            t.join(timeout=2)
        t2 = time.perf_counter()
        res.exit_code = proc.returncode & 0xFFFFFFFF if proc.returncode is not None else None
        msgs = job.drain_messages()
        res.notes.append(
            f"start={int((t0 - t_start) * 1000)}ms wait={res.time_ms}ms join={int((t2 - t1) * 1000)}ms drain={int((time.perf_counter() - t2) * 1000)}ms msgs={sorted(msgs)}"
        )
        res.cpu_timeout = JOB_OBJECT_MSG_END_OF_PROCESS_TIME in msgs
        res.memory_hit = JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT in msgs
        res.process_limit_hit = JOB_OBJECT_MSG_ACTIVE_PROCESS_LIMIT in msgs
        _finish_buffers(res)
        return res
    finally:
        job.close()


# ---------------------------------------------------------------- macOS：常驻内存轮询（代替设不上的 RLIMIT_AS）
_libproc = None


def _darwin_rss(pid: int) -> int | None:
    """用 libproc 的 proc_pidinfo(PROC_PIDTASKINFO) 读子进程常驻内存（字节）；读不到返回 None。"""
    global _libproc
    import ctypes

    if _libproc is None:
        try:
            _libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        except OSError:
            _libproc = False
    if not _libproc:
        return None
    # struct proc_taskinfo 开头两个字段：pti_virtual_size、pti_resident_size（uint64），整体 96 字节
    buf = (ctypes.c_uint64 * 12)()
    n = _libproc.proc_pidinfo(ctypes.c_int(pid), ctypes.c_int(4), ctypes.c_uint64(0), buf, ctypes.c_int(ctypes.sizeof(buf)))
    if n < 16:
        return None
    return int(buf[1])


def _watch_memory_darwin(proc, mem_bytes: int, res: RawRun, interval: float = 0.02) -> None:
    """每 20 ms 看一次常驻内存，超过上限就杀进程并标 memory_hit（会超出一点，够用了）。"""
    while proc.poll() is None:
        rss = _darwin_rss(proc.pid)
        if rss is not None and rss > mem_bytes:
            res.memory_hit = True
            try:
                proc.kill()
            except OSError:
                pass
            return
        time.sleep(interval)


def _run_posix(argv: list[str], stdin: bytes, limits: Limits, cwd: str | None) -> RawRun:
    """非 Windows 的简化版：resource 限内存 / CPU，墙钟超时 kill（不深做）。macOS 内存改为轮询常驻内存。"""

    # macOS（至少 macOS 26 / Apple Silicon）内核拒绝把 RLIMIT_AS / DATA / RSS 设成 256 MiB 这类小值
    # （EINVAL "current limit exceeds maximum limit"），preexec_fn 里一抛异常 Popen 就整个失败。
    # 所以 darwin 上内存限制逐项"尽量设、设不上就跳过"（只靠墙钟超时 + CPU 时间兜底）；
    # CPU / 进程数限制照旧设，设不上同样跳过。Linux（线上 ss）行为不变：任何一项失败都让启动失败。
    lenient = IS_DARWIN

    def _preexec():  # pragma: no cover - 只在子进程里跑
        import resource

        def _set(name: str, value: tuple[int, int]) -> None:
            res_id = getattr(resource, name, None)
            if res_id is None:
                if lenient:
                    return
                raise OSError(f"resource.{name} 不可用")
            try:
                resource.setrlimit(res_id, value)
            except (OSError, ValueError):
                if not lenient:
                    raise

        mem = int(limits.memory_mb) * 1024 * 1024
        if lenient:
            # 依次试 AS → DATA，哪个先设上就用哪个（当前 macOS 两个都会被拒，全部跳过）
            for name in ("RLIMIT_AS", "RLIMIT_DATA"):
                try:
                    resource.setrlimit(getattr(resource, name), (mem, mem))
                    break
                except (AttributeError, OSError, ValueError):
                    continue
        else:
            _set("RLIMIT_AS", (mem, mem))
        cpu = max(1, int(limits.cpu_s + 0.999))
        _set("RLIMIT_CPU", (cpu, cpu + 1))
        _set("RLIMIT_NPROC", (64, 64))
        os.setsid()

    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env=limits.env,
            preexec_fn=_preexec,
        )
    except subprocess.SubprocessError as e:
        return RawRun(start_error=f"无法设置子进程资源限制：{e}")
    except OSError as e:
        return RawRun(start_error=f"无法启动程序：{e}")
    res, threads = _collect(proc, stdin, limits, proc.kill)
    if lenient:
        # macOS 设不上内存 rlimit：另起一个线程轮询常驻内存兜底
        threads.append(
            threading.Thread(
                target=_watch_memory_darwin, args=(proc, int(limits.memory_mb) * 1024 * 1024, res), daemon=True
            )
        )
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    try:
        proc.wait(timeout=limits.wall_s)
    except subprocess.TimeoutExpired:
        res.wall_timeout = True
        proc.kill()
        proc.wait()
    res.time_ms = int((time.perf_counter() - t0) * 1000)
    for t in threads:
        t.join(timeout=2)
    rc = proc.returncode
    res.exit_code = rc
    if rc is not None and rc < 0:
        import signal

        if -rc == signal.SIGXCPU:
            res.cpu_timeout = True
    _finish_buffers(res)
    return res
