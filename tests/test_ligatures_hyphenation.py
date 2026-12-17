"""Typographic ligatures, U+2010 hyphens and a raised folio read as plain prose."""
from __future__ import annotations

from booktr.engine import ingest
from booktr.engine.document import join_wrapped, plain_text
from booktr.engine.segment import build_book
from booktr.engine.typeset import compile_typ

# Printed lines of a pocket-book chapter: ligatures are U+FB01..U+FB04 glyphs
# and every hyphen, line-end ones included, is U+2010 (Quartz/Pages style).
PAGE_ONE = [
    "The ﬁrst diﬃculty confronting the oﬃcial histo‐",
    "rian of the chancery is that its records are frag‐",
    "mentary and ﬂuctuating. Historians inﬂuenced",
    "by the pre‐",
    "Victorian antiquaries were inclined to dis‐",
    "miss the complaints of the aﬄicted as the gru‐",
    "mbling of the poor, and the oﬃcials who staf‐",
]
PAGE_TWO = [
    "fed it were fully conscious of the diﬃculties",
    "their work created for the families of the shire.",
]
FIRST = ("The first difficulty confronting the official historian of the chancery is that its "
         "records are fragmentary and fluctuating. Historians influenced by the pre‐Victorian "
         "antiquaries were inclined to dismiss the complaints of the afflicted as the grumbling "
         "of the poor, and the officials who staffed it were fully conscious of the difficulties "
         "their work created for the families of the shire.")


def _page(lines: list[str], folio: int) -> str:
    body = "#linebreak()\n".join(lines)
    return (f"{body}\n#place(bottom + center, dy: 32pt)[#text(size: 9pt)[{folio}]]\n")


def test_ligatures_hyphens_and_raised_folio(fake_engine):
    source = fake_engine.job.dir / "pocket.typ"
    source.write_text(
        "#set page(width: 312pt, height: 486pt, margin: (x: 36pt, top: 54pt, bottom: 60pt))\n"
        "#set text(size: 11pt, hyphenate: false)\n"
        "#set par(justify: false, leading: 0.6em)\n"
        "#text(size: 15pt)[Chapter Three: The Oﬃce of Aﬄiction]\n\n"
        + _page(PAGE_ONE, 41) + "#pagebreak()\n" + _page(PAGE_TWO, 42),
        encoding="utf-8")
    compile_typ(source, fake_engine.job.source_pdf)
    book = build_book(ingest.run(fake_engine), "Pocket")
    assert fake_engine.api.calls == []
    assert [ch["heading"] for ch in book["chapters"]] == ["Chapter Three: The Office of Affliction"]
    assert [p["text"] for p in book["chapters"][0]["paragraphs"]] == [FIRST]


def test_join_wrapped_rules():
    assert join_wrapped("inf‐", "luence") == "influence"
    assert join_wrapped("pre‐", "Victorian") == "pre‐Victorian"
    assert join_wrapped("non-", "European") == "non-European"
    assert join_wrapped("pre\u00ad", "Victorian") == "pre-Victorian"
    assert join_wrapped("absor\u00ad", "bed") == "absorbed"
    assert join_wrapped("end.", "Next") == "end. Next"
    assert join_wrapped("1914 -", "Next") == "1914 - Next"
    # Typst's own output keeps its established hyphen handling.
    assert join_wrapped("pre-", "Victorian", typst_text=True) == "pre- Victorian"
    assert plain_text("Anglo\u00adSaxon aﬃxed ﬂow\u00ad") == "Anglo-Saxon affixed flow\u00ad"
