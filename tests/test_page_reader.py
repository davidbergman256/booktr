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


def test_translated_title_can_keep_a_conference_name():
    from booktr.engine.validation import suspect_entries

    venue = "In Proceedings of the Annual Meeting of the Association for Computational Linguistics."
    assert not suspect_entries({"a": "Discovery of new relations. " + venue},
                               {"a": "Objevování nových vztahů. " + venue}, "en")
    assert suspect_entries({"a": "We had to leave the train at the next station."},
                           {"a": "Odjeli. We had to leave the train at the next station."}, "en") == ["a"]


def test_publisher_contacts_are_not_prose_but_surrounding_sentences_are():
    from booktr.engine.validation import suspect_entries

    address = "© Editori del centro\nVia Roma 8\ntel. 123\ninfo@editore.it\nwww.editore.it"
    text = {"a": address, "b": address + "\nPer ulteriori informazioni consultare il sito della nostra casa editrice."}
    assert suspect_entries(text, text, "it") == ["b"]


def test_blank_check_requires_explicit_independent_confirmation():
    from booktr.engine.scans import confirm_blank

    def check(response):
        def request(engine, system, prompt, png, parse):
            assert "JSON" in system
            return parse(response)
        return confirm_blank(None, b"", request)

    assert check('{"blank":true}')
    assert not any(check(r) for r in ('{}', '{"blank":false}', '{"blank":1}', 'invalid'))
