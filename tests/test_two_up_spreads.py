"""Two book pages printed side by side on one landscape PDF page (2-up export)."""
import re

import pytest
import typst
from PIL import Image

from booktr.engine import ingest

SHEETS = 3


def _sheet(n: int, shadow: str) -> str:
    left_folio, right_folio = 6 + 2 * n, 7 + 2 * n

    def page(dx, header, folio, folio_dx, body):
        return (f'#place(top + left, dx: {dx}pt, dy: 30pt, box(width: 420pt, align(center)['
                f'#text(size: 8.5pt)[{header}]]))\n'
                f'#place(top + left, dx: {dx + 52}pt, dy: 70pt, box(width: 320pt)[{body}])\n'
                f'#place(top + left, dx: {dx + folio_dx}pt, dy: 565pt, text(size: 10pt)[{folio}])\n')

    left = (f"#h(16pt)Sheet {n} opens with the keeper climbing the narrow stair towards the lamp room "
            f"above the rocks while the gulls circled the cliff and the tide turned slowly.\n\n"
            f"#h(16pt)Sheet {n} carries a paragraph across the fold, where the boy from the harbour "
            f"waited for the boat that never came back to the harbour.")
    right = (f"Nobody answered sheet {n} on the mainland, though the lights burned until morning "
             f"and the bell rang over the bay.\n\n"
             f"#h(16pt)Sheet {n} ends with the fisherman's widow keeping a careful record of every "
             f"passing ship in the grey hour before dawn.")
    if shadow == "vector":
        band = "rect(width: 68pt, height: 595pt, fill: gradient.linear(white, gray, white))"
    else:
        band = 'image("shadow.png", width: 68pt, height: 595pt, fit: "stretch")'
    return (f"#place(top + left, dx: 386pt, dy: 0pt, {band})\n"
            + page(0, "THE KEEPER OF HOLLOW POINT", left_folio, 42, left)
            + page(420, "THE LAMP AT HOLLOW POINT", right_folio, 365, right))


@pytest.mark.parametrize("shadow", ["vector", "raster"])
def test_two_up_sheet_reads_each_book_page_in_turn(fake_engine, shadow):
    job = fake_engine.job
    strip = Image.new("RGBA", (136, 8))
    for x in range(136):
        alpha = int(140 * (1 - abs(x - 67.5) / 68) ** 2)
        for y in range(8):
            strip.putpixel((x, y), (40, 36, 30, alpha))
    strip.save(job.dir / "shadow.png")
    source = job.dir / "source.typ"
    source.write_text('#set page(width: 840pt, height: 595pt, margin: 0pt)\n'
                      '#set text(size: 11pt)\n#set par(leading: 0.65em, spacing: 0.65em)\n'
                      + "#pagebreak()\n".join(_sheet(n, shadow) for n in range(SHEETS)), encoding="utf-8")
    job.source_pdf.write_bytes(typst.compile(str(source)))

    pages = ingest.run(fake_engine)

    assert fake_engine.api.calls == []  # a clean digital book needs no vision repair
    assert all(not page["footnotes"] and not page["warnings"] for page in pages)
    # The gutter shadow is a decoration, not an illustration strip.
    assert all(not page["images"] for page in pages)
    for n, page in enumerate(pages):
        texts = [block["text"] for block in page["blocks"]]
        assert not [t for t in texts if "HOLLOW POINT" in t or re.fullmatch(r"[\d\s]+", t)]
        # Left book page first, then right; the paragraph crossing the fold
        # stays one paragraph even across a sentence boundary.
        assert len(texts) == 3, texts
        assert texts[0].startswith(f"Sheet {n} opens") and texts[0].endswith("turned slowly.")
        assert texts[1].startswith(f"Sheet {n} carries")
        assert "back to the harbour. Nobody answered" in texts[1]
        assert texts[1].endswith("over the bay.")
        assert texts[2].startswith(f"Sheet {n} ends") and texts[2].endswith("before dawn.")


def test_only_smooth_gradient_strips_count_as_decoration():
    gradient = Image.new("RGB", (40, 300))
    for x in range(40):
        for y in range(300):
            gradient.putpixel((x, y), (200 - 3 * x,) * 3)
    assert ingest._shading_strip(gradient)
    # Blank paper (one tile of a tiled scan) and printed text are content.
    assert not ingest._shading_strip(Image.new("RGB", (40, 300), "#f4efe2"))
    tile = gradient.copy()
    for y in range(20, 300, 30):
        for x in range(5, 35):
            tile.putpixel((x, y), (0, 0, 0))
    assert not ingest._shading_strip(tile)


def test_gutter_needs_a_landscape_sheet_with_text_on_both_sides():
    from booktr.engine.document import spread_gutter

    def glyphs(x0, x1):
        return [{"text": "a", "x0": x, "x1": x + 5, "top": 100, "bottom": 111}
                for x in range(int(x0), int(x1), 6)]

    spread = glyphs(52, 372) + glyphs(472, 792)
    assert 372 < spread_gutter(spread, 840, 595) < 472
    assert spread_gutter(spread, 595, 840) is None  # portrait two-column page
    assert spread_gutter(glyphs(52, 792), 840, 595) is None  # one wide landscape page
    assert spread_gutter(glyphs(52, 372), 840, 595) is None  # facing page blank
