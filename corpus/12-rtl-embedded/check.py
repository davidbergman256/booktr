"""Oracle for 12-rtl-embedded (scribes-of-two-shores.pdf = gen_word.py ... controls).

Input: a 4-page A5 English essay exported "from Word" (HarfBuzz-shaped glyphs in
VISUAL order, Identity-H fonts, ToUnicode + /ActualText clusters). Every chapter
paragraph quotes Hebrew (some with niqqud) or Arabic inside English prose, with
Arabic-Indic (U+0660..) and Persian (U+06F0..) digits and Western numbers inside
RTL quotes. Each RTL quotation is wrapped in explicit bidi controls
RLE ... PDF and followed by RLM (they are in the font's ToUnicode).

A correct Windows app reads this like any ordinary digital book:
  * every source paragraph and chapter heading is extracted with its English
    words in the printed (logical) order -- PDF glyph order or a bidi-confused
    text engine must not reverse an English line;
  * every Hebrew/Arabic quotation is extracted in LOGICAL order (first word
    first, letters not reversed), without duplicated letters, "(cid:N)" junk or
    U+FFFD. Comparison ignores niqqud/harakat, bidi/format controls, spaces,
    punctuation, lam/alef ligature decomposition order (lam and alef letters are
    dropped from Arabic) and Arabic-Indic vs Persian digit glyph sharing (digits
    compared by value);
  * if bidi controls are kept, every embedding (RLE/RLO/LRE/LRO ... PDF) is
    balanced and wraps real content (RLE/RLO: RTL text; LRE/LRO: e.g. a number) (an empty or misplaced embedding reorders
    the reader's sentence);
  * outcome: success with a complete Czech PDF, or -- ONLY because the offline
    mock returns English prefixed "CZ:", which validation correctly flags -- a
    BookTrError('validation', 'Untranslated ...'). A typeset refusal ("Rendered PDF
    text differs ...") or any other error is a false refusal: the book is ordinary.
  * on success: >= 11 translated ("CZ") paragraphs in the output, each RTL quote
    rendered in logical order (pymupdf reading; digits ignored there because
    MuPDF itself mis-orders Arabic-Indic numbers), no "(cid:" text.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata as ud
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
truth = json.loads((HERE / case["truth"]).read_text("utf-8"))
problems: list[str] = []

RTL = re.compile(r"[֐-׿؀-ۿיִ-﷿ﹰ-﻿]")
QUOTE = re.compile(r"“([^”]*)”")
LAMALEF = set("لاأإآ")


def rtl_key(s: str, digits: bool = True) -> str:
    """Logical-order letter skeleton of RTL text (+ digit values)."""
    out = []
    for ch in ud.normalize("NFKC", s):
        cat = ud.category(ch)
        if cat in ("Mn", "Me", "Cf") or ch.isspace():
            continue
        if cat == "Nd":
            if digits:
                out.append(str(ud.digit(ch)))
            continue
        if "֐" <= ch <= "׿" and ch.isalpha():
            out.append(ch)
        elif "؀" <= ch <= "ۿ" and ch.isalpha() and ch not in LAMALEF:
            out.append(ch)
    return "".join(out)


def latin_words(s: str) -> list[str]:
    return re.findall(r"[a-z]+", ud.normalize("NFKC", s).casefold())


def quotes(par: str) -> list[str]:
    return [q for q in QUOTE.findall(par) if RTL.search(q)]


exc = report.get("exception") or {}
mock_limit = (not report.get("success") and exc.get("type") == "BookTrError"
              and exc.get("code") == "validation" and "Untranslated" in str(exc.get("detail"))
              and report.get("mock") == "normal")
if not report.get("success") and not mock_limit:
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail'))[:200]!r}")

truth_pars = [p for ch in truth["chapters"] for p in ch["paragraphs"]]
truth_heads = [ch["heading"] for ch in truth["chapters"]]

job_dir = Path(report.get("job_dir", ""))
book_path = job_dir / "book.json"
if not book_path.is_file():
    problems.append("no book.json: extraction never completed")
else:
    book = json.loads(book_path.read_text("utf-8"))
    units = []
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            units.append(ch["heading"])
        units.extend(p["text"] for p in ch.get("paragraphs", []))
    stream = " ".join(" ".join(latin_words(u)) for u in units)

    # 1. English word order.
    for head in truth_heads:
        if " ".join(latin_words(head)) not in stream:
            problems.append(f"chapter heading lost or scrambled: {head!r}")
    scrambled = []
    for i, par in enumerate(truth_pars):
        if f" {' '.join(latin_words(par))} " not in f" {stream} ":
            scrambled.append(i + 1)
    if scrambled:
        problems.append(f"{len(scrambled)}/{len(truth_pars)} paragraphs lost or have English words out of "
                        f"printed order (bidi line reversal), paragraphs {scrambled}")

    # 2. RTL quotations in logical order, paragraph by paragraph.
    def best_unit(par):
        want = set(latin_words(par))
        return max(units, key=lambda u: len(want & set(latin_words(u))) / max(1, len(want)), default="")

    bad_quotes = []
    for par in truth_pars:
        unit = best_unit(par)
        have = rtl_key(unit)
        for q in quotes(par):
            if rtl_key(q) not in have:
                runs = re.findall(r"[\u0590-\u06ff\ufb1d-\ufeff](?:[^A-Za-z]*[\u0590-\u06ff\ufb1d-\ufeff])?", unit)
                shown = re.sub(r"[\u200e\u200f\u202a-\u202e]", lambda m: f"<U+{ord(m[0]):04X}>", " | ".join(runs))
                bad_quotes.append((q, shown))
    total_q = sum(len(quotes(p)) for p in truth_pars)
    if bad_quotes:
        problems.append(f"{len(bad_quotes)}/{total_q} Hebrew/Arabic quotations not in logical order "
                        f"(reversed letters/words, duplicated letters or lost); truth -> RTL runs extracted for that paragraph: "
                        + "; ".join(f"{a!r} -> {b!r}" for a, b in bad_quotes[:4]))

    # 3. Junk.
    junk = [u[:80] for u in units if "(cid:" in u or "�" in u]
    if junk:
        problems.append(f"{len(junk)} extracted units contain (cid:N)/U+FFFD junk, e.g. {junk[0]!r}")

    # 4. Bidi controls must be balanced and wrap RTL text.
    broken = []
    for u in units:
        depth, start = [], None
        for k, ch in enumerate(u):
            if ch in "‪‫‭‮":
                depth.append(k)
            elif ch == "‬":
                if not depth:
                    broken.append(u); break
                s = depth.pop()
                inner = u[s + 1:k]
                # RLE/RLO must wrap RTL text; LRE/LRO must wrap visible LTR content.
                if (not RTL.search(inner) if u[s] in "\u202b\u202e"
                        else not any(c.isalnum() for c in inner)):
                    broken.append(u); break
        else:
            if depth:
                broken.append(u)
    if broken:
        problems.append(f"{len(broken)} paragraphs carry unbalanced/empty bidi embeddings (RLE/PDF moved away "
                        f"from the quote), e.g. ...{(lambda u, i: u[max(0, i - 30):i + 50])(broken[0], re.search(r'[\u202a-\u202e]', broken[0]).start() if re.search(r'[\u202a-\u202e]', broken[0]) else 0).encode('unicode_escape').decode()}...")

# 5. Output PDF (only reachable when translation passes).
if report.get("success"):
    out = report.get("output_pdf")
    if not out or not Path(out).is_file():
        problems.append(f"success reported but output PDF missing: {out}")
    else:
        import pymupdf
        doc = pymupdf.open(out)
        text = "\n".join(p.get_text() for p in doc)
        if report.get("mock") == "normal" and text.count("CZ") < len(truth_pars):
            problems.append(f"only {text.count('CZ')} translated paragraphs in output (need {len(truth_pars)})")
        if "(cid:" in text or "�" in text:
            problems.append("output PDF text contains (cid:)/U+FFFD junk")
        # MuPDF's reading of a Typst-made PDF has two artifacts that no PDF
        # BookTr writes can avoid (the fixture generator's own Typst output
        # without bidi controls shows both): a zero-advance vowel-point glyph
        # whose ToUnicode repeats its letter ("ררֵ"), and multi-word Arabic
        # runs (fallback font, space from the main font) listed in visual word
        # order. So compare each RTL WORD in logical letter order, with
        # immediately repeated letters collapsed on both sides. Reversed
        # letters inside a word still fail; whole-quote word order is checked
        # on the extracted manuscript above and by BookTr's own output audit.
        def dedupe(key):
            return re.sub(r"(.)\1+", r"\1", key)

        flat = dedupe(rtl_key(text, digits=False))
        miss = [q for p in truth_pars for q in quotes(p)
                if any(dedupe(rtl_key(w, digits=False)) not in flat for w in q.split() if rtl_key(w, digits=False))]
        if miss:
            problems.append(f"{len(miss)} RTL quotations not rendered in logical order in the output, e.g. {miss[:3]!r}")

if problems:
    for p in problems:
        print("FAIL:", p)
    sys.exit(1)
print("OK" + (" (validation refusal accepted: offline mock echoes English)" if mock_limit else ""))
