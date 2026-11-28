"""把 pptx 渲染成逐页 PNG + 一张拼图（montage），供肉眼核对。Mac / Windows 通用。

  python build/render.py out.pptx [--dpi 110] [--cols 3] [--montage x.png]

LibreOffice 无头转 PDF（独立的临时用户配置目录，不与已打开的 LibreOffice 冲突）→ pdftoppm 出 PNG → PIL 拼图。
字体：评委机器是 Windows + Office，页面字体写的是“微软雅黑”。Mac 没有这个字体，LibreOffice 会换成别的黑体，
换行位置就和 PowerPoint 不一样。所以渲染前把 build/_fonts/ 里的字体文件（msyh.ttc / msyhbd.ttc，从 Windows
C:/Windows/Fonts 拷来，不入 git）放进 LibreOffice 配置目录 build/_lo_profile 的 user/fonts/，LibreOffice 会直接加载，不用安装到系统。
_fonts 为空时照常渲染（字体被替换，只作粗看）。
不要用 PowerPoint COM（Windows 本机会挂死）。最终以 PowerPoint 打开为准。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONTS = HERE / "_fonts"


def _which(*names: str) -> str:
    for n in names:
        if os.path.isabs(n) and Path(n).exists():
            return n
        p = shutil.which(n)
        if p:
            return p
    raise FileNotFoundError(f"找不到 {names}")


SOFFICE = _which("soffice", "/Applications/LibreOffice.app/Contents/MacOS/soffice",
                 r"D:/Programs/文档相关/LibreOffice/program/soffice.com")
PDFTOPPM = _which("pdftoppm", r"D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/Library/bin/pdftoppm.exe")


def to_pdf(pptx: Path, outdir: Path) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    # 固定的 LibreOffice 配置目录（build/_lo_profile，不入 git，反复用；本项目不删文件，所以不用一次性临时目录）
    prof = HERE / "_lo_profile"
    fdir = prof / "user" / "fonts"
    fdir.mkdir(parents=True, exist_ok=True)
    for f in FONTS.glob("*.tt[cf]"):
        if not (fdir / f.name).exists():
            shutil.copy2(f, fdir / f.name)
    subprocess.run([SOFFICE, f"-env:UserInstallation={prof.as_uri()}", "--headless", "--norestore",
                    "--convert-to", "pdf", "--outdir", str(outdir), str(pptx)],
                   check=True, timeout=300, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pdf = outdir / (pptx.stem + ".pdf")
    if not pdf.exists():
        raise RuntimeError("LibreOffice 没有产出 PDF")
    return pdf


def to_pngs(pdf: Path, outdir: Path, dpi: int) -> list[Path]:
    # 旧的 page-*.png 由 pdftoppm 同名覆盖；页数变少时多出来的旧页挪到 _old/（不删）
    old = sorted(outdir.glob("page-*.png"))
    subprocess.run([PDFTOPPM, "-r", str(dpi), "-png", str(pdf), str(outdir / "page")], check=True, timeout=300)
    new = sorted(outdir.glob("page-*.png"))
    fresh = [p for p in new if p.stat().st_mtime >= pdf.stat().st_mtime - 1]
    for p in set(old) - set(fresh):
        (outdir / "_old").mkdir(exist_ok=True)
        p.rename(outdir / "_old" / p.name)
    return sorted(fresh)


def _font(size: int):
    for f in ("/System/Library/Fonts/Menlo.ttc", "C:/Windows/Fonts/consola.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def montage(pngs: list[Path], out: Path, cols: int = 3, gap: int = 16, width: int = 900) -> Path:
    ims = [Image.open(p).convert("RGB") for p in pngs]
    ims = [im.resize((width, round(im.height * width / im.width)), Image.LANCZOS) for im in ims]
    h = ims[0].height
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * width + (cols + 1) * gap, rows * (h + gap + 24) + gap), (205, 200, 190))
    d = ImageDraw.Draw(sheet)
    f = _font(18)
    for i, im in enumerate(ims):
        r, c = divmod(i, cols)
        x, y = gap + c * (width + gap), gap + r * (h + gap + 24)
        d.text((x, y), f"{i + 1:02d}", fill=(60, 50, 40), font=f)
        sheet.paste(im, (x, y + 24))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def render(pptx, dpi: int = 110, cols: int = 3, montage_path=None) -> tuple[list[Path], Path]:
    pptx = Path(pptx).resolve()
    outdir = pptx.parent / "_render" / pptx.stem
    pdf = to_pdf(pptx, outdir)
    pngs = to_pngs(pdf, outdir, dpi)
    m = montage(pngs, Path(montage_path) if montage_path else pptx.with_name(pptx.stem + "_montage.png"), cols)
    return pngs, m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--cols", type=int, default=3)
    ap.add_argument("--montage")
    a = ap.parse_args()
    pngs, m = render(a.pptx, a.dpi, a.cols, a.montage)
    print(f"PAGES {len(pngs)} → {pngs[0].parent}")
    print(f"MONTAGE {m}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
