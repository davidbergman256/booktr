"""Oracle for 46-incremental-updates (run with --mock pseudo).

Input (gen/make.py rebuilds everything): a 7-page English gardening memoir, PDF 2.0 header,
linearized ("Fast Web View"), object/xref streams, then edited and saved INCREMENTALLY
(appended revisions, xref-stream updates, the original bytes untouched):
  rev1  Acrobat-style Save: the "Editor's queries" page is deleted (removed from /Kids, its objects
        freed), page 4's content stream is replaced under the same object number, new /Info.
  rev2  online-editor "Whiteout" + "Add text": extra content streams paint white boxes over page 6's
        heading and 2nd paragraph and type the corrected text on top; page 2's 3rd paragraph is
        whited out with nothing typed over it (struck).
  rev3  a white-filled, printable Square comment hides page 7's last paragraph.
  The_Quince_Hedge.pdf = rev0..rev3 (CASE PDF); variants a_struct.pdf (rev0+1), b_whiteout.pdf (rev0..2).

Judged as the end user, who only ever sees what Acrobat/Edge show and print:
  * success, and every text the viewer shows (title page lines, headings, body paragraphs, caption)
    appears translated (pseudo mock: "CZ:" entries, Latin words end in "š"), in the viewer's page order;
  * nothing the viewer does not show: the deleted queries page, the replaced p4 paragraph, the
    whited-out heading/paragraphs (old text under the white boxes), the paragraph under the white comment;
  * no interleaved old+new letter salad ("EEaacchh WWrreennffoolldd");
  * the one illustration (900x560 JPEG) appears exactly once and intact; no extra "pictures"
    (white boxes / snapshots of English text cropped from the page as illustrations).
"""
from __future__ import annotations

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
truth = truth_all.get(stem) or truth_all["The_Quince_Hedge"]
problems: list[str] = []
exc = report.get("exception") or {}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("š", "").replace("\u00ad", "")
    return "".join(c for c in s.casefold() if c.isalnum())


def done(label: str):
    if problems:
        print(f"FAIL 46-incremental-updates [{name}]:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print(f"OK 46-incremental-updates [{name}] ({label})")
    sys.exit(0)


if not report.get("success"):
    problems.append(f"run did not succeed on a file every viewer opens: {exc.get('type')} code={exc.get('code')!r} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")
    done("-")
out_pdf = report.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("success reported but no output PDF")
    done("-")

import pymupdf  # noqa: E402

doc = pymupdf.open(out_pdf)
raw = "\n".join(ln for p in doc for ln in p.get_text().splitlines() if not re.fullmatch(r"\s*\d{1,4}\s*", ln))
flat = norm(raw)
pages = truth["pages"]

# 1. every text the viewer shows, in page order
missing, positions = [], []
for pno, texts in enumerate(pages, start=1):
    for t in texts:
        at = flat.find(norm(t))
        if at < 0:
            missing.append(f"p{pno}:{t[:50]!r}")
        else:
            positions.append((pno, at))
if missing:
    problems.append(f"{len(missing)} of {sum(map(len, pages))} texts the viewer shows are missing/garbled in the "
                    f"output: {missing}")
order = [p for p, _ in sorted(positions, key=lambda x: x[1])]
if order != sorted(order):
    problems.append(f"source pages out of the viewer's order in the output: {order}")

# 2. nothing the viewer does not show (deleted / replaced / whited-out / covered text)
ghosts = [t for t in truth["absent"] if norm(t) in flat]
if ghosts:
    problems.append(f"{len(ghosts)} texts that later revisions deleted/replaced/covered (invisible in every viewer) "
                    f"were translated into the book: {[g[:60] for g in ghosts]}")
if "editor" in flat and "query" in flat:
    problems.append("the deleted 'Editor's queries' page leaked into the book")

# 3. letter salad from overlapping old/new text
salad = [w for w in re.findall(r"[A-Za-z]{6,}", raw) if len(re.findall(r"([a-zA-Z])\1", w)) >= 3]
if salad:
    problems.append(f"interleaved old+new glyph salad in the output: {salad[:8]}")

# 4. translated
need = sum(map(len, pages))
cz = raw.count("CZ:")
if cz < need:
    problems.append(f"output has {cz} translated entries ('CZ:'), expected >= {need}")
latin = re.findall(r"\b[A-Za-z]{4,}\b", raw.replace("CZ:", ""))
untranslated = [w for w in latin if not w.endswith("š")]
if len(untranslated) > 5:
    problems.append(f"{len(untranslated)} untranslated English words in output, e.g. {untranslated[:8]}")

# 5. the illustration once and intact, no fake pictures
imgs = []
for p in doc:
    for info in p.get_images(full=True):
        for r in p.get_image_rects(info[0]):
            imgs.append((p.number + 1, info[2], info[3], round(r.width), round(r.height)))
real = [i for i in imgs if i[2] and 1.45 < i[1] / i[2] < 1.75 and i[1] >= 600]
if len(real) != 1 or len(imgs) != 1:
    problems.append(f"expected exactly one illustration (the 900x560 plate), found {len(imgs)} images "
                    f"(page, px w, px h, pt w, pt h): {imgs[:8]} -- extra ones are white boxes / snapshots of "
                    "English text cropped from the edited pages")
done("success")
