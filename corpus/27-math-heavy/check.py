"""Oracle for 27-math-heavy (run: toolsvenv/bin/python check.py report.json).

Input (make_pdf.py; truth in truth-<v>.json): a 2-page Word/LaTeX-style
statistics chapter ("3 Continuous Random Variables") with a digital text
layer. Body 11 pt Liberation Serif, variables italic, Greek/operators in
DejaVu Serif. Inline math uses real superscripts/subscripts (separate 7.5 pt
runs raised/lowered with text rise): sigma^2, x^2 + y^2 = r^2, E[X^2],
E[|X|^3], X_1 ... X_n. Five centred display equations (3.1)-(3.5) with stacked
fractions (filled hairline fraction bars), integral/sum/lim with limits set
above/below, radicals, and the equation number flush right.
  a (case PDF): plus three real footnotes (raised 5.5 pt markers 1-3 after
     "Gaussian integral", "closed form." and "n -> infinity:") on page 1, so
     the exponent "2" shares its label with footnote 2 and "3" with note 3.
  b: same chapter without footnotes.

A correct app, judged as the Czech reader:
  * outcome: success; or, with the stock --mock pseudo on variant a only,
    BookTrError validation "footnote markers changed" (the stock pseudo mock
    rewrites [[FN:..]] tokens) - then the manuscript is judged. Any other
    error is a failure;
  * manuscript (job_dir/book.json): every prose paragraph present, in order,
    as its own paragraph (paragraph breaks kept); headings are only the
    three real headings (a display equation is never a chapter heading);
  * exponents stay exponents: "sigma^2", "x^2 + y^2 = r^2", "E[X^2]",
    "(E[X])^2", "E[|X|^3]" are kept as superscripts (Unicode superscript
    digit, caret notation, or any explicit raised form) - never flattened to
    "x2 + y2 = r2" (reads as different maths) and never turned into a
    footnote reference;
  * footnotes (variant a): exactly the three printed notes, each referenced
    exactly once, right after its own marker word; no note attached to an
    exponent;
  * display equations: each equation is one block (its limits and fraction
    parts are not separate paragraphs such as "infinity" or "i=1 i=1"), with
    its symbols and its number, the number last (numerator/denominator or
    limits not printed after "(3.n)"), placed between its surrounding
    paragraphs - or the equation kept as a picture in place; no stray
    fragment paragraphs;
  * output PDF (when produced): all prose translated and present, every
    exponent site still shows its exponent digit (not a footnote number),
    equation numbers printed once at body size (not as chapter titles),
    variant a prints three footnotes numbered 1-3 in order of their markers.
The single running-header line on page 2 is tolerated (it cannot be told from
a one-off line on a 2-page document).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOKEN = re.compile(r"\[\[(?:FN|REF):([^\]\s]+)\]\]")
SUPS = {"2": "²", "3": "³"}
# (paragraph index, left context, exponent, right context) in the source prose
EXPONENTS = [
    (0, "variance σ", "2", "if its"),
    (2, "where x", "2", "+ y"),
    (2, "+ y", "2", "= r"),
    (2, "= r", "2", "and dx"),
    (4, "= E[X", "2", "] −"),
    (4, "(E[X])", "2", "= σ"),
    (4, "= σ", "2", ", so"),
    (6, "moment E[|X|", "3", "], the"),
    (7, "1/2 and σ", "2", "= 1/12"),
]
# footnote label -> words its marker follows
NOTE_ANCHORS = {"1": "Gaussian integral", "2": "closed form.", "3": "n → ∞:"}
FRAGMENTS = {"∞", "−∞", "nn", "i=1i=1", "n", "1"}
problems: list[str] = []


def ws(text: str) -> str:
    text = text.replace("\u00ad\n", "").replace("\u00ad", "").replace("\u0161", "")
    text = re.sub(r"CZ:\s*", "", text)
    return re.sub(r"\s+", " ", text).strip()


def alnum(text: str) -> str:
    text = TOKEN.sub("", ws(text))
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in text if c.isalnum())


def exp_pattern(left: str, exp: str, right: str) -> re.Pattern:
    form = rf"(?:{SUPS[exp]}|\^\s*[{{(]?\s*{exp}\s*[}})]?|<sup>{exp}</sup>|#super\[{exp}\])"
    return re.compile(re.escape(left).replace(r"\ ", r"\s*") + r"\s*" + form + r"\s*"
                      + re.escape(right).replace(r"\ ", r"\s*"))


def show(text, n=100):
    text = str(text)
    return repr(text if len(text) <= n else text[:n] + "...")


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    case = json.loads((HERE / "case.json").read_text("utf-8"))
    name = Path(report.get("pdf") or case["pdf"]).name
    match = re.search(r"math-(\w)\.pdf", name) or re.search(r"math-(\w)\.pdf", case["pdf"])
    variant = match.group(1)
    truth = json.loads((HERE / f"truth-{variant}.json").read_text("utf-8"))
    has_notes = bool(truth["footnotes"])

    exc = report.get("exception") or {}
    detail = str(exc.get("detail") or exc.get("message") or "")
    mock_limit = (not report.get("success") and exc.get("type") == "BookTrError" and exc.get("code") == "validation"
                  and report.get("mock") == "pseudo" and "footnote markers changed" in detail and has_notes)
    if not report.get("success") and not mock_limit:
        print(f"FAIL: an ordinary digital math chapter was not translated: {exc.get('type')} {exc.get('code')} "
              f"{show(exc.get('message') or detail, 300)}")
        return 1

    book_path = Path(report.get("job_dir", "")) / "book.json"
    if not book_path.is_file():
        print("FAIL: no book.json (extraction never finished)")
        return 1
    book = json.loads(book_path.read_text("utf-8"))
    notes = {n["id"]: n for n in book.get("footnotes", [])}

    # ---------------------------------------------------------------- manuscript
    blocks = []  # (kind, text) in reading order
    for chapter in book["chapters"]:
        if chapter.get("heading"):
            blocks.append(("heading", chapter["heading"]))
        for para in chapter["paragraphs"]:
            blocks.append(("para", para["text"]))
    heads = {alnum(h) for h in truth["headings"]}
    para_alnum = [alnum(re.sub(r"\[fn\d\]", "", p)) for p in truth["paragraphs"]]

    for kind, text in blocks:
        if kind == "heading" and alnum(text) not in heads:
            problems.append(f"manuscript: non-heading text made a chapter heading (new chapter/page in the "
                            f"Czech book): {show(text)}")

    # prose: each paragraph exactly one block (start and end), in order
    positions = []
    for i, target in enumerate(para_alnum):
        hit = [k for k, (_, text) in enumerate(blocks) if target and target in alnum(text)]
        if not hit:
            # tolerate flattened/changed exponents here: those are judged below
            loose = re.sub(r"\d", "", target)
            hit = [k for k, (_, text) in enumerate(blocks) if loose in re.sub(r"\d", "", alnum(text))]
        if not hit:
            problems.append(f"manuscript: prose paragraph {i + 1} missing or broken up: {show(truth['paragraphs'][i])}")
            positions.append(None)
            continue
        k = hit[0]
        positions.append(k)
        own = alnum(blocks[k][1])
        if own != target and re.sub(r"\d", "", own) != re.sub(r"\d", "", target):
            problems.append(f"manuscript: paragraph {i + 1} is not its own paragraph (merged with neighbouring "
                            f"text): {show(blocks[k][1], 160)}")
    located = [p for p in positions if p is not None]
    if located != sorted(located):
        problems.append(f"manuscript: prose paragraphs out of order: block indexes {positions}")

    # exponents
    full = "\n".join(text for _, text in blocks)
    bad = []
    for index, left, exp, right in EXPONENTS:
        if exp_pattern(left, exp, right).search(ws(full)):
            continue
        context = re.search(re.escape(left).replace(r"\ ", r"\s*") + r"(.{0,30})", ws(full))
        bad.append(f"{left}^{exp} -> {show(left + (context[1] if context else '?'), 60)}")
    if bad:
        problems.append(f"manuscript: {len(bad)}/{len(EXPONENTS)} inline exponents lost (flattened into plain "
                        f"digits that read as different maths, or turned into footnote references): {bad[:5]}")

    # footnotes
    if has_notes:
        refs = [m[1] for m in TOKEN.finditer(full)]
        by_label = {}
        for label, body in truth["footnotes"].items():
            want = alnum(body)[:40]
            ids = [i for i, n in notes.items() if alnum(n["text"]).startswith(want[:30])]
            if len(ids) != 1:
                problems.append(f"manuscript: footnote {label} not kept as exactly one note (found {len(ids)}): "
                                f"{show(body, 60)}")
                continue
            by_label[label] = ids[0]
        if len(notes) != len(truth["footnotes"]):
            problems.append(f"manuscript: {len(notes)} notes instead of {len(truth['footnotes'])}")
        for label, ident in by_label.items():
            count = refs.count(ident)
            if count != 1:
                problems.append(f"manuscript: footnote {label} referenced {count} times (exponents taken for "
                                f"footnote markers); expected once after {NOTE_ANCHORS[label]!r}")
            anchor = re.escape(NOTE_ANCHORS[label]).replace(r"\ ", r"\s*")
            if not re.search(anchor + r"\s*\[\[(?:FN|REF):" + re.escape(ident) + r"\]\]", full):
                problems.append(f"manuscript: footnote {label} not anchored after {NOTE_ANCHORS[label]!r}")

    # display equations
    images = book.get("images") or []
    order = [v for k, v in truth["order"]]
    kinds = [k for k, v in truth["order"]]
    eq_problems = []
    for eq in truth["equations"]:
        number = eq["number"]
        holders = [k for k, (kind, text) in enumerate(blocks) if number in text]
        # (3.1)/(3.5) are also cited in prose; the display holds the number plus maths symbols
        holders = [k for k in holders if not any(alnum(blocks[k][1]) == t or t in alnum(blocks[k][1])
                                                 for t in para_alnum if t)]
        if not holders:
            if len(images) >= len(truth["equations"]):
                continue  # kept as pictures
            eq_problems.append(f"{number} missing")
            continue
        if len(holders) > 1:
            eq_problems.append(f"{number} printed {len(holders)} times")
        k = holders[0]
        kind, text = blocks[k]
        if kind == "heading":
            eq_problems.append(f"{number} became a chapter heading")
        missing = [t for t in eq["tokens"] if t not in text]
        if missing:
            eq_problems.append(f"{number} lost symbols {missing}: {show(text, 70)}")
        after = text.split(number, 1)[1].strip()
        if after:
            eq_problems.append(f"{number} scrambled - equation parts printed after its number: {show(text, 90)}")
        # placement between surrounding prose
        j = order.index(number[1:-1])
        before_p = sum(1 for kk in kinds[:j] if kk == "p") - 1
        if 0 <= before_p < len(positions) and positions[before_p] is not None and positions[before_p] >= k:
            eq_problems.append(f"{number} placed before the paragraph that introduces it")
    if eq_problems:
        problems.append(f"manuscript: display equations broken: {eq_problems}")
    strays = []
    for kind, text in blocks:
        a = alnum(text)
        if kind == "para" and not any(e["number"] in text for e in truth["equations"]) and a not in heads \
                and not any(len(re.sub(r"\d", "", a)) >= 12 and (re.sub(r"\d", "", a) in re.sub(r"\d", "", t)
                                   or re.sub(r"\d", "", t) in re.sub(r"\d", "", a)) for t in para_alnum if t) \
                and "lecturenotes" not in a:
            strays.append(text)
    if strays:
        problems.append(f"manuscript: {len(strays)} stray fragment paragraphs (pieces of display equations - "
                        f"integral/sum limits, fraction parts - printed as their own paragraphs): "
                        f"{[show(s, 40) for s in strays[:6]]}")

    # ---------------------------------------------------------------- output PDF
    if report.get("success"):
        import pymupdf

        doc = pymupdf.open(report["output_pdf"])
        raw = "\n".join(page.get_text() for page in doc)
        flat = ws(raw)
        text = alnum(raw)
        if "recoveredbyocr" in text or "scannedparagraph" in text:
            problems.append("output: invented OCR text printed")
        if "\u0161" not in raw:
            problems.append("output: nothing was translated")
        for i, target in enumerate(para_alnum):
            loose = re.sub(r"\d", "", target)
            body = re.sub(r"\d", "", text)
            if loose[:40] not in body or loose[-40:] not in body:
                problems.append(f"output: prose paragraph {i + 1} missing: {show(truth['paragraphs'][i], 60)}")
        bad = []
        for index, left, exp, right in EXPONENTS:
            pat = re.compile(re.escape(left).replace(r"\ ", r"\s*") + rf"\s*(?:{exp}|{SUPS[exp]}|\^\s*{exp})\s*"
                             + re.escape(right).replace(r"\ ", r"\s*"))
            if not pat.search(flat):
                m = re.search(re.escape(left).replace(r"\ ", r"\s*") + r"(.{0,20})", flat)
                bad.append(show(left + (m[1] if m else "?"), 40))
        if bad:
            problems.append(f"output: {len(bad)} exponents print a different digit (footnote number) or "
                            f"vanished: {bad[:5]}")
        sizes = []
        for page in doc:
            for b in page.get_text("dict")["blocks"]:
                for line in b.get("lines", []):
                    for span in line["spans"]:
                        sizes += [round(span["size"], 1)] * len(span["text"])
        body_size = max(set(sizes), key=sizes.count) if sizes else 0
        for eq in truth["equations"]:
            spans = [span for page in doc for b in page.get_text("dict")["blocks"] for line in b.get("lines", [])
                     for span in line["spans"] if eq["number"] in span["text"]]
            cited = sum(p.count(eq["number"]) for p in truth["paragraphs"])  # "(3.1)" cited in prose
            if len(images) >= len(truth["equations"]) and len(spans) == cited:
                continue
            if len(spans) != cited + 1:
                problems.append(f"output: equation number {eq['number']} printed {len(spans)} times "
                                f"(expected {cited + 1}: the display plus {cited} citation(s))")
            for span in spans:
                if span["size"] > body_size * 1.15:
                    problems.append(f"output: equation {eq['number']} printed as a chapter title "
                                    f"({span['size']:.1f} pt vs body {body_size} pt): {show(span['text'], 60)}")
        if has_notes:
            numbered = {}
            for label, body in truth["footnotes"].items():
                head = re.escape(ws(body)[:25]).replace(r"\ ", r"\s*")
                m = re.findall(r"(\d)\s*" + head, flat)
                numbered[label] = m
            if any(len(v) != 1 for v in numbered.values()) or [v[0] for v in numbered.values()] != ["1", "2", "3"]:
                problems.append(f"output: footnotes not printed once each as 1, 2, 3 in marker order "
                                f"(found label -> printed numbers {numbered})")

    if problems:
        for problem in problems:
            print("FAIL:", problem)
        return 1
    print("OK: prose translated, exponents and footnotes intact, display equations whole and in place")
    return 0


if __name__ == "__main__":
    sys.exit(main())
