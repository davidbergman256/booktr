"""Checks on structured page data without generating a PDF or calling OpenAI."""
import pytest

from booktr.engine import ingest, segment
from booktr.errors import BookTrError


def test_empty_scan_cannot_publish_just_the_filename(fake_engine):
    fake_engine.job.write_json("pages.json", [{"index": 1, "text": "", "images": []}])
    with pytest.raises(BookTrError, match="No body"):
        segment.run(fake_engine)
    assert not fake_engine.api.calls


def test_recall_counts_repeated_words_and_excludes_figure_labels():
    body = "para\x02graph " * 40
    record = {"text": "paragraph " * 30, "footnotes": [{"text": "paragraph " * 8}]}
    assert ingest.word_recall(body + "map", record, "map") == .95
    assert ingest.word_recall("", record) is None


def test_caption_does_not_interrupt_sentence_or_detach_from_figure():
    assert not segment.is_caption({"text": "Figure 1.7 is a depiction of this process."})
    assert segment.is_caption({"text": "Figure 1.7: Summary"})
    pages = [{"index": 1, "text": "The location of the village near several"},
             {"index": 2, "blocks": [
                 {"type": "paragraph", "text": "Fig. 1. Bridge", "bbox": [20, 200, 190, 210]},
                 {"type": "paragraph", "text": "springs was significant.", "bbox": [20, 230, 190, 250]}],
              "images": [{"id": "art", "source_page": 2, "bbox": [20, 40, 190, 190]}]}]
    book = segment.build_book(pages, "An article")
    sentence, caption = book["chapters"][0]["paragraphs"]
    assert sentence["text"].endswith("several springs was significant.")
    assert sentence["source_pages"] == [1, 2]
    assert book["images"][0]["caption_id"] == caption["id"]


def test_scanner_hand_cannot_become_a_figure_or_cover(tmp_path):
    meta = {"index": 1, "cover": None, "ocr_image": "unused.png",
            "scan": {"art": [], "holding_hand": True}}
    page = ingest._normalize_ocr(
        '{"blocks":[{"text":"Opening words"}],"figures":[{"bbox":[560,0,999,999]}],'
        '"decorative_cover":true}', meta, tmp_path)
    assert page["text"] == "Opening words" and not page["images"] and not page["cover"]


def test_table_is_text_and_figure_stays_with_its_own_caption():
    page = {"index": 1, "blocks": [
        {"type": "paragraph", "style": "title", "text": "Birds of the coast"},
        {"type": "paragraph", "text": "Gulls nest nearby."},
        {"type": "paragraph", "style": "caption", "text": "Table 1: Populations"},
        {"type": "paragraph", "style": "caption", "text": "Figure 1: Gull"}],
        "images": [{"id": "art", "source_page": 1, "bbox": [20, 40, 190, 190]}]}
    book = segment.build_book([page], "uploaded-file")
    assert book["title"] == "Birds of the coast" and book["layout"] == "article"
    assert book["images"][0]["caption_id"] == "ch01-p003"
    assert segment.has_body(book)


def test_conference_name_is_routed_to_editor_like_other_long_copies():
    from booktr.engine.validation import suspect_entries

    venue = "In Proceedings of the Annual Meeting of the Association for Computational Linguistics."
    assert suspect_entries({"a": "Discovery of new relations. " + venue},
                               {"a": "Objevování nových vztahů. " + venue}, "en") == ["a"]
    assert suspect_entries({"a": "We had to leave the train at the next station."},
                           {"a": "Odjeli. We had to leave the train at the next station."}, "en") == ["a"]


def test_publisher_contacts_cannot_hide_untranslated_sentences():
    from booktr.engine.validation import suspect_entries

    address = "© Editori del centro\nVia Roma 8\ntel. 123\ninfo@editore.it\nwww.editore.it"
    text = {"a": address, "b": address + "\nPer ulteriori informazioni consultare il sito della nostra casa editrice."}
    assert suspect_entries(text, text, "it") == ["a", "b"]


def test_blank_check_requires_explicit_independent_confirmation():
    from booktr.engine.scans import confirm_blank

    def check(response):
        def request(engine, system, prompt, png, parse):
            assert "JSON" in system
            return parse(response)
        return confirm_blank(None, b"", request)

    assert check('{"blank":true}')
    assert not any(check(r) for r in ('{}', '{"blank":false}', '{"blank":1}', 'invalid'))


def test_consecutive_rescans_ignore_small_ocr_differences_but_keep_source_evidence():
    from booktr.engine.ingest import _omit_repeated_runs
    from booktr.engine.segment import build_book

    def scan(index, text):
        return dict(index=index, visual=True, raster=True, text=text,
                    blocks=[{"type": "paragraph", "text": text}], images=[], footnotes=[])

    prose = " ".join(f"word{i}" for i in range(150))
    a = f"An early example of transcription {prose} comes to an end."
    b = f"Another chapter begins {prose} and leads to"
    pages = [scan(1, a), scan(2, b), scan(3, a.replace("transcription", "transcrlption")),
             scan(4, b), scan(5, "a new beginning.")]
    def confirmed(pages):
        return _omit_repeated_runs(pages, lambda a, b: b == a + 2)

    uncertain = _omit_repeated_runs(pages, lambda a, b: a == 0)
    assert [p["text"] for p in uncertain] == [p["text"] for p in pages]
    assert uncertain[2]["possible_repeat"]
    result = confirmed(pages)
    assert [p.get("duplicate_of") for p in result] == [None, None, 1, 2, None]
    assert pages[2]["text"] and not result[2]["text"]
    joined = build_book(result, "Test")["chapters"][0]["paragraphs"][-1]
    assert joined["source_pages"] == [2, 5]
    assert joined["text"].endswith("leads to a new beginning.")
    for replacement in [scan(4, b.replace("word100", "word101")),
                        dict(pages[3], images=[{"path": "art.png"}]),
                        dict(pages[3], footnotes=[{"text": "additional note"}]),
                        dict(pages[3], raster=False), scan(4, "A short heading.")]:
        control = pages[:3] + [replacement] + pages[4:]
        assert confirmed(control) == control
    assert confirmed(pages[:3]) == pages[:3]
    damaged = [scan(1, a.replace("transcription", "trans[illegible]")), *pages[1:]]
    clearer = confirmed(damaged)
    assert [p.get("duplicate_of") for p in clearer] == [3, 4, None, None, None]
    assert clearer[2] == pages[2]


def test_cover_must_be_first_printed_page_after_empty_frames(tmp_path):
    import json
    from PIL import Image
    from booktr.engine.segment import build_book
    (tmp_path / "assets").mkdir()
    Image.new("RGB", (240, 300), "blue").save(tmp_path / "page.png")
    meta = {"index": 2, "ocr_image": "page.png", "width": 240, "height": 300, "cover": None,
            "scan": {"art": ["printed landscape"], "holding_hand": False}}
    data = {"decorative_cover": True, "blocks": [{"text": "The House", "type": "title"},
                                                {"text": "J. Smith", "type": "byline"}]}
    page = ingest._normalize_ocr(json.dumps(data), meta, tmp_path)
    items = [("a", None), ("b", (meta, ""))]
    ingest._front_cover_after_blanks([{"blocks": [{"text": "Body"}]}, page], items, tmp_path)
    assert not page["cover"] and page["text"]
    pages = [{"index": 1, "blocks": []}, page]
    ingest._front_cover_after_blanks(pages, items, tmp_path)
    book = build_book(pages, "scan", "en")
    assert book["cover"]["source_page"] == 2 and book["title"] == "The House"
    assert (tmp_path / book["cover"]["path"]).read_bytes() == (tmp_path / "page.png").read_bytes()


def test_only_independently_confirmed_blank_loses_marginal_clip(fake_engine, monkeypatch):
    from PIL import Image
    import json
    directory = fake_engine.job.dir
    (directory / "assets").mkdir()
    Image.new("RGB", (400, 600), "white").save(directory / "page.png")
    meta = {"index": 4, "ocr_image": "page.png", "width": 400, "height": 600, "cover": None,
            "scan": {"art": ["small object"], "holding_hand": False}}
    raw = json.dumps({"blocks": [], "figures": [{"bbox": [20, 430, 180, 540]}]})
    def request(engine, system, prompt, png, parse, **kwargs):
        return parse(raw)
    monkeypatch.setattr(ingest, "_visual_request", request)
    monkeypatch.setattr(ingest.scans, "confirm_blank", lambda *args: False)
    assert len(ingest._read_panel(fake_engine, meta, "", "")["images"]) == 1
    monkeypatch.setattr(ingest.scans, "confirm_blank", lambda *args: True)
    page = ingest._read_panel(fake_engine, meta, "", "")
    assert not page["images"] and page["blank_confirmed"]
