"""Offline checks for trial safeguards. No PDF generation or provider responses."""
import runpy
from pathlib import Path

import pytest

from booktr.config import Config
from booktr.errors import BookTrError

trial = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "vision_trial.py"))


def test_empty_scan_cannot_publish_just_the_filename():
    with pytest.raises(ValueError, match="No body"):
        trial["manuscript"]([{"index": 1, "text": "", "images": []}], "File name")


def test_offline_miss_cannot_call_the_provider(tmp_path):
    api = trial["TrialApi"](Config(), False, tmp_path / "receipt.jsonl")
    with pytest.raises(BookTrError, match="Cache miss"):
        api.complete("gpt-6-luna", "[OCR]", "read page")
    assert not api.receipt.exists()


def test_recall_counts_repeated_words_and_excludes_figure_labels():
    body = "para\x02graph " * 40
    record = {"text": "paragraph " * 30, "footnotes": [{"text": "paragraph " * 8}]}
    assert trial["word_recall"](body + "map", record, "map") == .95
    assert trial["word_recall"]("", record) is None


def test_caption_does_not_interrupt_sentence_or_detach_from_figure():
    pages = [{"index": 1, "text": "The location of the village near several"},
             {"index": 2, "blocks": [
                 {"type": "paragraph", "text": "Fig. 1. Bridge", "bbox": [20, 200, 190, 210]},
                 {"type": "paragraph", "text": "springs was significant.", "bbox": [20, 230, 190, 250]}],
              "images": [{"id": "art", "source_page": 2, "bbox": [20, 40, 190, 190]}]}]
    book = trial["manuscript"](pages, "An article")
    sentence, caption = book["chapters"][0]["paragraphs"]
    assert sentence["text"].endswith("several springs was significant.")
    assert sentence["source_pages"] == [1, 2]
    assert book["images"][0]["caption_id"] == caption["id"]
