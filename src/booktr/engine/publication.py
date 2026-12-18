"""Verify the compiled document before it can replace the reader's last PDF."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from pathlib import Path

from ..errors import BookTrError
from .checkpoints import fingerprint
from .document import NOTE_TOKEN
from .validation import source_entries


def _hash(path: Path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _rtl(c):
    return unicodedata.bidirectional(c) in ("R", "AL", "AN")


def _single_clusters(text):
    """Collapse a mark cluster with no precomposed form repeated after itself.

    A letter with marks that has no precomposed glyph ("ō̆", Greek with a
    scansion mark) is printed by Typst as a base glyph plus mark glyphs, and
    both the base's /ActualText and the mark's ToUnicode carry the whole
    cluster, so PDF text extraction reads "ō̆ō̆" for one printed "ō̆". Applied to
    the manuscript and the printed text alike, so nothing real is hidden.

    Indic syllables (Devanagari "प्रा", "क्षे") behave the same way: Typst's
    subset ToUnicode maps a conjunct or vowel-sign glyph reused later to the
    whole syllable it first printed, so extraction reads "प्राप्रा". A syllable
    is a letter with its vowel signs and marks (spacing ones included) and any
    consonant joined to it by a virama.
    """
    clusters = []
    for c in unicodedata.normalize("NFD", text):
        if clusters and (unicodedata.category(c).startswith("M") or c in "\u200c\u200d"
                         or (unicodedata.combining(clusters[-1][-1]) == 9
                             and unicodedata.category(c) == "Lo")):
            clusters[-1] += c
        else:
            clusters.append(c)
    return "".join(c for i, c in enumerate(clusters)
                   if not (i and len(c) > 1 and c == clusters[i-1]
                           and len(unicodedata.normalize("NFC", c)) > 1))


def _characters(text):
    # Ignore discretionary hyphens and smart punctuation. Normalize ligatures
    # and superscript digits before comparing printed prose, dates and figures.
    # PDF text extraction returns Hebrew/Arabic runs in visual order and may
    # split ligatures in reverse; those letters are compared by _rtl_letters.
    return "".join(c for c in unicodedata.normalize("NFKC", _single_clusters(text)).casefold()
                   if c.isalnum() and not _rtl(c))


def _rtl_letters(text):
    """Right-to-left letters independent of their logical or visual order."""
    return Counter(c for c in unicodedata.normalize("NFKC", _single_clusters(text)).casefold()
                   if c.isalnum() and _rtl(c))


def _targets(ids):
    # Printed numbering may restart in the source. Compare the actual relation
    # (1, 2, 1, 3, 3) independent of source page IDs and localized label text.
    order = {}
    return [order.setdefault(key, len(order)) for key in ids]


def _check_notes(path, references):
    import pdfplumber
    from .ingest import _note_annotations

    with pdfplumber.open(path) as pdf:
        links = _note_annotations(pdf)
        actual = [link for page in links.values() for link in page if "note_id" in link]
        first = set()
        for index, annotations in links.items():
            for link in annotations:
                target = link.get("note_id")
                if not target or target in first:
                    continue
                first.add(target)
                # A long preceding note can push the next note onto a later
                # page. A definition can never precede its first reference.
                if link["note_source_page"] < index + 1:
                    raise BookTrError("typeset", "Footnote printed before its first reference")
    expected = _targets(references)
    if (_targets(link["note_id"] for link in actual) != expected
            or [link["note_label"] for link in actual] != [str(i+1) for i in expected]):
        raise BookTrError("typeset", "Rendered footnote link targets differ from the original")


def _matches_reflow(pages, body, notes):
    """Each page prints a slice of the prose followed by a slice of the notes.

    A note may span several pages. Track possible cuts at each page boundary
    when the first characters of a note could also belong to the body. The
    total length read determines the note offset from the body offset.
    """
    positions = {0}
    consumed = 0
    for page in pages:
        following = set()
        for start in positions:
            note_start = consumed - start
            prefix = 0
            while (prefix < len(page) and start + prefix < len(body)
                   and page[prefix] == body[start+prefix]):
                prefix += 1
            if prefix == len(page):
                following.add(start + prefix)
            if note_start < len(notes):
                # Try only boundaries where the next note character occurs.
                first = notes[note_start]
                cut = page.find(first, max(0, len(page) - len(notes) + note_start), prefix+1)
                while cut >= 0:
                    if notes.startswith(page[cut:], note_start):
                        following.add(start + cut)
                    cut = page.find(first, cut+1, prefix+1)
        if not following:
            return False
        positions = following
        consumed += len(page)
    return consumed == len(body) + len(notes) and len(body) in positions


def _assets(book):
    if book.get("cover"):
        yield book["cover"]
    for asset in book.get("images", []):
        if asset.get("role") not in ("scan_background", "cover_artwork"):
            yield asset


def _preview(image):
    """Compare visible ink, ignoring the matte of fully transparent pixels."""
    from PIL import Image

    preview = image.resize((48, 48)).convert("RGBA")
    white = Image.new("RGBA", preview.size, "white")
    return Image.alpha_composite(white, preview).convert("RGB")


def _check_art(obj, asset, directory):
    from PIL import Image, ImageChops, ImageStat

    with Image.open(directory / asset["path"]) as picture:
        x0, y0, x1, y1 = obj.get_bounds()
        if (y1 <= y0 or x1 <= x0
                or abs((x1 - x0) * picture.height / ((y1 - y0) * picture.width) - 1) > .02):
            raise BookTrError("typeset", f"Distorted illustration: {asset['id']}")
        original = _preview(picture)
        size = picture.size
    # PDFium renders the placed image at its pixel size but rounds the
    # bitmap outwards from the fractional page position: an 80x16 badge
    # comes back 81x17 with a transparent fringe and a 4x2 swatch 5x3,
    # which shifts small pictures by a large share of their size. Render
    # an upright image on the asset's own pixel grid instead; the colour
    # space, masks and decoding still go through PDFium's renderer.
    import pypdfium2 as pdfium

    matrix = obj.get_matrix()
    upright = matrix.a > 0 and matrix.d > 0 and not matrix.b and not matrix.c
    if upright:
        obj.set_matrix(pdfium.PdfMatrix(size[0], 0, 0, size[1], 0, 0))
    try:
        bitmap = obj.get_bitmap(render=True)
    finally:
        if upright:
            obj.set_matrix(matrix)
    with bitmap.to_pil() as picture:
        rendered = _preview(picture)
    # PDF decoders can differ slightly on JPEG colors and antialiasing.
    difference = ImageStat.Stat(ImageChops.difference(original, rendered))
    if max(difference.mean) > 12:
        raise BookTrError("typeset", f"Unexpected illustration at {asset['id']}")


def title_page_entries(book):
    """Fold a matching printed title and byline into the generated title page."""
    if not book.get("chapters") or book.get("cover"):
        return []
    first = book["chapters"][0]
    paragraphs = first.get("paragraphs", [])
    if (first.get("heading") or not 1 <= len(paragraphs) <= 3
            or any(p.get("source_pages") != [1] or len(p.get("text", "")) > 100
                   or NOTE_TOKEN.search(p["text"]) for p in paragraphs)
            or any(a["source_page"] == 1 for a in book.get("images", []))
            or paragraphs[0]["text"].strip().casefold() != book.get("title", "").strip().casefold()):
        return []
    return [p["id"] for p in paragraphs]


def _mark_clusters(text):
    """Whether a letter carries a combining mark that has no precomposed form.

    Typst draws "ə̃", "r̥" or "ẹ́" as a base glyph plus mark glyphs. Its PDF
    gives each glyph one ToUnicode entry, the whole cluster it first printed,
    so a tilde reused under another letter reads as "ə̃" again and every
    reader (PDFium included) prints stray letters beside the real ones.
    """
    clusters = unicodedata.normalize("NFC", text)
    return any(unicodedata.category(c) in ("Mn", "Me")
               and unicodedata.category(clusters[i - 1]) in ("Ll", "Lu", "Lt", "Lm")
               for i, c in enumerate(clusters) if i)


_UNMAPPED_GLYPH = re.compile(r"\(cid:\d+\)")


def _reading_text(reader, page, index):
    from .document import _line_text, _lines, _marks_of
    from .ingest import with_actual_text

    # One pdfplumber document serves every page: reopening the output per
    # page walks its whole page tree each time, quadratic in a long book.
    plumbed = reader.pages[index]
    try:
        chars = with_actual_text(page, plumbed.chars)
    finally:
        plumbed.close()
    # A zero-advance mark glyph draws only its marks, whatever letters its
    # ToUnicode entry or /ActualText span repeats; its base glyph prints the
    # letter once.
    chars = [{**char, "text": marks} if (marks := _marks_of(char)) else char for char in chars]
    # Typst maps each glyph to the cluster it first printed, so the second
    # glyph of a shaped cluster (a Thai or Devanagari vowel mark) has no
    # ToUnicode entry and pdfminer reads "(cid:N)". Its text is already on
    # the base glyph; dropping it can only lose letters, which still fail.
    chars = [char for char in chars if not _UNMAPPED_GLYPH.fullmatch(char["text"])]
    # BookTr typesets Czech (lang "cs"): every paragraph has a left-to-right
    # base direction, even a line that is mostly a Hebrew quotation.
    return "\n".join(_line_text(line) for line in _lines(chars, ltr_base=True))


def audit(path, book, final, *, directory=None):
    import pypdfium2 as pdfium

    expected, references = [], []
    note_ids = {note["id"] for note in book.get("footnotes", [])}
    labels = {}

    def number(match):
        references.append(match[1])
        return labels.setdefault(match[1], str(len(labels) + 1))

    duplicate = title_page_entries(book)[:1]
    for key, original in source_entries(book).items():
        if key in duplicate or key in note_ids or original.strip().casefold() == "[illustration]":
            continue
        expected.append(NOTE_TOKEN.sub(number, final[key]))
    pages, figures, captions, rtl = [], 0, 0, Counter()
    assets = list(_assets(book))
    document = pdfium.PdfDocument(path)
    reader = None
    try:
        for index in range(len(document)):
            page = document[index]
            try:
                text = page.get_textpage()
                try:
                    printed = text.get_text_bounded().rstrip()
                    # A run Typst could not wrap is clipped at the paper edge;
                    # signs (an underscore answer line) escape the text check.
                    width, height = page.get_size()
                    whole = text.get_text_bounded(-1, -1, width + 1, height + 1)
                    if len("".join(text.get_text_range().split())) > len("".join(whole.split())):
                        raise BookTrError("typeset", f"Text runs off page {index + 1}")
                    if (any(unicodedata.bidirectional(c) in ("R", "AL") for c in printed)
                            or _mark_clusters(printed)):
                        # PDFium reorders a line with Hebrew/Arabic by its own
                        # guess and can reverse the Czech words around a quote.
                        # Read such pages in reading order, as ingest does.
                        # It also reads a reused mark glyph as its stale
                        # cluster ("[ɛ̃]" -> "[ɛə̃]"); glyph by glyph, a mark
                        # adds only its marks.
                        if reader is None:
                            import pdfplumber

                            reader = pdfplumber.open(path)
                        printed = _reading_text(reader, page, index).rstrip()
                    number = index - int(bool(book.get("cover")))
                    if number > 0:
                        printed = printed.removesuffix(str(number))
                    pages.append(_characters(printed))
                    rtl.update(_rtl_letters(printed))
                finally:
                    text.close()
                for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=15):
                    if figures >= len(assets):
                        raise BookTrError("typeset", "Unexpected image in rendered PDF")
                    asset = assets[figures]
                    _check_art(obj, asset, directory or path.parent)
                    if ident := asset.get("caption_id"):
                        caption = final[ident]
                        numbered = NOTE_TOKEN.sub(lambda m: labels[m[1]], caption)
                        if _characters(numbered) not in pages[-1]:
                            raise BookTrError("typeset", f"Missing illustration caption: {ident}")
                        captions += 1
                    figures += 1
            finally:
                page.close()
    finally:
        if reader is not None:
            reader.close()
        document.close()
    if not pages or figures != len(assets):
        raise BookTrError("typeset", "Rendered illustration count differs from the source")
    original = _characters("".join(expected))
    count = sum(map(len, pages)) + sum(rtl.values())
    if references:
        _check_notes(path, references)
        printed_notes = "".join(label + final[ident] for ident, label in labels.items())
        notes = _characters(printed_notes)
        matches = _matches_reflow(pages, original, notes)
        matches = matches and rtl == _rtl_letters("".join(expected) + printed_notes)
    else:
        matches = "".join(pages) == original and rtl == _rtl_letters("".join(expected))
    if not matches:
        raise BookTrError("typeset", "Rendered PDF text differs from the reviewed manuscript")
    return {"pages": len(pages), "images": figures, "captions": captions, "characters": count,
            "footnotes": len(set(references)), "links": len(references)}


def compile_checked(job, book, final, source, pdf, compiler):
    """Skip an exact reprint only if the PDF, source and every image still match."""
    digest = hashlib.sha256(b"publication-v5\0" + source.read_bytes())
    for image in _assets(book):
        digest.update(_hash(job.dir / image["path"]).encode())
    signature = digest.hexdigest()
    manuscript = fingerprint(book, final)
    if job.exists("publication.json") and pdf.is_file():
        try:
            last = job.read_json("publication.json")
            if (isinstance(last, dict) and last.get("input_sha256") == signature
                    and last.get("pdf_sha256") == _hash(pdf)):
                if last.get("manuscript_sha256") != manuscript:
                    # The rendered source, images and checked PDF are identical
                    # to the previous publication. Register the current text too.
                    job.write_json("publication.json", {**last, "manuscript_sha256": manuscript})
                return
        except (ValueError, OSError):
            pass
    compiler(source, pdf)
    checks = audit(pdf, book, final)
    job.write_json("publication.json", {"input_sha256": signature, "pdf_sha256": _hash(pdf),
                                        "manuscript_sha256": manuscript, **checks})
