"""An English LaTeX (OT1) paper full of Central European names.

TeX's \\accent draws a spacing accent (˝ ´ ¨ ˇ) kerned back over its letter.
Over x-height letters it is not raised, so a whole line is one baseline and
PDFium's fast path read "Erd˝os", "Tur´an", "G¨odel" straight into the
translation. The references are \\small with a hanging indent: a wrapped
line starting with a volume number ("48 (1941), 436-452.") was taken for
footnote 48 (the page was refused once no marker 48 could be found) and the
wrapped lines of every entry became paragraphs of their own.

Fixtures are hand-written PDFs: one font with 0.5 em letters and 0.4 em
spacing accents (Differences glyph names, no ToUnicode), words justified
with Tw as TeX does with glue.
"""
from __future__ import annotations

import io

import pdfplumber
import pypdfium2

from booktr.engine.document import extract_oriented_layout
from booktr.engine.ingest import _running_margins, _simple_text

W, H = 595.0, 842.0
LEFT, MEASURE = 72.0, 300.0
LETTER, ACCENT = 500, 400  # glyph widths in thousandths of an em
ACCENTS = {"˝": b"\\200", "´": b"\\201", "¨": b"\\202", "ˇ": b"\\203"}
NAMES = {"Erdős": "Erd˝os", "Turán": "Tur´an", "Gödel": "G¨odel", "Nešetřil": "Neˇsetˇril",
         "Rényi": "R´enyi", "Kőnig": "K˝onig"}
PROSE = ["Erdős and Stone extended the theorem of Turán in 1946, and Gödel followed the",
         "news from Princeton. Rényi and Kőnig wrote textbooks that were read in many",
         "languages, and Nešetřil later built the Prague school on the same questions",
         "about graphs that Erdős and Turán had asked in the Budapest of the thirties."]
BODY = [("The Budapest school became a centre of graph theory after the war. Its members "
         "met every week in a cafe near the university and wrote their papers together, "
         "often without knowing who had proved which lemma first."),
        ("The seminar in Prague kept close contact with Budapest. Letters travelled between "
         "the two cities every month, and problems posed in one were often solved in the "
         "other before the next meeting."),
        ("Many of the younger participants later moved abroad, but they kept writing to "
         "each other for decades. Their letters show how quickly a problem could travel "
         "from one seminar to another, and how often the answer came back within a single "
         "season, long before journals printed either the question or its solution.")]
REFERENCES = ["[1] O. Boruvka, O jistem problemu minimalnim, Prace Moravske prirodovedecke spolecnosti "
              "3 (1926), 37-58.",
              "[2] V. Jarnik, O jistem problemu minimalnim, Prace Moravske prirodovedecke spolecnosti "
              "6 (1930), 57-63.",
              "[3] D. Konig, Grafok es matrixok, Matematikai es Fizikai Lapok 38 (1931), 116-119.",
              "[4] P. Turan, Egy grafelmeleti szelsoertekfeladatrol, Matem. es Fiz. Lapok "
              "48 (1941), 436-452.",
              "[5] P. Erdos and A. Renyi, On the evolution of random graphs, Publ. Math. Inst. Hung. "
              "Acad. Sci. 5 (1960), 17-61."]


def _pdf(content: bytes) -> bytes:
    widths = " ".join(str(ACCENT if code in (0x80, 0x81, 0x82, 0x83) else LETTER) for code in range(32, 256))
    font = (b"<< /Type /Font /Subtype /Type1 /BaseFont /CharterBT-Roman /FirstChar 32 /LastChar 255 "
            b"/Widths [%s] /Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding "
            b"/Differences [128 /hungarumlaut /acute /dieresis /caron] >> >>" % widths.encode())
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>", font,
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.0f %.0f] /Contents 5 0 R "
               b"/Resources << /Font << /F1 3 0 R >> >> >>" % (W, H),
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _tex_line(text: str, x: float, y: float, size: float, spacing: float = 0.0) -> bytes:
    """One TJ: each accent kerned over the following letter, on the baseline."""
    for word, tex in NAMES.items():
        text = text.replace(word, tex)
    parts, run = [], b""
    shift = (LETTER - ACCENT) / 2
    for char in text:
        if char in ACCENTS:
            parts += [b"(%s)" % run, b"%d" % -shift, b"(%s)" % ACCENTS[char], b"%d" % (shift + ACCENT)]
            run = b""
        else:
            run += char.encode("latin-1").replace(b"(", b"\\(").replace(b")", b"\\)")
    parts.append(b"(%s)" % run)
    return b"BT /F1 %.1f Tf %.3f Tw 1 0 0 1 %.2f %.2f Tm [%s] TJ ET\n" % (size, spacing, x, y, b" ".join(parts))


def _set(text: str, y: float, size: float, leading: float, indent: float = 0.0,
         hang: float = 0.0) -> tuple[bytes, float]:
    """Typeset a justified paragraph (fixed-width letters, Tw glue)."""
    advance = LETTER * size / 1000
    lines, words = [], text.split()
    while words:
        room = MEASURE - (indent if not lines else hang)
        count = 1
        while count < len(words) and len(" ".join(words[:count + 1])) * advance <= room:
            count += 1
        lines.append(" ".join(words[:count]))
        words = words[count:]
    ops = b""
    for n, line in enumerate(lines):
        x = LEFT + (indent if n == 0 else hang)
        room = MEASURE - (indent if n == 0 else hang)
        gaps = line.count(" ")
        spacing = (room - len(line) * advance) / gaps if n < len(lines) - 1 and gaps else 0.0
        ops += _tex_line(line, x, y, size, spacing)
        y -= leading
    return ops, y


def _fast_path(data: bytes):
    pdf = pypdfium2.PdfDocument(data)
    try:
        page = pdf[0]
        text_page = page.get_textpage()
        text = text_page.get_text_bounded()
        text_page.close()
        width, height = page.get_size()
        return text, _simple_text(page, text, width, height, 1, _running_margins(pdf))
    finally:
        pdf.close()


def _prose_page() -> bytes:
    return b"".join(_tex_line(line, LEFT, 760 - 12 * n, 10) for n, line in enumerate(PROSE))


def test_baseline_tex_accents_skip_the_pdfium_fast_path_and_compose():
    plain = _pdf(b"".join(_tex_line(line.replace("ő", "o").replace("á", "a").replace("ö", "o")
                                    .replace("é", "e").replace("š", "s").replace("ř", "r"), LEFT, 760 - 12 * n, 10)
                          for n, line in enumerate(PROSE)))
    assert _fast_path(plain)[1] is not None  # the same page without accents is simple

    data = _pdf(_prose_page())
    text, simple = _fast_path(data)
    assert "Erd˝os" in text and "Tur´an" in text  # PDFium really reads them apart
    assert simple is None
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page = pdf.pages[0]
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    assert layout["text"].split() == " ".join(PROSE).split(), layout["text"]


def test_wrapped_reference_starting_with_a_number_is_no_footnote_and_entries_stay_whole():
    ops, y = b"", 760.0
    for paragraph in BODY:
        chunk, y = _set(paragraph, y, 10, 12, indent=15)
        ops += chunk
    y = H * .40  # the references sit in the bottom part of the page
    ops += _tex_line("References", LEFT, y, 10)
    y -= 16
    for entry in REFERENCES:
        chunk, y = _set(entry, y, 8, 10, hang=14)
        ops += chunk
        y -= 2
    with pdfplumber.open(io.BytesIO(_pdf(ops))) as pdf:
        page = pdf.pages[0]
        lines = page.extract_text().splitlines()
        assert "48 (1941), 436-452." in lines  # the wrapped line opens with "48"
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)

    assert layout["footnotes"] == [], layout["footnotes"]
    texts = [block["text"] for block in layout["blocks"]]
    assert texts == [*BODY, "References", *REFERENCES], texts


def test_small_type_note_after_a_finished_sentence_is_still_a_footnote():
    ops, y = b"", 760.0
    chunk, y = _set(BODY[0], y, 10, 12, indent=15)
    ops += chunk + b"BT /F1 6 Tf 1 0 0 1 %.2f %.2f Tm (1) Tj ET\n" % (LEFT + 200, y + 16)
    y = H * .20
    ops += _tex_line("A caption in small type that ends its sentence.", LEFT, y, 8)
    ops += _tex_line("1 The cafe was the Abbazia on the Oktogon.", LEFT, y - 10, 8)
    with pdfplumber.open(io.BytesIO(_pdf(ops))) as pdf:
        page = pdf.pages[0]
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    assert [note["label"] for note in layout["footnotes"]] == ["1"], layout
