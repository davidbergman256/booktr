"""Cross-page and source-evidence invariants for the V5.1 reader."""

from collections import Counter


import pytest

from booktr.engine import contents, evidence_review as ev, line_layout, segment, structure, typeset
from booktr.engine.validation import source_entries
from booktr.errors import BookTrError


def test_partial_word_regions_cannot_delete_text():
    words = {i: (1, str(i), [400, 100, 550, 200]) for i in range(1, 5)}
    blocks = {1: dict(text="1 2 3 4", source_words=[[2, 1, 4]])}

    def split(a, b):
        return ev.partition(
            blocks, words, {"blocks": [1], "parts": [["caption", a], ["paragraph", b]]}, 2
        )

    assert not split([[1, 2]], [[4, 4]])
    assert not split([[1, 3]], [[3, 4]])
    assert not split([[1, 1]], [[2, 40000]])
    _, parts, _ = split([[1, 1], [3, 3]], [[2, 2], [4, 4]])
    assert [b["text"] for b in parts] == ["1 3", "2 4"]
    assert not ev.edge([1, 2], words)


def test_separate_word_geometry():
    def token(a, b, x):
        return dict(
            layout=dict(
                textAnchor=dict(textSegments=[dict(startIndex=a, endIndex=b)]),
                boundingPoly=dict(normalizedVertices=[dict(x=x, y=0.1), dict(x=x + 0.01, y=0.11)]),
            )
        )

    doc = dict(text="left body", pages=[dict(tokens=[token(0, 4, 0.02), token(5, 9, 0.5)])])
    words = ev.word_map(dict(document=doc, lines=[dict(text=doc["text"], offsets=[[0, 9]], box=None)]))
    assert ev.edge([1], words)
    assert not ev.edge([2], words)
    assert not ev.edge([1, 2], words)


def test_continuation_across_boundary_keeps_provenance():
    pages = [
        dict(
            index=1,
            source_audit={"verified": True},
            footnotes=[dict(id="note", text="first ex-", source_page=1, source_lines=[[1, 4, 5]])],
            blocks=[dict(text="test[[FN:note]]", type="paragraph")],
            warnings=[],
        ),
        dict(
            index=2,
            source_audit={"verified": True},
            footnotes=[],
            reader=dict(detached=1),
            warnings=[],
            blocks=[
                dict(
                    type="paragraph",
                    text="ample",
                    continuation_candidate=True,
                    detached_note=True,
                    source_lines=[[2, 4, 4]],
                )
            ],
        ),
    ]
    structure._connect(pages)
    note = segment.build_book(pages, "Book")["footnotes"][0]
    assert note["text"] == "first example"
    assert note["source_lines"] == [[1, 4, 5], [2, 4, 4]]
    assert pages[1]["reader"]["detached"] == 0


def test_split_marker_and_quotes():
    assert line_layout._anchor('the world".75', "world”.75") == 'world".75'
    assert line_layout._anchor("same and same", "same") is None
    lines = [dict(text=s, box=None) for s in ("73", "illness, seen here", "73 First note.")]
    plan = line_layout.repair_references(
        lines, dict(groups=[["paragraph", 2, 2], ["note", 3, 3, "73", 1, "illness,73"]])
    )
    raw, audit = line_layout.assemble(lines, plan, [])
    assert audit["omitted"] == {1: "reference"}
    assert raw["blocks"][0]["text"] == "illness,[[FN:n3]] seen here"


def test_reflowed_contents_and_chapters(fake_engine, monkeypatch):
    def page(i, labels):
        return dict(
            index=i,
            source_audit={"verified": True},
            blocks=[
                dict(text=s, type="paragraph", style="section" if i > 1 or s == "Contents" else "table")
                for s in labels
            ],
        )

    pages = [
        page(1, ["Contents", "First opening", "27", "Next opening", "91"]),
        page(2, ["First opening"]),
        page(3, ["Next opening"]),
    ]
    structure._toc(pages[0])
    monkeypatch.setattr(ev, "ask", lambda *a: dict(chapters=["2.1", "3.1"]))
    structure.bind(fake_engine, pages)
    book = segment.build_book(pages, "Book")
    assert len(book["chapters"]) == 3
    final = source_entries(book)
    _, rows = contents.contents_rows(book, final)
    assert list(rows.values()) == [("First opening", "ch02-h000"), ("Next opening", "ch03-h000")]
    final = dict(
        zip(
            final,
            ["Kniha", "Obsah", "První část 27", "Další část 91", "První část", "Další část"],
            strict=True,
        )
    )
    for name, obj in [("book.json", book), ("final.json", final)]:
        fake_engine.job.write_json(name, obj)
    fake_engine.config.output_dir = str(fake_engine.job.dir / "exports")
    assert typeset.run(fake_engine).is_file()
    assert not fake_engine.job.read_json("publication.json").get("simple")


@pytest.mark.parametrize("reason", ["request", "refused", "truncated", "bad_pdf", "quota"])
def test_secondary_check_failure(fake_engine, monkeypatch, reason):
    def fail(*a, **kw):
        raise BookTrError(reason)

    monkeypatch.setattr(fake_engine.api, "complete", fail)
    if reason == "quota":
        with pytest.raises(BookTrError):
            ev.ask(fake_engine, "[AUDIT]", {})
    else:
        assert ev.ask(fake_engine, "[AUDIT]", {}) is None


def test_restore_heading_and_exclude_gutter_only(fake_engine, monkeypatch):
    job = fake_engine.job
    p = dict(
        index=4,
        reader=dict(layout="p4", evidence="key", rejected=0),
        blocks=[
            dict(text="xz", source_lines=[[4, 2, 2]], type="paragraph"),
            dict(text="body " * 25, source_lines=[[4, 3, 3]], type="paragraph"),
        ],
        footnotes=[],
        warnings=[],
    )
    job.save_chunk(
        "layout", "p4", dict(audit=dict(omitted={1: "header"}, rejected_fixes=[], restored=[]))
    )
    job.save_chunk(
        "evidence",
        "key",
        dict(
            lines=[
                dict(text="My section", box=[100, 5, 500, 40]),
                dict(text="xz", box=[970, 50, 999, 80]),
                dict(text="body " * 25, box=[300, 110, 700, 140]),
            ]
        ),
    )
    monkeypatch.setattr(ev, "ask", lambda *a: dict(outside=[1, 2], restore=[1]))
    image = job.dir / "scan"
    image.write_bytes(b"fixture")
    ev.inspect_page(fake_engine, p, image, {}, Counter())
    ev.verify_words(p)
    assert p["blocks"][0]["text"] == "My section"
    assert p["source_audit"]["excluded"] == [3]
    assert p["blocks"][1]["text"].startswith("body")
