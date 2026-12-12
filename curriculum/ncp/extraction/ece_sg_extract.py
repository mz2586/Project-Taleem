import os
"""Extract ECE expected learning outcomes from the NCP ECE Suggested Guidelines (digital PDF tables)."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, os.environ.get("NCP_WORK", ".") + "/pylib")
import pymupdf  # noqa: E402

BASE = Path(os.environ.get("NCP_WORK", ".") + "")
doc = pymupdf.open(BASE / "pdfs/ece_sg.pdf")
out = []
domain = strand = ""
for pno in range(18, 60):
    page = doc[pno - 1]
    for t in page.find_tables().tables:
        rows = t.extract()
        for row in rows:
            cells = [c if c is None else " ".join(c.split()) for c in row]
            joined = " ".join(c for c in cells if c)
            m = re.match(r"^Domain\s+([A-G])\s*:\s*(.+)$", joined)
            if m:
                domain = f"{m.group(1)}: {m.group(2)}"
                continue
            m = re.match(r"^Strand\s*([A-Z]?\d+[ab]?)\s*:\s*(.+)$", joined)
            if m:
                strand = f"{m.group(1)}: {m.group(2)}"
                continue
            code_cell = cells[0] or ""
            m = re.search(r"ECE-?\s*0?0-([A-G]\d[ab]?)-(\d\d)", code_cell.replace(" ", ""))
            if not m:
                continue
            code = f"ECE-00-{m.group(1)}-{m.group(2)}"
            body = cells[1:]
            # body columns: find the two age columns (non-code); None marks a merged (spanned) cell
            texts = body[1:3] if len(body) >= 3 else body
            a34 = texts[0]
            b45 = texts[1] if len(texts) > 1 else None
            merged = False
            if a34 and b45 is None:
                b45, merged = a34, True
            elif b45 and a34 is None:
                a34, merged = b45, True
            out.append({"code": code, "page": pno, "domain": domain, "strand": strand, "merged": merged,
                        "age_3_4": a34 or "", "age_4_5": b45 or ""})
(BASE / "ext2/ece_sg.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(len(out), len({o["code"] for o in out}))
