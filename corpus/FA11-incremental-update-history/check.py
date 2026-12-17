"""Oracle for FA11-incremental-update-history (run with --mock pseudo).

Input (gen/make.py rebuilds every variant + truth.json): a 7-page A5 English family memoir
("The Saltmarsh Letters", Word-made, embedded Liberation Serif, one 900x560 JPEG illustration) whose
life is recorded as INCREMENTAL updates (earlier bytes untouched, each revision appended with /Prev):
  rev0  Word "Save as PDF"
  rev1  visible approval signature (adbe.pkcs7.detached, real CMS over a correct /ByteRange) on p7
  rev2  "Find Text & Redact": /Redact marks over every "Gideon Ashcombe" (p2 mid-line, p4 split across a
        line end/start, p7 near a line end) and over a whole p4 paragraph; Fill & Sign FreeText note on p2
  rev3  redactions APPLIED (glyphs removed, black boxes painted, marks removed), Fill & Sign note deleted,
        p5 "Reader's report" page deleted, p6 draft chapter removed and the revised chapter typed in
  rev4  clean-up save freeing every orphaned object (xref 'f' entries), old bytes still in the file
  Saltmarsh_Letters_signed_redacted.pdf = rev0..rev4 (CASE PDF); v_redact_only.pdf = rev0..rev3;
  v_marked.pdf = rev0..rev2 (redactions only marked: Acrobat/Edge still show the text).

Judged as the end user, against what Acrobat/Edge show for the final revision:
  * success (job done) -- it is an ordinary, undamaged, signed PDF;
  * every text the viewer shows (title page, headings, body paragraphs, caption) appears translated
    (pseudo mock: "CZ:" entries, Latin words end in "š") CONTIGUOUSLY and in page order: a sentence
    that runs past a redaction box ("... it was my uncle [box] who rowed down the lane ...") stays one
    paragraph, it is not cut into two separately translated fragments;
  * nothing from a superseded revision or under a redaction (name, redacted paragraph, deleted page,
    draft chapter, deleted Fill & Sign note) in the output PDF or the manuscript (book.json);
  * the one illustration appears exactly once and intact; any other picture may only be a plain
    redaction bar (no lettering cropped from the page);
  * no words the viewer does not show (no letter salad / resurrected vocabulary).
Signature appearance text ("Digitally signed by ...") is neither required nor forbidden.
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
truth_all = json.loads((HERE / "truth.json").read_text("utf-8"))
name = Path(report.get("pdf", "")).name
stem = Path(name).stem
truth = truth_all.get(stem) or truth_all["Saltmarsh_Letters_signed_redacted"]
problems: list[str] = []
exc = report.get("exception") or {}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("š", "").replace("\u00ad", "")
    return "".join(c for c in s.casefold() if c.isalnum())


def done(label: str):
    if problems:
        print(f"FAIL FA11-incremental-update-history [{name}]:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print(f"OK FA11-incremental-update-history [{name}] ({label})")
    sys.exit(0)


if not report.get("success"):
    problems.append(f"run did not succeed on an undamaged signed PDF every viewer opens: {exc.get('type')} "
                    f"code={exc.get('code')!r} detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")
    done("-")
status = (report.get("job_status") or {}).get("status")
if status != "done":
    problems.append(f"job status {status!r}, expected 'done'")
out_pdf = report.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("success reported but no output PDF")
    done("-")

import pymupdf  # noqa: E402

doc = pymupdf.open(out_pdf)
raw_lines = [ln for p in doc for ln in p.get_text().splitlines() if not re.fullmatch(r"\s*\d{1,4}\s*", ln)]
raw = "\n".join(raw_lines)
flat = norm(raw)
pages = truth["pages"]

# 1. every text the viewer shows, contiguous, in page order
missing, positions = [], []
for pno, texts in enumerate(pages, start=1):
    for t in texts:
        at = flat.find(norm(t))
        if at < 0:
            # say whether it is split into fragments (e.g. at a redaction box)
            words = t.split()
            half = norm(" ".join(words[: max(4, len(words) // 3)]))
            hint = " (its start is there: the paragraph is cut into separately translated pieces)" \
                if half and half in flat else ""
            missing.append(f"p{pno}:{t[:70]!r}{hint}")
        else:
            positions.append((pno, at))
if missing:
    problems.append(f"{len(missing)} visible text(s) not found contiguously in the output: " + "; ".join(missing[:6]))
order = [at for _, at in positions]
if order != sorted(order):
    problems.append("visible texts appear out of page order in the output")

# paragraphs cut mid-sentence: an entry ending without terminal punctuation followed by a lower-case entry
entries = re.split(r"\n?CZ:\s*", raw)
cuts = []
for a, b in zip(entries, entries[1:]):
    a_s, b_s = a.strip(), b.strip()
    if a_s and b_s and re.search(r"[a-zš]$", a_s) and b_s[:1].islower() and len(a_s.split()) > 6:
        cuts.append(f"...{a_s[-40:]!r} | {b_s[:40]!r}...")
if cuts:
    problems.append(f"{len(cuts)} sentence(s) split into two translated paragraphs: " + "; ".join(cuts[:4]))

# 2. nothing hidden / superseded
book_txt = ""
job_dir = report.get("job_dir")
if job_dir and (Path(job_dir) / "book.json").is_file():
    book_txt = (Path(job_dir) / "book.json").read_text("utf-8")
leaks = []
for f in truth["forbidden"]:
    key = norm(f)
    if key in flat:
        leaks.append(f"{f!r} in output PDF")
    if book_txt and key in norm(book_txt):
        leaks.append(f"{f!r} in manuscript book.json")
if leaks:
    problems.append("text the viewer does not show (redacted/superseded) leaked: " + "; ".join(leaks[:8]))

# 3. illustrations: the photo exactly once and intact; other pictures only plain redaction bars
from PIL import Image  # noqa: E402

photos, bad_pictures = 0, []
for pno, page in enumerate(doc, start=1):
    for img in page.get_images(full=True):
        xref = img[0]
        try:
            pix = pymupdf.Pixmap(doc, xref)
            if pix.n - pix.alpha >= 3 and pix.colorspace and pix.colorspace.n != 3:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            pil = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
        except Exception as e:  # noqa: BLE001
            bad_pictures.append(f"p{pno}: unreadable image ({e})")
            continue
        w, h = pil.size
        if w >= 500 and 1.4 <= w / h <= 1.85:
            photos += 1
            continue
        # a redaction bar crop: rows are either paper or long dark runs (few transitions per row)
        small = pil.resize((min(w, 400), max(1, round(h * min(w, 400) / w))))
        px = small.load()
        sw, sh = small.size
        worst = 0
        for y in range(sh):
            dark = [px[x, y] < 100 for x in range(sw)]
            worst = max(worst, sum(1 for x in range(1, sw) if dark[x] != dark[x - 1]))
        if worst > 6:
            bad_pictures.append(f"p{pno}: extra {w}x{h} picture with fine detail (page lettering cropped "
                                f"as an illustration?)")
if photos != 1:
    problems.append(f"the sea-wall illustration appears {photos} times in the output (expected exactly once, intact)")
if bad_pictures:
    problems.append("unexpected pictures: " + "; ".join(bad_pictures[:4]))

# 4. no vocabulary the viewer does not show
visible = set()
for texts in pages:
    for t in texts:
        visible.update(norm(w) for w in t.split())
visible.update(norm(w) for w in re.split(r"[\s_]+", stem))
visible.update({"cz", "", "thistlewood", "copy", "not", "for", "circulation"})  # optional Fill & Sign note
words = [norm(w) for w in re.split(r"[\s\-–—/]+", raw)]
words = [w for w in words if w and not w.isdigit()]
alien = [w for w in words if w not in visible and not any(w in v for v in visible if len(w) >= 3)]
if words and len(alien) > 0.03 * len(words):
    problems.append(f"{len(alien)}/{len(words)} output words the viewer does not show, e.g. {sorted(set(alien))[:12]}")

done(f"{len(positions)} texts, {photos} photo")
