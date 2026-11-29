"""校验课程包编程题 packs/<pack>/labs/<topic>/<lab>.yaml（schema 见方案 §4.6 与三语言契约 §1），真编译 / 真运行参考答案。

用法（在 backend/ 目录下）：
  python -m scripts.verify_labs                         # settings.toml 的 default_pack
  python -m scripts.verify_labs --pack data-structures
  python -m scripts.verify_labs --pack-dir ../packs/data-structures --only inorder-complete
  python -m scripts.verify_labs --write-expected        # 把主语言参考答案跑出的输出回写到顶层 tests[].expected

检查（任何一条不过 → 非零退出）：
  - YAML 语法（同一个表里键重复也算错）；必填字段 id / topic / title / mode(complete|fix|write) / lang(c|cpp|py) /
    goal / starter / solution / tests；
  - id 全局唯一；topic 与所在目录名一致；tests 每项有 name、stdin（字符串）；compare ∈ exact|trim|tokens；
  - hints 最多 2 条；time_limit_ms 是正整数（可省）；至少一个非隐藏用例；profiles（可省）里的学段课程包 pack.yaml 里要有；
    再过一遍 labbank.validate_lab（多写了不认识的字段也算错）；
  - variants（可省）：键 ∈ c / cpp / py 且不与主语言重复、每种语言一次；每个版本有 starter / solution，hints ≤ 2 条；
  - 主语言 solution 通过预检、能编译（Python = 语法检查）、每个用例运行 status = ok（打印跑出的 expected）；
  - yaml 里写了 expected 的，必须与跑出来的一致（按 compare 规则）；没写的提示用 --write-expected 补；
  - 每个 variant 的 solution 同样真跑，输出必须按 compare 与主语言跑出的一致；
  - 每种语言的 starter 非空、通过预检；fix 题的 starter 必须能编译 / 通过语法检查；complete / write 的 starter
    编译不过只警告；starter 原样就能通过全部用例的只警告（题目可能出错了）。
  - 需要的编译器 / Python 解释器不可用 → 该题报错。
每题一行 `✓ <路径>  [mode / cpp+c+py / n 个用例]`。--write-expected 只回写顶层 tests（variants 不动内容，整个文件按 yaml 重新排版）。
labs 目录不存在或没有 yaml：打印提示，正常退出。不读写 data/coderun-cache.json。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from app.agent import labbank
from app.coderun import runner
from app.coderun.precheck import precheck, precheck_python
from app.packs.loader import default_pack_id
from app.config import PACKS_DIR

REQUIRED = ("id", "topic", "title", "mode", "lang", "goal", "starter", "solution", "tests")
MODES = ("complete", "fix", "write")
LANG_CN = {"c": "C", "cpp": "C++", "py": "Python"}


class _LiteralDumper(yaml.SafeDumper):
    pass


def _str_repr(dumper: yaml.SafeDumper, data: str):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


_LiteralDumper.add_representer(str, _str_repr)


def _short(s: str, n: int = 200) -> str:
    s = s.replace("\n", "⏎")
    return s if len(s) <= n else s[:n] + "…"


def _precheck(code: str, lang: str) -> str | None:
    return precheck_python(code) if lang == "py" else precheck(code)


def _hints_errs(hints, where: str) -> list[str]:
    if hints is None:
        return []
    if not isinstance(hints, list) or len(hints) > 2:
        return [f"{where}hints 必须是列表且最多 2 条"]
    return []


def check_variants(lab: dict) -> list[str]:
    errs: list[str] = []
    variants = lab.get("variants")
    if variants is None:
        return errs
    if not isinstance(variants, dict):
        return ["variants 必须是 {语言: {starter, solution, hints?}} 的表"]
    main = labbank.norm_lang(lab.get("lang"))
    seen: set[str] = set()
    for key, v in variants.items():
        lang = labbank.norm_lang(key)
        where = f"variants.{key}："
        if lang not in labbank.LANGS:
            errs.append(f"{where}语言只能是 c / cpp / py")
            continue
        if lang == main:
            errs.append(f"{where}与主语言 lang 重复（主语言的代码写在顶层）")
        if lang in seen:
            errs.append(f"{where}语言 {lang} 出现了不止一次")
        seen.add(lang)
        if not isinstance(v, dict):
            errs.append(f"{where}必须是表")
            continue
        extra = set(v) - {"starter", "solution", "hints"}
        if extra:
            errs.append(f"{where}多了字段 {sorted(extra)}")
        for k in ("starter", "solution"):
            if not isinstance(v.get(k), str) or not v[k].strip():
                errs.append(f"{where}缺少 {k}")
        errs += _hints_errs(v.get("hints"), where)
    return errs


def check_schema(lab: dict, path: Path) -> list[str]:
    errs: list[str] = []
    for k in REQUIRED:
        if k not in lab or lab[k] in (None, "", []):
            errs.append(f"缺少字段 {k}")
    if errs:
        return errs
    if lab["mode"] not in MODES:
        errs.append(f"mode 只能是 {'/'.join(MODES)}，现在是 {lab['mode']!r}")
    if labbank.norm_lang(lab["lang"]) not in labbank.LANGS:
        errs.append(f"lang 只能是 c / cpp / py，现在是 {lab['lang']!r}")
    if lab["topic"] != path.parent.name:
        errs.append(f"topic {lab['topic']!r} 与所在目录 {path.parent.name!r} 不一致")
    if lab.get("compare", "trim") not in runner.COMPARE_MODES:
        errs.append(f"compare 只能是 {'/'.join(runner.COMPARE_MODES)}")
    errs += _hints_errs(lab.get("hints") or [], "")
    tl = lab.get("time_limit_ms")
    if tl is not None and (not isinstance(tl, int) or tl <= 0):
        errs.append("time_limit_ms 必须是正整数")
    errs += check_variants(lab)
    tests = lab["tests"]
    if not isinstance(tests, list):
        return errs + ["tests 必须是列表"]
    names = set()
    for i, t in enumerate(tests):
        if not isinstance(t, dict):
            errs.append(f"tests[{i}] 不是表")
            continue
        if not t.get("name"):
            errs.append(f"tests[{i}] 缺 name")
        elif t["name"] in names:
            errs.append(f"tests[{i}] name 重复：{t['name']}")
        names.add(t.get("name"))
        if not isinstance(t.get("stdin", ""), str):
            errs.append(f"tests[{i}] stdin 必须是字符串")
        if "expected" in t and not isinstance(t["expected"], str):
            errs.append(f"tests[{i}] expected 必须是字符串")
    if tests and all(isinstance(t, dict) and t.get("hidden") for t in tests):
        errs.append("至少要有一个非隐藏用例")
    return errs


def lab_langs(lab: dict) -> list[str]:
    """[主语言, *variants]（已归一）。"""
    main = labbank.norm_lang(lab["lang"])
    return [main, *[labbank.norm_lang(k) for k in (lab.get("variants") or {}) if labbank.norm_lang(k) != main]]


def code_of(lab: dict, lang: str, key: str) -> str:
    """某种语言的 starter / solution。"""
    if lang == labbank.norm_lang(lab["lang"]):
        return lab.get(key) or ""
    for k, v in (lab.get("variants") or {}).items():
        if labbank.norm_lang(k) == lang and isinstance(v, dict):
            return v.get(key) or ""
    return ""


def run_solution(lab: dict, lang: str | None = None) -> tuple[list[str] | None, list[str]]:
    """编译某种语言的参考答案并跑每个用例。返回 (每个用例的输出 | None, 错误列表)。不走缓存。"""
    lang = lang or labbank.norm_lang(lab["lang"])
    name = LANG_CN[lang]
    code = code_of(lab, lang, "solution")
    if not runner.available(lang):
        return None, [f"{name} 的{'Python 解释器' if lang == 'py' else '编译器'}不可用，没法验证 {name} 版本"]
    reason = _precheck(code, lang)
    if reason:
        return None, [f"{name} solution 没通过预检：{reason}"]
    cr = runner.compile_source(code, lang)
    try:
        if not cr.ok:
            return None, [f"{name} solution 编译失败（{cr.status}）：{cr.message}\n{cr.output}"]
        limits = runner.limits_for(lang, lab.get("time_limit_ms"))
        outs, errs = [], []
        for t in lab["tests"]:
            r = runner.run_program(cr, str(t.get("stdin") or ""), limits)
            if r.status != "ok":
                errs.append(f"{name} solution 在用例「{t.get('name')}」上 {r.status}：{r.message}（用时 {r.time_ms} ms）")
            outs.append(r.stdout)
        return (None if errs else outs), errs
    finally:
        runner.cleanup(cr.workdir)


def check_starter(lab: dict, expected: list[str] | None, lang: str | None = None) -> tuple[list[str], list[str]]:
    """某种语言的 starter。返回 (错误, 警告)。"""
    lang = lang or labbank.norm_lang(lab["lang"])
    name = LANG_CN[lang]
    errs, warns = [], []
    starter = code_of(lab, lang, "starter")
    if not starter.strip():
        return [f"{name} starter 是空的"], warns
    reason = _precheck(starter, lang)
    if reason:
        return [f"{name} starter 没通过预检：{reason}"], warns
    if expected is not None and runner.available(lang):
        tests = [{**t, "expected": e} for t, e in zip(lab["tests"], expected)]
        jr = runner.judge(starter, lang, tests, lab.get("compare", "trim"), lab.get("time_limit_ms"))
        if jr.status == "compile_error":
            msg = f"{name} starter {'语法检查不过' if lang == 'py' else '编译不过'}：{jr.message}"
            (errs if lab["mode"] == "fix" else warns).append(msg)
        elif jr.status == "ok" and jr.passed == jr.total:
            warns.append(f"{name} starter 原样就能通过全部用例——题目是不是出错了？")
        elif jr.status not in ("ok", "compile_error"):
            errs.append(f"{name} starter 判题异常（{jr.status}）：{jr.message}")
    return errs, warns


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pack", help="课程包 id（默认 settings.toml 的 default_pack）")
    ap.add_argument("--pack-dir", help="直接指定课程包目录")
    ap.add_argument("--only", help="只校验这些 lab id（逗号分隔）")
    ap.add_argument("--write-expected", action="store_true", help="把主语言跑出的输出回写到顶层 tests[].expected")
    ap.add_argument("--no-starter", action="store_true", help="跳过 starter 检查")
    args = ap.parse_args()

    pack_dir = Path(args.pack_dir) if args.pack_dir else PACKS_DIR / (args.pack or default_pack_id())
    labs_dir = pack_dir / "labs"
    files = sorted(labs_dir.glob("**/*.yaml")) if labs_dir.is_dir() else []
    if not files:
        print(f"没有编程题：{labs_dir} 不存在或没有 *.yaml，跳过。")
        return 0
    if not runner.available() and not runner.available("py"):
        print("找不到 gcc / g++，也找不到 Python 解释器：请检查 config/settings.local.toml 的 [coderun] gcc_dir / python_exe。")
        return 2
    print(f"编译器：{runner.gcc_version() or '（不可用：C / C++ 版本会报错）'}")
    print(f"Python：{runner.python_version() or '（不可用：Python 版本会报错）'}")
    print(f"课程包：{pack_dir}\n")
    only = {x.strip() for x in args.only.split(",")} if args.only else None
    try:
        pack_meta = yaml.safe_load((pack_dir / "pack.yaml").read_text(encoding="utf-8")) or {}
        pack_profiles = {str(x.get("id")) for x in pack_meta.get("profiles") or [] if isinstance(x, dict)}
    except (OSError, yaml.YAMLError):
        pack_profiles = set()

    failed, warned, seen = 0, 0, {}
    for path in files:
        rel = path.relative_to(pack_dir)
        try:
            lab = labbank.load_yaml(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            print(f"✗ {rel}: YAML 语法错误：{e}")
            failed += 1
            continue
        if not isinstance(lab, dict):
            print(f"✗ {rel}: 顶层必须是表")
            failed += 1
            continue
        if only and lab.get("id") not in only:
            continue
        errs = check_schema(lab, path)
        if not errs:
            try:
                labbank.validate_lab(lab, where=str(rel))
            except labbank.LabError as e:
                errs.append(str(e))
        bad_prof = [x for x in (lab.get("profiles") or []) if pack_profiles and x not in pack_profiles]
        if bad_prof:
            errs.append(f"profiles 里有课程包没有的学段：{bad_prof}（课程包有 {sorted(pack_profiles)}）")
        lid = lab.get("id")
        if lid in seen:
            errs.append(f"id {lid!r} 与 {seen[lid]} 重复")
        seen[lid] = rel
        if errs:
            print(f"✗ {rel}")
            for e in errs:
                print(f"    - {e}")
            failed += 1
            continue

        langs = lab_langs(lab)
        outs, run_errs = run_solution(lab, langs[0])
        errs += run_errs
        warns: list[str] = []
        compare = lab.get("compare", "trim")
        changed = False
        if outs is not None:
            for t, got in zip(lab["tests"], outs):
                if "expected" in t:
                    if not runner.outputs_match(got, t["expected"], compare):
                        if args.write_expected:
                            t["expected"] = got
                            changed = True
                        else:
                            errs.append(
                                f"用例「{t['name']}」的 expected 与参考答案输出不一致："
                                f"写的 {_short(t['expected'])!r}，跑出 {_short(got)!r}"
                            )
                else:
                    if args.write_expected:
                        t["expected"] = got
                        changed = True
                    else:
                        warns.append(f"用例「{t['name']}」没写 expected（可用 --write-expected 补）")
            # 其它语言版本：输出必须与主语言一致
            for lang in langs[1:]:
                v_outs, v_errs = run_solution(lab, lang)
                errs += v_errs
                if v_outs is not None:
                    for t, want, got in zip(lab["tests"], outs, v_outs):
                        if not runner.outputs_match(got, want, compare):
                            errs.append(
                                f"{LANG_CN[lang]} solution 在用例「{t['name']}」上与主语言输出不一致："
                                f"主语言 {_short(want)!r}，{LANG_CN[lang]} {_short(got)!r}"
                            )
            if not args.no_starter:
                for lang in langs:
                    s_errs, s_warns = check_starter(lab, outs, lang)
                    errs += s_errs
                    warns += s_warns

        mark = "✗" if errs else ("!" if warns else "✓")
        print(f"{mark} {rel}  [{lab['mode']} / {'+'.join(langs)} / {len(lab['tests'])} 个用例]")
        if outs is not None:
            for t, got in zip(lab["tests"], outs):
                tag = "（隐藏）" if t.get("hidden") else ""
                print(f"    {t['name']}{tag}: stdin={_short(str(t.get('stdin') or ''), 60)!r} → {_short(got, 80)!r}")
        for e in errs:
            print(f"    - 错误：{e}")
        for w in warns:
            print(f"    - 警告：{w}")
        if errs:
            failed += 1
        elif warns:
            warned += 1
        if changed and not errs:
            path.write_text(
                yaml.dump(lab, Dumper=_LiteralDumper, allow_unicode=True, sort_keys=False, width=1000),
                encoding="utf-8",
            )
            print("    已回写 expected")

    total = len(seen)
    print(f"\n共 {total} 道：失败 {failed}，有警告 {warned}。")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
