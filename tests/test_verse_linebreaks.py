"""Poetry keeps its line breaks, indents and stanza gaps (corpus 28-poetry-linebreaks).

A poetry collection prints every verse line as a line of its own: short
ragged lines broken although the next word would have fitted, often after a
comma or mid-sentence, staircase indents and a blank line between stanzas.
extract_layout joined each stanza into one prose paragraph (indented lines
were taken for first-line indents, so lines were split and joined
arbitrarily), a one-line ALL-CAPS stanza and the lower-case section numbers
"i"/"ii" became page-starting chapters, the centred dedication was joined to
the title page's author line, and the Czech book printed the poems as
justified prose with success reported. Prose on the same kind of page, and a
ragged-right paragraph, must stay prose.
"""
from __future__ import annotations

from pathlib import Path

import pdfplumber
from booktr.engine import ingest
from booktr.engine.segment import build_book, looks_like_heading
from booktr.engine.typeset import compile_typ, render_typ

STANZAS = [
    [(0, "The water leaves the way a guest does,"), (0, "slowly, then all at once,"),
     (0, "and the mud lies open like a ledger"), (0, "no one wanted to read.")],
    [(0, "one kettle"), (1, "chipped at the spout"), (2, "still singing"),
     (0, "two coats on the hook"), (1, "his and the one"), (2, "I wear to feel him")],
    [(0, "NOTHING ELSE TO DECLARE")],
]
SECTIONS = [[(0, "Fog on the harbour:"), (0, "the boats are rumours"), (0, "of boats.")],
            [(0, "Rain all night."), (0, "The gutter rehearses"), (0, "its one word.")]]
PROSE = ("The supply boat came only twice a month, and in November it often did not come at all. "
         "Thomas Hale had learned to measure the season by the coal heap behind the oil house, "
         "which shrank a little every evening while the light above it burned. ")


def _stanza(lines) -> str:
    rows = [(f"#h({2 * level}em)" if level else "") + text for level, text in lines]
    return "#block(above: 2.2em, below: 2.2em)[" + " \\\n".join(rows) + "]"


SOURCE = rf"""#set page(width: 432pt, height: 648pt, margin: 54pt)
#set text(size: 11pt)
#set par(leading: 0.75em)
#align(center)[#text(size: 26pt)[*The Salt Road*]]
#v(30pt)
#align(center)[#text(size: 14pt)[Margaret Ellery Vance]]
#pagebreak()
#v(160pt)
#align(center)[_for my mother, \ who kept the lamp lit_]
#pagebreak()
#align(center)[#text(size: 13pt)[*Low Tide*]]
{chr(10).join(_stanza(s) for s in STANZAS)}
#align(center)[i]
{_stanza(SECTIONS[0])}
#align(center)[ii]
{_stanza(SECTIONS[1])}
#pagebreak()
#set par(justify: true, first-line-indent: 1.5em)
{PROSE * 2}

{PROSE}

#v(1.5em)
#set par(justify: false, first-line-indent: 0pt)
{PROSE * 2}
"""


def _ingest(fake_engine):
    source = fake_engine.job.dir / "poems.typ"
    source.write_text(SOURCE, encoding="utf-8")
    compile_typ(source, fake_engine.job.source_pdf)
    return ingest.run(fake_engine)


def test_stanzas_keep_their_lines_and_indents(fake_engine):
    pages = _ingest(fake_engine)
    book = build_book(pages, "The Salt Road", "en")
    paragraphs = [p for ch in book["chapters"] for p in ch["paragraphs"]]
    verse = {p["text"]: p for p in paragraphs if p.get("verse")}
    # Each stanza is one entry whose lines stay lines, with their indent levels.
    for stanza in STANZAS[:2] + SECTIONS:
        text = "\n".join(line for _, line in stanza)
        assert text in verse, [p["text"] for p in paragraphs]
        indents = verse[text]["verse"]
        levels = [level for level, _ in stanza]
        assert [indents[i] < indents[j] for i, j in zip(range(len(levels)), range(1, len(levels)))] == \
            [a < b for a, b in zip(levels, levels[1:])]
        assert all(indent == 0 for indent, level in zip(indents, levels) if level == 0)
    # A verse line in capitals and the section numbers are no chapters.
    assert "NOTHING ELSE TO DECLARE" in verse
    assert [ch["heading"] for ch in book["chapters"] if ch["heading"]] == ["The Salt Road"]
    assert not looks_like_heading("ii") and looks_like_heading("II")
    # The centred dedication keeps its two lines, apart from the author line.
    dedication = verse["for my mother,\nwho kept the lamp lit"]
    assert dedication.get("centred")
    assert "Margaret Ellery Vance" in [p["text"] for p in paragraphs]
    # Justified and ragged-right prose stays prose.
    prose = [p for p in paragraphs if p["text"].startswith("The supply boat")]
    assert len(prose) == 3 and not any(p.get("verse") or "\n" in p["text"] for p in prose)


def test_verse_is_typeset_line_for_line(fake_engine, tmp_path):
    book = build_book(_ingest(fake_engine), "The Salt Road", "en")
    final = {"book-title": "Solná cesta"}
    for ch in book["chapters"]:
        if ch["heading"]:
            final[f"{ch['id']}-h000"] = ch["heading"]
        for p in ch["paragraphs"]:
            final[p["id"]] = "\n".join("CZ " + line for line in p["text"].split("\n"))
    preamble = (Path(ingest.__file__).resolve().parent.parent / "assets" / "book.typ").read_text(encoding="utf-8")
    source = tmp_path / "book.typ"
    source.write_text(render_typ(book, final, preamble.replace("{{PAPER}}", "a5").replace("{{FONT_SIZE}}", "12")),
                      encoding="utf-8")
    pdf = tmp_path / "book.pdf"
    compile_typ(source, pdf)
    rows = []
    with pdfplumber.open(pdf) as document:
        for number, page in enumerate(document.pages):
            for line in page.extract_text_lines():
                rows.append((number, round(line["x0"], 1), round(line["bottom"], 1), line["text"]))
    texts = [text for _, _, _, text in rows]
    where = {text: n for n, text in enumerate(texts)}
    lines = [line for stanza in STANZAS + SECTIONS for _, line in stanza]
    # Every verse line is its own printed line, in order.
    assert all("CZ " + line in where for line in lines), texts
    order = [where["CZ " + line] for line in lines]
    assert order == sorted(order)
    # Indented lines print right of the stanza's unindented ones, deeper further.
    x = {line: rows[where["CZ " + line]][1] for line in lines}
    assert x["one kettle"] < x["chipped at the spout"] < x["still singing"]
    assert x["two coats on the hook"] == x["one kettle"] < x["his and the one"] < x["I wear to feel him"]
    # A stanza break is visibly wider than the line spacing inside a stanza.
    def gap(a, b):
        return rows[where["CZ " + b]][2] - rows[where["CZ " + a]][2]
    inner = gap("one kettle", "chipped at the spout")
    assert gap("no one wanted to read.", "one kettle") > 1.3 * inner
    assert gap("I wear to feel him", "NOTHING ELSE TO DECLARE") > 1.3 * inner
    # Section numbers stay on the page of their section's first line.
    assert rows[where["CZ i"]][0] == rows[where["CZ Fog on the harbour:"]][0]
    assert rows[where["CZ ii"]][0] == rows[where["CZ Rain all night."]][0]
    # The dedication's lines stay two lines.
    assert "CZ for my mother," in where and "CZ who kept the lamp lit" in where


def test_translator_is_told_to_keep_verse_lines_and_long_stanzas_rejoin_at_breaks():
    from booktr.engine import translate

    book = {"title": "", "source_lang": "en", "chapters": [{"id": "ch01", "heading": "", "paragraphs": [
        {"id": "ch01-p001", "text": PROSE},
        {"id": "ch01-p002", "text": "one kettle\nchipped at the spout", "verse": [0, 2]}]}]}
    verse, prose = (translate.chunk_user_prompt({"chapter": "ch01", "paragraphs": [p]}, {}, book)
                    for p in reversed(book["chapters"][0]["paragraphs"]))
    assert translate.VERSE_NOTE in verse and translate.VERSE_NOTE not in prose
    stanza = "\n".join(f"line {n} of the long stanza," for n in range(40))
    parts = list(translate._split_long({"id": "p", "text": stanza}, 60))
    assert len(parts) > 1 and all(part["joiner"] == "\n" for part in parts[1:])
    assert "".join(part["joiner"] * bool(n) + part["text"] for n, part in enumerate(parts)) == stanza


def test_verse_lines_that_look_like_markup_print_as_text(tmp_path):
    lines = ["- a dash begins this line", "(an aside in brackets)", "1. counted", "+ plus", "/ slash", "#hash"]
    book = {"title": "Kniha", "chapters": [{"id": "ch01", "heading": "", "paragraphs": [
        {"id": "ch01-p001", "text": "\n".join(lines), "verse": [0, 2, 0, 1, 0, 3]}]}]}
    final = {"book-title": "Kniha", "ch01-p001": "\n".join(lines)}
    source = tmp_path / "book.typ"
    source.write_text(render_typ(book, final, '#set page(paper: "a5")'), encoding="utf-8")
    pdf = tmp_path / "book.pdf"
    compile_typ(source, pdf)
    with pdfplumber.open(pdf) as document:
        printed = [line["text"] for line in document.pages[-1].extract_text_lines()]
    assert all(line in printed for line in lines), printed
