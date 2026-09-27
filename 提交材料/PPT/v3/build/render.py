"""把 pptx 渲染成逐页 PNG + 一张拼图（montage），供肉眼核对。

  python build/render.py out.pptx [--dpi 110] [--cols 2] [--montage x.png]

LibreOffice 无头转 PDF（独立的临时用户配置目录，不与已打开的 LibreOffice 冲突）→ pdftoppm 出 PNG → PIL 拼图。
不要用 PowerPoint COM（本机会挂死）。注意 LibreOffice 与 PowerPoint 的排版有细微差别
（行距略松、阴影模糊半径不同），最终以 PowerPoint 打开为准。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SOFFICE = r"D:/Programs/文档相关/LibreOffice/program/soffice.com"
PDFTOPPM = r"D:/Programs/DevEnvironments/Anaconda/anaconda3/envs/myenv/Library/bin/pdftoppm.exe"


def to_pdf(pptx: Path, outdir: Path) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    prof = Path(tempfile.mkdtemp(prefix="lo-render-"))
    try:
        subprocess.run([SOFFICE, f"-env:UserInstallation={prof.as_uri()}", "--headless", "--norestore",
                        "--convert-to", "pdf", "--outdir", str(outdir), str(pptx)],
                       check=True, timeout=300, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    pdf = outdir / (pptx.stem + ".pdf")
    if not pdf.exists():
        raise RuntimeError("LibreOffice 没有产出 PDF")
    return pdf


def to_pngs(pdf: Path, outdir: Path, dpi: int) -> list[Path]:
    for old in outdir.glob("page-*.png"):
        old.unlink()
    subprocess.run([PDFTOPPM, "-r", str(dpi), "-png", str(pdf), str(outdir / "page")], check=True, timeout=300)
    return sorted(outdir.glob("page-*.png"))


def montage(pngs: list[Path], out: Path, cols: int = 2, gap: int = 16, width: int = 1000) -> Path:
    ims = [Image.open(p).convert("RGB") for p in pngs]
    ims = [im.resize((width, round(im.height * width / im.width)), Image.LANCZOS) for im in ims]
    h = ims[0].height
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * width + (cols + 1) * gap, rows * (h + gap + 22) + gap), (200, 196, 188))
    d = ImageDraw.Draw(sheet)
    try:
        f = ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 16)
    except OSError:
        f = ImageFont.load_default()
    for i, im in enumerate(ims):
        r, c = divmod(i, cols)
        x, y = gap + c * (width + gap), gap + r * (h + gap + 22)
        d.text((x, y), f"{i + 1:02d}", fill=(60, 50, 40), font=f)
        sheet.paste(im, (x, y + 22))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def render(pptx, dpi: int = 110, cols: int = 2, montage_path=None) -> tuple[list[Path], Path]:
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
    ap.add_argument("--cols", type=int, default=2)
    ap.add_argument("--montage")
    a = ap.parse_args()
    pngs, m = render(a.pptx, a.dpi, a.cols, a.montage)
    print(f"PAGES {len(pngs)} → {pngs[0].parent}")
    print(f"MONTAGE {m}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
