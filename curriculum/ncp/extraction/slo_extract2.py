import os
"""Extract coded SLOs from an NCP progression-grid PDF (scanned tables with an OCR text layer).

Method: rasterise each page, detect the table's ruled grid lines (near-black long runs), assign each
OCR word to a grid cell, and split each column's text at "[SLO: X-GG-D-NN]" markers. A cell at the
top of a page's table that has no marker continues the column's last SLO from the previous page.

Output JSON: {code: {"text": str, "page": int, "pages": [..]}} plus headings found per page.
Args: pdf, out.json, code-prefix regex (e.g. "M" or "B|C").
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, os.environ.get("NCP_WORK", ".") + "/pylib")
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402

pdf, out, prefix = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
VOCR = Path(os.environ.get("NCP_WORK", ".") + "/vocr") / pdf.stem
CODE_RE = re.compile(
    rf"\[?\s*S\s*L\s*O\s*[:;.]?\s*\(?\s*(?P<code>(?:{prefix})\s*-\s*\d\s*\d\s*-\s*[A-Z]\s*\d?\s*-?\s*(?:\d\s*\d?|A\s*D\s*D))\s*\]?"
)
ZOOM = 2.0


def _longest_runs(mask):
    # longest consecutive True run along axis 0, per column
    best = np.zeros(mask.shape[1], dtype=int)
    cur = np.zeros(mask.shape[1], dtype=int)
    for row in mask:
        cur = np.where(row, cur + 1, 0)
        best = np.maximum(best, cur)
    return best


def grid_lines(page):
    pix = page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM))
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
    dark = (a < 215).all(axis=2) & ((a.max(axis=2).astype(int) - a.min(axis=2)) < 60)
    h, w = dark.shape
    vr = _longest_runs(dark)
    hr = _longest_runs(dark.T)
    vx = [x for x in range(w) if vr[x] > max(70, 0.1 * h)]
    hy = [y for y in range(h) if hr[y] > max(300, 0.35 * w)]

    def merge(vals):
        groups = []
        for v in vals:
            if groups and v - groups[-1][-1] <= 3:
                groups[-1].append(v)
            else:
                groups.append([v])
        return [sum(g) / len(g) / ZOOM for g in groups]

    return merge(vx), merge(hy)


def band(v, lines):
    for i in range(len(lines) - 1):
        if lines[i] <= v < lines[i + 1]:
            return i
    return None


doc = pymupdf.open(pdf)
slos: dict[str, dict] = {}
order: list[str] = []
last_in_col: dict[int, str] = {}
last_page: dict[str, int] = {}
headings: list[dict] = []
prev_ncols = None
for pno, page in enumerate(doc, start=1):
    vx, hy = grid_lines(page)
    vj = VOCR / f"p{pno:03d}.json"
    words = []
    if vj.exists():
        for w in json.loads(vj.read_text()):
            words.append((w["x0"] / 2.5, w["y0"] / 2.5, w["x1"] / 2.5, w["y1"] / 2.5, w["t"], w["line"]))
    # headings: text lines outside the grid
    vlines: dict[int, list] = {}
    for w in words:
        vlines.setdefault(w[5], []).append(w[4])
    for lw in vlines.values():
        s = " ".join(lw)
        if re.match(r"^(Domain|Strand|Standard|Sub-?\s*Strand|Theme|Unit|Chapter)\b", s, re.I):
            headings.append({"page": pno, "text": s})
    if len(vx) < 2 or len(hy) < 2:
        continue
    ncols = len(vx) - 1
    if prev_ncols is not None and ncols != prev_ncols:
        last_in_col = {}
    last_in_col = {c: k for c, k in last_in_col.items() if slos[k]["pages"][-1] >= pno - 1}
    prev_ncols = ncols
    cells: dict[tuple[int, int], list] = {}
    for w in words:
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        c, r = band(cx, vx), band(cy, hy)
        if c is None or r is None:
            continue
        cells.setdefault((c, r), []).append(w)
    for c in range(ncols):
        rows = sorted(r for (cc, r) in cells if cc == c)
        for r in rows:
            ws = cells[(c, r)]
            # reading order: by line then x (words already sorted by pymupdf)
            ly = {}
            for w in ws:
                ly.setdefault(w[5], []).append(w[1])
            ws.sort(key=lambda w: (sum(ly[w[5]]) / len(ly[w[5]]), w[0]))
            cell_text = " ".join(w[4] for w in ws)
            cell_text = " ".join(cell_text.split())
            parts = list(CODE_RE.finditer(cell_text))
            if not parts:
                if r == 0 and c in last_in_col and cell_text and not re.fullmatch(r"[-–—\s]*", cell_text) and not re.search(r"Benchmark|Standard|Student Learning Outcomes|Domain [A-Z]:", cell_text):
                    code = last_in_col[c]
                    slos[code]["text"] += " " + cell_text
                    if pno not in slos[code]["pages"]:
                        slos[code]["pages"].append(pno)
                continue
            head = cell_text[: parts[0].start()].strip()
            if head and r == 0 and c in last_in_col and not re.fullmatch(r"[-–—\s]*", head):
                code = last_in_col[c]
                slos[code]["text"] += " " + head
                if pno not in slos[code]["pages"]:
                    slos[code]["pages"].append(pno)
            pending: list[str] = []
            for i, m in enumerate(parts):
                code = re.sub(r"\s+", "", m.group("code"))
                end = parts[i + 1].start() if i + 1 < len(parts) else len(cell_text)
                body = cell_text[m.end() : end].strip()
                key = code
                n = 2
                while key in slos:
                    key = f"{code}#{n}"
                    n += 1
                slos[key] = {"text": body, "page": pno, "pages": [pno], "col": c, "row": r, "ncols": ncols, "shared_with": []}
                order.append(key)
                last_in_col[c] = key
                if not body or re.fullmatch(r"[\W_]*", body):
                    pending.append(key)
                    continue
                for pk in pending:
                    slos[pk]["text"] = body
                    slos[pk]["shared_with"] = [x for x in pending if x != pk] + [key]
                if pending:
                    slos[key]["shared_with"] = list(pending)
                pending = []
for k in slos:
    t = slos[k]["text"].replace("|", " ")
    slos[k]["text"] = " ".join(t.split())
out.write_text(json.dumps({"order": order, "slos": slos, "headings": headings}, ensure_ascii=False, indent=1))
print(pdf.name, "slos:", len(slos), "dups:", sum("#" in k for k in slos))
