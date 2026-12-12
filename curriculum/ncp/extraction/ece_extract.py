import os
"""Extract NCP ECE expected learning outcomes (3-4 / 4-5 year columns) from Vision OCR + page grid."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, os.environ.get("NCP_WORK", ".") + "/pylib")
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402

BASE = Path(os.environ.get("NCP_WORK", ".") + "")
ZOOM = 2.0
doc = pymupdf.open(BASE / "pdfs/ece_pg.pdf")


def runs(mask):
    best = np.zeros(mask.shape[1], dtype=int)
    cur = np.zeros(mask.shape[1], dtype=int)
    for row in mask:
        cur = np.where(row, cur + 1, 0)
        best = np.maximum(best, cur)
    return best


def merge(vals):
    groups = []
    for v in vals:
        if groups and v - groups[-1][-1] <= 3:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [sum(g) / len(g) for g in groups]


out = []
domain = strand = ""
for pno in range(8, 32):
    page = doc[pno - 1]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM))
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
    dark = (a < 215).all(axis=2) & ((a.max(axis=2).astype(int) - a.min(axis=2)) < 60)
    h, w = dark.shape
    vx = merge([x for x in range(w) if runs(dark)[x] > 0.1 * h])
    hy = merge([y for y in range(h) if runs(dark.T)[y] > 0.3 * w])
    words = json.loads((BASE / f"vocr/ece_pg/p{pno:03d}.json").read_text())
    lines: dict[int, list] = {}
    for wd in words:
        lines.setdefault(wd["line"], []).append(wd)
    for ws in lines.values():
        s = " ".join(x["t"] for x in ws)
        m = re.match(r"^Domain\s+([A-G]):\s*(.+)$", s)
        if m:
            domain = f"{m.group(1)}: {m.group(2)}"
        m = re.match(r"^Strand\s*([A-Z]?\d+[ab]?)\s*:\s*(.+)$", s)
        if m:
            strand = f"{m.group(1)}: {m.group(2)}"
    # px coords at zoom 2 -> vision coords at zoom 2.5
    sc = 2.5 / ZOOM
    vxs = [v * sc for v in vx]
    hys = [v * sc for v in hy]
    if len(vxs) < 3:
        print("page", pno, "grid?", vx, file=sys.stderr)
        continue
    # columns: code | 3-4 | 4-5 ; use the last 3 intervals that are wide
    cols = list(zip(vxs, vxs[1:]))
    cols = [c for c in cols if c[1] - c[0] > 40]
    code_col, c34, c45 = cols[0], cols[1], cols[-1]
    sep_x = int(c34[1] / sc)  # separator between age columns, zoom-2 px
    codews = sorted([wd for wd in words if code_col[0] <= (wd["x0"] + wd["x1"]) / 2 < code_col[1]], key=lambda x: x["y0"])
    starts = [wd["y0"] for wd in codews if wd["t"].lstrip("[").upper().startswith("SLO")]
    table_bottom = hys[-1] if hys else 1e9
    bands = [(y - 10, (starts[i + 1] - 10) if i + 1 < len(starts) else table_bottom) for i, y in enumerate(starts)]
    for r0, r1 in bands:
        cell = {"code": [], "a": [], "b": []}
        for wd in words:
            cx, cy = (wd["x0"] + wd["x1"]) / 2, (wd["y0"] + wd["y1"]) / 2
            if not r0 <= cy < r1:
                continue
            if code_col[0] <= cx < code_col[1]:
                cell["code"].append(wd)
            elif c34[0] <= cx < c34[1]:
                cell["a"].append(wd)
            elif c45[0] <= cx < c45[1]:
                cell["b"].append(wd)
        code_txt = "".join(x["t"] for x in sorted(cell["code"], key=lambda x: (x["y0"], x["x0"])))
        m = re.search(r"ECE-?0?0-?([A-G]\d[ab]?)-?(\d\d)", re.sub(r"[^A-Za-z0-9-]", "", code_txt))
        if not m:
            continue
        code = f"ECE-00-{m.group(1)}-{m.group(2)}"
        y0, y1 = int(r0 / sc) + 3, int(r1 / sc) - 3
        seg = dark[y0:y1, max(sep_x - 2, 0) : sep_x + 3].any(axis=1)
        merged = seg.mean() < 0.6

        def txt(ws):
            ws = sorted(ws, key=lambda x: (round(x["y0"] / 12), x["x0"]))
            return " ".join(" ".join(x["t"] for x in ws).replace("|", " ").split())

        if merged:
            both = txt(cell["a"] + cell["b"])
            a34 = b45 = both
        else:
            a34, b45 = txt(cell["a"]), txt(cell["b"])
        out.append({"code": code, "page": pno, "domain": domain, "strand": strand, "merged": bool(merged),
                    "age_3_4": a34, "age_4_5": b45})
(BASE / "ext2/ece.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(len(out))
