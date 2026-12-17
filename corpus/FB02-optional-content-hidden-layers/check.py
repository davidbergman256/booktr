"""Oracle for FB02-optional-content-hidden-layers.

Input (var_c.pdf, see make_pdf.py): a 5-page InDesign/Acrobat-layered English
field guide ("Birds of the Kitchen Garden") with two labelled figures. Acrobat,
Edge/Chrome (PDFium) and MuPDF all show a plain English book. Its optional
content also holds things no viewer displays:
  * layer "Deutsch": /D default state ON, but Acrobat Layer Properties
    "Never visible / Never prints" (/Usage /View /ViewState /OFF applied via
    the /D /AS auto-state array): a German translation on the SAME baselines
    and a German-labelled copy of each figure placed exactly over the English;
  * layer "Original scan 1987" (/OFF): a page-sized grey scan of the old
    edition under the re-typeset text on pages 3-5;
  * layer "Review copy" (View OFF / Print ON via /AS): a print-only notice.
(var_a: only the never-visible German layer; var_b: German layer plainly
/OFF + the /OFF scan layer.)

A correct app translates what the reader sees and nothing else. Judged with
--mock pseudo (TRANSLATE returns "CZ: " + every Latin word suffixed "š"):
  1. the run succeeds (ordinary readable book);
  2. every visible heading/paragraph/caption is one contiguous unit of the
     manuscript (job_dir/book.json) and of the output PDF text -- no letter
     salad from the never-visible layer, no native text replaced by OCR;
  3. no hidden string (German layer, print-only notice) becomes content, and
     no OCR mock text appears (nothing visible is a scan);
  4. >= 95 % of output words come from the visible English source;
  5. the output PDF shows exactly the two visible figures (green-framed
     English versions), never the hidden German-labelled copies
     (blue frame) nor the hidden 1987 page scans.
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
case = json.loads((HERE / "case.json").read_text("utf-8"))
truth = json.loads((HERE / case["truth"]).read_text("utf-8"))
problems: list[str] = []


def clean(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "").replace("\u00ad", "")
    return unicodedata.normalize("NFKC", s)


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


visible = [u for page in truth["pages"] for u in page]
hidden = truth["hidden"]
OCR_MOCK = re.compile(r"scanned\s+paragraph", re.I)

exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")


def judge(where: str, raw: str, units: list[str]) -> None:
    stream = norm(raw)
    missing = [u for u in visible if norm(u) not in stream]
    if missing:
        problems.append(f"{where}: {len(missing)}/{len(visible)} visible headings/paragraphs/captions are "
                        f"missing or not contiguous (hidden layer interleaved, or native text lost), "
                        f"e.g. {missing[0][:70]!r}; first unit reads {units[0][:90] if units else ''!r}")
    leaked = [h for h in hidden if norm(h)[:36] in stream]
    if leaked:
        problems.append(f"{where}: {len(leaked)}/{len(hidden)} never-displayed layer strings became content, "
                        f"e.g. {[h[:50] for h in leaked[:3]]!r}")
    ocr = OCR_MOCK.findall(clean(raw))
    if ocr:
        problems.append(f"{where}: {len(ocr)} OCR-mock paragraph(s) present -- a native page was OCR'd "
                        f"because of a hidden picture layer")


job_dir = Path(report.get("job_dir") or "")
book_path = job_dir / "book.json"
if book_path.is_file():
    book = json.loads(book_path.read_text("utf-8"))
    units = []
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            units.append(ch["heading"])
        units += [p["text"] for p in ch.get("paragraphs", [])]
    judge("manuscript", "\n".join(units), units)
elif report.get("success"):
    problems.append("no book.json in job_dir")

out = report.get("output_pdf")
if report.get("success"):
    if not out or not Path(out).is_file():
        problems.append("success reported but no output PDF")
    else:
        import pymupdf
        from PIL import Image

        kinds = {"english": 0, "german": 0, "other": 0}
        with pymupdf.open(out) as doc:
            text = "\n".join(page.get_text() for page in doc)
            for page in doc:
                for info in page.get_images(full=True):
                    try:
                        data = doc.extract_image(info[0])["image"]
                        with Image.open(io.BytesIO(data)) as im:
                            im = im.convert("RGB")
                            ratio = im.width / im.height
                            if abs(ratio - 900 / 520) > .05:
                                kinds["other"] += 1
                                continue
                            im = im.resize((900, 520))
                            band = [im.getpixel((x, y)) for x in range(1, 6) for y in range(60, 460, 8)]
                    except Exception as e:  # unreadable picture is itself a defect
                        problems.append(f"output image xref {info[0]} unreadable: {e}")
                        continue
                    r, g, b = (sum(p[i] for p in band) / len(band) for i in range(3))
                    kinds["english" if g > b + 20 else "german" if b > g + 20 else "other"] += 1
        lines = [ln for ln in text.splitlines() if ln.strip()]
        judge("output PDF", text, lines)
        vocab = {w.casefold() for u in visible for w in re.findall(r"[^\W\d_]+", u)}
        words = [w.casefold() for w in re.findall(r"[^\W\d_]+", clean(text).replace("-\n", ""))]
        stray = [w for w in words if w not in vocab]
        if words and len(stray) / len(words) > .05:
            problems.append(f"output PDF: {len(stray)}/{len(words)} words are not in the visible source "
                            f"(hidden layer/garbage text printed), e.g. {sorted(set(stray))[:12]!r}")
        want = len(truth["visible_figures"])
        if kinds["german"] or kinds["other"] or kinds["english"] != want:
            problems.append(f"output PDF pictures: {kinds['english']} visible English figure(s) (want {want}), "
                            f"{kinds['german']} hidden German-layer figure(s), {kinds['other']} other picture(s) "
                            f"(hidden scan layer) -- never-displayed layer pictures were reproduced")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK: only the displayed English layer was translated; never-visible/off layers "
      "(German text and figures, 1987 scan, print-only notice) stayed out")
