"""A Czech book quoting Sanskrit in Devanagari passes the publication audit.

Typst's subset /ToUnicode maps a glyph that is reused across Indic syllables
(the ā vowel sign, a half form, a conjunct) to the whole syllable it first
printed, so every PDF reader extracts "प्राप्राप्राणायाम" for a correctly
printed "प्राणायाम". The audit used to refuse such a book after translation had
been paid for ("Rendered PDF text differs from the reviewed manuscript").
"""
from __future__ import annotations

import pypdfium2 as pdfium
from booktr.engine import publication, segment, typeset

SANSKRIT = ("In the classical texts breathing is called prāṇāyāma (प्राणायाम), the body "
            "a field, kṣetra (क्षेत्र), faith śraddhā (श्रद्धा), knowledge jñāna (ज्ञान), "
            "the pairs of opposites dvandva (द्वन्द्व) and self-study svādhyāya (स्वाध्याय).")


def test_repeated_indic_syllable_from_extraction_is_one_syllable():
    for printed, manuscript in [("प्राप्राप्राणायाम", "प्राणायाम"), ("क्षेक्षेत्र", "क्षेत्र"),
                                ("स्वास्वाध्याय", "स्वाध्याय"), ("ক্ষেক্ষেত্র", "ক্ষেত্র")]:
        assert publication._characters(printed) == publication._characters(manuscript)
    # Different syllables, plain repeated letters and missing text still count.
    assert publication._characters("ककक") != publication._characters("क")
    assert publication._characters("प्राणा") != publication._characters("प्राणायाम")
    assert publication._characters("क्षेत्र") != publication._characters("क्षेक्षेत्त्र")
    assert publication._characters("Trōōiae") != publication._characters("Trōiae")


def test_typst_book_with_devanagari_conjuncts_passes_audit(fake_engine):
    job = fake_engine.job
    book = segment.build_book(["Chapter I\n\nThe first teachers of yoga did not write "
                               "manuals; they offered a practice.\n\n" + SANSKRIT],
                              "Yoga", "en")
    final = {"book-title": "Jóga", "ch01-h000": "Kapitola I",
             "ch01-p001": "První učitelé jógy nepsali příručky; nabízeli praxi.",
             "ch01-p002": "V klasických textech se dýchání nazývá prāṇāyāma (प्राणायाम), tělo "
                          "pole, kṣetra (क्षेत्र), víra śraddhā (श्रद्धा), poznání jñāna (ज्ञान), "
                          "dvojice protikladů dvandva (द्वन्द्व) a sebestudium svādhyāya (स्वाध्याय)."}
    job.write_json("book.json", book)
    job.write_json("final.json", final)
    fake_engine.config.output_dir = str(job.dir / "export")
    dest = typeset.run(fake_engine)
    document = pdfium.PdfDocument(dest)
    try:
        printed = "".join(document[i].get_textpage().get_text_bounded()
                          for i in range(len(document)))
    finally:
        document.close()
    for term in ("प्राणायाम", "क्षेत्र", "श्रद्धा", "ज्ञान", "द्वन्द्व", "स्वाध्याय"):
        assert publication._characters(term) in publication._characters(printed), printed
