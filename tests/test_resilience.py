"""Inject local and systemic failures through the real PDF engine."""
import json

import pdfplumber
import pytest
import typst
from PIL import Image, ImageDraw

from booktr.audio.sources import load_saved
from booktr.engine import Engine, ingest, pipeline, scans, segment, stylesheet
from booktr.engine.validation import ORIGINAL, validate_publication
from booktr.errors import BookTrError
from mock_api import MockApi, _paragraphs_from

FIRST = "The road led south towards the mountains."
SECOND = "The train left before sunrise."
LAST = "The forest stretched to the sea."
CZECH = {FIRST: "Cesta vedla na jih k horám.", SECOND: "Vlak odjel před svítáním.",
         LAST: "Les se táhl až k moři."}


class Fault(MockApi):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode

    def translate(self, text):
        return CZECH.get(text, "Cesta")

    def complete(self, model, system, user, **kwargs):
        if system.startswith("[TRANSLATE]"):
            rows = _paragraphs_from(user, "PARAGRAPHS_JSON:")
            if SECOND in rows.values():
                if self.mode == "malformed":
                    return json.dumps({k: self.translate(v) for k, v in rows.items() if v != SECOND})
                if self.mode == "copy":
                    return json.dumps({k: self.translate(v) if v != SECOND else v for k, v in rows.items()})
                if self.mode in ("refused", "truncated", "auth", "network", "quota", "cancelled", "unknown"):
                    raise BookTrError(self.mode)
        if system.startswith("[REVIEW]") and self.mode == "review" and SECOND in user:
            return "broken"
        if system.startswith("[CHECK]") and self.mode == "copy":
            return json.dumps({k: "repair" for k in json.loads(user)})
        return super().complete(model, system, user, **kwargs)


def story(job, config):
    config.output_dir = str(job.dir / "export")
    job.source_pdf.write_bytes(typst.compile("\n#pagebreak()\n".join([FIRST, SECOND, LAST]).encode()))


@pytest.mark.parametrize("mode", ["malformed", "copy", "review", "truncated", "refused"])
def test_one_failed_entry_reaches_pdf_with_report_and_offline_reprint(job, config, mode):
    story(job, config)
    api = Fault(mode)
    output = Engine(job, api, config).run()
    final = job.read_json("final.json")
    key = "ch01-p002"
    assert final["ch01-p001"] == CZECH[FIRST] and final["ch01-p003"] == CZECH[LAST]
    assert final[key] == (CZECH[SECOND] if mode == "review" else ORIGINAL + SECOND)
    with pdfplumber.open(output) as doc:
        text = " ".join(page.extract_text() for page in doc.pages)
        assert ("Vlak odjel" if mode == "review" else "The train") in text
        page = next(p.page_number for p in doc.pages if
                    ("Vlak odjel" if mode == "review" else "The train") in p.extract_text())
    report = output.with_suffix(".kontrola.txt").read_text(encoding="utf8")
    assert f"České PDF – str. {page}" in report and "Původní PDF – str. 2" in report
    assert key not in report and SECOND not in report
    assert len(job.read_json("warnings.json")) == 1
    if mode != "review":
        with pytest.raises(BookTrError, match="untranslated"):
            load_saved(job)
    before = output.read_bytes()
    api.complete = lambda *a, **kw: pytest.fail("unexpected paid call on reprint")
    assert Engine(job, api, config).run().read_bytes() == before


@pytest.mark.parametrize("mode", ["auth", "network", "quota", "cancelled", "unknown"])
def test_service_errors_are_never_mistaken_for_bad_content(job, config, mode):
    story(job, config)
    with pytest.raises(BookTrError) as err:
        Engine(job, Fault(mode), config).run()
    assert err.value.code == mode
    assert not job.exists("publication.json")


def scans_pdf(job, config):
    config.output_dir = str(job.dir / "export")
    images = []
    for line in (FIRST, SECOND, LAST):
        frame = Image.new("RGB", (480, 600), "white")
        ImageDraw.Draw(frame).text((40, 100), line, fill="black")
        images.append(frame)
    images[0].save(job.source_pdf, "PDF", save_all=True, append_images=images[1:])


class ScanFault(Fault):
    def complete(self, model, system, user, **kwargs):
        if system.startswith("[OCR]") and user.startswith("Transcribe source page"):
            number = int(user.split()[3])
            if self.mode == "all" or (number == 2 and self.mode == "ocr"):
                return "{"
            return json.dumps({"blocks": [{"text": (FIRST, SECOND, LAST)[number-1],
                                          "type": "paragraph", "bbox": [40, 100, 920, 180]}]})
        if system.startswith(ingest.SCAN_CHECK):
            if self.mode == "proof" and SECOND in user:
                return "bad proof"
            return '{"corrections": {}, "uncertain": []}'
        return super().complete(model, system, user, **kwargs)


@pytest.mark.parametrize("mode", ["ocr", "proof"])
def test_scan_failure_preserves_evidence_in_output(job, config, mode, monkeypatch):
    # This fixture targets the vision-only reader's separate proof pass.
    monkeypatch.setattr(ingest.ocr_first, "ENABLED", False)
    scans_pdf(job, config)
    api = ScanFault(mode)
    output = Engine(job, api, config).run()
    report = job.read_json("extraction-report.json")
    assert report["uncertain_pages"] == [2]
    checklist = output.with_suffix(".kontrola.txt").read_text(encoding="utf8")
    assert "Původní PDF – str. 2" in checklist
    assert ingest.artifacts_valid(job)
    with pdfplumber.open(output) as pdf:
        text = " ".join(p.extract_text() for p in pdf.pages)
        assert "Cesta vedla" in text and "Les se táhl" in text
        if mode == "ocr":
            assert report["original_scans"] == {"2": "bad_pdf"}
            assert sum(len(p.images) for p in pdf.pages) == 1
            assert "Strana 2" in text
            page = next(p.page_number for p in pdf.pages if p.images)
            assert f"České PDF – str. {page}" in checklist
            assert "Celá stránka je bez překladu" in checklist
            with pytest.raises(BookTrError, match="untranslated"):
                load_saved(job)
        else:
            assert report["original_scans"] == {}
            assert "Vlak odjel" in text
    api.complete = lambda *a, **kw: pytest.fail("unexpected paid call")
    assert Engine(job, api, config).run() == output


@pytest.mark.parametrize("local_reader", [False, True])
def test_total_scan_failure_never_publishes_a_book_of_placeholders(job, config, monkeypatch, local_reader):
    monkeypatch.setattr("booktr.engine.document_ai.ENABLED", False)
    monkeypatch.setattr(ingest.ocr_first, "ENABLED", local_reader)
    monkeypatch.setattr(ingest.ocr_first, "recognize", lambda *a: ("", 0))
    monkeypatch.setattr("booktr.engine.windows_ocr.read_lines", lambda path: "")
    scans_pdf(job, config)
    with pytest.raises(BookTrError, match="No body"):
        Engine(job, ScanFault("all"), config).run()
    assert not job.exists("publication.json")
    assert Engine(job, ScanFault("good"), config).run().is_file()
    assert job.read_json("extraction-report.json")["original_scans"] == {}


def test_pair_evidence_binds_both_images_and_rejects_malformed_decisions(fake_engine):
    calls = []

    def answer(model, system, user, images, **kwargs):
        calls.append(images)
        return '{"decision":"rescan"}' if len(calls) == 1 else '{"decision":"rescan","decision":"keep"}'

    fake_engine.api.complete = answer
    for _ in range(2):
        assert scans.same_sheet(fake_engine, [b"left", b"right"], ingest._visual_request)
    assert not scans.same_sheet(fake_engine, [b"left", b"other"], ingest._visual_request)
    assert calls == [[b"left", b"right"], [b"left", b"other"]]


def test_legitimate_unchanged_citation_and_untranslated_prose_get_different_decisions(fake_engine):
    reference = "Doe, The Railway and the Life of the City (Boston, 1991)."
    book = segment.build_book([reference, SECOND, LAST], "Journey", "en")
    job = fake_engine.job
    job.write_json("book.json", book)
    job.write_json("synopses.json", {})
    seen = []

    class Editor(MockApi):
        def translate(self, text):
            return text if text in (reference, SECOND) and not seen else CZECH.get(text, "Cesta")

        def complete(self, model, system, user, **kwargs):
            if system.startswith("[CHECK]"):
                seen.append(json.loads(user))
                return '{"ch01-p001":"keep","ch01-p002":"repair"}'
            return super().complete(model, system, user, **kwargs)

    fake_engine.api = Editor()
    final = pipeline.run(fake_engine)
    assert list(seen[0]) == ["ch01-p001", "ch01-p002"]
    assert final["ch01-p001"] == reference and final["ch01-p002"] == CZECH[SECOND]
    assert validate_publication(book, final, job) == final
    with pytest.raises(ValueError, match="untranslated"):
        validate_publication(book, {**final, "ch01-p002": SECOND}, job)
    changed = segment.build_book([SECOND, SECOND, LAST], "Journey", "en")
    with pytest.raises(ValueError, match="untranslated"):
        validate_publication(changed, {**final, "ch01-p001": SECOND}, job)


def test_invalid_style_guide_is_optional(fake_engine):
    job = fake_engine.job
    book = segment.build_book([FIRST, SECOND, LAST], "Book", "en")
    job.write_json("book.json", book)
    fake_engine.config.chunk_words = 4
    fake_engine.api.complete = lambda *a, **kwargs: "{}"
    stylesheet.run(fake_engine)
    assert job.read_text("stylesheet.md") == stylesheet.DEFAULT_STYLE
    assert job.read_json("synopses.json") == {}

def test_second_opinion_retries_only_the_missing_decision(fake_engine):
    from booktr.engine.quality import _decide
    seen = []

    def partial(model, system, user, **kwargs):
        seen.append(list(json.loads(user)))
        return '{"a":"keep"}' if len(seen) == 1 else 'invalid'

    fake_engine.api.complete = partial
    source = {"a": "Example University", "b": SECOND}
    assert _decide(fake_engine, source, source) == {"a": "keep", "b": "uncertain"}
    assert seen == [["a", "b"], ["b"]]


def test_visual_classification_overrides_caption_pattern(fake_engine):
    raw = json.dumps({"blocks": [{"type": "paragraph", "text": "Figure 1. This is running prose."}]})
    page = ingest._normalize_ocr(raw, {"index": 2}, fake_engine.job.dir)
    assert not segment.is_caption(page["blocks"][0])


@pytest.mark.parametrize("answer,expected", [('{"printed":true}', 1), ('{"printed":false}', 0), ('{}', None)])
def test_disputed_art_is_checked_against_the_image(fake_engine, answer, expected):
    folder = fake_engine.job.dir
    (folder / "assets").mkdir()
    Image.new("RGB", (200, 320), "blue").save(folder / "page.png")
    meta = {"index": 4, "ocr_image": "page.png", "width": 200, "height": 320, "cover": None,
            "scan": {"art": [], "holding_hand": True}}
    def decide(model, system, user, images, **kwargs):
        if system.startswith("[ART]"):
            assert images == [(folder / "page.png").read_bytes()]
            return answer
        return '{"blocks":[{"text":"Read this."}], "figures":[{"bbox":[100,500,700,860]}]}'

    fake_engine.api.complete = decide
    if expected is None:
        with pytest.raises(BookTrError, match="conflicting readings"):
            ingest._read_panel(fake_engine, meta, "", "")
    else:
        page = ingest._read_panel(fake_engine, meta, "", "")
        assert len(page["images"]) == expected
        assert page["text"] == "Read this."

def test_disputed_repair_can_preserve_a_better_reviewed_version(fake_engine):
    venue = "Proceedings of the Institute for Research on Human Language and Society"
    original = "We reported this in " + venue
    earlier = "Výsledky jsme zveřejnili v " + venue
    repaired = "We reported výsledky v " + venue
    job = fake_engine.job
    book = segment.build_book([original], "Report", "en")
    job.write_json("book.json", book)
    job.write_json("synopses.json", {})
    seen = []

    class Editor(MockApi):
        def translate(self, text):
            if text == original:
                return repaired if seen else earlier
            return "Zpráva"

        def complete(self, model, system, user, **kwargs):
            if system.startswith("[CHECK]"):
                seen.append("check")
                return '{"ch01-p001":"repair"}'
            if system.startswith("[COMPARE]"):
                assert json.loads(user)["ch01-p001"] == {
                    "source": original, "earlier": earlier, "proposed": repaired}
                seen.append("compare")
                return '{"ch01-p001":"earlier"}'
            return super().complete(model, system, user, **kwargs)

    fake_engine.api = Editor()
    final = pipeline.run(fake_engine)
    assert final["ch01-p001"] == earlier
    assert validate_publication(book, final, job) == final
    assert seen == ["check", "compare"]
    assert pipeline.run(fake_engine) == final
    assert seen == ["check", "compare"]


def test_verified_publication_when_every_visual_reading_is_unavailable(job, config, monkeypatch):
    scans_pdf(job, config)
    monkeypatch.setattr("booktr.engine.document_ai.ENABLED", False)
    monkeypatch.setattr(ingest.ocr_first, "ENABLED", True)

    def recognize(path, language):
        line = (FIRST, SECOND, LAST)[int(path.stem[1:])]
        return line + " " + line, 93

    class NoVision(ScanFault):
        def complete(self, model, system, user, **kwargs):
            if system.startswith("[OCR]"):
                raise BookTrError("refused")
            return super().complete(model, system, user, **kwargs)

        def translate(self, text):
            for line, translated in CZECH.items():
                if text == line + " " + line:
                    return translated + " " + translated
            return super().translate(text)

    monkeypatch.setattr(ingest.ocr_first, "recognize", recognize)
    out = Engine(job, NoVision("all"), config).run()
    report = job.read_json("extraction-report.json")
    assert report["uncertain_pages"] == [1, 2, 3] and not report["original_scans"]
    assert all(r["method"] == "plain" for r in report["reader_pages"].values())
    with pdfplumber.open(out) as pdf:
        text = " ".join(page.extract_text() for page in pdf.pages)
        assert all(text.count(phrase) == 2 for phrase in ("Cesta vedla", "Vlak odjel", "Les se táhl"))


def test_report_points_to_image_in_shorter_book_even_when_label_is_elsewhere(job):
    from booktr.engine.quality import report

    book = {"cover": {"id": "cover"}, "chapters": [{"id": "ch01", "paragraphs": [
        {"id": "label", "source_page": 365}, {"id": "text", "source_pages": [7, 8]}]}],
        "images": [{"role": "facsimile", "id": "scan", "source_page": 365}]}
    job.write_json("publication.json", {"pages": 291, "image_pages": {"scan": 280},
                                       "entry_pages": {"label": [279], "text": [5, 6]}})
    job.write_json("extraction-report.json", {"uncertain_pages": [8, 365],
                                               "original_scans": {"365": "bad_pdf"}})
    report(job, book, job.dir / "test.pdf")
    scan, text = job.read_json("warnings.json")
    assert scan.startswith("České PDF – str. 280 (dole na stránce 278)")
    assert "Původní PDF – str. 365" in scan and "279" not in scan
    assert text.startswith("České PDF – str. 5–6")
    assert job.read_text("kontrola.txt") == job.read_text("test.kontrola.txt")
