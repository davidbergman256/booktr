"""Regression cases for source facsimiles, translated figures and note links."""
import json

import pdfplumber
import pytest
import typst
from PIL import Image

from booktr.engine import Engine, ingest, publication, segment, typeset
from booktr.engine.document import note_tokens
from booktr.engine.validation import source_entries
from booktr.errors import BookTrError
from mock_api import MockApi


def make_pdf(job, body):
    source = job.dir / "source.typ"
    source.write_text('#set page(paper: "a5", margin: 18mm)\n#set text(size: 12pt)\n' + body,
                      encoding="utf-8")
    job.source_pdf.write_bytes(typst.compile(str(source)))


def _scanned_story(job, config, reshape=None):
    api = MockApi()
    api.ocr_text = json.dumps({
        "blocks": [{"type": "paragraph", "text": "We met by the river.", "bbox": [60, 50, 940, 150]}],
        "figures": [{"bbox": [100, 200, 900, 530]}],
    })
    api.translate = lambda t: "Potkali jsme se u řeky." if "river" in t else t
    Image.new("RGB", (320, 460), "#b0bece").save(job.source_pdf, format="PDF")
    if reshape:
        reshape(job.source_pdf)
    config.output_dir = str(job.dir)
    Engine(job, api, config).run()
    assert api.calls == ["OCR", "LANG", "TRANSLATE", "REVIEW"]
    return api


def test_asset_repair_replays_only_matching_valid_ocr_responses(job, config):
    api = _scanned_story(job, config)
    figure = next((job.dir / "assets").glob("figure-*.png"))
    original = figure.read_bytes()
    figure.unlink()
    Engine(job, api, config).run()
    assert figure.read_bytes() == original
    assert len(api.calls) == 4
    # Even an intact, same-size image from another book must be replaced.
    with Image.open(figure) as img:
        size = img.size
    Image.new("RGB", size, "#f47734").save(figure)
    assert not ingest.artifacts_valid(job)
    Engine(job, api, config).run()
    assert figure.read_bytes() == original
    assert len(api.calls) == 4
    # Damaged saved output cannot silently replace the printed text.
    saved = next((job.dir / "chunks").glob("visual-*.json"))
    record = json.loads(saved.read_text())
    record["response"] = "Wrong manuscript"
    saved.write_text(json.dumps(record))
    figure.unlink()
    Engine(job, api, config).run()
    assert api.calls[4:] == ["OCR"]
    assert figure.read_bytes() == original
    # Changing the raster requires fresh OCR even at the same page index.
    Image.new("RGB", (320, 460), "#ff8800").save(job.source_pdf, format="PDF")
    Engine(job, api, config).run()
    assert api.calls[5:] == ["OCR"]
    assert figure.read_bytes() != original


@pytest.mark.parametrize("old", [9, 10])  # the extractions v0.3.0 can leave on disk
@pytest.mark.parametrize("changed", [False, True])
def test_migration_of_scans_requires_original_raster(job, config, monkeypatch, old, changed):
    with monkeypatch.context() as m:
        m.setattr(ingest, "EXTRACTION_VERSION", old)
        api = _scanned_story(job, config)
    for stage in ("visual", "language"):
        for checkpoint in (job.dir / "chunks").glob(stage + "-*.json"):
            checkpoint.unlink()  # these weren't in old jobs
    if changed:
        (job.dir / "assets" / "cover.png").write_bytes(b"changed raster")
    Engine(job, api, config).run()
    if changed:
        assert api.calls[4:] == ["OCR", "LANG"]
    else:
        assert len(api.calls) == 4


def _rotated(path):
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(path.read_bytes()) as pdf:
        pdf[0].set_rotation(90)
        pdf.save(path)


def _shifted_xref(path):
    data = path.read_bytes()
    header = data.index(b"\n") + 1
    path.write_bytes(data[:header] + b"%" + b"x" * 40 + b"\n" + data[header:])


@pytest.mark.parametrize("reshape", [_rotated, _shifted_xref])
def test_migration_of_scans_refuses_what_extraction_reads_anew(job, config, monkeypatch, reshape):
    # Pictures are now bounded in the displayed frame and damaged files are
    # read from a rebuilt copy: an old scan's OCR may not match either.
    with monkeypatch.context() as m:
        m.setattr(ingest, "EXTRACTION_VERSION", 10)
        api = _scanned_story(job, config, reshape)
    for checkpoint in (job.dir / "chunks").glob("visual-*.json"):
        checkpoint.unlink()
    Engine(job, api, config).run()
    assert api.calls[4:5] == ["OCR"]


@pytest.mark.parametrize("scanned", [False, True])
def test_opening_chapter_never_returned_as_a_source_screenshot(job, config, scanned):
    if scanned:
        Image.new("RGB", (400, 600), "#eeeeee").save(job.source_pdf, format="PDF")
    else:
        make_pdf(job, "= Chapter I\n\nThe first chapter of the book begins with text and has no illustrated cover.")

    class Translator(MockApi):
        ocr_text = json.dumps({"blocks": [{"text": "Chapter I", "type": "heading"},
                                          {"text": "The first chapter begins here."}], "figures": []})

        def complete(self, model, system, user, **kwargs):
            if system.startswith("[TRANSLATE]"):
                return json.dumps({"book-title": "Příběh", "ch01-h000": "První kapitola",
                                   "ch01-p001": "Tady začíná příběh."})
            return super().complete(model, system, user, **kwargs)

    config.output_dir = str(job.dir)
    api = Translator()
    output = Engine(job, api, config).run()
    assert job.read_json("book.json")["cover"] is None
    assert api.call_count("OCR") == int(scanned)
    with pdfplumber.open(output) as pdf:
        assert len(pdf.pages) == 2
        assert not any(p.images for p in pdf.pages)
        assert "Příběh" in pdf.pages[0].extract_text()
        assert "První kapitola" in pdf.pages[1].extract_text()


def test_first_page_picture_kept_once_with_translated_caption(fake_engine):
    job = fake_engine.job
    Image.new("RGB", (300, 200), "#327e55").save(job.dir / "river.png")
    make_pdf(job, '''= Chapter I
#align(center)[#image("river.png", width: 65%)]

#align(center)[#text(size: 10pt)[Figure 1. The river]]

An English paragraph with enough original text to check the native extraction.
''')
    book = segment.build_book(ingest.run(fake_engine), "River", "en")
    assert book["cover"] is None
    asset, = book["images"]
    assert asset["after_heading"] == "ch01-h000"
    assert asset["caption_id"] == "ch01-p001"
    job.write_json("book.json", book)
    job.write_json("final.json", {"book-title": "Řeka", "ch01-h000": "První kapitola",
                                  "ch01-p001": "Obrázek 1. Řeka", "ch01-p002": "Český odstavec."})
    fake_engine.config.output_dir = str(job.dir)
    with pdfplumber.open(typeset.run(fake_engine)) as pdf:
        assert sum(len(p.images) for p in pdf.pages) == 1
        page = next(p for p in pdf.pages if p.images)
        text = page.extract_text()
        assert text.count("Obrázek 1. Řeka") == 1
        assert "The river" not in text
        assert page.search("První kapitola")[0]["bottom"] < page.images[0]["top"]
        assert page.images[0]["bottom"] < page.search("Obrázek 1")[0]["top"]
        assert page.images[0]["width"] / page.images[0]["height"] == pytest.approx(1.5, rel=.01)
    final = job.read_json("final.json")
    with pytest.raises(BookTrError, match="Missing illustration caption"):
        publication.audit(job.dir / "book.pdf", book, {**final, asset["caption_id"]: "Jiný popisek"})
    # A same-sized but unrelated illustration must fail even if the count,
    # aspect ratio and caption are correct.
    Image.new("RGB", (300, 200), "#eebb21").save(job.dir / asset["path"])
    with pytest.raises(BookTrError, match="Unexpected illustration"):
        publication.audit(job.dir / "book.pdf", book, final)


def test_image_order_follows_printed_coordinates_around_headings():
    def box(y):
        return [12, y, 150, y + 20]

    book = segment.build_book([{"index": 1, "blocks": [
        {"type": "heading", "text": "Chapter I", "bbox": box(50)},
        {"type": "paragraph", "text": "Opening paragraph.", "bbox": box(200)},
        {"type": "heading", "text": "Chapter II", "bbox": box(350)},
        {"type": "paragraph", "text": "Second paragraph.", "bbox": box(500)},
    ], "images": [{"source_page": 1, "id": str(y), "bbox": box(y)} for y in [405, 140, 10, 280, 95]]}], "T")
    images = book["images"]
    assert [x["id"] for x in images] == ["10", "95", "140", "280", "405"]
    assert images[0]["before_heading"] == "ch01-h000"
    assert images[1]["after_heading"] == images[2]["after_heading"] == "ch01-h000"
    assert images[3]["after_paragraph"] == "ch01-p001"
    assert images[4]["after_heading"] == "ch02-h000"


def test_adjacent_distinct_and_repeated_footnotes_have_working_links(fake_engine):
    job = fake_engine.job
    make_pdf(job, """The main paragraph has adjacent notes#footnote[First original note.]<first>#footnote[Second original note.].
It refers again to the same note#footnote(<first>).""")
    book = segment.build_book(ingest.run(fake_engine), "Notes", "en")
    first, second = book["footnotes"]
    key = "ch01-p001"
    assert note_tokens(source_entries(book)[key]) == [first["id"], second["id"], first["id"]]
    final = {"book-title": "Poznámky", first["id"]: "První poznámka.", second["id"]: "Druhá poznámka.",
             key: f'Odkazy[[FN:{first["id"]}]][[FN:{second["id"]}]]. Další odkaz[[FN:{first["id"]}]].'}
    job.write_json("book.json", book)
    job.write_json("final.json", final)
    fake_engine.config.output_dir = str(job.dir)
    with pdfplumber.open(typeset.run(fake_engine)) as pdf:
        page = pdf.pages[-1]
        text = page.extract_text()
        assert text.count("První poznámka.") == text.count("Druhá poznámka.") == 1
        links = ingest._note_annotations(pdf)[len(pdf.pages) - 1]
        targets = [a["note_id"] for a in links if "note_id" in a]
        assert len(targets) == 3
        assert targets[0] == targets[2] != targets[1]
    swapped = {**final, first["id"]: final[second["id"]], second["id"]: final[first["id"]]}
    with pytest.raises(BookTrError, match="Rendered PDF text"):
        publication.audit(job.dir / "book.pdf", book, swapped)


def test_continued_note_and_prose_stay_in_reading_order(fake_engine):
    job = fake_engine.job
    book = segment.build_book(["Chapter I\n\nA visitor arrived early in the morning."], "Letter", "en")
    book["footnotes"] = [{"id": "old", "label": "7", "text": "From an old letter."}]
    book["chapters"][0]["paragraphs"][0]["text"] += "[[FN:old]]"
    final = {"book-title": "Dopis", "ch01-h000": "První kapitola",
             "ch01-p001": "Host dorazil časně ráno.[[FN:old]] " + "Byla ještě tma. " * 100,
             "old": "Z dopisu z roku 1814. " * 180}
    job.write_json("book.json", book)
    job.write_json("final.json", final)
    fake_engine.config.output_dir = str(job.dir)
    fake_engine.config.page_format = "a5"
    typeset.run(fake_engine)
    assert job.read_json("publication.json")["pages"] >= 4
    wrong_date = {**final, "old": final["old"].replace("1814", "1841", 1)}
    with pytest.raises(BookTrError, match="Rendered PDF text"):
        publication.audit(job.dir / "book.pdf", book, wrong_date)


def test_tight_notes_restarting_labels_keep_their_own_links(fake_engine):
    job = fake_engine.job
    make_pdf(job, '''#set text(size: 11pt)
#set footnote.entry(gap: 0.4em)
Two close notes#footnote[The summer of 1814.]<a>#footnote[Seven minutes.]<b>.
The first one again#footnote(<a>).
#pagebreak()
#counter(footnote).update(0)
A third original#footnote[The letter from York.]<c> and again#footnote(<c>).''')
    book = segment.build_book(ingest.run(fake_engine), "Notes", "en")
    assert [n["label"] for n in book["footnotes"]] == ["1", "2", "1"]
    assert [n["text"] for n in book["footnotes"]] == [
        "The summer of 1814.", "Seven minutes.", "The letter from York."]
    ids = [n["id"] for n in book["footnotes"]]
    links = [token for v in source_entries(book).values() for token in note_tokens(v)]
    assert links == [ids[0], ids[1], ids[0], ids[2], ids[2]]


def test_hidden_lower_image_region_stays_hidden(fake_engine):
    job = fake_engine.job
    art = Image.new("RGB", (300, 300), "#117034")
    art.paste("#df4f99", (0, 155, 300, 300))
    art.save(job.dir / "clipped.png")
    make_pdf(job, '''= Chapter I
#align(center)[#block(width: 150pt, height: 75pt, clip:true)[
#place(top+left, image("clipped.png", width:150pt, height:150pt))
]]
The illustrated page continues with a full original paragraph below the picture.''')
    book = segment.build_book(ingest.run(fake_engine), "Garden", "en")
    image, = book["images"]
    with Image.open(job.dir / image["path"]) as raster:
        assert raster.width / raster.height == pytest.approx(2, rel=.02)
        assert raster.convert("RGB").getpixel((raster.width // 2, raster.height - 3)) == (17, 112, 52)


def test_scan_prose_cannot_be_reintroduced_as_a_figure(tmp_path):
    from booktr.errors import BookTrError

    (tmp_path / "assets").mkdir()
    Image.new("RGB", (400, 600), "white").save(tmp_path / "page.png")
    metadata = {"index": 1, "ocr_image": "page.png", "width": 400, "height": 600,
                "cover": {"path": "page.png"}, "images": [
                    {"role": "scan_background", "source_page": 1, "bbox": [0, 0, 400, 600]}]}
    data = {"decorative_cover": True,
            "blocks": [{"text": "Chapter I", "type": "heading", "bbox": [30, 40, 160, 90]},
                       {"text": "This is the opening paragraph.", "bbox": [30, 200, 980, 400]}],
            "figures": [{"bbox": [0, 0, 1000, 1000]}]}
    with pytest.raises(BookTrError, match="whole-page figure"):
        ingest._normalize_ocr(json.dumps(data), metadata, tmp_path)
    data["figures"] = [{"bbox": [15, 110, 995, 610]}]
    with pytest.raises(BookTrError, match="overlaps transcribed text"):
        ingest._normalize_ocr(json.dumps(data), metadata, tmp_path)
    assert metadata["images"][0]["role"] == "scan_background"
    data.update(blocks=[{"type": "heading", "text": "Cesta kolem řeky"}], figures=[])
    cover = ingest._normalize_ocr(json.dumps(data), metadata, tmp_path)
    assert cover["cover_lettering"][0]["text"] == "Cesta kolem řeky"
    assert segment.build_book([cover], "Cesta", "cs")["cover"]


def test_reviewed_manuscript_and_rendered_pdf_are_checked_before_publication(fake_engine, monkeypatch):
    from booktr.errors import BookTrError

    j = fake_engine.job
    fake_engine.config.output_dir = str(j.dir / "export")
    book = segment.build_book(["Chapter I\n\nThe train never stopped at this little station."], "Train", "en")
    final = {"book-title": "Vlak", "ch01-h000": "Kapitola I",
             "ch01-p001": "V téhle stanici vlak nikdy nezastavoval."}
    j.write_json("book.json", book)
    j.write_json("final.json", final)
    dest = typeset.run(fake_engine)
    good = dest.read_bytes()
    def wrong_book(typ_file, target):
        target.write_bytes(typst.compile(b"Unrelated, unreviewed content."))
    monkeypatch.setattr(typeset, "compile_typ", wrong_book)
    assert typeset.run(fake_engine).read_bytes() == good  # byte-verified instant reprint
    (j.dir / "book.pdf").write_bytes(b"corrupt PDF")
    with pytest.raises(BookTrError, match="Rendered PDF text"):
        typeset.run(fake_engine)
    assert dest.read_bytes() == good
    j.write_json("final.json", {**final, "ch01-p001": source_entries(book)["ch01-p001"]})
    with pytest.raises(BookTrError, match="untranslated"):
        typeset.run(fake_engine)
    assert dest.read_bytes() == good


def test_single_damaged_image_repairs_only_its_page_and_keeps_reviewed_text(job, config, monkeypatch):
    Image.new("RGB", (160, 110), "#296B43").save(job.dir / "trees.png")
    make_pdf(job, """The morning was cold.
#pagebreak()
They met by the river.

#image("trees.png", width: 50%)
#pagebreak()
They both went home.
""")
    config.output_dir = str(job.dir / "out")
    api = MockApi()
    api.translate = lambda text: {
        "The morning was cold.": "Ráno bylo studené.",
        "They met by the river.": "Potkali se u řeky.",
        "They both went home.": "Oba šli domů.",
    }.get(text, text)
    Engine(job, api, config).run()
    # A late correction can be newer than the individual model response.
    patches = {**job.read_json("patches.json"), "ch01-p001": "Bylo chladné ráno."}
    job.write_json("patches.json", patches)
    expected = Engine(job, api, config).run().read_bytes()
    texts = job.read_json("final.json")
    assert texts["ch01-p001"] == "Bylo chladné ráno."
    picture = job.dir / job.read_json("pages.json")[1]["images"][0]["path"]
    original = picture.read_bytes()
    picture.unlink()
    api.calls.clear()
    visited = []
    original_extract = ingest._extract_images

    def count(page, number, directory, *args, **kwargs):
        visited.append(number)
        return original_extract(page, number, directory, *args, **kwargs)

    monkeypatch.setattr(ingest, "_extract_images", count)
    actual = Engine(job, api, config).run()
    assert visited == [2] and api.calls == []
    assert picture.read_bytes() == original
    assert job.read_json("final.json") == texts and job.read_json("patches.json") == patches
    assert actual.read_bytes() == expected
