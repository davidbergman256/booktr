"""Unbreakable runs in any script, and rows of signs (corpus FA06-unbreakable-overflow-runs).

A course reader quoted manuscript lines in scriptio continua (Greek uncials,
Old Church Slavonic, Armenian, Georgian) and ended with full-measure answer
lines of underscores. Only Latin letters and digits got break points, so
Typst printed the other runs past the paper edge: the audit refused the
whole, already translated book with a generic typeset error, and rows of
underscores (no letters, invisible to the text check) were clipped silently.
"""
from __future__ import annotations

import re
from pathlib import Path

import pdfplumber
import pytest

from booktr.engine import ingest, typeset
from booktr.engine.publication import audit
from booktr.engine.typeset import _breakable, compile_typ, escape_typst, render_typ
from booktr.errors import BookTrError

GREEK = "ΕΝΑΡΧΗΗΝΟΛΟΓΟΣΚΑΙΟΛΟΓΟΣΗΝΠΡΟΣΤΟΝΘΝΚΑΙΘΣΗΝΟΛΟΓΟΣΟΥΤΟΣΗΝΕΝΑΡΧΗΠΡΟ"
SLAVONIC = "ВЪНАЧАЛѢБѢСЛОВОИСЛОВОБѢОТЪБАИБЪБѢСЛОВОСЕБѢИСКОНИКЪБОУВЬСЯТѢМЬБ"
ARMENIAN = "ԻՍԿԶԲԱՆԷՐԲԱՆԵՒԲԱՆՆԷՐԱՌԱԾՆԱՅԵՒԱՍՏՈՒԱԾԷՐԲԱՆՆԱՅՆԷՐԻՍԿԶԲԱՆԱՌԱԾՆԱՅ"
GEORGIAN = "პირველითგანიყოსიტყუაჲდასიტყუაჲიგიიყოღმრთისათანადაღმერთიიყოსიტყუაჲიგიესეიყოპი"
LINE = "_" * 82
RUNS = [GREEK, SLAVONIC, ARMENIAN, GEORGIAN]
TEXTS = RUNS + [LINE, "Name: " + "_" * 70, "=" * 90, "." * 120]


def _book():
    paragraphs = [{"id": f"ch01-p{n:03d}", "text": text, "source_pages": [1]} for n, text in enumerate(TEXTS, 1)]
    book = {"title": "Reader", "source_lang": "en",
            "chapters": [{"id": "ch01", "heading": "Lessons", "paragraphs": paragraphs}]}
    final = {"book-title": "Čítanka", "ch01-h000": "Lekce"}
    final.update({p["id"]: "CZ: " + p["text"] for p in paragraphs})
    return book, final


def _render(book, final, tmp_path):
    preamble = (Path(ingest.__file__).resolve().parent.parent / "assets" / "book.typ").read_text(encoding="utf-8")
    source = tmp_path / "book.typ"
    # The narrowest measure: A5 at the largest type size.
    source.write_text(render_typ(book, final, preamble.replace("{{PAPER}}", "a5").replace("{{FONT_SIZE}}", "24")),
                      encoding="utf-8")
    pdf = tmp_path / "book.pdf"
    compile_typ(source, pdf)
    return pdf


def test_runs_in_any_script_and_rows_of_signs_get_break_points():
    for run in TEXTS:
        broken = _breakable(run)
        assert broken != run and broken.replace("\u200b", "") == run
        assert max(map(len, broken.split("\u200b"))) <= 12 or run.startswith("Name")
    # Real words and scripts Typst wraps by itself stay whole.
    assert _breakable("Rechtsschutzversicherungsgesellschaften") == "Rechtsschutzversicherungsgesellschaften"
    thai = "กขคงจฉชซฌญฎฏฐฑฒณดตถทธนบปผฝพฟภมยรลวศษสหฬอฮ" * 2
    assert _breakable(thai) == thai
    assert _breakable("אבגדהוזחטיכלמנסעפצקרשת" * 3) == "אבגדהוזחטיכלמנסעפצקרשת" * 3
    # Never before a combining mark or after a virama: the letters stay whole.
    devanagari = "अनुच्छेदक्षत्रियकिताबपुस्तकालयविद्यार्थीसंस्कृतव्याकरणसम्मेलनप्रतिष्ठान"
    for piece in _breakable(devanagari).split("\u200b")[1:]:
        assert not piece[0] in "\u094d\u093e\u093f\u0940\u0941\u0942\u0947\u0948\u094b\u094c\u0902"
    assert "\u094d\u200b" not in _breakable(devanagari)
    titlo = ("БГ\u0483Ъ" * 20)
    assert "\u200b\u0483" not in _breakable(titlo)
    markup = escape_typst("Name: " + "_" * 30)
    assert markup.startswith("Name: #text(ligatures: false, hyphenate: false)[#box[\\_")


def test_unbreakable_runs_wrap_inside_the_page_and_print_verbatim(tmp_path):
    book, final = _book()
    pdf = _render(book, final, tmp_path)
    audit(pdf, book, final)  # the reviewed text is printed, nothing clipped
    printed = []
    with pdfplumber.open(pdf) as document:
        for page in document.pages:
            assert all(c["x0"] >= 20 and c["x1"] <= page.width - 20 for c in page.chars if c["text"].strip())
            # Page numbers aside: a run may continue on the next page.
            printed.append("".join(c["text"] for c in page.chars if c["top"] < page.height * .93))
    text = re.sub(r"\s", "", "".join(printed))
    for run in RUNS + [LINE]:
        assert run in text
    assert len(re.findall("_{20,}", "\n".join(printed))) >= 2


def test_text_printed_off_the_paper_is_refused(tmp_path, monkeypatch):
    # Without break points a row of underscores runs off the paper; the
    # audit must not report success for the clipped PDF.
    monkeypatch.setattr(typeset, "_breakable", lambda run: run)
    book, final = _book()
    book["chapters"][0]["paragraphs"] = [p for p in book["chapters"][0]["paragraphs"] if p["text"] == LINE]
    pdf = _render(book, final, tmp_path)
    with pytest.raises(BookTrError, match="off page"):
        audit(pdf, book, final)
