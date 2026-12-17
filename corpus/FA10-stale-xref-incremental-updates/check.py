"""Oracle for FA10-stale-xref-incremental-updates (run with --mock pseudo).

Input (gen/make.py rebuilds all variants + truth.json): a 6-page A5 English memoir excerpt (Word-like
metadata, embedded Caladea, two 900x560 JPEG illustrations on pages 3 and 5) edited and saved
INCREMENTALLY three times; the third save crashed:
  rev1  page 2 content stream replaced (same object number)
  rev2  page 5 content stream + page 5 illustration replaced ("lane" photo)
  rev3  page 3 content stream + page 3 illustration replaced ("hives" photo, "hawthorn" text)
  t_crash_tail.pdf     CASE PDF. rev3 objects complete, its xref table cut off half-way (no trailer, no
                       startxref, no %%EOF). PDFium (Edge), MuPDF and Acrobat rebuild the xref and show
                       rev3; pdfminer finds rev2's startxref (valid, so no fallback) and reads rev2 text.
  m_mid_object.pdf     rev3 complete but its startxref points into the middle of rev3's image stream.
  s_stale_offsets.pdf  rev3 complete, but every rev3 xref offset is 37 bytes early (stale). MuPDF and
                       Acrobat repair and show rev3; PDFium does not rebuild and shows page 3 blank.

Judged as the end user (Czech reader of the output PDF), against what MuPDF/Acrobat show (rev3):
  * success; every printed text of every page (title page, headings, body paragraphs, captions) appears
    translated (pseudo mock: "CZ:" entries, Latin words end in "š") in page order;
  * no text from a superseded revision (rev0/rev2 page 3, rev0 page 2 and page 5 versions);
  * exactly two illustrations, intact (900x560-ish, not strips): page 3 = beehives photo, page 5 = lane
    photo -- never the superseded orchard/meadow pictures; a picture never sits next to a caption of
    another revision (beehive photo captioned "The orchard ... drawn by my sister").
  * s_stale_offsets only: a clean refusal (BookTrError with a specific code, no paid calls, no output PDF,
    job not 'running') is also acceptable, since the app's renderer (PDFium) cannot show page 3.
"""
from __future__ import annotations

import io
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
truth = json.loads((HERE / "truth.json").read_text("utf-8"))
name = Path(report.get("pdf", "")).name
variant = name.split("_")[0]
problems: list[str] = []
exc = report.get("exception") or {}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("š", "").replace("\u00ad", "").replace("CZ:", "")
    return "".join(c for c in s.casefold() if c.isalnum())


def done(label: str):
    if problems:
        print(f"FAIL FA10-stale-xref-incremental-updates [{name}]:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print(f"OK FA10-stale-xref-incremental-updates [{name}] ({label})")
    sys.exit(0)


if not report.get("success"):
    status = (report.get("job_status") or {}).get("status")
    if variant == "s" and exc.get("type") == "BookTrError" and exc.get("code") not in (None, "", "unknown"):
        calls = {k: v for k, v in (report.get("api_calls") or {}).items() if v}
        if calls:
            problems.append(f"paid API calls for a refused file: {calls}")
        out = report.get("output_pdf")
        if out and Path(out).exists():
            problems.append(f"output PDF written for a refused file: {out}")
        if status == "running":
            problems.append("refused job left in status 'running'")
        done(f"clean refusal {exc.get('code')}")
    problems.append(f"run did not succeed on a file MuPDF/Acrobat open and repair: {exc.get('type')} "
                    f"code={exc.get('code')!r} detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")
    if status == "running":
        problems.append("failed job left in status 'running'")
    done("-")

out_pdf = report.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("success reported but no output PDF")
    done("-")

import pymupdf  # noqa: E402
from PIL import Image  # noqa: E402

doc = pymupdf.open(out_pdf)
raw = "\n".join(ln for p in doc for ln in p.get_text().splitlines()
                if not re.fullmatch(r"\s*\d{1,4}\s*", ln))
flat = norm(raw)
pages = truth["viewer_pages"]

# 1. every printed text of the shown revision, in page order
missing, positions = [], []
for pno, texts in enumerate(pages, start=1):
    for t in texts:
        at = flat.find(norm(t))
        if at < 0:
            missing.append(f"p{pno}:{t[:50]!r}")
        else:
            positions.append((pno, at))
if missing:
    lost = sorted({m.split(":")[0] for m in missing})
    problems.append(f"{len(missing)} of {sum(map(len, pages))} texts of the revision viewers show are missing "
                    f"from the output (source pages {', '.join(lost)}): {missing[:8]}")
order = [p for p, _ in sorted(positions, key=lambda x: x[1])]
if order != sorted(order):
    problems.append(f"source pages out of order in the output: {order}")

# 2. no text of superseded revisions (would come from a stale xref / first-definition fallback)
stale = truth["stale_only"]
stale_texts = [("p2 rev0", stale["p2_rev0"])] + [("p3 rev0/rev2", t) for t in stale["p3_rev0"]] + \
              [("p5 rev0", t) for t in stale["p5_rev0"]]
found = [f"{label}:{t[:50]!r}" for label, t in stale_texts if norm(t) in flat]
if found:
    problems.append(f"output contains {len(found)} texts of SUPERSEDED revisions that no viewer shows: {found[:6]}")

# 3. translated, not copied English
need = sum(map(len, pages))
cz = raw.count("CZ:")
if cz < need - 2:  # title/author may be typeset on a title page without an entry marker
    problems.append(f"output has {cz} translated entries ('CZ:'), expected about {need}")
latin = re.findall(r"\b[A-Za-z]{4,}\b", raw.replace("CZ:", ""))
untranslated = [w for w in latin if not w.endswith("š")]
if len(untranslated) > 5:
    problems.append(f"{len(untranslated)} untranslated English words in output, e.g. {untranslated[:8]}")


# 4. illustrations: the two shown pictures, once each, intact; none superseded
def kind(img: Image.Image) -> str:
    img = img.convert("RGB").resize((90, 56))
    top = img.getpixel((45, 5))
    mid = img.getpixel((45, 14))
    if top[2] > top[0] + 40:
        return "hives"          # blue sky
    if abs(top[0] - 200) < 20 and abs(top[2] - 205) < 20 and top[0] - top[2] < 10:
        return "lane"           # grey sky
    if abs(top[0] - 180) < 20 and abs(top[2] - 175) < 20:
        return "meadow"
    if top[0] > 235 and top[2] < top[0] - 8:
        return "orchard"        # cream paper
    return f"unknown{top}{mid}"


imgs = []
for p in doc:
    for info in p.get_images(full=True):
        pix = pymupdf.Pixmap(doc, info[0])
        if pix.n - pix.alpha > 3:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        im = Image.open(io.BytesIO(pix.tobytes("png")))
        rects = p.get_image_rects(info[0])
        for r in rects or [None]:
            imgs.append({"page": p.number + 1, "w": info[2], "h": info[3], "kind": kind(im),
                         "rect": r, "placed_w": r.width if r else 0})
kinds = sorted(i["kind"] for i in imgs)
if kinds != ["hives", "lane"]:
    problems.append(f"expected the two pictures viewers show (beehives on p3, lane on p5), once each; "
                    f"output has {[(i['page'], i['kind'], i['w'], i['h']) for i in imgs]}")
for i in imgs:
    if i["w"] < 600 or not (1.45 < i["w"] / max(i["h"], 1) < 1.75) or i["placed_w"] < 120:
        problems.append(f"illustration damaged/cropped: {i['kind']} {i['w']}x{i['h']} px placed "
                        f"{i['placed_w']:.0f} pt wide (source 900x560)")

# 5. picture and caption from the same revision
for i in imgs:
    if not i["rect"]:
        continue
    page = doc[i["page"] - 1]
    below = pymupdf.Rect(i["rect"].x0 - 40, i["rect"].y1, i["rect"].x1 + 40, i["rect"].y1 + 60)
    caption = norm(page.get_textbox(below))
    if i["kind"] == "hives" and ("orchardbehindthecottage" in caption or "drawnbymysister" in caption):
        problems.append("beehive photo (rev3) is captioned 'The orchard behind the cottage, drawn by my sister' "
                        "(rev0/rev2): text and picture of page 3 come from different revisions")
    if i["kind"] == "lane" and "lowermeadowatdunmore" in caption:
        problems.append("lane photo (rev2) carries the rev0 meadow caption")

done("success")
