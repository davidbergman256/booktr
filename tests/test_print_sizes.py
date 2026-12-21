"""Check real Typst note placement under every reader size and page format."""
import random

import pdfplumber
import pytest

from booktr.engine import ingest, typeset
from booktr.engine.validation import source_entries


def _dense_book(seed):
    randomizer = random.Random(seed)
    chapters, notes = [], []

    def note(text):
        key = f"note{len(notes) + 1}"
        notes.append({"id": key, "text": text, "label": str(len(notes) + 1)})
        return f"[[FN:{key}]]"

    for n in range(40):
        if n in (0, 14, 27):
            paragraphs = []
            chapters.append({"id": f"c{n}", "heading": "Ranní dostavník", "paragraphs": paragraphs})
        if randomizer.random() < .45:
            text = "V té době se hodiny v obou městech rozcházely o sedm minut. " * randomizer.randint(1, 5)
            paragraphs.append({"id": f"q{n}", "text": text})
        prefix = "Už od šesti čekala u vrat na dostavník z Bathu. " * randomizer.randint(0, 7)
        suffix = "U nás už bylo hodně pozdě. " * randomizer.randint(0, 5)
        body = "Tady se narodil můj otec. " * randomizer.randint(1, 8)
        if n % 17 == 0:
            body += "Občas ji čekal v nejbližším knihkupectví. " * 12
        refs = note(body)
        if n % 5 == 0:
            refs += note("Místo bylo převzato z mapy.")
        paragraphs.append({"id": f"p{n}", "text": f"{prefix}Poslali ho tam brzy{refs}. {suffix}"})
    return {"chapters": chapters, "footnotes": notes, "images": [], "title": "Příběh", "source_lang": "cs"}


@pytest.mark.parametrize("paper", ["a4", "a5"])
@pytest.mark.parametrize("font", [10, 10.7, 11.3, *range(12, 25)])
def test_first_note_begins_on_reference_page_and_adjacent_notes_can_flow(fake_engine, paper, font):
    job = fake_engine.job
    cfg = fake_engine.config
    cfg.page_format, cfg.font_size, cfg.output_dir = paper, font, str(job.dir)
    book = _dense_book(123 + font)
    job.write_json("book.json", book)
    job.write_json("final.json", source_entries(book))
    output = typeset.run(fake_engine)
    with pdfplumber.open(output) as pdf:
        assert any(char["size"] == pytest.approx(font, abs=0.01)
                   for page in pdf.pages for char in page.chars)
        links = [(index + 1, int(a["note_label"]), a["note_source_page"])
                 for index, page in ingest._note_annotations(pdf).items()
                 for a in page if a.get("note_id")]
    assert [number for _, number, _ in links] == list(range(1, 49))
    # Each group of six starts with adjacent notes. A long first note can
    # occupy the remaining space and force the second note to continue later.
    for page, number, target in links:
        assert target >= page
        if target > page:
            assert number % 6 == 2
            assert links[number - 2][0] == page
