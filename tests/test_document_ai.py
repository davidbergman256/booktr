"""Unaffiliated OCR evidence must survive malformed semantic decisions."""
import json

import pytest
from PIL import Image

from booktr.engine import document_ai as da, line_layout as layout, segment
from booktr.errors import BookTrError


def inventory():
    return [dict(text=t, box=[10, 50+i*90, 460, 92+i*90], confidence=.97)
            for i, t in enumerate(["Collection title", "Opening verse", "The left page ends.",
                                    "The right side starts.", "1 A printed note."])]


def test_recover_only_unassigned_lines_and_preserve_anchor():
    plan = {"groups": [["header", 1, 1], ["verse", 2, 2], ["paragraph", 4, 4],
                       ["note", 5, 5, "1", 4, "starts."]]}
    raw, audit = layout.assemble(inventory(), plan, [])
    assert audit["restored"] == [3] and audit["omitted"] == {1: "header"}
    assert raw["blocks"][0]["type"] == "verse"
    assert raw["blocks"][1]["text"] == "The left page ends."
    assert raw["blocks"][2]["text"].endswith("[[FN:n5]]")
    assert raw["footnotes"][0]["text"] == "A printed note."


def test_invalid_anchor_preserves_note_as_prose():
    plan = {"groups": [["paragraph", 1, 4], ["note", 5, 5, "1", 91, "unknown"]]}
    raw, audit = layout.assemble(inventory(), plan, [])
    assert audit["detached_notes"] == [5] and raw["blocks"][-1]["text"] == "1 A printed note."
    assert not raw["footnotes"]


def test_every_line_once_under_overlap_noise_or_shortening():
    lines = inventory()
    plan = {"groups": [["paragraph", 1, 2], ["verse", 2, 3], ["noise", 4, 4],
                       ["unknown", 5, 6], ["section", -4, 6], None],
            "fixes": {"2": "X"}}
    raw, audit = layout.assemble(lines, plan, [])
    assert audit["rejected_fixes"] == [2]
    joined = " ".join(b["text"] for b in raw["blocks"])
    assert all(joined.count(line["text"]) == 1 for line in lines)


def test_reordering_keeps_boxes_and_provenance(fake_engine, monkeypatch):
    lines = inventory()
    plan = {"groups": [["header", 1, 1], ["verse", 2, 2], ["paragraph", 4, 4],
                       ["paragraph", 3, 3], ["note", 5, 5, "1", 4, "starts."]]}
    monkeypatch.setattr(fake_engine.api, "complete", lambda *a, **k: json.dumps(plan))
    page = layout.reconstruct(fake_engine, dict(index=2, width=500, height=800, images=[], cover=None,
                              ocr_image="img.png"), dict(lines=lines, source="google"), "test", b"image")
    book = segment.build_book([page], "Sample")
    assert book["footnotes"][0]["source_lines"] == [[2,5,5]]
    entries = book["chapters"][0]["paragraphs"]
    assert entries[1]["source_lines"] == [[2,4,4]]
    assert entries[1]["bbox"][0] == 5
    assert entries[2]["text"] == lines[2]["text"]


def test_evidence_keeps_unboxed_text():
    doc = dict(text="Left\nRight\nEnd", pages=[dict(lines=[dict(layout=dict(
        textAnchor=dict(textSegments=[dict(startIndex=5,endIndex=10)]),
        boundingPoly=dict(normalizedVertices=[{},dict(x=.9,y=.8)])))])])
    rows = da.google_lines(doc)
    assert [r["text"] for r in rows] == ["Left","Right","End"]
    assert rows[1]["box"] == [0,0,900,800]


@pytest.mark.parametrize("reason", ["refused", "request", "quota"])
def test_failed_planning_keeps_inventory_unless_systemic(fake_engine, monkeypatch, reason):
    def fail(*args, **kwargs):
        raise BookTrError(reason)
    monkeypatch.setattr(fake_engine.api, "complete", fail)
    meta = dict(index=1,width=500,height=800,images=[],cover=None,ocr_image="image.png")
    def read():
        return layout.reconstruct(fake_engine,meta,dict(lines=inventory(),source="google"),"test",b"png")
    if reason == "quota":
        with pytest.raises(BookTrError, match="quota"):
            read()
    else:
        page = read()
        assert page["reader"]["restored"] == 5 and page["warnings"]


def test_google_failure_keeps_local_word_evidence(fake_engine,monkeypatch):
    def fail(*a):
        raise RuntimeError("sensitive provider message")
    monkeypatch.setattr(da, "recognize", fail)
    monkeypatch.setattr(da, "local_lines", lambda *a: inventory())
    path = fake_engine.job.dir / "p.png"
    Image.new("RGB",(20,20)).save(path)
    key, result = da.inventory(fake_engine,path,"eng","")
    assert result["source"] == "tesseract" and result["failure"] == "RuntimeError"
    assert fake_engine.job.load_chunk("evidence",key)["lines"] == inventory()


def test_disputed_edits_need_independent_confirmation(fake_engine,monkeypatch):
    lines = inventory()
    lines[1].update(confidence=.51)
    plan = {"groups":[["paragraph",1,5]],"fixes":{"2":"Opening"}}
    _, audit = layout.assemble(lines,plan,[])
    for reply,expected in [("Other",{}),("Opening",{2:"Opening"})]:
        monkeypatch.setattr(fake_engine.api, "complete", lambda *a,**k:json.dumps({"lines":{"2":reply}}))
        assert layout.verify_disputes(fake_engine,reply.encode(),lines,plan,audit) == expected
