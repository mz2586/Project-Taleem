import os
"""Extract Computer Science SLOs: grades 9-12 from the NCC SLO assessment frameworks (digital tables),
grades 6-8 from the CS Assessment Framework (VI-VIII) 'Codes, SLOs and Assessment Strategies' tables."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, os.environ.get("NCP_WORK", ".") + "/pylib")
import pymupdf  # noqa: E402

BASE = Path(os.environ.get("NCP_WORK", ".") + "")
out = []
for g in ("09", "10", "11", "12"):
    doc = pymupdf.open(BASE / f"pdfs2/cs_af_{g}.pdf")
    for pno, page in enumerate(doc, start=1):
        for t in page.find_tables().tables:
            for row in t.extract():
                cells = [" ".join((c or "").split()) for c in row]
                code_i = next((i for i, c in enumerate(cells) if re.search(r"CS-\d\d-[A-Z]-\d\d", c)), None)
                if code_i is None:
                    continue
                code = re.search(r"CS-\d\d-[A-Z]-\d\d", cells[code_i]).group(0)
                out.append({
                    "file_grade": g, "code": code, "page": pno,
                    "domain": cells[1] if len(cells) > 1 else "",
                    "standard": cells[2] if len(cells) > 2 else "",
                    "benchmark": cells[3] if len(cells) > 3 else "",
                    "topic": cells[4] if len(cells) > 4 else "",
                    "text": cells[code_i + 1] if len(cells) > code_i + 1 else "",
                    "status": cells[code_i + 2] if len(cells) > code_i + 2 else "",
                    "cognitive": cells[code_i + 4] if len(cells) > code_i + 4 else "",
                })
# grades 6-8: parse page words of the "Codes, SLOs and Assessment Strategies" tables by x-position
doc = pymupdf.open(BASE / "pdfs2/cs_af_68.pdf")
seen = set()
for pno in range(15, 40):
    page = doc[pno - 1]
    words = page.get_text("words", sort=True)
    codes = [w for w in words if re.fullmatch(r"CS-0[678]-[A-Z]-(\d\d|Add)", w[4])]
    if not codes:
        continue
    # SLO text column: right of code column, left of the "Codes" column (e.g. 'CUC A-01')
    for i, cw in enumerate(codes):
        code = cw[4]
        if code in seen:
            continue
        y_end = codes[i + 1][1] if i + 1 < len(codes) else cw[1] + 80
        x_lo = cw[2] + 2
        same_line = [w for w in words if abs(w[1] - cw[1]) < 3 and w[0] > x_lo]
        # stop at the short domain code (CUC/CAP/CANC/CCP/A..) column
        stop = next((w[0] for w in same_line if re.fullmatch(r"[A-Z]{2,5}", w[4]) and w[0] > x_lo + 150), x_lo + 260)
        body = [w for w in words if cw[1] - 2 <= w[1] < y_end - 2 and x_lo <= w[0] < stop - 2]
        body.sort(key=lambda w: (round(w[1] / 3), w[0]))
        text = " ".join(w[4] for w in body)
        seen.add(code)
        out.append({"file_grade": code[3:5], "code": code, "page": pno, "domain": "", "standard": "",
                    "benchmark": "", "topic": "", "text": " ".join(text.split()), "status": "", "cognitive": ""})
(BASE / "ext2/cs.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(len(out))
