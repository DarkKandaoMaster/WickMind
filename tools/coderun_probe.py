"""C 运行器选型验证（方案 §6.5，P1-0）：编译耗时、限制是否生效、中文输出、Defender 首次运行延迟。

用法（仓库根目录）：
  python tools/coderun_probe.py --gcc-dir "D:/Programs/DevEnvironments/w64devkit/bin" [--repeat 5] [--json out.json]
  python tools/coderun_probe.py --gcc-dir "D:/Program Files/Programming/C,C++/mingw64/bin"

运行部分直接复用后端的 backend/app/coderun/winjob.py（Job Object）与 precheck.py，所以测到的就是线上会用的那套限制。
临时文件放在 %TEMP%/wickmind-probe-<随机>/，结束时不删（留着排查；由系统临时目录清理）。
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.coderun.precheck import precheck  # noqa: E402
from app.coderun.winjob import Limits, run_limited  # noqa: E402

SRC_DIR = ROOT / "reference" / "数据结构资料" / "4-教材算法对应的源代码" / "算法源代码" / "第5章"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

HELLO_C = r"""#include <stdio.h>
int main(void){ printf("hello\n"); return 0; }
"""

# LeetCode 515 风格：输入层序序列（# 表示空），输出每一层的最大值
LC515_CPP = r"""#include <iostream>
#include <queue>
#include <vector>
#include <string>
#include <sstream>
#include <climits>
using namespace std;
struct TreeNode { int val; TreeNode *left, *right; TreeNode(int v): val(v), left(NULL), right(NULL) {} };
TreeNode* build(const vector<string>& a) {
    if (a.empty() || a[0] == "#") return NULL;
    TreeNode* root = new TreeNode(stoi(a[0]));
    queue<TreeNode*> q; q.push(root);
    size_t i = 1;
    while (!q.empty() && i < a.size()) {
        TreeNode* n = q.front(); q.pop();
        if (i < a.size() && a[i] != "#") { n->left = new TreeNode(stoi(a[i])); q.push(n->left); } i++;
        if (i < a.size() && a[i] != "#") { n->right = new TreeNode(stoi(a[i])); q.push(n->right); } i++;
    }
    return root;
}
vector<int> largestValues(TreeNode* root) {
    vector<int> res; if (!root) return res;
    queue<TreeNode*> q; q.push(root);
    while (!q.empty()) {
        int n = q.size(), m = INT_MIN;
        for (int k = 0; k < n; k++) {
            TreeNode* t = q.front(); q.pop();
            if (t->val > m) m = t->val;
            if (t->left) q.push(t->left);
            if (t->right) q.push(t->right);
        }
        res.push_back(m);
    }
    return res;
}
int main() {
    string line, tok; getline(cin, line);
    istringstream ss(line); vector<string> a;
    while (ss >> tok) a.push_back(tok);
    vector<int> r = largestValues(build(a));
    for (size_t i = 0; i < r.size(); i++) cout << (i ? " " : "") << r[i];
    cout << endl;
    return 0;
}
"""

LIMIT_CASES = {
    "loop": ("c", "int main(void){ volatile unsigned long x = 0; for(;;) x++; }\n", ""),
    "malloc_1g": (
        "c",
        "#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n"
        "int main(void){ char *p = (char*)malloc(1u<<30); printf(\"p=%p\\n\", (void*)p); fflush(stdout);"
        " memset(p, 1, 1u<<30); puts(\"done\"); return 0; }\n",
        "",
    ),
    "new_1g": (
        "cpp",
        # 大小从输入读，免得编译器把 new + memset 整个优化掉（C++14 允许省略 new）
        "#include <iostream>\n#include <cstring>\nint main(){ size_t n; std::cin >> n; char *p = new char[n]; std::memset(p, 1, n);"
        " std::cout << (int)p[n / 2] << std::endl; return 0; }\n",
        "1073741824\n",
    ),
    "recursion_1e6": (
        "c",
        "#include <stdio.h>\nint f(int n){ volatile char buf[64]; buf[0]=(char)n; return n==0?0:f(n-1)+buf[0]; }\n"
        "int main(void){ printf(\"%d\\n\", f(1000000)); return 0; }\n",
        "",
    ),
    "null_write": ("c", "#include <stdio.h>\nint main(void){ puts(\"before\"); fflush(stdout); *(volatile int*)0 = 1; return 0; }\n", ""),
    "div_zero": ("c", "#include <stdio.h>\nint main(void){ int z; scanf(\"%d\", &z); printf(\"%d\\n\", 100 / z); return 0; }\n", "0\n"),
    "print_10mb": (
        "c",
        "#include <stdio.h>\nint main(void){ for (int i = 0; i < 10*1024*1024/16; i++) fputs(\"0123456789abcde\\n\", stdout); return 0; }\n",
        "",
    ),
    "read_stdin_eof": (
        "c",
        "#include <stdio.h>\nint main(void){ int c, n = 0; while ((c = getchar()) != EOF) n++; printf(\"%d\\n\", n); return 0; }\n",
        "abc\n",
    ),
    # 名字藏在 asm 标签的字符串里，预检看不到（预检会清空字符串），靠 Job 进程数 = 1 挡住
    "createprocess_bypass": (
        "c",
        "#include <stdio.h>\n"
        "typedef struct { unsigned long cb; void *a, *b, *c; unsigned long d[8]; unsigned short e, f; void *g, *h, *i, *j; } SI;\n"
        "typedef struct { void *hp, *ht; unsigned long pid, tid; } PI;\n"
        "int sneaky(const char*, char*, void*, void*, int, unsigned long, void*, const char*, SI*, PI*) __asm__(\"CreateProcessA\");\n"
        "unsigned long lasterr(void) __asm__(\"GetLastError\");\n"
        "int main(void){ SI si = {0}; PI pi; si.cb = sizeof(si); char cmd[] = \"cmd.exe /c echo pwned\";"
        " int ok = sneaky(0, cmd, 0, 0, 0, 0, 0, 0, &si, &pi); printf(\"ok=%d err=%lu\\n\", ok, lasterr()); return 0; }\n",
        "",
    ),
}

PRECHECK_CASES = {
    "system_dir": "#include <stdlib.h>\nint main(void){ system(\"dir\"); return 0; }\n",
    "windows_h": "#include <windows.h>\nint main(void){ return 0; }\n",
    "popen": "#include <stdio.h>\nint main(void){ FILE*f=_popen(\"dir\",\"r\"); return 0; }\n",
    "ok_in_comment": "#include <stdio.h>\n// system(\"dir\")\nint main(void){ puts(\"system(x)\"); return 0; }\n",
    "own_remove": "#include <stdio.h>\nint remove(int *a, int i){ return a[i]; }\nint main(void){ int a[3]={1,2,3}; printf(\"%d\\n\", remove(a,1)); return 0; }\n",
}

ZH_C = '#include <stdio.h>\nint main(void){ printf("中文 printf：二叉树\\n"); return 0; }\n'
ZH_CPP = '#include <iostream>\nusing namespace std;\nint main(){ cout << "中文 cout：哈夫曼树" << endl; return 0; }\n'


class Probe:
    def __init__(self, gcc_dir: str, work: Path):
        self.bin = Path(gcc_dir)
        exe = ".exe" if sys.platform == "win32" else ""
        self.gcc = str(self.bin / f"gcc{exe}")
        self.gxx = str(self.bin / f"g++{exe}")
        self.work = work
        self.version = subprocess.run([self.gxx, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
        major = int(subprocess.run([self.gxx, "-dumpversion"], capture_output=True, text=True).stdout.split(".")[0])
        self.diag = (
            ["-fdiagnostics-plain-output", "-fno-diagnostics-color"]
            if major >= 11
            else ["-fno-diagnostics-show-caret", "-fdiagnostics-color=never"]
        )
        self.env_path = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ.get("PATH", ""))
        # 运行时"PATH 注入"模式：只有编译器 bin + 系统目录，确认 exe 确实从 gcc_dir 拿 DLL
        system_path = os.defpath
        if os.name == "nt":
            windows = Path(os.environ["SystemRoot"])
            system_path = os.pathsep.join(map(str, (windows, windows / "System32")))
        self.run_env_path = dict(os.environ, PATH=str(self.bin) + os.pathsep + system_path)
        self.run_env_bare = dict(os.environ, PATH=system_path)
        if "clang" in self.version.lower():
            self.diag = ["-fno-caret-diagnostics", "-fno-color-diagnostics"]

    def compile(self, code: str, lang: str, static: bool) -> tuple[bool, float, str, Path]:
        d = self.work / uuid.uuid4().hex[:10]
        d.mkdir(parents=True)
        src = d / ("main.c" if lang == "c" else "main.cpp")
        src.write_text(code, encoding="utf-8")
        cmd = [self.gcc, "-std=c11"] if lang == "c" else [self.gxx, "-std=c++14"]
        cmd += ["-O1", *self.diag]
        if static:
            cmd.append("-static")
        cmd += ["-o", "prog.exe", src.name]
        t0 = time.perf_counter()
        p = subprocess.run(cmd, cwd=d, env=self.env_path, capture_output=True, creationflags=NO_WINDOW)
        dt = time.perf_counter() - t0
        out = (p.stdout + p.stderr).decode("utf-8", "replace")
        return p.returncode == 0, dt, out, d / "prog.exe"

    def run(self, exe: Path, stdin: str = "", static: bool = True, wall: float = 3.0):
        env = None if static else self.run_env_path
        lim = Limits(wall_s=wall, cpu_s=2, memory_mb=256, output_kb=64, env=env)
        t0 = time.perf_counter()
        r = run_limited([str(exe)], stdin.encode("utf-8"), lim, cwd=str(exe.parent))
        return r, time.perf_counter() - t0


def textbook_53() -> str:
    """教材算法 5.3（GBK → UTF-8 原样），程序里写死了先序串 ABD##E##C#F##。"""
    p = SRC_DIR / "5.3 按照先序遍历的顺序建立二叉链表.cpp"
    return p.read_bytes().decode("gbk")


def median_ms(xs: list[float]) -> int:
    return int(statistics.median(xs) * 1000)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gcc-dir", required=True)
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--json", help="结果另存 JSON")
    args = ap.parse_args()

    work = Path(tempfile.gettempdir()) / f"wickmind-probe-{uuid.uuid4().hex[:8]}"
    work.mkdir(parents=True)
    pr = Probe(args.gcc_dir, work)
    report: dict = {"gcc_dir": args.gcc_dir, "version": pr.version, "work": str(work), "compile": [], "limits": [], "precheck": [], "zh": [], "defender": {}}
    print(f"# coderun_probe  {pr.version}\n  gcc_dir = {args.gcc_dir}\n  work    = {work}\n")

    # ---- 1. 编译耗时
    print("## 1. 编译耗时（中位数，ms）")
    print("| 程序 | link | 编译 | exe 大小 | 首次运行 | 再次运行 | 输出 |")
    print("|---|---|---|---|---|---|---|")
    progs = [
        ("hello.c", "c", HELLO_C, ""),
        ("教材 5.3（iostream）", "cpp", textbook_53(), ""),
        ("LeetCode 515 风格", "cpp", LC515_CPP, "1 3 2 5 3 # 9\n"),
    ]
    for name, lang, code, stdin in progs:
        for static in (True, False):
            times, first_runs, again_runs = [], [], []
            out_text, ok_all, size = "", True, 0
            for _ in range(args.repeat):
                ok, dt, cout, exe = pr.compile(code, lang, static)
                if not ok:
                    ok_all = False
                    out_text = cout.strip().splitlines()[0] if cout.strip() else "编译失败"
                    break
                times.append(dt)
                size = exe.stat().st_size
                r1, t1 = pr.run(exe, stdin, static)
                r2, t2 = pr.run(exe, stdin, static)
                first_runs.append(t1)
                again_runs.append(t2)
                out_text = r1.stdout.decode("utf-8", "replace").replace("\r\n", "\n").strip().replace("\n", " ⏎ ")
                if r1.exit_code != 0:
                    out_text = f"退出码 0x{(r1.exit_code or 0) & 0xFFFFFFFF:08X} {r1.start_error}"
            link = "-static" if static else "PATH 注入"
            row = {
                "program": name, "link": link, "ok": ok_all,
                "compile_ms": median_ms(times) if times else None,
                "exe_kb": size // 1024,
                "first_run_ms": median_ms(first_runs) if first_runs else None,
                "again_run_ms": median_ms(again_runs) if again_runs else None,
                "output": out_text[:80],
            }
            report["compile"].append(row)
            print(f"| {name} | {link} | {row['compile_ms']} | {row['exe_kb']} KB | {row['first_run_ms']} | {row['again_run_ms']} | {row['output']} |")

    # 不注入 PATH 时动态链接的 C++ 程序能否运行（看是否依赖 libstdc++-6.dll）
    ok, _, _, exe = pr.compile(LC515_CPP, "cpp", static=False)
    if ok:
        lim = Limits(env=pr.run_env_bare)
        r = run_limited([str(exe)], b"1 3 2\n", lim, cwd=str(exe.parent))
        code = (r.exit_code or 0) & 0xFFFFFFFF
        report["dynamic_without_path"] = f"0x{code:08X}"
        print(f"\n动态链接、运行时 PATH 不含 gcc_dir：退出码 0x{code:08X}（0xC0000135 = 找不到 DLL）")

    # ---- 2. 限制
    print("\n## 2. 限制是否生效（-static，墙钟 3 s / CPU 2 s / 内存 256 MB / 输出 64 KB）")
    print("| 用例 | 退出码 | 总用时 ms（含启动） | 启动 ms | 墙钟超时 | CPU 超时 | 内存超限 | 进程数超限 | 输出超限 | 输出（前 60 字） |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for name, (lang, code, stdin) in LIMIT_CASES.items():
        reason = precheck(code)
        ok, _, cout, exe = pr.compile(code, lang, static=True)
        if not ok:
            print(f"| {name} | 编译失败 | | | | | | | {cout.strip()[:60]} |")
            report["limits"].append({"case": name, "compile_error": cout[:500]})
            continue
        r, dt = pr.run(exe, stdin, True)
        code_hex = f"0x{(r.exit_code or 0) & 0xFFFFFFFF:08X}"
        out = r.stdout.decode("utf-8", "replace").replace("\r\n", "\n").strip().replace("\n", " ⏎ ")[:60]
        row = {
            "case": name, "precheck": reason, "exit_code": code_hex, "time_ms": int(dt * 1000),
            "wall_timeout": r.wall_timeout, "cpu_timeout": r.cpu_timeout, "memory_hit": r.memory_hit,
            "process_limit_hit": r.process_limit_hit, "output_hit": r.output_hit, "stdout_bytes": len(r.stdout),
            "output": out, "notes": r.notes,
        }
        report["limits"].append(row)
        yn = lambda b: "是" if b else ""  # noqa: E731
        print(
            f"| {name}{'（预检会拒）' if reason else ''} | {code_hex} | {row['time_ms']} | {(r.notes[0].split()[0][6:] if r.notes else '')} | {yn(r.wall_timeout)} | {yn(r.cpu_timeout)} | "
            f"{yn(r.memory_hit)} | {yn(r.process_limit_hit)} | {yn(r.output_hit)} | {out} |"
        )

    print("\n## 2b. 预检")
    for name, code in PRECHECK_CASES.items():
        reason = precheck(code)
        report["precheck"].append({"case": name, "rejected": bool(reason), "reason": reason})
        print(f"- {name}: {'拒绝 —— ' + reason if reason else '通过'}")

    # ---- 3. 中文
    print("\n## 3. 中文输出")
    for name, lang, code in (("printf", "c", ZH_C), ("cout", "cpp", ZH_CPP)):
        ok, _, cout, exe = pr.compile(code, lang, static=True)
        if not ok:
            print(f"- {name}: 编译失败 {cout[:200]}")
            continue
        r, _ = pr.run(exe)
        text = r.stdout.decode("utf-8", "replace").strip()
        report["zh"].append({"case": name, "stdout": text, "ok": "中文" in text and "\ufffd" not in text})
        print(f"- {name}: {text!r}  {'正确' if '中文' in text and chr(0xFFFD) not in text else '乱码'}")

    # ---- 4. Defender：新 exe 首次运行 vs 同一 exe 再次运行
    print("\n## 4. 新生成 exe 首次运行延迟（hello.c，-static，各 5 个新 exe）")
    firsts, agains = [], []
    for i in range(5):
        ok, _, _, exe = pr.compile(HELLO_C.replace("hello", f"hello{i}{uuid.uuid4().hex[:6]}"), "c", True)
        if ok:
            _, t1 = pr.run(exe)
            _, t2 = pr.run(exe)
            firsts.append(t1)
            agains.append(t2)
    if firsts:
        report["defender"] = {"first_ms": [int(x * 1000) for x in firsts], "again_ms": [int(x * 1000) for x in agains]}
        print(f"首次：{report['defender']['first_ms']} ms；再次：{report['defender']['again_ms']} ms")

    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nJSON 已写到 {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
