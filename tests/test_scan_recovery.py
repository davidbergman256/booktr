"""Recovery must use evidence from the scanned page and fail locally."""
from __future__ import annotations

import json

import pytest
from PIL import Image

from booktr.engine import ingest, scans, windows_ocr
from booktr.errors import BookTrError

TEXT = "The road led south towards the mountains.\nThe train left before sunrise."
MATCH = {"plain_text": True, "blocks": [["paragraph", 1, 2]]}


def sheet(engine):
    image = engine.job.dir / "page.png"
    frame = Image.new("RGB", (240, 310), "white")
    frame.putpixel((50, 50), (0, 0, 0))
    frame.save(image)
    return dict(index=2, width=240, height=310, images=[], cover=None, ocr_image=image.name, raster=True)


@pytest.mark.parametrize("reason", ["refused", "truncated", "bad_pdf"])
@pytest.mark.parametrize("layer", [True, False])
def test_recover_only_after_page_failure(fake_engine, monkeypatch, reason, layer):
    engine = fake_engine
    meta = sheet(engine)
    original = TEXT.replace("train", "trarn")
    calls = []

    def recognize(path):
        assert not layer and path.name == "page.png"
        return original

    def complete(model, system, user, images, **kwargs):
        calls.append(system)
        if system == scans.SURVEY:
            return json.dumps(dict(top="top", layout="single", holding_hand=True, blank=False, art=[]))
        if system == ingest.OCR_SYSTEM:
            raise BookTrError(reason)
        assert system == scans.ALIGN
        assert list(json.loads(user).values()) == original.splitlines()
        assert images == [(engine.job.dir / "page.png").read_bytes()]
        return json.dumps({**MATCH, "corrections": {"2": TEXT.splitlines()[1]}})

    monkeypatch.setattr(windows_ocr, "read_lines", recognize)
    engine.api.complete = complete
    page = ingest._read_image(engine, (meta, original if layer else ""))
    assert calls == [scans.SURVEY, ingest.OCR_SYSTEM, scans.ALIGN]
    assert page["text"] == TEXT.replace("\n", " ") and not page["images"]
    ingest.write_report(engine.job, [page])
    report = engine.job.read_json("extraction-report.json")
    assert report["recovered_pages"] == {"2": {"source": "pdf" if layer else "windows", "reason": reason}}
    assert report["uncertain_pages"] == [2] and not report["original_scans"]
    # Reuse the confirmed reading without another visual request.
    assert ingest._recover_text(engine, meta, original, reason)["text"] == page["text"]
    assert calls.count(scans.ALIGN) == 1


@pytest.mark.parametrize("invalid", [
    {"plain_text": False}, {"blocks": []}, {"blocks": [["paragraph", 1, 1]]},
    {"blocks": [["paragraph", 1, 2], ["section", 2, 2]]},
    {"blocks": [["omit", 1, 1], ["paragraph", 2, 2]]},
    {"blocks": [["paragraph", True, 2]]}, {"blocks": [["table", 1, 2]]},
    {"corrections": {"3": "extra"}}, {"corrections": {"1": "a\nb"}},
    {"corrections": {"1": "a", "2": "b"}},
])
def test_incomplete_or_unconfirmed_reading_is_never_cached(fake_engine, invalid):
    fake_engine.api.ocr_text = json.dumps({**MATCH, **invalid})
    with pytest.raises(BookTrError, match="Cannot verify"):
        ingest._recover_text(fake_engine, sheet(fake_engine), TEXT, "refused")
    assert fake_engine.api.calls == ["OCR", "OCR"]
    assert not list((fake_engine.job.dir / "chunks").glob("visual-*.json"))


@pytest.mark.parametrize("reason", ["cancelled", "network", "auth", "quota", "refused"])
def test_no_text_replacement_for_service_failure_or_printed_art(fake_engine, monkeypatch, reason):
    def complete(model, system, user, **kwargs):
        if system == scans.SURVEY:
            return json.dumps(dict(top="top", layout="single", holding_hand=False, blank=False,
                                   art=["drawing"] if reason == "refused" else []))
        assert system == ingest.OCR_SYSTEM
        raise BookTrError(reason)

    fake_engine.api.complete = complete
    monkeypatch.setattr(windows_ocr, "read_lines", lambda path: pytest.fail("unexpected local OCR"))
    with pytest.raises(BookTrError) as err:
        ingest._read_image(fake_engine, (sheet(fake_engine), ""))
    assert err.value.code == reason


def test_bad_survey_still_allows_normal_transcription(fake_engine):
    def complete(model, system, user, **kwargs):
        if system == scans.SURVEY:
            return "{}"
        assert system == ingest.OCR_SYSTEM
        return json.dumps({"blocks": [{"text": TEXT}]})

    fake_engine.api.complete = complete
    page = ingest._read_image(fake_engine, (sheet(fake_engine), ""))
    assert page["survey_failed"] == "bad_pdf" and page["text"] == TEXT and page["warnings"]


def test_recovered_omissions_must_pass_the_same_check(fake_engine, monkeypatch):
    item = sheet(fake_engine), TEXT
    first = {"blocks": []}
    fake_engine.api.ocr_text = json.dumps(MATCH)
    monkeypatch.setattr(ingest, "_check_text", lambda pdf, page: False)
    assert ingest._recover_omissions(fake_engine, None, item, first, first) is None
    monkeypatch.setattr(ingest, "_check_text", lambda pdf, page: True)
    page = ingest._recover_omissions(fake_engine, None, item, first, first)
    assert page["recovery"]["reason"] == "missing_text"
    for extra in ({"footnotes": [{}]}, {"scan": {"layout": "spread"}}, {"images": [{}]}):
        assert ingest._recover_omissions(fake_engine, None, item, first, {**first, **extra}) is None


@pytest.mark.parametrize("cover", [True, False])
def test_ambiguous_cover_is_checked_against_image(fake_engine, cover):
    (fake_engine.job.dir / "assets").mkdir()
    meta = {**sheet(fake_engine), "index": 1}
    calls = []

    def complete(model, system, user, images, **kwargs):
        calls.append(system)
        if system == scans.SURVEY:
            return json.dumps(dict(top="top", layout="single", holding_hand=False, blank=False,
                                   art=["printed landscape"]))
        if system != ingest.OCR_SYSTEM:
            assert "JSON" in system
            assert images == [(fake_engine.job.dir / "page.png").read_bytes()]
            return json.dumps({"cover": cover})
        blocks = [{"type": "title", "text": "The Valley"}, {"type": "paragraph", "text": TEXT}]
        if calls.count(system) == 1:
            return json.dumps({"decorative_cover": True, "blocks": blocks})
        return json.dumps({"blocks": blocks, "figures": [{"bbox": [20, 200, 980, 600]}]})

    fake_engine.api.complete = complete
    page = ingest._read_image(fake_engine, (meta, ""))
    if cover:
        assert page["cover"] and not page["blocks"] and page["cover_lettering"][1]["text"] == TEXT
        assert calls.count(ingest.OCR_SYSTEM) == 1
    else:
        assert not page["cover"] and TEXT in page["text"] and page["images"]
        assert calls.count(ingest.OCR_SYSTEM) == 2
