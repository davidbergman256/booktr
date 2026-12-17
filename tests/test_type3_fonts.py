"""Old dvips/Ghostscript preprints set every glyph in Type3 bitmap fonts.

With the dvips coordinate system (`0.24 0 0 -0.24 0 792 cm`, FontMatrix
[1 0 0 -1 0 0], `Tf 1`) pdfminer reports 10 pt type as 0.24 pt, so every
printed line became its own paragraph. Ghostscript's opaque glyph names
(/a1, /a2 ...) without ToUnicode give "(cid:N)" text that must be OCR'd.
"""
from __future__ import annotations

import pdfplumber
import pytest

from booktr.engine import ingest
from booktr.engine.document import extract_oriented_layout, repair_type3_sizes, undecodable_share

DPI_PT = 300 / 72
HEADING = "Chapter One"
FIRST = ("The survey of the channel was completed in the spring by a team from the Admiralty, "
         "who measured the depth of the water at every hundred yards between the breakwater and the sea.")
SECOND = ("Their soundings showed that the channel had narrowed by almost a third since the previous "
          "survey, and they recommended that the harbour begin dredging before the autumn storms.")
HIDDEN = ("This page was set with opaque glyph names, so its text layer cannot be decoded at all "
          "although every letter is printed clearly on the page for the reader.")


def _advance(ch: str, em: float) -> int:
    share = {"i": .28, "l": .28, "j": .28, "t": .3, "f": .33, "r": .36, "m": .78, "w": .72,
             ".": .25, ",": .25}.get(ch, .7 if ch.isupper() else .5)
    return max(1, round(em * share))


class _Font:
    def __init__(self, key: str, size_pt: float, opaque: bool, dvips: bool):
        self.key, self.em, self.opaque, self.dvips = key, size_pt * (DPI_PT if dvips else 1), opaque, dvips
        self.codes: dict[str, tuple[int, str]] = {}

    def code(self, ch: str) -> int:
        if ch not in self.codes:
            if self.opaque:
                n = len(self.codes) + 1
                self.codes[ch] = (n, f"a{n}")
            else:
                self.codes[ch] = (ord(ch), {".": "period", ",": "comma"}.get(ch, ch))
        return self.codes[ch][0]

    def objects(self, first_id: int) -> tuple[bytes, list[bytes]]:
        """The font dictionary and its glyph procedures (filled boxes)."""
        ordered = sorted(self.codes.items(), key=lambda item: item[1][0])
        first, last = ordered[0][1][0], ordered[-1][1][0]
        widths = [0] * (last - first + 1)
        procs, streams, diffs = [], [], []
        height = round(self.em * .68)
        for n, (ch, (code, name)) in enumerate(ordered):
            width = _advance(ch, self.em)
            widths[code - first] = width
            diffs.append(f"{code} /{name}")
            body = f"{width} 0 0 0 {width - 1} {height} d1 0 0 {width - 1} {height} re f".encode()
            streams.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body))
            procs.append(f"/{name} {first_id + 1 + n} 0 R")
        font = (f"<< /Type /Font /Subtype /Type3 /FontBBox [0 0 {round(self.em)} {height}] "
                f"/FontMatrix [1 0 0 {-1 if self.dvips else 1} 0 0] /FirstChar {first} /LastChar {last} "
                f"/Widths [{' '.join(map(str, widths))}] "
                f"/Encoding << /Type /Encoding /Differences [{' '.join(diffs)}] >> "
                f"/CharProcs << {' '.join(procs)} >> /Resources << >> >>").encode()
        return font, streams


def _page_ops(blocks: list[tuple[_Font, str, bool]], dvips: bool) -> bytes:
    # dvips: 300 dpi device pixels, y down. Otherwise glyph units are points.
    unit = DPI_PT if dvips else 1
    margin, measure = 72 * unit, 468 * unit
    ops = ["q 0.24 0 0 -0.24 0 792 cm" if dvips else "q", "BT"]
    y = margin
    for font, text, indent in blocks:
        space = round(font.em * .25)
        lines, line, used = [], [], 0.0
        for word in text.split():
            width = sum(_advance(ch, font.em) for ch in word)
            if line and used + space + width > measure:
                lines.append(line)
                line, used = [], 0.0
            used += (space if line else 0) + width
            line.append(word)
        lines.append(line)
        y += 4 * unit
        ops.append(f"/{font.key} 1 Tf")
        for n, words in enumerate(lines):
            y += font.em * 1.2
            x = margin + (15 * unit if indent and n == 0 else 0)
            parts = []
            for w, word in enumerate(words):
                if w:
                    parts.append(str(-space * 1000))  # word gap: TJ kerning, no space glyph
                parts.append("<" + bytes(font.code(ch) for ch in word).hex() + ">")
            ops.append(f"1 0 0 1 {x:.2f} {y if dvips else 792 - y:.2f} Tm [{' '.join(parts)}] TJ")
    ops += ["ET", "Q"]
    return "\n".join(ops).encode()


def _type3_preprint(path, dvips=True) -> None:
    body, title, opaque = (_Font(key, size, key == "F3", dvips) for key, size in (("F1", 10), ("F2", 16), ("F3", 10)))
    contents = [_page_ops([(title, HEADING, False), (body, FIRST, True), (body, SECOND, True)], dvips),
                _page_ops([(opaque, HIDDEN, True)], dvips)]
    objects: list[bytes] = [b"", b""]  # catalog, pages
    font_ids = {}
    for font in (body, title, opaque):
        font_ids[font.key] = len(objects) + 1
        definition, procs = font.objects(len(objects) + 1)
        objects += [definition, *procs]
    resources = "/Font << " + " ".join(f"/{key} {ident} 0 R" for key, ident in font_ids.items()) + " >>"
    kids = []
    for content in contents:
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content))
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << {resources} >> "
                       f"/Contents {len(objects)} 0 R >>".encode())
        kids.append(f"{len(objects)} 0 R")
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, obj)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(out))


def test_type3_bitmap_font_sizes_come_from_glyph_advances(tmp_path):
    _type3_preprint(tmp_path / "preprint.pdf")
    with pdfplumber.open(tmp_path / "preprint.pdf") as pdf:
        page = pdf.pages[0]
        assert max(char["size"] for char in page.chars) < 1  # the pdfminer artifact this repairs
        chars = repair_type3_sizes(page.chars)
        layout = extract_oriented_layout(chars, page.lines, page.width, page.height, 1)
    sizes = sorted({round(char["size"]) for char in chars})
    assert len(sizes) == 2 and 8 <= sizes[0] <= 12 and sizes[1] / sizes[0] > 1.4
    assert [(b["type"], b["text"]) for b in layout["blocks"]] == [
        ("heading", HEADING), ("paragraph", FIRST), ("paragraph", SECOND)]


def test_ordinary_font_sizes_are_left_alone():
    chars = [{"text": ch, "size": 10.0, "x0": 5.0 * n, "x1": 5.0 * n + 5, "top": 90.0, "bottom": 100.0}
             for n, ch in enumerate("Ordinary text")]
    assert repair_type3_sizes(chars) is chars


@pytest.mark.parametrize("dvips", [True, False])
def test_undecodable_type3_page_is_ocred_not_translated_as_cid_garbage(fake_engine, dvips):
    # Without dvips coordinates the page also reaches PDFium's simple-text path,
    # which must not trust a Type3 font size of 1 either.
    _type3_preprint(fake_engine.job.source_pdf, dvips)
    with pdfplumber.open(fake_engine.job.source_pdf) as pdf:
        assert undecodable_share(pdf.pages[0].chars) == 0
        assert undecodable_share(pdf.pages[1].chars) > .5
    requests = []
    complete = fake_engine.api.complete

    def recording(model, system, user, *args, **kwargs):
        requests.append(user)
        return complete(model, system, user, *args, **kwargs)

    fake_engine.api.complete = recording
    pages = ingest.run(fake_engine)
    assert fake_engine.api.calls == ["OCR"]
    assert "(cid:" not in requests[0] and not any("\x00" < ch < "\x09" for ch in requests[0])
    assert [b["text"] for b in pages[0]["blocks"]] == [HEADING, FIRST, SECOND]
    assert pages[1]["blocks"] and all("(cid:" not in b["text"] for b in pages[1]["blocks"])
