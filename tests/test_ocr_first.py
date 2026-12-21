"""Architecture checks for the optional bundled document recognizer."""
import json

import pytest
from PIL import Image

from booktr.engine import ingest, ocr_first, publication, segment, typeset
from booktr.errors import BookTrError

@pytest.fixture(autouse=True)
def original_reader(monkeypatch):
    from booktr.engine import document_ai
    monkeypatch.setattr(document_ai, "ENABLED", False)


TEXT = "The road led south towards the mountains.\nThe train left before sunrise."


def sheet(job):
    (job.dir / "assets").mkdir(exist_ok=True)
    path = job.dir / "whole.png"
    frame = Image.new("RGB", (580, 280), "white")
    frame.putpixel((220, 105), (0, 0, 0))
    frame.save(path)
    return dict(index=2, width=580, height=280, images=[], cover=None, ocr_image=path.name, raster=True)


def survey(**extra):
    return json.dumps(dict(top="top", layout="spread", holding_hand=True, blank=False,
                           art=[], structured=False, language="eng") | extra)


@pytest.mark.parametrize("reason", ["refused", "truncated", "bad_pdf"])
def test_failed_visual_layout_keeps_independent_text(fake_engine, monkeypatch, reason):
    calls = []

    def recognize(path, language):
        with Image.open(path) as frame:
            assert frame.size == (580, 280) and language == "eng"
        calls.append(path)
        return TEXT, 93

    def complete(model, system, user, **kwargs):
        if system == ocr_first.INSPECT:
            return survey()
        raise BookTrError(reason)

    fake_engine.api.complete = complete
    monkeypatch.setattr(ocr_first, "recognize", recognize)
    page = ocr_first.read(fake_engine, (sheet(fake_engine.job), ""))
    assert page["text"] == TEXT.replace("\n", " ")
    assert len(calls) == 1 and not page["images"] and page["warnings"]
    assert page["reader"] == {"source": "tesseract", "method": "plain", "confidence": 93}


def test_layer_is_numbered_and_corrected_on_intact_image(fake_engine, monkeypatch):
    meta = sheet(fake_engine.job)
    def complete(model, system, user, images, **kwargs):
        if system == ocr_first.INSPECT:
            return survey()
        assert system == ocr_first.ALIGN and json.loads(user)["2"].startswith("The trarn")
        assert images == [(fake_engine.job.dir / "whole.png").read_bytes()]
        return json.dumps({"plain_text": True, "blocks": [["paragraph", 1, 2]],
                           "corrections": {"2": TEXT.splitlines()[1]}})

    monkeypatch.setattr(ocr_first, "recognize", lambda *a: pytest.fail("redundant local OCR"))
    fake_engine.api.complete = complete
    page = ocr_first.read(fake_engine, (meta, TEXT.replace("train", "trarn")))
    assert page["text"] == TEXT.replace("\n", " ")
    assert page["reader"]["source"] == "pdf"
    assert not page["warnings"]


def test_system_failure_is_not_a_page_fallback(fake_engine):
    def complete(model, system, user, **kwargs):
        if system == ocr_first.INSPECT:
            return survey()
        raise BookTrError("quota")

    fake_engine.api.complete = complete
    with pytest.raises(BookTrError) as err:
        ocr_first.read(fake_engine, (sheet(fake_engine.job), TEXT))
    assert err.value.code == "quota"


@pytest.mark.parametrize("illustrated", [False, True])
def test_missing_side_with_anchored_notes_restores_sheet(fake_engine, monkeypatch, illustrated):
    meta = sheet(fake_engine.job)
    left = "These are the opening lines on the left side of the book."
    right = "The right side carries on the story."
    note = "First published in the spring."
    original = "\n\n".join((left, right, note))
    monkeypatch.setattr(ocr_first, "recognize", lambda *a: (original, 68))

    def complete(model, system, user, **kwargs):
        if system == ocr_first.INSPECT:
            return survey(structured=True, art=["diagram"] if illustrated else [])
        return json.dumps({"blocks": [{"text": right + "[[FN:1]]"}],
                           "footnotes": [{"label": "1", "text": note}],
                           "figures": [{"bbox": [20, 20, 200, 200]}] if illustrated else []})

    fake_engine.api.complete = complete
    page = ocr_first.read(fake_engine, (meta, ""))
    assert page["text"] == original and not page["footnotes"]
    assert bool(page["images"]) == illustrated
    assert page["reader"]["rejected_layout"]["method"] == "layout"
    assert page["warnings"]


def test_alignment_cannot_hide_a_missing_passage_in_a_long_sheet(fake_engine):
    lost = "The message never reached the coast."
    native = "\n".join([TEXT] * 8 + [lost] + [TEXT] * 8)

    def complete(model, system, user, **kwargs):
        if system == ocr_first.INSPECT:
            return survey()
        return json.dumps({"plain_text": True, "blocks": [
            ["paragraph", 1, 16], ["omit", 17, 17], ["paragraph", 18, 33]]})

    fake_engine.api.complete = complete
    page = ocr_first.read(fake_engine, (sheet(fake_engine.job), native))
    assert page["reader"]["rejected_layout"]["matched"] > .9
    assert lost in page["text"] and page["reader"]["method"] == "plain"


def test_coverage_counts_repetitions_but_allows_reordering_and_corrections():
    first, last = TEXT.splitlines()
    note = "This was the final departure."
    page = dict(text=last + "[[FN:123]] " + first, footnotes=[{"text": note}])
    assert ocr_first.coverage(TEXT.replace("train", "trarn") + note, page) is None
    assert ocr_first.coverage(TEXT + TEXT + note, page)
    assert ocr_first.coverage("On the mountain", {"text": "Elsewhere"})
    assert ocr_first.coverage(TEXT, {"text": "", "cover_lettering": [{"text": TEXT}]}) is None


def test_untrusted_recognition_does_not_replace_prose(fake_engine, monkeypatch):
    def complete(model, system, user, **kwargs):
        if system == ocr_first.INSPECT:
            return survey()
        raise BookTrError("refused")
    fake_engine.api.complete = complete
    monkeypatch.setattr(ocr_first, "recognize", lambda *a: (TEXT, 15))
    with pytest.raises(BookTrError) as err:
        ocr_first.read(fake_engine, (sheet(fake_engine.job), "" ))
    assert err.value.code == "refused"


def test_endnote_fallback_validates_text_and_repeated_references(fake_engine, monkeypatch):
    job = fake_engine.job
    book = segment.build_book(["Chapter I\n\nAn old letter arrived."], "Letter", "en")
    book["footnotes"] = [{"id": "old", "label": "7", "text": "From an old letter."}]
    book["chapters"][0]["paragraphs"][0]["text"] += "[[FN:old]] Again.[[FN:old]]"
    final = {"book-title": "Dopis", "ch01-h000": "První kapitola",
             "ch01-p001": "Přišel starý dopis.[[FN:old]] Ještě jednou.[[FN:old]]",
             "old": "Z dopisu z roku 1814."}
    job.write_json("book.json", book)
    job.write_json("final.json", final)
    fake_engine.config.output_dir = str(job.dir)
    def reject_layout(*args):
        raise BookTrError("typeset", "Unusable placement")
    monkeypatch.setattr(publication, "_check_notes", reject_layout)
    path = typeset.run(fake_engine)
    result = publication.audit(path, book, final, directory=job.dir)
    assert result["simple"] and result["links"] == 0 and result["footnotes"] == 1
    assert "zjednodušenou" in path.with_suffix(".kontrola.txt").read_text(encoding="utf8")
    assert (job.dir / "book.typ").read_text(encoding="utf8").count("#super[1]") == 2
    with pytest.raises(BookTrError, match="text differs"):
        publication.audit(path, book, {**final, "old": "Ztracený text."}, simple=True)
