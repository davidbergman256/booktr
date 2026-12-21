"""Regression cases for separate OCR lines and unsupported translation edits."""
import json

import pytest

from booktr.engine import line_layout as layout
from booktr.engine import review, translate
from booktr.engine.validation import validate_text_map


def rows(*strings):
    return [dict(text=t, box=None, confidence=.98) for t in strings]


def test_reflow_keeps_both_halves_or_neither():
    lines = rows("The bright sun shone over the quiet\nblue sea", ".")
    plan = {"groups": [["paragraph", 1, 2]], "fixes": {"1": "The bright sun shone over the quiet"}}
    raw, audit = layout.assemble(lines, plan, [])
    assert "blue sea" in raw["blocks"][0]["text"] and audit["rejected_fixes"] == [1]
    plan["fixes"]["2"] = "blue sea."
    raw, audit = layout.assemble(lines, plan, [])
    assert raw["blocks"][0]["text"] == "The bright sun shone over the quiet blue sea."
    assert not audit["rejected_fixes"]


def test_separated_note_numbers_do_not_consume_the_anchor():
    lines = rows("One.7 Two.8", "7", "8", "First reference.", "Second reference.")
    groups = [["paragraph", 1, 1], ["note", 2, 2, "7", 1, "One.7"],
              ["note", 3, 3, "8", 1, "Two.8"], ["note", 4, 4, "7", 1, "One.7"],
              ["note", 5, 5, "8", 1, "Two.8"]]
    raw, audit = layout.assemble(lines, dict(groups=groups), [])
    assert raw["blocks"][0]["text"] == "One.[[FN:n4]] Two.[[FN:n5]]"
    assert [n["text"] for n in raw["footnotes"]] == ["First reference.", "Second reference."]
    assert audit["omitted"] == {2: "reference", 3: "reference"}
    assert audit["notes"] == [[4, 4], [5, 5]]


def test_unlabelled_definition_after_detached_number():
    lines = rows("Book.5", "5", "Author, p. 23.")
    groups = [["paragraph", 1, 1], ["note", 2, 2, "5", 1, "Book.5"], ["note", 3, 3, "", 0, ""]]
    raw, _ = layout.assemble(lines, dict(groups=groups), [])
    assert raw["footnotes"][0]["text"] == "Author, p. 23."
    assert raw["blocks"][0]["text"] == "Book.[[FN:n3]]"


def test_unresolved_number_preserved_without_fake_link():
    raw, audit = layout.assemble(rows("See this.1", "1"), {
        "groups": [["paragraph", 1, 1], ["note", 2, 2, "1", 1, "this.1"]]}, [])
    assert not raw["footnotes"] and audit["detached_notes"] == [2]
    assert [b["text"] for b in raw["blocks"]] == ["See this.1", "1"]


@pytest.mark.parametrize("source, bad", [
    ("د..", "Autor se domnívá, že toto tvrzení má dvě zásadní omezení."),
    ("A short paragraph.", "Krátký odstavec. 東京語 العربية"),
    ("One word", "Jedno slovo } } }"),
])
def test_bad_renderings_cannot_be_approved(source, bad):
    with pytest.raises(ValueError):
        validate_text_map({"entry": source}, {"entry": bad})


def test_valid_foreign_quotation_kept():
    validate_text_map({"p": "The title was 日本語の本."}, {"p": "Název byl 日本語の本."})


def test_retry_only_corrupt_entry(fake_engine, monkeypatch):
    replies = iter([{"a": "Správně.", "b": "Poškozené }}}}"}, {"b": "V pořádku."}])
    monkeypatch.setattr(fake_engine.api, "complete", lambda *a, **k: json.dumps(next(replies)))
    chunk = dict(key="test", chapter="c", paragraphs=[dict(id="a", text="Right."), dict(id="b", text="Fine.")])
    result = translate.translate_chunk(fake_engine, "translate", chunk, {}, {"source_lang": "en", "chapters": []})
    assert result == {"a": "Správně.", "b": "V pořádku."}


def test_review_cannot_turn_fragment_into_paragraph(fake_engine, monkeypatch):
    reply = json.dumps({"a": "Zde by se měla objevit naprosto nová myšlenka."})
    monkeypatch.setattr(fake_engine.api, "complete", lambda *a, **k: reply)
    chunk = dict(key="test", chapter="c", paragraphs=[dict(id="a", text="د..")])
    failed = set()
    assert review.review_chunk(fake_engine, "review", chunk, {"a": "…"}, failed=failed) == {}
    assert failed == {"a"}

