"""A Czech book keeping letters with marks that have no precomposed form.

Yoruba "ẹ́", IPA "[ə̃]", Lithuanian "ą̃" and Sanskrit "r̥̄" are typeset by Typst
as a base glyph plus mark glyphs. Typst's subset /ToUnicode maps each glyph
to the whole cluster it first printed, so a tilde reused under another vowel
reads "ə̃" again and PDFium extracted "[ɛə̃]", "r̥̄r̥̄" or a stray "t̪" after
"[t̪]". The publication audit refused such correctly printed books ("Rendered
PDF text differs from the reviewed manuscript").
"""
from __future__ import annotations

import pytest
import pypdfium2 as pdfium
from booktr.engine import publication, segment, typeset
from booktr.errors import BookTrError

SOURCE = ("Chapter 1\n\nWhen I first arrived in Ọ̀yọ́ my host said ẹ̀ṣẹ̀ and ẹ̀sẹ̀; Ọ̀ṣun and Ẹ̀ṣù "
          "are names, and ẹ̀gbọ́n means elder sibling.\n\nChapter 2\n\nThe vowel [ə] becomes "
          "[ə̃], and [ɛ] and [ɔ] become [ɛ̃] and [ɔ̃]; French [ɑ̃], Portuguese [ɐ̃w̃] and a "
          "dental [t̪] beside the alveolar [t]. Lithuanian writes ą̃, ę̃, į̃ and ų̃ in rañką̃ "
          "and žą̃sį̃.\n\nChapter 3\n\nSanskrit has a syllabic r̥, its long r̥̄, the god Kr̥ṣṇa, "
          "the order r̥ta, the ancestors pitr̥̄n and a syllabic l̥ in kl̥p; a reader of "
          "Russian sees за́мок and замо́к.")
FINAL = {
    "book-title": "Zvuky bez písmen",
    "ch01-h000": "Kapitola 1",
    "ch01-p001": "Když jsem poprvé přijel do Ọ̀yọ́, můj hostitel řekl ẹ̀ṣẹ̀ a ẹ̀sẹ̀; Ọ̀ṣun a Ẹ̀ṣù "
                 "jsou jména a ẹ̀gbọ́n znamená starší sourozenec.",
    "ch02-h000": "Kapitola 2",
    "ch02-p001": "Samohláska [ə] se mění v [ə̃], [ɛ] a [ɔ] v [ɛ̃] a [ɔ̃]; francouzské [ɑ̃], "
                 "portugalské [ɐ̃w̃] a dentální [t̪] vedle alveolárního [t]. Litevština píše "
                 "ą̃, ę̃, į̃ a ų̃ ve slovech rañką̃ a žą̃sį̃.",
    "ch03-h000": "Kapitola 3",
    "ch03-p001": "Sanskrt má slabičné r̥, jeho dlouhé r̥̄, boha Kr̥ṣṇa, řád r̥ta, předky "
                 "pitr̥̄n a slabičné l̥ v kl̥p; čtenář ruštiny vidí за́мок a замо́к.",
}


def test_mark_clusters_are_detected_only_without_precomposed_form():
    assert publication._mark_clusters("Kr̥ṣṇa")
    assert publication._mark_clusters("[ɛ̃]")
    assert publication._mark_clusters("за́мок")
    assert not publication._mark_clusters("Příliš žluťoučký kůň úpěl, ẹ and ọ")
    assert not publication._mark_clusters("प्राणायाम क्षें")


def _book(fake_engine):
    job = fake_engine.job
    book = segment.build_book([SOURCE], "Sounds", "en")
    assert set(FINAL) == {"book-title"} | {p["id"] for ch in book["chapters"]
                                           for p in ch["paragraphs"]} | {
        ch["id"] + "-h000" for ch in book["chapters"] if ch.get("heading")}
    job.write_json("book.json", book)
    job.write_json("final.json", FINAL)
    fake_engine.config.output_dir = str(job.dir / "export")
    return book


def test_typst_book_with_mark_clusters_passes_audit(fake_engine):
    book = _book(fake_engine)
    dest = typeset.run(fake_engine)
    document = pdfium.PdfDocument(dest)
    try:
        printed = "".join(document[i].get_textpage().get_text_bounded()
                          for i in range(len(document)))
    finally:
        document.close()
    # The marks are printed, not stripped from the Czech text.
    for cluster in ("ẹ̀", "ọ́", "ə̃", "ą̃", "r̥", "l̥", "t̪"):
        assert cluster in printed, cluster
    # The audit still refuses a manuscript the PDF does not print.
    changed = {**FINAL, "ch02-p001": FINAL["ch02-p001"].replace("[ɛ̃] a", "[ɛ̃] i")}
    with pytest.raises(BookTrError, match="Rendered PDF text"):
        publication.audit(dest, book, changed)
    missing = {**FINAL, "ch03-p001": FINAL["ch03-p001"].replace("pitr̥̄n", "pitr̥̄nr̥")}
    with pytest.raises(BookTrError, match="Rendered PDF text"):
        publication.audit(dest, book, missing)
