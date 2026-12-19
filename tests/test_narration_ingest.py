"""Narrating an existing book extracts source words without translation calls."""
from __future__ import annotations

import json

import pytest
from PIL import Image

from booktr.engine import Engine, ingest
from booktr.engine.segment import build_book
from booktr.engine.typeset import compile_typ
from booktr.errors import BookTrError


class TranscriptionOnlyApi:
    """Only a real scanned body page earns an external transcription request."""

    def __init__(self, responses=None):
        self.responses = dict(responses or {})
        self.calls = []

    def complete(self, model, system, user, **kwargs):
        self.calls.append((system, user))
        assert system == ingest.OCR_SYSTEM, "Narration must never translate or detect language"
        page = next((number for number in self.responses
                     if f"source page {number} " in user), None)
        assert page is not None, "A native or decorative page must not call OpenAI"
        response = self.responses[page]
        if isinstance(response, Exception):
            raise response
        return json.dumps(response, ensure_ascii=False)


def _engine(job, config, api=None, *, narration_only=True):
    context = Engine(job, api or TranscriptionOnlyApi(), config)
    context.narration_only = narration_only
    return context


def _compile(job, source):
    path = job.dir / "narration-source.typ"
    path.write_text(source, encoding="utf-8")
    compile_typ(path, job.source_pdf)


def test_native_narration_keeps_chapters_notes_and_short_pages_without_openai(job, config):
    Image.new("RGB", (500, 700), "#234b36").save(job.dir / "cover.png")
    Image.new("RGB", (500, 700), "#dcc39e").save(job.dir / "illustration.png")
    _compile(job, '''#set page(paper: "a5", margin: 18mm)
#set text(size: 12pt)
#page(margin: 0pt)[#image("cover.png", width: 100%, height: 100%)]
= První kapitola
Toto je přesné znění již přeložené knihy s původní poznámkou#footnote[Úplné české znění poznámky včetně roku 1842.]. Další slova zůstávají ve stejném pořadí.

#image("illustration.png", width: 90%, height: 190pt)

Krátký odstavec pod obrázkem.
#pagebreak()
Konec.
''')
    context = _engine(job, config)
    pages = ingest.run(context)
    book = build_book(pages, "Hotová kniha")
    assert context.api.calls == []
    assert pages[0]["blocks"] == []
    assert book["chapters"][0]["heading"] == "První kapitola"
    body = "\n".join(p["text"] for ch in book["chapters"] for p in ch["paragraphs"])
    assert "původní poznámkou[[FN:fn-p0002-001]]." in body
    assert "Krátký odstavec pod obrázkem." in body
    assert "Konec." in body
    assert [note["text"] for note in book["footnotes"]] == [
        "Úplné české znění poznámky včetně roku 1842."
    ]


def test_native_single_short_page_is_spoken_without_openai(job, config):
    _compile(job, '#set page(paper: "a5", margin: 18mm)\nKonec.')
    context = _engine(job, config)
    pages = ingest.run(context)
    assert context.api.calls == []
    assert pages[0]["text"] == "Konec."


def test_native_body_over_full_page_background_never_needs_transcription(job, config):
    Image.new("RGB", (500, 700), "#f4eedf").save(job.dir / "background.png")
    _compile(job, '''#set page(paper: "a5", margin: 18mm)
#place(top + left, dx: -18mm, dy: -18mm, image("background.png", width: 148mm, height: 210mm))
Přesný český odstavec je uložen v textové vrstvě dokumentu, přestože původní stránka používá obrázek jako celostránkové pozadí.
''')
    context = _engine(job, config)
    pages = ingest.run(context)
    assert context.api.calls == []
    assert pages[0]["text"] == (
        "Přesný český odstavec je uložen v textové vrstvě dokumentu, přestože původní stránka "
        "používá obrázek jako celostránkové pozadí."
    )


def test_scanned_book_transcribes_front_page_before_omitting_empty_cover_text(job, config):
    Image.new("RGB", (500, 700), "#234b36").save(job.dir / "cover.png")
    Image.new("RGB", (500, 700), "white").save(job.dir / "scan.png")
    _compile(job, '''#set page(paper: "a5", margin: 0pt)
#page[#image("cover.png", width: 100%, height: 100%)]
#page[#image("scan.png", width: 100%, height: 100%)]
''')
    api = TranscriptionOnlyApi({1: {"blocks": [], "decorative_cover": True}, 2: {
        "blocks": [{"type": "heading", "text": "Druhá kapitola"},
                   {"type": "paragraph", "text": "Český text naskenované knihy."}],
        "footnotes": [], "figures": [],
    }})
    pages = ingest.run(_engine(job, config, api))
    assert len(api.calls) == 2
    assert pages[0]["text"] == ""
    assert pages[1]["text"] == "## Druhá kapitola\n\nČeský text naskenované knihy."


def test_scanned_first_chapter_is_not_mistaken_for_a_cover(job, config):
    Image.new("RGB", (500, 700), "white").save(job.dir / "scan.png")
    _compile(job, '''#set page(paper: "a5", margin: 0pt)
#page[#image("scan.png", width: 100%, height: 100%)]
#page[#image("scan.png", width: 100%, height: 100%)]
''')
    api = TranscriptionOnlyApi({
        1: {"blocks": [{"type": "paragraph", "text": "První skutečný odstavec knihy."}],
            "footnotes": [], "figures": []},
        2: {"blocks": [{"type": "paragraph", "text": "Druhý skutečný odstavec knihy."}],
            "footnotes": [], "figures": []},
    })
    pages = ingest.run(_engine(job, config, api))
    assert len(api.calls) == 2
    assert [page["text"] for page in pages] == [
        "První skutečný odstavec knihy.", "Druhý skutečný odstavec knihy."
    ]


def test_single_scanned_page_is_body_and_requires_transcription(job, config):
    Image.new("RGB", (500, 700), "white").save(job.dir / "scan.png")
    _compile(job, '''#set page(paper: "a5", margin: 0pt)
#image("scan.png", width: 100%, height: 100%)
''')
    api = TranscriptionOnlyApi({1: {
        "blocks": [{"text": "Celé znění jednostránkového českého dokumentu."}],
        "footnotes": [], "figures": [],
    }})
    pages = ingest.run(_engine(job, config, api))
    assert len(api.calls) == 1
    assert pages[0]["text"] == "Celé znění jednostránkového českého dokumentu."


def test_resumed_body_scan_checkpoint_still_requires_first_page_transcription(job, config):
    Image.new("RGB", (500, 700), "white").save(job.dir / "scan.png")
    _compile(job, '''#set page(paper: "a5", margin: 0pt)
#page[#image("scan.png", width: 100%, height: 100%)]
#page[#image("scan.png", width: 100%, height: 100%)]
''')
    body = {"blocks": [{"text": "Druhý skutečný odstavec knihy."}], "footnotes": [], "figures": []}
    interrupted = TranscriptionOnlyApi({1: BookTrError("bad_pdf", "Interrupted first-page OCR"), 2: body})
    with pytest.raises(BookTrError, match="Interrupted first-page OCR"):
        ingest.run(_engine(job, config, interrupted))
    assert job.has_chunk("ingest", "p0001")
    resumed = TranscriptionOnlyApi({1: {
        "blocks": [{"text": "První skutečný odstavec knihy."}], "footnotes": [], "figures": [],
    }})
    pages = ingest.run(_engine(job, config, resumed))
    assert len(resumed.calls) == 1
    assert [page["text"] for page in pages] == [
        "První skutečný odstavec knihy.", "Druhý skutečný odstavec knihy."
    ]


def test_scan_with_only_native_margin_header_still_transcribes_body(job, config):
    Image.new("RGB", (500, 700), "white").save(job.dir / "scan.png")
    _compile(job, '''#set page(paper: "a5", margin: 18mm)
Úvodní nativní stránka je dostatečně dlouhá a uchovává všechna původní česká slova.
#pagebreak()
#place(top + left, image("scan.png", width: 100%, height: 100%))
#place(top + left, dy: -45pt, text(size: 9pt)[Název knihy])
''')
    api = TranscriptionOnlyApi({2: {
        "blocks": [{"type": "paragraph", "text": "Skutečný text těla naskenované stránky."}],
        "footnotes": [], "figures": [],
    }})
    pages = ingest.run(_engine(job, config, api))
    assert len(api.calls) == 1
    assert pages[1]["text"] == "Skutečný text těla naskenované stránky."


def test_scan_with_native_chapter_title_still_transcribes_missing_body(job, config):
    Image.new("RGB", (500, 700), "white").save(job.dir / "scan.png")
    _compile(job, '''#set page(paper: "a5", margin: 18mm)
Úvodní nativní stránka je dostatečně dlouhá a uchovává všechna původní česká slova.
#pagebreak()
#place(top + left, image("scan.png", width: 100%, height: 100%))
#v(40pt)
#text(size: 20pt)[Druhá kapitola]
''')
    api = TranscriptionOnlyApi({2: {
        "blocks": [{"type": "heading", "text": "Druhá kapitola"},
                   {"type": "paragraph", "text": "Naskenované tělo knihy musí být rovněž zachováno."}],
        "footnotes": [], "figures": [],
    }})
    pages = ingest.run(_engine(job, config, api))
    assert len(api.calls) == 1
    assert pages[1]["text"] == "## Druhá kapitola\n\nNaskenované tělo knihy musí být rovněž zachováno."


def test_blank_body_page_never_requests_transcription(job, config):
    _compile(job, '''#set page(paper: "a5", margin: 18mm)
Krátký začátek.
#pagebreak()
#box(width: 0pt, height: 0pt)
#pagebreak()
Krátký konec.
''')
    context = _engine(job, config)
    pages = ingest.run(context)
    assert context.api.calls == []
    assert [page["text"] for page in pages] == ["Krátký začátek.", "", "Krátký konec."]


def test_translation_mode_reads_short_native_text_without_paid_ocr(job, config):
    _compile(job, '#set page(paper: "a5", margin: 18mm)\nKonec.')
    api = TranscriptionOnlyApi({1: {"blocks": [{"text": "Konec."}], "footnotes": [], "figures": []}})
    pages = ingest.run(_engine(job, config, api, narration_only=False))
    assert not api.calls
    assert pages[0]["text"] == "Konec."


def test_ambiguous_native_note_fails_without_paid_anchor_repair(job, config):
    _compile(job, '''#set page(paper: "a5", margin: 18mm)
#set text(size: 12pt)
Původní český odstavec nemá žádný odkaz na poznámku, ale jeho znění musí zůstat beze změn.
#place(bottom + left, block[
  #line(length: 30%, stroke: 0.5pt)
  #text(size: 10pt)[1 Tuto poznámku nelze spolehlivě přiřadit k odstavci.]
])
''')
    context = _engine(job, config)
    with pytest.raises(BookTrError, match="native footnote"):
        ingest.run(context)
    assert context.api.calls == []


@pytest.mark.parametrize("language", ["cs", "de"])
def test_localized_typst_footnote_links_retain_native_reference_without_openai(job, config, language):
    _compile(job, f'''#set page(paper: "a5", margin: 18mm)
#set text(lang: "{language}", size: 14pt)
Přesné znění již přeložené knihy má původní poznámku#footnote[Celé původní znění poznámky autora.]. Každý odkaz musí být zachován i při novém formátu PDF.
''')
    context = _engine(job, config)
    pages = ingest.run(context)
    assert context.api.calls == []
    assert [note["text"] for note in pages[0]["footnotes"]] == ["Celé původní znění poznámky autora."]
    assert "poznámku[[FN:fn-p0001-001]]." in pages[0]["text"]
    assert pages[0]["warnings"] == []


def test_printed_book_and_saved_translation_have_the_same_narration(job, config, tmp_path):
    from booktr.audio.providers import GoogleProvider, ElevenLabsProvider
    from booktr.audio.service import _plan
    from booktr.audio.sources import prepare_source
    from booktr.engine import typeset
    from booktr.engine.validation import source_entries
    from booktr.state import Job

    config.output_dir = str(tmp_path / "export")
    Image.new("RGB", (200, 90), "#28642f").save(job.dir / "park.png")
    book = {
        "title": "Ranní vycházka", "source_lang": "cs",
        "chapters": [{"id": "ch01", "heading": "První kapitola", "paragraphs": [
            {"id": "a", "text": "Půjdete-li kolem parku[[FN:x]][[FN:y]], uvidíte starou bránu. "
                                "K ní vede dlouhá cesta mezi vysokými stromy."},
            {"id": "pic", "text": "Brána do parku"},
            {"id": "b", "text": "Podél parku[[FN:x]] vede úzká stezka. "
                                "Každého rána po ní chodím se svým psem."}]}],
        "footnotes": [{"id": "x", "text": "Park založili v roce 1840.", "source_page": 1},
                      {"id": "y", "text": "Dnes je přístupný veřejnosti.", "source_page": 1}],
        "images": [{"id": "park", "path": "park.png", "source_page": 1, "bbox": [70, 100, 270, 190],
                    "after_paragraph": "a", "caption_id": "pic"}],
    }
    final = source_entries(book)
    job.write_json("book.json", book)
    job.write_json("final.json", final)
    pdf = typeset.run(Engine(job, None, config))
    imported = Job.from_pdf(pdf, base_dir=tmp_path / "narration")
    imported.set_progress(audio_source_kind="czech_pdf")
    rebuilt, spoken = prepare_source(imported, config)
    assert rebuilt["title"] == book["title"]
    assert len(rebuilt["chapters"]) == 1 and len(rebuilt["footnotes"]) == 2
    assert any(p.get("style") == "caption" for p in rebuilt["chapters"][0]["paragraphs"])
    for factory in (GoogleProvider, ElevenLabsProvider):
        provider = factory(config)
        try:
            assert _plan(rebuilt, spoken, provider) == _plan(book, final, provider)
        finally:
            provider.close()


def test_typst_hyphenation_preserves_czech_compounds_and_page_breaks():
    from booktr.engine.document import extract_layout

    def page(lines, index):
        chars = [{"text": c, "x0": 50 + i * 6, "x1": 56 + i * 6, "size": 12,
                  "top": 50 + j * 16, "bottom": 62 + j * 16}
                 for j, line in enumerate(lines) for i, c in enumerate(line)]
        return {"index": index, **extract_layout(chars, 420, 600, index,
                                                  narration_only=True, typst_text=True)}

    first = page(["Cestu\u00ad", "jete\u00ad", "\u00adli s patnácti\u00ad ", "či šestnácti dětmi, zkus\u00ad"], 1)
    second = page(["te\u00adli to bez přípravy", "—bude to těžké."], 2)
    book = build_book([first, second], "Příběh", "cs")
    [paragraph] = book["chapters"][0]["paragraphs"]
    assert paragraph["text"] == "Cestujete-li s patnácti- či šestnácti dětmi, zkuste-li to bez přípravy—bude to těžké."
    assert paragraph["source_pages"] == [1, 2]
