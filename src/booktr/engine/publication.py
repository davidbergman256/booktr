"""Verify the compiled document before it can replace the reader's last PDF."""
from __future__ import annotations

import hashlib
import unicodedata
from itertools import accumulate
from pathlib import Path

from ..errors import BookTrError
from .checkpoints import fingerprint
from .contents import contents_rows
from .document import NOTE_TOKEN, display_text
from .validation import source_entries


def _hash(path: Path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _characters(text):
    # Ignore discretionary hyphens and smart punctuation. Normalize ligatures
    # and superscript digits before comparing printed prose, dates and figures.
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def _printed_characters(text, folio):
    printed = text.rstrip()
    return _characters(printed.removesuffix(str(folio)) if folio > 0 else printed)


def _check_combining_marks(path, affected, pages, offset):
    """Reconstruct overprinted combining glyphs from their physical advances.

    PDFium may expand the entire cluster once per glyph. Only use the independent
    reading on pages that contain a zero-advance mark mapped to its base too.
    A second printed letter has its own advance and must never be collapsed.
    """
    import pdfplumber

    with pdfplumber.open(path, pages=[i + 1 for i in affected]) as pdf:
        for page in pdf.pages:
            letters = []
            changed = False
            previous = None
            for glyph in page.chars:
                value = glyph["text"]
                if (previous and previous["adv"] > 0 and glyph["adv"] == 0
                        and previous["x0"] <= glyph["x0"] <= previous["x1"]
                        and glyph["fontname"] == previous["fontname"]
                        and abs(glyph["top"] - previous["top"]) < glyph["size"]
                        and len(value) > 1 and previous["text"] in (value[0], value)
                        and all(unicodedata.combining(c) for c in value[1:])):
                    value = "" if previous["text"] == value else value[1:]
                    changed = True
                letters.append(value)
                previous = glyph
            if changed:
                index = page.page_number - 1
                pages[index] = _printed_characters("".join(letters), index + offset)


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


def _reflow_boundaries(pages, body, notes):
    """Each page prints a slice of the prose followed by a slice of the notes.

    A note may span several pages. Track possible cuts at each page boundary
    when the first characters of a note could also belong to the body. The
    total length read determines the note offset from the body offset.
    """
    history = []
    positions = {0}
    consumed = 0
    for page in pages:
        following = {}
        for start in positions:
            note_start = consumed - start
            prefix = 0
            while (prefix < len(page) and start + prefix < len(body)
                   and page[prefix] == body[start+prefix]):
                prefix += 1
            if prefix == len(page):
                following[start + prefix] = start
            if note_start < len(notes):
                # Try only boundaries where the next note character occurs.
                first = notes[note_start]
                cut = page.find(first, max(0, len(page) - len(notes) + note_start), prefix+1)
                while cut >= 0:
                    if notes.startswith(page[cut:], note_start):
                        following[start + cut] = start
                    cut = page.find(first, cut+1, prefix+1)
        if not following:
            return None
        history.append(following)
        positions = following
        consumed += len(page)
    end = len(body)
    if consumed != end + len(notes) or end not in positions:
        return None
    # Follow a complete, verified layout backwards. A greedy split can
    # mistake the beginning of a footnote for the end of a paragraph.
    ends = []
    for previous in reversed(history):
        ends.append(end)
        end = previous[end]
    return ends[::-1]


def _entry_pages(entries, ends):
    """Intersect normalized manuscript spans with physical PDF pages."""
    result = {}
    start = index = 0
    for key, text in entries.items():
        end = start + len(text)
        while index < len(ends) and ends[index] <= start:
            index += 1
        page = index
        while page < len(ends) and (ends[page-1] if page else 0) < end:
            if key and text and (not page or ends[page] > ends[page-1]):
                result.setdefault(key, []).append(page + 1)
            page += 1
        start = end
    return result


def _assets(book):
    if book.get("cover"):
        yield book["cover"]
    for asset in book.get("images", []):
        if asset.get("role") not in ("scan_background", "cover_artwork"):
            yield asset


def _preview(image):
    """Compare visible ink, ignoring the matte of fully transparent pixels."""
    from PIL import Image

    # Fractional placement can give a PDFium bitmap a transparent border.
    # Sample the same visible extent at every font size.
    bounds = image.getbbox() if image.mode == "RGBA" else None
    preview = image.resize((48, 48), box=bounds).convert("RGBA")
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
    bitmap = obj.get_bitmap(render=True)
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


def audit(path, book, final, *, directory=None, simple=None):
    import json
    import pypdfium2 as pdfium

    if simple is None:
        # External verification can use the layout receipt only for these exact bytes.
        receipt = (directory or path.parent) / "publication.json"
        try:
            saved = json.loads(receipt.read_bytes())
            simple = (saved.get("simple") is True and saved.get("pdf_sha256") == _hash(path)
                      and saved.get("manuscript_sha256") == fingerprint(book, final))
        except (OSError, ValueError, AttributeError):
            simple = False

    expected, references = {}, []
    image_pages = {}
    note_ids = {note["id"] for note in book.get("footnotes", [])}
    labels = {}

    def number(match):
        references.append(match[1])
        return labels.setdefault(match[1], str(len(labels) + 1))

    pages, figures, captions = [], 0, 0
    combining = []
    assets = list(_assets(book))
    contents = {} if simple else contents_rows(book, final)[1]
    offset = int(book.get("layout") == "article") - int(bool(book.get("cover")))
    document = pdfium.PdfDocument(path)
    try:
        # Check printed folios against actual PDF destinations at this font size.
        folios = {}
        for _, target in contents.values():
            if target:
                dest = pdfium.raw.FPDF_GetNamedDestByName(document, f"sec-{target}".encode())
                page_index = pdfium.raw.FPDFDest_GetDestPageIndex(document, dest) if dest else -1
                if page_index < 0:
                    raise BookTrError("typeset", f"Missing contents destination for {target}")
                folios[target] = str(page_index + offset)
        duplicate = title_page_entries(book)[:1] if book.get("show_title", True) else ["book-title"]
        for key, original in source_entries(book).items():
            if key in duplicate or key in note_ids or original.strip().casefold() == "[illustration]":
                continue
            text = final[key]
            if key in contents:
                title, target = contents[key]
                text = title + (folios[target] if target else "")
            expected[key] = _characters(NOTE_TOKEN.sub(number, display_text(text)))
        for index in range(len(document)):
            page = document[index]
            try:
                text = page.get_textpage()
                try:
                    printed = text.get_text_bounded()
                    if any(map(unicodedata.combining, printed)):
                        combining.append(index)
                    pages.append(_printed_characters(printed, index + offset))
                finally:
                    text.close()
                for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=15):
                    if figures >= len(assets):
                        raise BookTrError("typeset", "Unexpected image in rendered PDF")
                    asset = assets[figures]
                    _check_art(obj, asset, directory or path.parent)
                    image_pages[asset['id']] = index + 1
                    if not simple and (ident := asset.get("caption_id")):
                        caption = final[ident]
                        numbered = NOTE_TOKEN.sub(lambda m: labels[m[1]], display_text(caption))
                        if _characters(numbered) not in pages[-1]:
                            raise BookTrError("typeset", f"Missing illustration caption: {ident}")
                        captions += 1
                    figures += 1
            finally:
                page.close()
    finally:
        document.close()
    if not pages or figures != len(assets):
        raise BookTrError("typeset", "Rendered illustration count differs from the source")
    note_entries = {key: _characters(label + display_text(final[key])) for key, label in labels.items()}
    if references:
        if simple:
            expected[None] = _characters("Poznámky")
            expected.update(note_entries)
            note_entries.clear()
        else:
            _check_notes(path, references)

    body = "".join(expected.values())
    notes = "".join(note_entries.values())

    def boundaries():
        if notes:
            return _reflow_boundaries(pages, body, notes)
        if "".join(pages) == body:
            return list(accumulate(map(len, pages)))

    ends = boundaries()
    if ends is None and combining:
        _check_combining_marks(path, combining, pages, offset)
        ends = boundaries()
    if ends is None:
        raise BookTrError("typeset", "Rendered PDF text differs from the reviewed manuscript")
    entry_pages = _entry_pages(expected, ends)
    if notes:
        note_ends = [total - end for total, end in zip(accumulate(map(len, pages)), ends)]
        entry_pages.update(_entry_pages(note_entries, note_ends))
    if duplicate and "book-title" in entry_pages:
        entry_pages[duplicate[0]] = entry_pages["book-title"]
    count = sum(map(len, pages))
    return {"entry_pages": entry_pages, "image_pages": image_pages,
            "pages": len(pages), "images": figures, "captions": captions, "characters": count,
            "footnotes": len(set(references)), "links": 0 if simple else len(references),
            **({"simple": True} if simple else {})}


def compile_checked(job, book, final, source, pdf, compiler, *, simple=False):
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
                if last.get("manuscript_sha256") != manuscript or "entry_pages" not in last:
                    checks = audit(pdf, book, final, simple=simple)
                    job.write_json("publication.json", {**last, **checks, "manuscript_sha256": manuscript})
                return
        except (ValueError, OSError):
            pass
    compiler(source, pdf)
    checks = audit(pdf, book, final, simple=simple)
    job.write_json("publication.json", {"input_sha256": signature, "pdf_sha256": _hash(pdf),
                                        "manuscript_sha256": manuscript, **checks})
