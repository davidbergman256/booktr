"""Vector diagrams whose labels are live text (Word/Visio flowcharts, pipelines).

The labels inside the drawn boxes were read as prose: labels of side-by-side
boxes on one baseline were joined row by row into word salad, short ALL-CAPS
labels became chapter headings, and the picture's crop (paths only) cut off
the arrow labels printed just above the boxes. A diagram keeps its labels in
its picture; tinted prose boxes and captions stay text.
"""
from __future__ import annotations

from PIL import Image

from booktr.engine import ingest
from booktr.engine.segment import build_book
from booktr.engine.typeset import compile_typ

PROSE = ("A second useful picture is the data pipeline. Where the flowchart shows decisions, the "
         "pipeline shows transformations: each stage takes the output of the previous one, changes "
         "it in a well defined way, and hands it on to the next stage of the nightly job.")
AFTER = ("Pipelines are easy to test one stage at a time. If the cleaned records look wrong, the "
         "fault lies in the cleaning step or in the raw export, and nowhere else at all.")
NOTE = ("Keep every stage small. A stage that does two things at once is twice as hard to test, "
        "and its failures are twice as hard to explain to the people who depend on it.")
CAPTION = "Figure 3.2: The nightly sales data pipeline."
STAGES = [("SHOP", "DATABASE"), ("EXPORT", "JOB"), ("CLEAN AND", "DEDUPLICATE"), ("SALES", "DASHBOARD")]
ARROWS = ["RAW ORDERS", "CSV FILE", "TOTALS"]


def _pipeline() -> str:
    parts = []
    for n, (top, bottom) in enumerate(STAGES):
        parts.append(f'#place(dx: {n * 82}pt, dy: 14pt, rect(width: 60pt, height: 30pt, fill: rgb("#dfe8f5"), '
                     f'stroke: 0.8pt, inset: 3pt, align(center + horizon, text(size: 6pt, font: "DejaVu Sans")'
                     f'[{top}\\ {bottom}])))')
    for n, label in enumerate(ARROWS):
        x = n * 82 + 60
        parts.append(f"#place(dx: {x}pt, dy: 29pt, line(length: 22pt, stroke: 1pt))")
        parts.append(f'#place(dx: {x - 8}pt, dy: 4pt, box(width: 38pt, align(center, '
                     f'text(size: 5pt, font: "DejaVu Sans")[{label}])))')
    return "#block(width: 100%, height: 48pt)[\n" + "\n".join(parts) + "\n]"


BOOK = f"""#set page(width: 432pt, height: 648pt, margin: 54pt)
#set text(size: 10pt)
#text(size: 18pt)[*Designing Reliable Workflows*]
#v(10pt)
{PROSE}

#v(8pt)
{_pipeline()}
#v(6pt)
#align(center, text(size: 9pt)[{CAPTION}])
#v(8pt)
{AFTER}

#v(8pt)
#block(width: 100%, inset: 8pt, fill: rgb("#f3eedc"), stroke: 0.5pt)[{NOTE}]
"""


def test_diagram_labels_stay_in_the_picture_not_the_prose(fake_engine):
    source = fake_engine.job.dir / "book-source.typ"
    source.write_text(BOOK, encoding="utf-8")
    compile_typ(source, fake_engine.job.source_pdf)

    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 0
    book = build_book(pages, "Book")
    headings = [ch["heading"] for ch in book["chapters"] if ch["heading"]]
    paragraphs = [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]]
    assert headings == ["Designing Reliable Workflows"]
    assert paragraphs[:3] == [PROSE, CAPTION, AFTER]
    # The tinted note box is prose, not a diagram: its text is still read.
    assert " ".join(paragraphs[3:]) == NOTE

    # One picture: the drawn boxes plus the arrow labels printed above them.
    images = sorted((image for page in pages for image in page["images"] if image["role"] == "illustration"),
                    key=lambda image: image["bbox"][1])
    assert images
    labels = [c for c in _page_chars(fake_engine) if c["text"] in "RAWCSVTOTALS" and c["size"] < 5.5]
    assert labels and images[0]["bbox"][1] <= min(c["top"] for c in labels) + 0.5
    with Image.open(fake_engine.job.dir / images[0]["path"]) as picture:
        box = images[0]["bbox"]
        # The saved crop is the widened box, not the boxes alone.
        assert abs(picture.width / picture.height / ((box[2] - box[0]) / (box[3] - box[1])) - 1) < .03


def _page_chars(fake_engine) -> list[dict]:
    import pdfplumber

    with pdfplumber.open(fake_engine.job.source_pdf) as pdf:
        return [dict(c) for c in pdf.pages[0].chars]


def test_prose_in_a_tinted_box_and_boxed_list_stays_text():
    # A boxed bullet list: short lines, one column - not a diagram.
    chars = []
    for row, item in enumerate(["Save often", "Back up weekly", "Label every box", "Ask for help"]):
        for k, letter in enumerate(item):
            chars.append({"text": letter, "x0": 80 + k * 5, "x1": 85 + k * 5, "top": 100 + row * 14,
                          "bottom": 110 + row * 14, "size": 10, "matrix": (1, 0, 0, 1, 0, 0)})
    figure = {"bbox": [70, 95, 300, 160], "role": "illustration"}
    kept, grown = ingest._diagram_labels(chars, [figure], 432, 648)
    assert kept == chars and not grown and figure["bbox"] == [70, 95, 300, 160]
