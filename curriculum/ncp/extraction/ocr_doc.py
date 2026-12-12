import os
"""Render every page of a PDF (zoom 2.5), OCR with the Vision tool in batches, keep only JSON.
Args: pdf, outdir."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.environ.get("NCP_WORK", ".") + "/pylib")
import pymupdf  # noqa: E402

OCR = os.environ.get("NCP_WORK", ".") + "/ocr/ocr"
pdf, outdir = Path(sys.argv[1]), Path(sys.argv[2])
outdir.mkdir(parents=True, exist_ok=True)
doc = pymupdf.open(pdf)
batch: list[Path] = []


def flush() -> None:
    if batch:
        subprocess.run([OCR, *map(str, batch)], check=False)
        for p in batch:
            p.unlink(missing_ok=True)
        batch.clear()


for i, page in enumerate(doc, start=1):
    js = outdir / f"p{i:03d}.json"
    if js.exists():
        continue
    png = outdir / f"p{i:03d}.png"
    page.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5)).save(png)
    batch.append(png)
    if len(batch) >= 10:
        flush()
flush()
print(pdf.name, "done", doc.page_count)
