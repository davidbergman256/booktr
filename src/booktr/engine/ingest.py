"""Extract book geometry, original art and note provenance.

PDFium stays on one thread. OCR works from persisted page images in parallel;
a long scanned book never accumulates every rendered page in memory.
"""
from __future__ import annotations

import ctypes
import functools
import hashlib
import io
import json
import logging
import mmap
import re
import statistics
import unicodedata
from collections import Counter
from pathlib import Path

from ..errors import PDFIUM_LOCKED, BookTrError
from .checkpoints import checkpoint_key, fingerprint, model_settings
from .document import (NOTE_TOKEN, REF_TOKEN, SCHEMA_VERSION, _SPACING_ACCENTS, _join_lines, _lines, extract_layout,
                       extract_oriented_layout, folio_number, footnote_id, head_folio, margin_key, note_tokens, spread_gutter, text_orientation,
                       to_text_frame, undecodable_share, vertical_writing, with_line_boxes,
                       without_running_margins)
from .decrypt import CRYPT_FILTER, decrypted_copy
from .fontsubst import open_layout_pdf
from .legacy_encoding import has_legacy_words, looks_garbled
from .visibility import _white, hidden_pictures, ocg_states, pdfium_text_may_hide, picture_key, reader_page

log = logging.getLogger("booktr.ingest")
# Extraction 10 shipped in v0.3.0. Extraction 11 rereads every book:
# - OCR: tiled, striped and sparse image pages, pages whose text layer is
#   invisible, undecodable or mis-encoded, pictures of print on native pages
#   and lettering converted to outlines (also under a live print header,
#   footer or folio, and per page beside a native notice page or note); MRC
#   stencil layers belong to the scan; huge pages render within a pixel budget;
#   scans fed sideways or upside down are turned upright for OCR.
# - native text: only what a viewer shows (layers, clips, covers, whiteout,
#   watermarks, echoes, reflections), read in order (columns, two-up sheets,
#   parallel texts, RTL, CJK, backwards lines), decoded (ActualText, symbol,
#   legacy, CID, Type3 and TeX math-extension fonts, ligatures, accents)
#   and grouped (verse, tables, maths, quotes, sidebars, dialogue,
#   redactions, page turns).
# - furniture and notes: running heads and folios (a bold or foot-folioed
#   top number stays a heading; a running head on a page of tiny diagram
#   labels is still furniture), note rules (a table rule or a framed
#   figure opening a column continues no finished note), notes only at the
#   foot of a column and never in heading-size type, labels and endnote links.
# - pictures: page backgrounds, panels (plain frames round any text too),
#   plates, diagram labels (with the diagram's title and long code-list
#   entries), initials, gutter strips, cell grids and folio badges; pictures
#   sliced into bands or tiles are joined; rotated and CropBox-offset pages.
# - files: FreeText and form-field text, XFA shells, damaged or cut-off
#   cross-reference data (encrypted ones too), joined PDFs and per-stream
#   crypt filters.
EXTRACTION_VERSION = 11

# Share of visible glyphs without a character mapping that makes the native
# text layer unusable. A few unmapped math symbols do not.
UNDECODABLE_SHARE = .1
MIN_TEXT_CHARS = 50
RENDER_SCALE = 160 / 72
# Pixel budget of one rendered page or crop. 160 dpi stays for book pages up
# to A3; a poster, banner or mis-sized scan is rendered coarser, so an OCR
# request stays far below the API's 50 MB request cap (vision models downscale
# to about 2048 px anyway) and a 200-inch page cannot exhaust the RAM.
RENDER_MAX_PIXELS = 6_000_000
RENDER_MAX_SIDE = 4096
# Pixel budget of one extracted picture. Book art and 600 dpi page scans keep
# their native resolution; a 2400 dpi plotter export or a 200 Mpx phone photo
# is rendered smaller (still several hundred dpi where it is printed). PDFium
# (Edge) blacks out part of a 400 Mpx picture, MuPDF refuses it, and PIL and
# the decoded bitmap would need gigabytes of RAM.
IMAGE_MAX_PIXELS = 24_000_000
IMAGE_MAX_SIDE = 16384
# Side of the page size (A4, in points) that drawing thresholds are tuned for.
REFERENCE_PAGE_SIDE = (595 * 842) ** .5
OCR_SYSTEM = """[OCR] Transcribe this original book page faithfully; never translate or invent text.
Return one JSON object:
{"blocks":[{"type":"paragraph|heading", "text":"verbatim text", "bbox":[left,top,right,bottom]}],
 "footnotes":[{"key":"note-1", "label":"original marker", "text":"complete original note body", "bbox":[left,top,right,bottom]}],
 "footnote_continuations":[{"text":"continued original note from the previous page"}],
 "figures":[{"bbox":[left,top,right,bottom]}], "decorative_cover": false}
Preserve every paragraph, quotation, caption and footnote; join line-wrap hyphens.
Copy every letter with its exact accents and diacritics (macrons, dots below,
carons, apostrophe-like ʿ ʾ); never normalize or drop one.
Drop running headers, footers, and standalone page numbers.
Heading means a genuine chapter title, never shouted dialogue.
A note definition is its physical printed entry, not each reference in the prose.
Return exactly one footnotes record per printed definition. If the same definition
is referenced several times, reuse its key at every reference and include its body once.
Give each physical definition a unique key, even when printed markers restart
(two separately printed notes labeled 1). Separate identical entries at distinct
printed locations remain separate definitions. Include each definition's original bbox.
At each reference write [[FN:note key]] in its exact text position, matching that note.
If a reference's note is not printed on this page (endnotes, or a note on a missing
page), write [[REF:printed marker]] there instead, e.g. [[REF:1]], and add no footnotes record.
Extract its complete body separately in footnotes, excluding its printed marker.
If a bottom note continues from the preceding page without a new printed marker,
put its text in footnote_continuations, never body prose and never invent a marker.
All block, footnote and figure coordinates are integers 0..1000 relative to the page, origin top left.
Include ONLY visible artwork, photographs or diagrams; never prose or a whole text page.
A whole page may be a figure only if it actually consists of artwork.
Set decorative_cover to true ONLY on page one for a designed front cover with
artwork and only title, author or publisher lettering. Never for an opening
chapter, front matter, a contents page, a caption, or any page with body prose.
For a cover, transcribe its lettering in blocks but omit figures.
Do not transcribe lettering inside artwork as body text; preserve captions.
An empty page has empty arrays. Return JSON only."""

ANCHOR_SYSTEM = """[OCR_ANCHORS] Locate original footnote references in this visual PDF page.
The supplied numbered blocks contain exact extracted original prose. Preserve every
letter, space and punctuation. Replace each printed note marker with [[FN:note id]]
using the supplied note IDs, labels, and original bodies. Printed labels may restart;
identify each note from its position and body. Do not translate or rewrite prose.
Markers already expressed as [[FN:...]] must remain unchanged. Every supplied note
must be referenced. Return {"blocks":{"0":"exact block with inserted note tokens",...}}.
Return every supplied block; change only printed reference markers."""


def _asset_hash(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def _oversized(path: Path) -> bool:
    """A picture over the extraction budget, from an older job (header only)."""
    from PIL import Image

    try:
        with Image.open(path) as picture:
            width, height = picture.size
    except Image.DecompressionBombError:
        return True
    return width * height > IMAGE_MAX_PIXELS * 1.01 or max(width, height) > IMAGE_MAX_SIDE + 1


def _page_valid(page: object, directory: Path, expected_index: int) -> bool:
    if (not isinstance(page, dict) or page.get("schema_version") != SCHEMA_VERSION
            or page.get("index") != expected_index or not isinstance(page.get("blocks"), list)
            or not isinstance(page.get("footnotes"), list) or not isinstance(page.get("images"), list)):
        return False
    try:
        assets = list(page["images"])
        if page.get("cover"):
            assets.append(page["cover"])
        for asset in assets:
            path = Path(asset["path"])
            if path.is_absolute() or ".." in path.parts or path.parts[:1] != ("assets",):
                return False
            destination = directory / path
            if not destination.is_file() or destination.stat().st_size == 0:
                return False
            if asset.get("role") != "scan_background" and _oversized(destination):
                return False  # extracted before IMAGE_MAX_PIXELS: extract again
            if destination.suffix == ".jpg" and _has_icc(destination.read_bytes()):
                return False  # passed through with a stray profile before the fix
            if "asset_hashes" in page:
                # A different, well-formed picture would pass Image.verify().
                if page["asset_hashes"].get(asset["path"]) != _asset_hash(destination):
                    return False
                continue
            # A broken PNG is as unusable as a missing one. verify() does not
            # decode the full-resolution raster into memory.
            from PIL import Image

            with Image.open(destination) as picture:
                picture.verify()
        note_ids = {note["id"] for note in page["footnotes"]}
        if len(note_ids) != len(page["footnotes"]):
            return False
        if any(not isinstance(note["text"], str) or not note["text"].strip() for note in page["footnotes"]):
            return False
        for block in page["blocks"]:
            if not isinstance(block["text"], str) or not set(note_tokens(block["text"])).issubset(note_ids | set(page.get("external_footnotes", []))):
                return False
        for continuation in page.get("footnote_continuations", []):
            if not continuation.get("id") or not isinstance(continuation.get("text"), str) or not continuation["text"].strip():
                return False
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def artifacts_valid(job) -> bool:
    """Check resumable metadata and all linked source artwork before reusing it."""
    try:
        pages = job.read_json("pages.json")
        if not isinstance(pages, list):
            return False
        known_notes = {note["id"] for page in pages for note in page.get("footnotes", [])}
        return bool(isinstance(pages, list) and pages and all(
            _page_valid(page, job.dir, index) and set(page.get("external_footnotes", [])).issubset(known_notes)
            and {c["id"] for c in page.get("footnote_continuations", [])}.issubset(known_notes)
            for index, page in enumerate(pages, start=1)
        ))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def _running_margins(pdf) -> set[str]:
    """Find recurring short margin lines without a second character parse."""
    counts = Counter()
    # Folios printed in a page's margin bands, and the text that shares a
    # line with one: the current chapter title in a recto running head.
    folios: dict[int, set[int]] = {}
    headed: list[tuple[int, int, str]] = []
    # Each band run's place on its page: (page, band, bottom, top, key).
    placed: list[tuple[int, str, float, float, str]] = []
    for index in range(len(pdf)):
        page = pdf[index]
        text_page = page.get_textpage()
        try:
            width, height = page.get_size()
            # Bounded text is in user space: shift the bands to the page box.
            ox, oy = page.get_bbox()[:2] if not page.get_rotation() else (0, 0)
            # A two-up sheet carries one running header per book page on a
            # shared baseline. Read each half too; spread_gutter splits them.
            spans = [(0, width)] + ([(0, width / 2), (width / 2, width)] if width >= height * 1.2 else [])
            bands = [("header", height * .915, height), ("footer", 0, height * .06)]
            regions = [(region, text_page.get_text_bounded(left=ox + left, bottom=oy + bottom,
                                                           right=ox + right, top=oy + top))
                       for left, right in spans
                       for region, bottom, top in bands]
            # A header often sets a constant book title at one end and the
            # current chapter at the other on one baseline. PDFium splits
            # such a line into separate runs; count each run on its own.
            runs = 0 if page.get_rotation() else text_page.count_rects(0, text_page.count_chars())
            for n in range(runs):
                left, bottom, right, top = text_page.get_rect(n)
                middle = (bottom + top) / 2 - oy
                region = next((region for region, low, high in bands if low <= middle <= high), None)
                if region:
                    text = text_page.get_text_bounded(left=left, bottom=bottom, right=right, top=top)
                    regions.append((region, text))
                    if "\n" not in text.strip() and top > bottom:
                        placed.append((index, region, bottom - oy, top - oy, margin_key(text)))
            seen = set()
            for region, text in regions:
                for line in text.splitlines():
                    key = margin_key(line)
                    if not key or len(key) > 120 or key == "#":
                        continue
                    if region == "footer" and re.match(r"^\s*(?:\d{1,3}|[*†‡§‖¶]+)[.)]?\s*\D", line):
                        continue  # repeated short author notes are still notes
                    seen.add(key)
                    # Front matter is paged in lowercase roman ("viii PREFACE").
                    folio = head_folio(line)
                    if folio is not None and len(key) <= 60 and len(key.split()) <= 10:
                        headed.append((index, folio, key))
                for line in text.splitlines():
                    if (number := folio_number(line)) is not None:
                        folios.setdefault(index, set()).add(number)
            counts.update(seen)
        finally:
            text_page.close()
            page.close()
    # A short document repeats its head on every page but the title page:
    # two of three pages is as much repetition as it can show.
    repeated = {key for key, count in counts.items()
                if count >= max(3, len(pdf) * .15) or count >= max(2, len(pdf) - 1)}
    for index, number, _key in headed:
        folios.setdefault(index, set()).add(number)
    # A recto head names the current chapter, so in a long book it recurs on
    # too few pages to pass the frequency test. Its folio still gives it
    # away: the number counts on with the pages around it.
    for index, number, key in headed:
        if any(number + step in folios.get(index + step, ()) for step in (-3, -2, -1, 1, 2, 3)):
            repeated.add(key)
    # A Word-style report sets the book title as the verso head and the
    # current chapter as the recto head, both on one baseline in one size,
    # with the folio elsewhere. Chapters of a page or two name their recto
    # head too rarely for the frequency test, but it takes the slot the
    # recurring head holds on other pages.
    slots = Counter((region, round(bottom), round(top)) for _index, region, bottom, top, key in placed
                    if key in repeated)
    slots = [slot for slot, count in slots.items() if count >= max(3, len(pdf) * .15)]
    for _index, region, bottom, top, key in placed:
        if key in repeated or not key or len(key) > 60 or len(key.split()) > 10 or key == "#":
            continue
        for band, low, high in slots:
            overlap = min(top, high) - max(bottom, low)
            tall, short = max(top - bottom, high - low), min(top - bottom, high - low)
            if band == region and overlap >= .6 * tall > 0 and tall <= short * 1.6:
                repeated.add(key)
                break
    return repeated


def _page_annots(page) -> list[dict]:
    """Read a page's annotations without following their reference graph.

    pdfplumber's Page.annots resolves every annotation recursively, with no
    visited set and no memo. Comment threads, popups, form fields and links
    point at each other (/Parent, /Popup, /IRT, /Kids, /P, action /Next,
    destinations into the outline tree): a loop recurses until Python gives
    up, and a reply thread whose entries are reached twice (by /IRT and by
    the popup's /Parent) grows exponentially, so ingest hangs while memory
    runs out. Only the shallow values callers use are kept (rectangle,
    subtype, text, flags, destination, the action's URI and destination),
    each resolved a bounded number of steps; pdfplumber then parses those
    into the usual positioned dictionaries.
    """
    from pdfminer.pdftypes import PDFObjRef
    from pdfminer.psparser import PSLiteral
    from pdfplumber.utils.exceptions import MalformedPDFException

    def shallow(value):
        for _ in range(8):  # a chain of bare references may itself loop
            if not isinstance(value, PDFObjRef):
                return value
            try:
                value = value.resolve()
            except (MalformedPDFException, RecursionError, KeyError, TypeError, ValueError):
                return None
        return None if isinstance(value, PDFObjRef) else value

    def scalar(value):
        value = shallow(value)
        return value if isinstance(value, (bytes, str, int, float, PSLiteral)) else None

    def text(value):
        value = shallow(value)
        return value if isinstance(value, (bytes, str)) else None

    def destination(value):
        """An explicit destination: a page reference followed by a fit name and numbers."""
        value = shallow(value)
        if isinstance(value, (bytes, str, PSLiteral)):
            return value  # a named destination
        if not isinstance(value, list) or len(value) > 8:
            return None
        resolved = []
        for item in value:
            if isinstance(item, PDFObjRef):
                target = shallow(item)
                if isinstance(target, dict):
                    if getattr(shallow(target.get("Type")), "name", None) != "Page":
                        return None  # an outline item or other non-page target
                    resolved.append(item)  # keep the page reference, as pdfplumber does
                    continue
                item = target
            if item is not None and not isinstance(item, (int, float, PSLiteral)):
                return None
            resolved.append(item)
        return resolved

    cleaned = []
    items = shallow(page.page_obj.annots)
    for item in items if isinstance(items, list) else []:
        annotation = shallow(item)
        if not isinstance(annotation, dict):
            continue
        rect = shallow(annotation.get("Rect"))
        rect = [shallow(v) for v in rect] if isinstance(rect, list) else []
        if len(rect) != 4 or not all(isinstance(v, (int, float)) for v in rect):
            continue
        kept = {"Rect": rect}
        for key in ("Type", "Subtype", "Contents", "T", "NM", "F"):
            value = (scalar if key in ("Type", "Subtype", "F") else text)(annotation.get(key))
            if value is not None:
                kept[key] = value
        if "Dest" in annotation:
            kept["Dest"] = destination(annotation["Dest"])
        action = shallow(annotation.get("A"))
        if isinstance(action, dict):
            kept["A"] = {key: value for key, value in (
                ("S", scalar(action.get("S"))), ("URI", text(action.get("URI"))),
                ("D", destination(action.get("D")))) if value is not None}
        cleaned.append(kept)
    original = page.page_obj.annots
    page.page_obj.annots = cleaned
    try:
        return [dict(a) for a in page.annots]
    except (MalformedPDFException, RecursionError, KeyError, TypeError, ValueError):
        return []
    finally:
        page.page_obj.annots = original


def _note_annotations(pdf) -> dict[int, list[dict]]:
    """Resolve original internal note links across pages, before reading prose."""
    pages = pdf.pages
    by_object = {page.page_obj.pageid: index for index, page in enumerate(pages)}
    annotations = {index: _page_annots(page) for index, page in enumerate(pages)}
    definitions: dict[int, list[dict]] = {}
    references = []
    for index, annots in annotations.items():
        for annotation in annots:
            contents = str(annotation.get("contents") or "").strip()
            # Typst 0.15 localizes link descriptions to the document language.
            # Keep recognizing semantic note links for our Czech output and
            # English/German input, with the original destination/backlink checks.
            match = re.fullmatch(r"(?:Footnote|Poznámka|Fußnote)\s+(\d{1,3}|[*†‡§‖¶]+|[A-Za-z]{1,8})",
                                 contents, re.IGNORECASE)
            destination = annotation.get("data", {}).get("Dest")
            if (not match or not isinstance(destination, list) or len(destination) < 4
                    or not all(isinstance(v, (int, float)) for v in destination[2:4])):
                continue  # /XYZ null coordinates name no note position
            target = by_object.get(getattr(destination[0], "objid", None))
            if target is None:
                continue
            candidates = [a for a in annotations[target] if str(a.get("contents") or "").strip() == match[1]]
            if not candidates:
                continue
            reciprocal = []
            for candidate in candidates:
                backlink = candidate.get("data", {}).get("Dest")
                if (isinstance(backlink, list) and len(backlink) >= 4
                        and all(isinstance(v, (int, float)) for v in backlink[2:4])
                        and by_object.get(getattr(backlink[0], "objid", None)) == index
                        and abs(float(backlink[2]) - annotation["x0"]) < 3
                        and abs(pages[index].height - float(backlink[3]) - annotation["top"]) < 20):
                    reciprocal.append(candidate)
            if reciprocal:
                candidates = reciprocal
            elif not re.fullmatch(r"\d{1,3}|[*†‡§‖¶]+", match[1]):
                # A word in link contents is not sufficient evidence for a
                # letter/Roman note; its original definition must point back.
                continue
            y = pages[target].height - float(destination[3])
            following = [a for a in candidates if y - 1 <= a["top"] <= y + 25]
            definition = min(following or candidates, key=lambda a: abs(a["top"] - y) + abs(a["x0"] - float(destination[2])))
            if definition not in definitions.setdefault(target, []):
                definitions[target].append(definition)
            references.append((annotation, definition, target, match[1]))
    for index, defs in definitions.items():
        for n, definition in enumerate(sorted(defs, key=lambda a: (a["top"], a["x0"])), start=1):
            definition["footnote_id"] = footnote_id(index + 1, n)
            definition["footnote_label"] = str(definition["contents"]).strip()
    for reference, definition, target, label in references:
        reference["note_id"] = definition["footnote_id"]
        reference["note_label"] = label
        reference["note_source_page"] = target + 1
    return annotations


# Form field flags (PDF 32000-1, tables 226 and 228).
_FIELD_MULTILINE, _FIELD_PASSWORD, _FIELD_FILE_SELECT = 1 << 12, 1 << 13, 1 << 20


def _xfa_values(pdf) -> list[tuple[list[tuple[str, int]], str]]:
    """Leaf values of a form's XFA datasets: (path of (name, occurrence), text).

    Static XFA forms (LiveCycle, XFA data-merge tools) may keep a filled answer
    only in the datasets packet, with the AcroForm field's /V left empty;
    Adobe Reader still prints it in the field.
    """
    import xml.etree.ElementTree as ElementTree

    import pypdfium2.raw as raw

    def local(tag) -> str:
        return str(tag).rsplit("}", 1)[-1]

    values: list[tuple[list[tuple[str, int]], str]] = []

    def walk(element, path):
        seen: Counter = Counter()
        for child in element:
            if not isinstance(child.tag, str):
                continue
            name = local(child.tag)
            step = path + [(name, seen[name])]
            seen[name] += 1
            if len(child):
                walk(child, step)
            elif (child.text or "").strip():
                values.append((step, child.text))

    for n in range(raw.FPDF_GetXFAPacketCount(pdf.raw)):
        size = ctypes.c_ulong()
        if not raw.FPDF_GetXFAPacketContent(pdf.raw, n, None, 0, ctypes.byref(size)) or not size.value:
            continue
        buffer = ctypes.create_string_buffer(size.value)
        raw.FPDF_GetXFAPacketContent(pdf.raw, n, buffer, size.value, ctypes.byref(size))
        try:
            root = ElementTree.fromstring(buffer.raw[:size.value])
            for element in root.iter():
                if isinstance(element.tag, str) and local(element.tag) == "data":
                    walk(element, [])
                    break
        except (ElementTree.ParseError, RecursionError):
            continue  # a split packet (preamble) or broken XML holds no values
    return values


def _xfa_value(values: list[tuple[list[tuple[str, int]], str]], field_name: str) -> str:
    """The datasets value bound by name to an AcroForm field ("form1[0].#subform[0].q1[0]")."""
    parts = []
    for part in field_name.split("."):
        match = re.fullmatch(r"(.*?)(?:\[(\d+)\])?", part)
        if match and match[1] and not match[1].startswith("#"):
            parts.append((match[1], int(match[2]) if match[2] else None))
    if not parts:
        return ""
    for path, text in values:
        name, occurrence = path[-1]
        if name != parts[-1][0] or parts[-1][1] not in (None, occurrence):
            continue
        ancestors = iter(path[:-1])  # named enclosing subforms, in order
        if all(any(step[0] == part[0] and part[1] in (None, step[1]) for step in ancestors)
               for part in parts[:-1]):
            return text
    return ""


# Adobe's stand-in page of a dynamic XFA form, for viewers that cannot draw it.
_XFA_PLACEHOLDER = re.compile(r"eventually\s+replaced\s+by\s+the\s+proper\s+contents", re.IGNORECASE)
# Other stock viewer notices on such a page. A real form may carry one of
# these as a note, so they only count on a page that holds little else.
_XFA_NOTICE = re.compile(
    r"requires\s+(?:the\s+)?Adobe\s+(?:Acrobat\s+)?Reader\s+(?:version\s+)?\d+(?:\.\d+)?\s+or\s+(?:higher|later)"
    r"|pdf_forms_configure|XFA[\s-]*capable\s+viewer", re.IGNORECASE)
# Distinct words (4+ letters) a viewer notice page holds at most.
_XFA_NOTICE_WORDS = 60


def _xfa_shell(pdf) -> bool:
    """The pages are only a stand-in for a dynamic XFA form, not its content.

    LiveCycle Designer saves a dynamic form with one static "Please wait...
    If this message is not eventually replaced by the proper contents of the
    document" page (or "The document you are trying to load requires Adobe
    Reader 8 or higher"); Adobe Reader draws the real pages from the XFA
    template. A static XFA form prints its template text on the pages, so a
    template whose words the pages do not show (or that viewers must render
    themselves, /NeedsRendering) means the pages are not the document. A
    short notice page that viewers must replace (/NeedsRendering, which
    PDFium reports as FORMTYPE_XFA_FULL) or that reads like Adobe's notice
    is a stand-in however small the template is.
    """
    import xml.etree.ElementTree as ElementTree

    import pypdfium2.raw as raw

    count = raw.FPDF_GetXFAPacketCount(pdf.raw)
    if count <= 0:
        return False
    page_text = []
    for index in range(len(pdf)):
        page = pdf[index]
        try:
            text_page = page.get_textpage()
            try:
                page_text.append(text_page.get_text_bounded() or "")
            finally:
                text_page.close()
        finally:
            page.close()
    shown = " ".join(page_text)
    if _XFA_PLACEHOLDER.search(shown):
        return True

    def local(tag) -> str:
        return str(tag).rsplit("}", 1)[-1]

    template_words: set[str] = set()
    for n in range(count):
        size = ctypes.c_ulong()
        if not raw.FPDF_GetXFAPacketContent(pdf.raw, n, None, 0, ctypes.byref(size)) or not size.value:
            continue
        buffer = ctypes.create_string_buffer(size.value)
        raw.FPDF_GetXFAPacketContent(pdf.raw, n, buffer, size.value, ctypes.byref(size))
        try:
            root = ElementTree.fromstring(buffer.raw[:size.value])
        except (ElementTree.ParseError, RecursionError):
            continue  # a split packet (preamble) or broken XML
        for element in root.iter():
            # Printed text: boilerplate draws and field captions.
            if isinstance(element.tag, str) and local(element.tag) in ("draw", "caption"):
                for value in element:
                    if not (isinstance(value.tag, str) and local(value.tag) == "value"):
                        continue
                    for content in value:
                        # Only text contents print words; an <image> (or a
                        # non-text <exData>) holds base64 data whose runs of
                        # letters would swamp the template's real words.
                        if not isinstance(content.tag, str):
                            continue
                        kind = local(content.tag)
                        if kind == "exData":
                            if (not content.get("contentType", "text/").startswith("text/")
                                    or content.get("transferEncoding", "none") != "none"):
                                continue
                        elif kind != "text":
                            continue
                        template_words.update(re.findall(r"[^\W\d_]{4,}", " ".join(content.itertext()).casefold()))
    shown_words = set(re.findall(r"[^\W\d_]{4,}", shown.casefold()))
    if (0 < len(shown_words) <= _XFA_NOTICE_WORDS
            and (pdf.get_formtype() == raw.FORMTYPE_XFA_FULL or _XFA_NOTICE.search(shown))
            and len(template_words & shown_words) <= .5 * len(template_words)):
        return True  # a short notice, not the template's text
    if len(template_words) < 15:
        return False  # too little template text to compare
    if not shown_words and pdf.get_formtype() != raw.FORMTYPE_XFA_FULL:
        return False  # pages without a text layer: a scan or outlined text
    return len(template_words & shown_words) < .2 * len(template_words)


def _typst_string(text: str) -> str:
    out = []
    for char in text:
        if char in '\\"':
            out.append("\\" + char)
        elif char == "\n":
            out.append("\\n")
        elif ord(char) < 32 or 0x7f <= ord(char) < 0xa0:
            out.append(" ")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def _field_text_pages(pages: list[tuple[float, float, list[dict]]]) -> bytes:
    """A PDF page per entry with each field value typeset inside its rectangle.

    Entries are (width, height, fields), each field {"box": (left, top, width,
    height) from the page's top left, "size", "multiline", "text"}. The text
    is set in Typst's bundled fonts with font fallback, so every character of
    the value is printed and extractable (PDFium's regenerated appearances
    drop characters its substitute font lacks, e.g. polytonic Greek).
    """
    import typst

    source = ["#set text(hyphenate: false, fill: black)",
              "#let field(x, y, w, h, size, multi, body) = place(top + left, dx: x, dy: y, context {",
              "  let inner(s) = block(width: w, inset: (x: 2pt, y: 1pt), text(size: s, body))",
              "  let s = size",
              "  while s > 3pt and measure(inner(s)).height > h { s -= 0.5pt }",
              "  box(width: w, height: h, align(if multi { top } else { horizon }, inner(s)))",
              "})"]
    for n, (width, height, fields) in enumerate(pages):
        if n:
            source.append("#pagebreak()")
        source.append(f"#set page(width: {width:.3f}pt, height: {height:.3f}pt, margin: 0pt)")
        source.append("#[]")
        for field in fields:
            x, y, w, h = field["box"]
            source.append(f"#field({x:.3f}pt, {y:.3f}pt, {w:.3f}pt, {h:.3f}pt, {field['size']:.2f}pt, "
                          f"{'true' if field['multiline'] else 'false'}, {_typst_string(field['text'])})")
    return typst.compile("\n".join(source).encode("utf-8"))


def _flatten_text_annotations(pdfium, source, annotations: dict[int, list[dict]], need_appearances: bool = False):
    """Make visible annotation and form-field prose part of the page content.

    Acrobat Reader keeps typewriter/FreeText notes and filled form fields
    outside the content stream, so text extraction and plain renders miss
    them although the reader sees them on the page. Returns a flattened copy
    of the PDF and, per page, the displayed boxes of those text annotations
    (their borders and printed frames are not artwork), or None when no page
    has any.
    Review markup (sticky notes, stamps, highlights, links) is left out of
    the copy; note links are still resolved from the original document.
    Text fields whose appearance a viewer builds from the value (no appearance
    stream, /NeedAppearances, or a value kept only in XFA datasets) show that
    value, typeset with every character, instead of PDFium's regeneration.
    """
    import pypdfium2.raw as raw

    from .attachments import _wide_string

    def subtype(annotation):
        value = (annotation.get("data") or {}).get("Subtype")
        return str(getattr(value, "name", value) or "").lstrip("/")

    pages = sorted(index for index, annots in annotations.items()
                   if any(subtype(a) in ("FreeText", "Widget") for a in annots))
    if not pages:
        return None
    text_fields = (raw.FPDF_FORMFIELD_TEXTFIELD, raw.FPDF_FORMFIELD_COMBOBOX, raw.FPDF_FORMFIELD_LISTBOX)
    document = source if isinstance(source, bytes) else str(source)
    pdf = pdfium.PdfDocument(document)
    try:
        has_form = pdf.get_formtype() != raw.FORMTYPE_NONE
        # Which widgets come with their own appearance: PDFium writes the ones
        # it generates into the annotation, so look before the form loads.
        appearances: dict[int, list[bool]] = {}
        if has_form:
            probe = pdfium.PdfDocument(document)
            try:
                for index in pages:
                    page = probe[index]
                    try:
                        appearances[index] = []
                        for n in range(raw.FPDFPage_GetAnnotCount(page.raw)):
                            annot = raw.FPDFPage_GetAnnot(page.raw, n)
                            try:
                                appearances[index].append(
                                    raw.FPDFAnnot_GetAP(annot, raw.FPDF_ANNOT_APPEARANCEMODE_NORMAL, None, 0) > 2)
                            finally:
                                raw.FPDFPage_CloseAnnot(annot)
                    finally:
                        page.close()
            finally:
                probe.close()
            # Generates missing field appearances; field types need the form.
            pdf.init_forms()
        form = pdf.formenv.raw if pdf.formenv else None
        xfa = _xfa_values(pdf) if form else []
        boxes: dict[int, list[list[float]]] = {}
        plans: dict[int, tuple[list[bool], list[int], list[dict]]] = {}
        for index in pages:
            page = pdf[index]
            try:
                left, bottom, right, top = page.get_mediabox()
                keep, typed, fields = [], [], []
                for n in range(raw.FPDFPage_GetAnnotCount(page.raw)):
                    annot = raw.FPDFPage_GetAnnot(page.raw, n)
                    value, field_flags, size = "", 0, ctypes.c_float(0)
                    try:
                        kind = raw.FPDFAnnot_GetSubtype(annot)
                        flags = raw.FPDFAnnot_GetFlags(annot)
                        rect = raw.FS_RECTF()
                        located = raw.FPDFAnnot_GetRect(annot, rect)
                        field_type = (raw.FPDFAnnot_GetFormFieldType(form, annot)
                                      if kind == raw.FPDF_ANNOT_WIDGET and form else None)
                        text = kind == raw.FPDF_ANNOT_FREETEXT or field_type in text_fields
                        field_flags = raw.FPDFAnnot_GetFormFieldFlags(form, annot) if field_type else 0
                        if (field_type == raw.FPDF_FORMFIELD_TEXTFIELD and located
                                and not field_flags & (_FIELD_PASSWORD | _FIELD_FILE_SELECT)):
                            value = _wide_string(functools.partial(raw.FPDFAnnot_GetFormFieldValue, form), annot)
                            from_xfa = not value.strip() and xfa
                            if from_xfa:
                                value = _xfa_value(xfa, _wide_string(
                                    functools.partial(raw.FPDFAnnot_GetFormFieldName, form), annot))
                            own = appearances.get(index, [])
                            generated = need_appearances or n >= len(own) or not own[n]
                            if not value.strip() or not (from_xfa or generated):
                                value = ""
                            if value and not raw.FPDFAnnot_GetFontSize(form, annot, ctypes.byref(size)):
                                size.value = 0
                    finally:
                        raw.FPDFPage_CloseAnnot(annot)
                    hidden = flags & (raw.FPDF_ANNOT_FLAG_HIDDEN | raw.FPDF_ANNOT_FLAG_INVISIBLE
                                      | raw.FPDF_ANNOT_FLAG_NOVIEW)
                    keep.append(bool(text and not hidden))
                    if keep[-1] and located:
                        x0, y0, x1, y1 = _display_box(page, rect.left, rect.bottom, rect.right, rect.top)
                        # A printed frame around a field (stroke outside an
                        # inset widget) is form furniture, not a drawing.
                        boxes.setdefault(index, []).append([min(x0, x1) - 3, min(y0, y1) - 3,
                                                            max(x0, x1) + 3, max(y0, y1) + 3])
                    if keep[-1] and value:
                        value = value.replace("\r\n", "\n").replace("\r", "\n")
                        multiline = bool(field_flags & _FIELD_MULTILINE)
                        if not multiline:
                            value = " ".join(value.split())
                        typed.append(n)
                        fields.append({"box": (min(rect.left, rect.right) - left, top - max(rect.top, rect.bottom),
                                               abs(rect.right - rect.left), abs(rect.top - rect.bottom)),
                                       "size": size.value if 0 < size.value < 72 else 12.0,
                                       "multiline": multiline, "text": value})
                if any(keep):
                    plans[index] = (keep, typed, fields)
            finally:
                page.close()
        stamped: dict[int, int] = {}
        typed_pages = [index for index in plans if plans[index][1]]
        overlay = None
        if typed_pages:
            sizes = []
            for index in typed_pages:
                page = pdf[index]
                try:
                    left, bottom, right, top = page.get_mediabox()
                finally:
                    page.close()
                sizes.append((right - left, top - bottom, plans[index][2]))
            try:
                overlay = pdfium.PdfDocument(_field_text_pages(sizes))
                stamped = {index: n for n, index in enumerate(typed_pages)}
            except Exception as exc:  # noqa: BLE001 - PDFium's own appearances still show the fields
                log.warning("Form field values could not be typeset (%s); using PDFium appearances",
                            type(exc).__name__)
        try:
            for index, (keep, typed, _fields) in plans.items():
                page = pdf[index]
                try:
                    replaced = set(typed) if index in stamped else set()
                    for n in reversed(range(len(keep))):
                        if not keep[n] or n in replaced:
                            raw.FPDFPage_RemoveAnnot(page.raw, n)
                    if replaced:
                        left, bottom, _right, _top = page.get_mediabox()
                        stamp = overlay.page_as_xobject(stamped[index], pdf).as_pageobject()
                        stamp.transform(pdfium.PdfMatrix().translate(left, bottom))
                        page.insert_obj(stamp)
                        page.gen_content()
                    if raw.FPDFPage_Flatten(page.raw, raw.FLAT_NORMALDISPLAY) == raw.FLATTEN_FAIL:
                        raise BookTrError("bad_pdf", f"Cannot read annotations on source page {index + 1}")
                finally:
                    page.close()
        finally:
            if overlay is not None:
                overlay.close()
        if not boxes:
            return None
        buffer = io.BytesIO()
        pdf.save(buffer)
        return buffer.getvalue(), boxes
    finally:
        pdf.close()


def _needs_appearances(layout_pdf) -> bool:
    """Whether the AcroForm asks viewers to rebuild field appearances from their values."""
    from pdfminer.pdftypes import resolve1

    try:
        form = resolve1(layout_pdf.doc.catalog.get("AcroForm"))
        return isinstance(form, dict) and resolve1(form.get("NeedAppearances")) is True
    except Exception:  # noqa: BLE001 - a damaged AcroForm only loses this hint
        return False


def _has_text_annotations(page) -> bool:
    """Whether a page carries FreeText or form-field annotations."""
    import pypdfium2.raw as raw

    for n in range(raw.FPDFPage_GetAnnotCount(page.raw)):
        annot = raw.FPDFPage_GetAnnot(page.raw, n)
        try:
            if raw.FPDFAnnot_GetSubtype(annot) in (raw.FPDF_ANNOT_FREETEXT, raw.FPDF_ANNOT_WIDGET):
                return True
        finally:
            raw.FPDFPage_CloseAnnot(annot)
    return False


def _object_bounds(obj):
    """PDF user-space bounds of a page object, also inside form XObjects."""
    bounds = obj.get_bounds()
    container = obj.container
    while container is not None:
        bounds = container.get_matrix().on_rect(*bounds)
        container = container.container
    return bounds


def _render_scale(width: float, height: float) -> float:
    """RENDER_SCALE, reduced so a width x height pt area fits the pixel budget."""
    if width <= 0 or height <= 0:
        return RENDER_SCALE
    return min(RENDER_SCALE, (RENDER_MAX_PIXELS / (width * height)) ** .5,
               RENDER_MAX_SIDE / max(width, height))


def _render_png(page) -> bytes:
    bitmap = page.render(scale=_render_scale(*page.get_size()))
    try:
        buf = io.BytesIO()
        bitmap.to_pil().save(buf, format="PNG")
        return buf.getvalue()
    finally:
        bitmap.close()


def _bounded_png(path: Path) -> bytes:
    """A saved page image within the render budget (older jobs saved larger ones)."""
    from PIL import Image

    data = path.read_bytes()
    with Image.open(io.BytesIO(data)) as picture:
        width, height = picture.size
        factor = min(1.0, (RENDER_MAX_PIXELS / (width * height)) ** .5, RENDER_MAX_SIDE / max(width, height))
        if factor >= 1:
            return data
        size = (max(1, round(picture.width * factor)), max(1, round(picture.height * factor)))
        buf = io.BytesIO()
        picture.resize(size, Image.Resampling.LANCZOS).save(buf, format="PNG")
    path.write_bytes(buf.getvalue())
    return buf.getvalue()


def _line_profile(ink, strips: int) -> tuple[int, float, float, float]:
    """Lines of print across ``strips`` vertical strips of a 255-is-ink mask.

    Returns their count and the ink above, below and inside their densest
    band (the x-height of Latin print)."""
    from PIL import Image

    width, height = ink.size
    count, above, below, cores = 0, 0.0, 0.0, 0.0
    for n in range(strips):
        strip = ink.crop((width * n // strips, 0, max(width * (n + 1) // strips, width * n // strips + 1), height))
        profile = [value / 255 for value in strip.resize((1, height), Image.Resampling.BOX).tobytes()]
        row = 0
        while row < height:
            if profile[row] <= .02:
                row += 1
                continue
            start = row
            while row < height and profile[row] > .02:
                row += 1
            run = profile[start:row]
            peak = max(run)
            if not 4 <= len(run) <= height * .05 or peak < .08:
                continue  # a speck, a rule or a picture, not a line of print
            core = [k for k, value in enumerate(run) if value >= peak / 2]
            count += 1
            above += sum(run[:core[0]])
            below += sum(run[core[-1] + 1:])
            cores += sum(run[core[0]:core[-1] + 1])
    return count, above, below, cores


def _upright(ink) -> str | None:
    """'up' or 'down' when the mask's horizontal lines read as upright or
    upside-down Latin print, None when unsure.

    Two independent signs must agree: ascenders outweigh descenders within a
    thin zone around a dense x-height band (Latin and Greek print; Cyrillic,
    Hebrew, Arabic and all-capital lines fall outside these bounds), and no
    more lines end flush at the right than start flush at the left (short
    last lines and ragged right edges)."""
    count, above, below, core = _line_profile(ink, 6)
    if count < 12 or not .04 * core <= max(above, below) <= .3 * core:
        return None
    flush = []
    box = ink.getbbox()
    for left, right in ((box[0], box[0] + (box[2] - box[0]) // 10), (box[2] - (box[2] - box[0]) // 10, box[2])):
        flush.append(_line_profile(ink.crop((left, 0, max(right, left + 1), ink.height)), 1)[0])
    starts, ends = flush
    ratio = (above + .01) / (below + .01)
    if 1.6 <= ratio <= 10 and ends <= starts * 1.1 + 1:
        return "up"
    if .1 <= ratio <= 1 / 1.6 and starts * 1.1 + 1 < ends:
        return "down"
    return None


def _page_turn(picture) -> int:
    """Counter-clockwise quarter turn (0, 90, 180 or 270) that shows a page
    image's print upright: scanners and phone apps store pages fed sideways or
    upside down as they were fed. A vision model misreads turned print and
    boxes text and figures in the turned frame. 0 unless the print says so
    clearly (pictures, sparse pages and vertical CJK writing stay as stored)."""
    from PIL import Image

    gray = picture.convert("L")
    gray.thumbnail((1600, 1600), Image.Resampling.BOX)
    histogram = gray.histogram()
    total, seen, levels = sum(histogram), 0, {}
    for value, count in enumerate(histogram):
        seen += count
        for share in (.005, .5):
            if share not in levels and seen >= total * share:
                levels[share] = value
    if levels[.5] - levels[.005] < 64:
        return 0  # no print on paper
    threshold = (levels[.5] + levels[.005]) / 2
    ink = gray.point(lambda value: 255 if value <= threshold else 0)
    across = ink.transpose(Image.Transpose.ROTATE_90)

    def spread(mask) -> float:
        """Variance of the row profiles: high where lines of print run across."""
        width, height = mask.size
        total = 0.0
        for n in range(4):
            strip = mask.crop((width * n // 4, 0, max(width * (n + 1) // 4, width * n // 4 + 1), height))
            profile = [value / 255 for value in strip.resize((1, height), Image.Resampling.BOX).tobytes()]
            mean = sum(profile) / height
            total += sum((value - mean) ** 2 for value in profile) / height
        return total

    rows, columns = spread(ink), spread(across)
    if rows >= 1.5 * columns:
        return 180 if _upright(ink) == "down" else 0
    if columns >= 1.5 * rows:
        # Lines run down the page; true vertical writing has no Latin zones.
        return {"up": 90, "down": 270}.get(_upright(across), 0)
    return 0


def _turn_upright(metadata: dict, directory: Path) -> None:
    """Turn a scanned page's OCR image upright, with its pictures and frame.

    The OCR boxes, figure crops and reading order then all use the upright
    page; metadata["ocr_turn"] records the counter-clockwise turn."""
    from PIL import Image

    path = directory / metadata["ocr_image"]
    with Image.open(path) as picture:
        turn = _page_turn(picture)
        transpose = {90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180,
                     270: Image.Transpose.ROTATE_270}.get(turn)
        upright = picture.transpose(transpose) if transpose else None
    if upright is None:
        return
    # Written once the source file is closed (Windows locks open files).
    upright.save(path, "PNG")
    width, height = metadata["width"], metadata["height"]

    def turned(box):
        x0, y0, x1, y1 = box
        if turn == 90:
            return [y0, width - x1, y1, width - x0]
        if turn == 180:
            return [width - x1, height - y1, width - x0, height - y0]
        return [height - y1, x0, height - y0, x1]

    for asset in metadata["images"]:
        asset["bbox"] = turned(asset["bbox"])
        if asset.get("role") != "scan_background":
            with Image.open(directory / asset["path"]) as picture:
                art = picture.transpose(transpose)
            art.save(directory / asset["path"], "JPEG" if asset["path"].endswith(".jpg") else "PNG",
                     **({"quality": 95} if asset["path"].endswith(".jpg") else {}))
    if turn != 180:
        metadata["width"], metadata["height"] = height, width
    metadata["ocr_turn"] = turn


_OBJECT_HEADER = re.compile(rb"\s*(\d+)\s+\d+\s+obj\b")
_TAIL_OBJECT = re.compile(rb"(?<![^\s])\d+\s+\d+\s+obj\b")


def _unterminated_update(path) -> bool:
    """Whether objects follow the last startxref: an incremental save that crashed
    before writing its xref table, trailer or startxref. pdfminer reads the previous
    revision, whereas PDFium (no startxref near the end) and viewers rebuild the
    table and show the new objects."""
    with open(path, "rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        end = data.rfind(b"startxref")
        return end >= 0 and _TAIL_OBJECT.search(data, end) is not None


# A further PDF header right after an end-of-file marker: another whole PDF
# appended to the file. Incremental updates carry no header of their own.
_JOINED_HEADER = re.compile(rb"%%EOF[\x00\t\n\f\r\x1a ]*(?=%PDF-\d)")


def _joined_copy(pdfium, path) -> bytes | None:
    """All pages of several complete PDFs joined into one file, in file order.

    Windows "copy /b part1.pdf+part2.pdf book.pdf" or a scanner appending a
    session writes whole documents back to back, each with its own header,
    cross-reference data relative to its own start and the same object
    numbers. PDFium and viewers follow the last trailer and show only the
    last part, so the start of the book would vanish without a trace. None
    unless every part opens on its own with pages.
    """
    import pypdfium2.raw as raw

    with open(path, "rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        starts = [match.end() for match in _JOINED_HEADER.finditer(data)]
        if not starts:
            return None
        bounds = [0, *starts, len(data)]
        chunks = [data[begin:end] for begin, end in zip(bounds, bounds[1:])]
    parts = []
    try:
        for chunk in chunks:
            try:
                part = pdfium.PdfDocument(chunk)
            except pdfium.PdfiumError:
                return None
            parts.append(part)
            if not len(part):
                return None
        # The first part keeps its metadata and outline.
        joined, *rest = parts
        for part in rest:
            joined.import_pages(part)
        buffer = io.BytesIO()
        joined.save(buffer, flags=raw.FPDF_REMOVE_SECURITY)  # one plain document
        return buffer.getvalue()
    except pdfium.PdfiumError:
        return None
    finally:
        for part in parts:
            part.close()


_CUT_OFF_NOTICE = ("Soubor PDF je neúplný (nejspíš se přerušilo stahování), část knihy proto chybí. "
                   "Pokud můžete, stáhněte knihu znovu.")


def _cut_off_object(path) -> tuple[int, bool] | None:
    """The object a cut-off download ends inside, and whether it is a stream.

    A complete PDF ends every object with endobj and the file with %%EOF; a
    download or copy that stopped early ends inside its last object. PDFium's
    repair drops that object without a trace (a blank page, a lost picture).
    """
    with open(path, "rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        last = _TAIL_OBJECT.search(data, data.rfind(b"endobj") + 1)
        if last is None or data.find(b"%%EOF", last.end()) >= 0:
            return None
        return int(last.group().split()[0]), data.find(b"stream", last.end()) >= 0


def _pages_using(layout_pdf, objid: int) -> dict[int, str]:
    """Pages whose content or resources refer to object `objid`: page index ->
    "text" (its content stream), "picture" (an XObject) or "page" (anything else)."""
    from pdfminer.pdftypes import PDFObjRef, PDFStream

    found: dict[int, str] = {}
    for index, page in enumerate(layout_pdf.pages):
        attrs = page.page_obj.attrs
        roots = [("text", attrs.get("Contents")), ("page", page.page_obj.resources), ("page", attrs.get("Annots"))]
        seen: set[int] = set()
        stack = list(roots)
        while stack and index not in found:
            kind, value = stack.pop()
            if isinstance(value, PDFObjRef):
                if value.objid == objid:
                    found[index] = kind
                    break
                if value.objid in seen:
                    continue
                seen.add(value.objid)
                try:
                    value = value.resolve()
                except Exception:  # noqa: BLE001 - another missing object
                    continue
            if isinstance(value, PDFStream):
                value = value.attrs
            if isinstance(value, dict):
                stack.extend((("picture" if key == "XObject" or kind == "picture" else kind), item)
                             for key, item in value.items() if key not in ("Parent", "P"))
            elif isinstance(value, list):
                stack.extend((kind, item) for item in value)
    return found


def _cut_off_damage(pdfium, path, pdf, cut: tuple[int, bool], repaired: bytes,
                    decrypt: bool = False) -> tuple[bytes, dict[int, str]]:
    """The copy to read from a cut-off download, and the damage per page index
    (-1 when no page refers to the lost object).

    A content stream cut short still holds the page's first lines, which
    MuPDF and Acrobat show: closing the stream keeps them. A cut picture is
    left out rather than shown half grey, and its page is flagged. With
    `decrypt`, `repaired` is the decrypted copy and the closed copy is
    decrypted too, unless its streams opt out with their own /Crypt filter
    (PDFium would decrypt those into noise).
    """
    objid, is_stream = cut
    probe = open_layout_pdf(io.BytesIO(repaired))
    try:
        usage = _pages_using(probe, objid)
    finally:
        probe.close()
    if is_stream and usage and all(kind == "text" for kind in usage.values()) and not (
            decrypt and CRYPT_FILTER.search(Path(path).read_bytes())):
        repaired = _rebuilt_copy(pdfium, path, pdf, tail=b"\nendstream\nendobj\n", decrypt=decrypt)
    return repaired, usage or {-1: "end"}


_CUT_OFF_DAMAGE = {"text": ("its text ends early and the rest of the page is missing", "chybí konec textu"),
                   "picture": ("a picture is missing", "chybí obrázek"),
                   "page": ("part of it is missing", "část strany chybí")}


def _cut_off_warning(index: int, kind: str, czech: bool = False) -> str:
    if kind not in _CUT_OFF_DAMAGE:
        return ("Konec souboru chybí." if czech else
                "The PDF file is incomplete: it is cut off (an interrupted download?) and its end is missing.")
    english, czech_text = _CUT_OFF_DAMAGE[kind]
    if czech:
        return f"Strana {index + 1} původní knihy je neúplná: {czech_text}."
    return f"Source page {index + 1} is incomplete: the PDF file is cut off (an interrupted download?), {english}."


def _rebuilt_copy(pdfium, path, pdf, tail: bytes = b"", decrypt: bool = False) -> bytes:
    """PDFium's copy of the source with its cross-reference table rebuilt from the objects.

    Without a startxref in the last 4 KB PDFium scans the whole file and keeps the
    last definition of each object, as MuPDF and Acrobat repair it. Opened normally,
    PDFium trusts stale offsets in a damaged table: pages come out blank.
    """
    buffer = io.BytesIO()
    try:
        rebuilt = pdfium.PdfDocument(Path(path).read_bytes() + tail + b"\n" + b" " * 8192 + b"\n")
    except pdfium.PdfiumError:
        rebuilt = None
    try:
        (rebuilt if rebuilt is not None and len(rebuilt) else pdf).save(
            buffer, **({"flags": pdfium.raw.FPDF_REMOVE_SECURITY} if decrypt else {}))
    finally:
        if rebuilt is not None:
            rebuilt.close()
    return buffer.getvalue()


def _xref_damaged(layout_pdf, path, pages: int) -> bool:
    """Whether pdfminer reads a different document than PDFium and viewers show.

    Viewers silently rebuild a damaged cross-reference table: offsets shifted
    by an in-place metadata edit, a startxref missing an appended incremental
    update, a truncated tail without trailer. pdfminer either trusts the wrong
    offsets (pages read as empty) or rebuilds the table keeping the first
    definition of each object (pages of the original revision), whereas the
    PDF specification and PDFium keep the last one.
    """
    from pdfminer.pdfdocument import PDFXRefFallback

    xrefs = layout_pdf.doc.xrefs
    if any(isinstance(xref, PDFXRefFallback) for xref in xrefs) or _unterminated_update(path):
        return True
    with open(path, "rb") as stream:
        for xref in xrefs:
            for objid in xref.get_objids():
                try:
                    container, position, _ = xref.get_pos(objid)
                except KeyError:
                    continue  # a freed (type 0) xref-stream entry, e.g. a deleted page
                except Exception:  # noqa: BLE001 - an unreadable entry is damage
                    return True
                if container is not None:
                    continue  # inside an object stream, located by its own entry
                stream.seek(position)
                match = _OBJECT_HEADER.match(stream.read(64))
                if not match or int(match[1]) != objid:
                    return True
    return len(layout_pdf.pages) != pages


def _own_text(page, boxes: list[list[float]] | None = None) -> bool:
    """Whether the page has extractable text outside its flattened annotation boxes."""
    text_page = page.get_textpage()
    try:
        if not boxes:
            return bool((text_page.get_text_bounded() or "").strip())
        for i in range(text_page.count_chars()):
            if not text_page.get_text_range(i, 1).strip():
                continue
            x0, y0, x1, y1 = _display_box(page, *text_page.get_charbox(i))
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            if not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes):
                return True
        return False
    finally:
        text_page.close()


def _mostly_image_only(pdf, annotation_boxes: dict[int, list[list[float]]]) -> bool:
    """Whether nearly all pages (four in five) have no text layer of their own:
    a scan, perhaps with a digitiser's native notice page or a flattened
    reader's note, not a native book with a few picture pages. Stops as soon
    as more than a fifth of the pages prove to have text."""
    total = len(pdf)
    with_text = 0
    for index in range(total):
        page = pdf[index]
        try:
            with_text += _own_text(page, annotation_boxes.get(index))
        finally:
            page.close()
        if with_text * 5 > total:
            return False
    return True


def _body_chars(chars: list[dict], height: float) -> int:
    """Visible characters in a page's body band, between the running-head and footer bands.

    A browser's print header and footer, a running head or a live folio left
    on an outlined or tiled page are not its prose.
    """
    return sum(len(c["text"].strip()) for c in chars
               if c.get("text", "").strip() and height * .085 <= (c["top"] + c["bottom"]) / 2 <= height * .94)


def _save_crop(page, bbox: list[float], destination: Path) -> None:
    left, top, right, bottom = bbox
    width, height = page.get_size()
    bitmap = page.render(scale=_render_scale(right - left, bottom - top),
                         crop=(max(0, left), max(0, height - bottom),
                               max(0, width - right), max(0, top)))
    try:
        bitmap.to_pil().save(destination, "PNG")
    finally:
        bitmap.close()


def _display_box(page, left, bottom, right, top) -> list[float]:
    """Map a PDF user-space rectangle to top-down coordinates as displayed.

    PDFium object bounds ignore the page /Rotate entry, while the page size,
    rendering and pdfplumber characters all use the displayed orientation.
    """
    box_left, box_bottom, box_right, box_top = page.get_bbox()
    w, h = box_right - box_left, box_top - box_bottom
    u0, u1, v0, v1 = left - box_left, right - box_left, box_top - top, box_top - bottom
    rotation = page.get_rotation() % 360
    if rotation == 90:
        return [h - v1, u0, h - v0, u1]
    if rotation == 180:
        return [w - u1, h - v1, w - u0, h - v0]
    if rotation == 270:
        return [v0, w - u1, v1, w - u0]
    return [u0, v0, u1, v1]


def _displayed_bounds(obj, page_box):
    """Intersect a raster's native PDF bounds with page and rectangular clips.

    A stored picture may extend outside the visible plate. Exporting the raw
    bitmap in that case can restore a hidden caption or even an adjacent page.
    Returns the visible (left, bottom, right, top) in PDF user space.
    """
    import ctypes
    import pypdfium2.raw as raw

    left, bottom, right, top = obj.get_bounds()
    left, bottom = max(page_box[0], left), max(page_box[1], bottom)
    right, top = min(page_box[2], right), min(page_box[3], top)
    clip = raw.FPDFPageObj_GetClipPath(obj)
    for path in range(raw.FPDFClipPath_CountPaths(clip) if clip else 0):
        points = []
        for n in range(raw.FPDFClipPath_CountPathSegments(clip, path)):
            segment = raw.FPDFClipPath_GetPathSegment(clip, path, n)
            x, y = ctypes.c_float(), ctypes.c_float()
            if not raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y)):
                break
            points.append((x.value, y.value))
        if len(set(points)) == 4:
            xs, ys = zip(*points)
            if len(set(xs)) == len(set(ys)) == 2:
                left, bottom = max(left, min(xs)), max(bottom, min(ys))
                right, top = min(right, max(xs)), min(top, max(ys))
    return left, bottom, right, top


def _without_icc(data: bytes) -> bytes | None:
    """The JPEG without APP2 ICC_PROFILE segments; None if its headers are malformed.

    A PDF image dictionary's /ColorSpace overrides a profile embedded in the
    JPEG stream (viewers and PDFium ignore it), but Typst honours the profile
    and would re-tag a /DeviceRGB picture as Adobe RGB, Display P3 etc.
    """
    if data[:2] != b"\xff\xd8":
        return None
    out, at = bytearray(data[:2]), 2
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        if marker == 0xFF:  # fill byte before a marker
            at += 1
            continue
        if marker == 0xDA:  # start of scan: entropy-coded data follows
            return bytes(out + data[at:])
        length = int.from_bytes(data[at + 2:at + 4], "big")
        if length < 2 or at + 2 + length > len(data):
            return None
        if not (marker == 0xE2 and data[at + 4:at + 16] == b"ICC_PROFILE\0"):
            out += data[at:at + 2 + length]
        at += 2 + length
    return None


def _has_icc(data: bytes) -> bool:
    return _without_icc(data) not in (None, data)


def _original_jpeg(obj, picture):
    """Avoid inflating an opaque, unmodified JPEG into a large lossless PNG."""
    from PIL import Image, ImageChops, ImageStat

    matrix = obj.get_matrix()
    if (matrix.a <= 0 or matrix.d <= 0 or matrix.b or matrix.c
            or obj.get_filters() != ["DCTDecode"] or "A" in picture.getbands()
            and picture.getchannel("A").getextrema() != (255, 255)):
        return None
    data = bytes(obj.get_data(decode_simple=True))
    try:
        with Image.open(io.BytesIO(data)) as original:
            if (original.format != "JPEG" or original.mode not in ("RGB", "L")
                    or original.getexif().get(274, 1) != 1
                    or abs(original.width * picture.height / (original.height * picture.width) - 1) > .005):
                return None
            # A PDF decode array or color transform can change even an
            # apparently unmasked JPEG. Confirm its displayed appearance.
            preview = original.resize((48, 48)).convert("RGB")
            rendered = picture.resize((48, 48)).convert("RGB")
            # The check above compared the raw samples, which is what the PDF
            # shows; drop an embedded profile so Typst shows those samples too.
            if max(ImageStat.Stat(ImageChops.difference(preview, rendered)).mean) < 2:
                return _without_icc(data)
    except (OSError, ValueError):
        pass
    return None


def _decorative_band(bbox, width, height) -> bool:
    """A narrow, full-height band: gutter shadow or edge tint of a sheet."""
    return bbox[3] - bbox[1] >= height * .9 and bbox[2] - bbox[0] <= width * .15


def _shading_strip(picture) -> bool:
    """Columns of one tone each, varying across: a gradient, never art or a scan tile."""
    from PIL import ImageChops

    sample = picture.convert("RGBA").resize((min(picture.width, 48), min(picture.height, 48)))
    def spread(edge):
        difference = ImageChops.difference(sample, sample.crop(edge).resize(sample.size))
        return max(high for _, high in difference.getextrema())
    return spread((0, 0, sample.width, 1)) <= 6 and spread((0, 0, 1, sample.height)) >= 12


def _image_bitmap(obj):
    """Render an image object at its native resolution, or within the picture budget.

    Returns the bitmap and whether it was reduced. The scale is chosen before
    rendering, so a 20000 x 20000 px drawing never becomes a 1.6 GB bitmap.
    """
    px_w, px_h = obj.get_px_size()
    left, bottom, right, top = obj.get_bounds()
    content_w, content_h = abs(right - left), abs(top - bottom)
    if not content_w or not content_h:
        return obj.get_bitmap(render=True), False
    if (px_w < px_h) != (content_w < content_h):  # turned by its matrix
        px_w, px_h = px_h, px_w
    # pypdfium2's scale_to_original (a squashed picture is partly upscaled),
    # reduced so the rendered bitmap fits the budget.
    scale = max(px_w / content_w, px_h / content_h)
    width, height = content_w * scale, content_h * scale
    factor = min(1.0, (IMAGE_MAX_PIXELS / max(1, width * height)) ** .5, IMAGE_MAX_SIDE / max(1, width, height))
    if factor >= 1:
        return obj.get_bitmap(render=True), False
    scale *= factor
    matrix = obj.get_matrix()
    obj.set_matrix(matrix.scale(scale, scale))
    try:
        return obj.get_bitmap(render=True, scale_to_original=False), True
    finally:
        obj.set_matrix(matrix)


def _extract_images(page, page_no: int, directory: Path, hidden: frozenset[str] = frozenset()) -> list[dict]:
    """The page's raster pictures; ``hidden`` holds picture_key()s of ones in off layers."""
    import ctypes

    import pypdfium2.raw as raw
    from PIL import Image

    width, height = page.get_size()
    page_box = page.get_bbox()
    # Object bitmaps are in user space; turn them as the reader sees the page.
    turn = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
            270: Image.Transpose.ROTATE_90}.get(page.get_rotation() % 360)
    assets: list[dict] = []
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=15):
        x0, y0, x1, y1 = obj.get_bounds()
        left, bottom, right, top = _displayed_bounds(obj, page_box)
        if right <= left or top <= bottom:
            continue
        if hidden:
            try:
                key = picture_key(obj.get_data(decode_simple=False))
            except Exception:  # noqa: BLE001 - an unreadable stream is judged as before
                key = None
            if key in hidden:
                continue  # optional content no viewer displays
        bbox = _display_box(page, left, bottom, right, top)
        ident = f"img-p{page_no:04d}-{len(assets) + 1:03d}"
        relative = f"assets/{ident}.png"
        # Preserve the original raster resolution (within IMAGE_MAX_PIXELS)
        # and its PDF alpha mask. Complex PDF image encodings can still fall
        # back to a displayed crop.
        try:
            bitmap, reduced = _image_bitmap(obj)
            # The PIL view can share PDFium's buffer. Release the view first
            # and let the bitmap finalizer free the buffer when unreferenced.
            with bitmap.to_pil() as picture:
                if _decorative_band(bbox, width, height) and _shading_strip(picture):
                    continue
                crop = (round((left - x0) * picture.width / (x1 - x0)),
                        round((y1 - top) * picture.height / (y1 - y0)),
                        round((right - x0) * picture.width / (x1 - x0)),
                        round((y1 - bottom) * picture.height / (y1 - y0)))
                jpeg = None
                if crop != (0, 0, picture.width, picture.height):
                    picture = picture.crop(crop)
                elif not turn and not reduced:
                    jpeg = _original_jpeg(obj, picture)
                if turn:
                    picture = picture.transpose(turn)
                if jpeg:
                    relative = f"assets/{ident}.jpg"
                    (directory / relative).write_bytes(jpeg)
                elif (reduced and obj.get_filters() == ["DCTDecode"]
                      and ("A" not in picture.getbands() or picture.getchannel("A").getextrema() == (255, 255))):
                    # A reduced opaque photo: a lossless PNG would be huge.
                    relative = f"assets/{ident}.jpg"
                    picture.convert("RGB").save(directory / relative, "JPEG", quality=92)
                else:
                    picture.save(directory / relative, "PNG", compress_level=2)
        except Exception:
            log.warning("Falling back to displayed raster for source page %s image %s", page_no, ident)
            relative = f"assets/{ident}.png"
            _save_crop(page, bbox, directory / relative)
        coverage = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]) / (width * height)
        assets.append({"id": ident, "path": relative, "source_page": page_no,
                       "bbox": bbox, "role": "scan_background" if coverage > .85 else "illustration"})
        # Transient for run(): where the picture is in painting order.
        assets[-1]["object"] = ctypes.cast(obj.raw, ctypes.c_void_p).value
        try:
            # Transient hint for run(): 1-bit scans and image masks (CCITT,
            # JBIG2) are printed text in a PDF without a text layer.
            if obj.get_metadata().bits_per_pixel == 1:
                assets[-1]["bilevel"] = True
        except Exception:
            pass
    return assets


def _join_slices(pieces: list[dict], directory: Path) -> list[tuple[dict, list[dict]]]:
    """Join pictures placed edge to edge into one illustration.

    Word and other office exporters slice a large picture into bands or
    tiles that meet exactly. Printed as separate pictures, each in its own
    block, they come apart with gaps that cut the drawing's lines. Two pieces
    join when they share a whole edge (the same span across, touching within
    1 pt along), so every joined group is still a rectangle.

    Returns (joined asset, pieces it replaces) for each group of two or more.
    """
    from PIL import Image

    def shares_edge(a, b):
        for across, along in ((0, 1), (1, 0)):
            if (abs(a[across] - b[across]) <= 1 and abs(a[across + 2] - b[across + 2]) <= 1
                    and (abs(a[along + 2] - b[along]) <= 1 or abs(b[along + 2] - a[along]) <= 1)):
                return True
        return False

    groups = [[piece] for piece in pieces]
    boxes = [list(piece["bbox"]) for piece in pieces]
    joined = True
    while joined:
        joined = False
        for i in range(len(groups)):
            j = next((j for j in range(i + 1, len(groups)) if shares_edge(boxes[i], boxes[j])), None)
            if j is not None:
                a, b = boxes[i], boxes.pop(j)
                boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                groups[i] += groups.pop(j)
                joined = True
                break
    result = []
    for group, box in zip(groups, boxes):
        if len(group) < 2:
            continue
        try:
            images = []
            for piece in group:
                with Image.open(directory / piece["path"]) as picture:
                    picture.load()
                    images.append(picture.convert("RGBA") if picture.mode in ("RGBA", "LA", "PA")
                                  or "transparency" in picture.info else picture.convert("RGB"))
        except (OSError, ValueError, Image.DecompressionBombError):
            continue  # an unreadable piece: keep the pieces as they are
        # The finest piece sets the resolution, within the picture budget.
        density = max(max(image.width / max(p["bbox"][2] - p["bbox"][0], 1e-6),
                          image.height / max(p["bbox"][3] - p["bbox"][1], 1e-6))
                      for image, p in zip(images, group))
        density = min(density, (IMAGE_MAX_PIXELS / max((box[2] - box[0]) * (box[3] - box[1]), 1e-6)) ** .5)
        mode = "RGBA" if any(image.mode == "RGBA" for image in images) else "RGB"
        canvas = Image.new(mode, (max(1, round((box[2] - box[0]) * density)),
                                  max(1, round((box[3] - box[1]) * density))), (255, 255, 255, 0)[:len(mode)])
        for image, piece in zip(images, group):
            x0, y0, x1, y1 = (round((piece["bbox"][k] - box[k % 2]) * density) for k in range(4))
            if x1 > x0 and y1 > y0:
                canvas.paste(image.convert(mode).resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS), (x0, y0))
        first = group[0]
        photo = mode == "RGB" and all(piece["path"].endswith(".jpg") for piece in group)
        relative = f"assets/{first['id']}.{'jpg' if photo else 'png'}"
        for piece in group:
            (directory / piece["path"]).unlink(missing_ok=True)
        if photo:
            canvas.save(directory / relative, "JPEG", quality=92)
        else:
            canvas.save(directory / relative, "PNG", compress_level=2)
        result.append(({**first, "path": relative, "bbox": box, "role": "illustration"}, group))
    return result


# Visible glyphs painted over a picture that make it a page background rather
# than a scan or a labelled figure: running prose, not a few map labels.
BACKGROUND_TEXT_CHARS = 2 * MIN_TEXT_CHARS


def _painted_text(page, rasters: list[dict], objects: dict[str, int]) -> dict[str, tuple[int, int, int]]:
    """Per raster id: (visible body glyphs painted over it, glyphs it hides, visible body glyphs beside it).

    Live text printed after a picture (labels on a map, a caption inside its
    frame, prose over paper texture) is what a reader sees. Scanner and OCR
    software hide their text layer instead: render mode 3, fully transparent
    fill, or painted before the page image so the image covers it. Visible
    glyphs in the top and bottom margins (folios, licence stamps) not counted.
    """
    import ctypes

    import pypdfium2.raw as raw

    order: dict[int, int] = {}

    def walk(parent, count, get, depth):
        for i in range(count(parent)):
            obj = get(parent, i)
            if not obj:
                continue
            order[ctypes.cast(obj, ctypes.c_void_p).value] = len(order)
            if depth < 15 and raw.FPDFPageObj_GetType(obj) == raw.FPDF_PAGEOBJ_FORM:
                walk(obj, raw.FPDFFormObj_CountObjects, raw.FPDFFormObj_GetObject, depth + 1)

    walk(page.raw, raw.FPDFPage_CountObjects, raw.FPDFPage_GetObject, 1)
    placed = [(asset, order.get(objects.get(asset["id"]))) for asset in rasters]
    placed = [(asset, rank) for asset, rank in placed if rank is not None]
    counts = {asset["id"]: [0, 0, 0] for asset, _ in placed}
    height = page.get_size()[1]
    if not placed:
        return {}
    stroked = (raw.FPDF_TEXTRENDERMODE_STROKE, raw.FPDF_TEXTRENDERMODE_STROKE_CLIP)
    text_page = page.get_textpage()
    try:
        for i in range(text_page.count_chars()):
            obj = raw.FPDFText_GetTextObject(text_page.raw, i)
            if not obj or chr(raw.FPDFText_GetUnicode(text_page.raw, i) or 32).isspace():
                continue
            box = _display_box(page, *text_page.get_charbox(i))
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            mode = raw.FPDFTextObj_GetTextRenderMode(obj)
            visible = mode not in (raw.FPDF_TEXTRENDERMODE_INVISIBLE, raw.FPDF_TEXTRENDERMODE_CLIP)
            if visible:
                r, g, b, a = (ctypes.c_uint() for _ in range(4))
                color = raw.FPDFPageObj_GetStrokeColor if mode in stroked else raw.FPDFPageObj_GetFillColor
                if color(obj, r, g, b, a):
                    visible = a.value > 0
            rank = order.get(ctypes.cast(obj, ctypes.c_void_p).value, -1)
            body = height * .085 < y < height * .94
            for asset, under in placed:
                if not (asset["bbox"][0] <= x <= asset["bbox"][2] and asset["bbox"][1] <= y <= asset["bbox"][3]):
                    counts[asset["id"]][2] += visible and body
                elif not visible or rank < under:
                    counts[asset["id"]][1] += 1
                else:
                    counts[asset["id"]][0] += body
    finally:
        text_page.close()
    return {ident: tuple(count) for ident, count in counts.items()}


def _faint(path: Path) -> bool:
    """A flat or washed-out picture: paper texture, a tint, a Word watermark."""
    from PIL import Image

    try:
        with Image.open(path) as picture:
            sample = picture.convert("L").resize((64, 64), Image.Resampling.BOX)
    except (OSError, ValueError):
        return False
    histogram = sample.histogram()
    seen, median = 0, 0
    for median, count in enumerate(histogram):
        seen += count
        if seen * 2 >= 64 * 64:
            break
    far = sum(count for value, count in enumerate(histogram) if abs(value - median) > 32)
    return far < .1 * 64 * 64


def _flat(path: Path) -> bool:
    """A picture of mostly one colour: a pasted black bar or a plain note, never a photo."""
    from PIL import Image

    try:
        with Image.open(path) as picture:
            sample = picture.convert("RGB").resize((64, 64), Image.Resampling.BOX).point(lambda v: v // 32 * 32)
    except (OSError, ValueError):
        return False
    return max(count for count, _ in sample.getcolors(64 * 64)) >= .75 * 64 * 64


def _cover_assets(assets: list[dict], covers: list[dict], rasters: list[dict], directory: Path) -> list[dict]:
    """Illustrations that are covers painted over text, not artwork.

    A black bar or a plain note pasted "in front of text", or a Word shape
    drawn over a paragraph, hides the glyphs beneath it (they never reach the
    layout); reprinting it would put floating bars and untranslated English
    notes into the book. Photos and pictures of printed text pasted over
    text stay pictures.
    """
    raster_ids = {asset["id"] for asset in rasters}
    found = []
    for asset in assets:
        if asset.get("role") != "illustration":
            continue
        x0, y0, x1, y1 = asset["bbox"]
        area = (x1 - x0) * (y1 - y0)
        if area <= 0:
            continue
        hidden = 0.0
        for cover in covers:
            c0, c1, c2, c3 = cover["bbox"]
            if (c2 - c0) * (c3 - c1) > 2 * area:
                continue  # a page-sized cover is no proof about a smaller picture
            hidden += max(0.0, min(x1, c2) - max(x0, c0)) * max(0.0, min(y1, c3) - max(y0, c1))
        if hidden >= .8 * area and (asset["id"] not in raster_ids or (
                _flat(directory / asset["path"]) and _text_lines(directory / asset["path"]) < TEXT_RASTER_LINES)):
            found.append(asset)
    return found


# Prose lines that make a raster printed text (a scanned page, a pasted
# screenshot of paragraphs) rather than artwork.
TEXT_RASTER_LINES = 3


def _text_lines(path: Path, skip: list[tuple[float, float]] = ()) -> int:
    """Lines of running text in a picture: 0 for photos, art, diagrams and grids.

    A line is a band of dark-on-light (or light-on-dark) ink across much of
    the picture, densest in its middle (x-height, not box edges), broken into
    many irregular runs (letters and words, not a row of equal boxes); most
    lines share a left edge. ``skip`` gives (top, bottom) fractions of the
    picture's height covered by live text painted over it, which do not count.
    """
    from PIL import Image, ImageChops

    try:
        with Image.open(path) as picture:
            picture.draft("L", (1200, 1200))
            gray = picture.convert("L")
    except (OSError, ValueError, Image.DecompressionBombError):
        return 0
    gray.thumbnail((1000, 1000), Image.Resampling.BOX)
    width, height = gray.size
    if width < 64 or height < 32:
        return 0
    histogram = gray.histogram()
    seen = 0
    for median, count in enumerate(histogram):
        seen += count
        if seen * 2 >= width * height:
            break
    if median < 128:  # light text on a dark screen
        gray = ImageChops.invert(gray)
        median = 255 - median
        histogram = histogram[::-1]
    if median < 150:
        return 0  # no paper or screen background
    ink_level = median - 80
    ink = sum(histogram[:ink_level])
    if ink > .3 * width * height or sum(histogram[ink_level:median - 32]) > 1.5 * ink:
        return 0  # photographic tones, not printed text
    mask = gray.point(lambda value: 255 if value < ink_level else 0)
    # Columns inked top to bottom (a book gutter's shadow, a frame) are no text.
    keep = Image.new("L", (width, 1))
    keep.putdata([0 if value > 128 else 255 for value in mask.resize((width, 1), Image.Resampling.BOX).tobytes()])
    mask = ImageChops.multiply(mask, keep.resize((width, height), Image.Resampling.NEAREST))
    rows = list(mask.resize((1, height), Image.Resampling.BOX).tobytes())
    for top, bottom in skip:
        for y in range(max(int(top * height) - 2, 0), min(int(bottom * height) + 3, height)):
            rows[y] = 0
    bands, start = [], None
    for y, value in enumerate(rows + [0]):
        if value > 1 and start is None:
            start = y
        elif value <= 1 and start is not None:
            bands.append((start, y))
            start = None
    lines = []
    for top, bottom in bands:
        tall = bottom - top
        if not 4 <= tall <= height / 3:
            continue
        densest = max(range(top, bottom), key=lambda y: rows[y])
        if not top + .15 * tall <= densest <= bottom - .15 * tall:
            continue  # ruled boxes and frames: ink on the band's edges
        band = list(mask.crop((0, top, width, bottom)).resize((width, 1), Image.Resampling.BOX).tobytes())
        inked = [x for x, value in enumerate(band) if value > 8]
        if not inked:
            continue
        runs, run = [], 0
        for value in band + [0]:
            if value > 8:
                run += 1
            elif run:
                runs.append(run)
                run = 0
        span = inked[-1] - inked[0]
        mean = sum(runs) / len(runs)
        spread = (sum((run - mean) ** 2 for run in runs) / len(runs)) ** .5 / mean
        if (span >= .3 * width and len(runs) >= max(6, span / (4 * tall))
                and .04 <= sum(band) / 255 / max(span, 1) <= .5 and spread >= .25):
            lines.append((top, bottom, inked[0]))
    if len(lines) < TEXT_RASTER_LINES:
        return len(lines)
    typical = sorted(bottom - top for top, bottom, _ in lines)[len(lines) // 2]
    lines = [line for line in lines if typical / 2 <= line[1] - line[0] <= typical * 2]
    aligned = max((sum(1 for other in lines if abs(other[2] - line[2]) <= .02 * width) for line in lines),
                  default=0)
    return len(lines) if aligned * 2 >= len(lines) else 0


def _hidden_ocr_scans(page, rasters: list[dict], height) -> list[dict]:
    """Rasters under an aligned invisible (render mode 3) OCR text layer.

    Scanner software and OCRmyPDF place the page image with invisible text
    over it. Whatever its size, such a raster is the scanned page itself,
    not an illustration. Require the hidden text over rasters to be most of
    the page's text, so a native page with an OCR'd picture keeps it.

    OCR software with a resolution bug shifts or scales the layer off the
    picture (often into a margin), and it may be garbage. When nearly all of
    the page's text is invisible, a reader sees only the pictures; if they
    are page-sized they are the scan, wherever the layer landed.
    """
    import pypdfium2.raw as raw

    if not rasters:
        return []
    inside = [0] * len(rasters)
    hidden = total = invisible = 0
    text_page = page.get_textpage()
    try:
        for i in range(text_page.count_chars()):
            obj = raw.FPDFText_GetTextObject(text_page.raw, i)
            if not obj or chr(raw.FPDFText_GetUnicode(text_page.raw, i) or 32).isspace():
                continue  # generated spacing or whitespace
            total += 1
            if raw.FPDFTextObj_GetTextRenderMode(obj) != raw.FPDF_TEXTRENDERMODE_INVISIBLE:
                continue
            invisible += 1
            # Char boxes are in user space; raster bboxes are as displayed.
            box = _display_box(page, *text_page.get_charbox(i))
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            over = False
            for n, asset in enumerate(rasters):
                x0, y0, x1, y1 = asset["bbox"]
                if x0 <= x <= x1 and y0 <= y <= y1:
                    inside[n] += 1
                    over = True
            hidden += over
    finally:
        text_page.close()
    if hidden and hidden * 2 >= total:
        return [asset for asset, count in zip(rasters, inside) if count]
    width = page.get_size()[0]
    area = sum((a["bbox"][2] - a["bbox"][0]) * (a["bbox"][3] - a["bbox"][1]) for a in rasters)
    if invisible and invisible >= .9 * total and area >= .25 * width * height:
        return list(rasters)
    return []


def _scan_tiles(assets: list[dict], width: float, height: float) -> list[dict]:
    """Return the raster pieces of a text-free page printed as many small images.

    Print drivers (Microsoft Print to PDF, Edge, Word) may emit an image-only
    page as a grid of bands or one picture per text line, so no single raster
    looks like a scan. Require several line-shaped strips, or adjoining tiles
    covering much of the page; a photo gallery with gutters stays native. A
    picture far larger than its sibling tiles remains a real illustration.
    """
    if len(assets) < 3:
        return []
    page_area = width * height

    def area(asset):
        box = asset["bbox"]
        return (box[2] - box[0]) * (box[3] - box[1])

    median = sorted(area(a) for a in assets)[len(assets) // 2]
    tiles = [a for a in assets if area(a) < max(page_area * .05, median * 4)]
    if len(tiles) < 3:
        return []
    covered = sum(area(a) for a in tiles)
    strips = sum(1 for a in tiles if a["bbox"][2] - a["bbox"][0] >= 3 * (a["bbox"][3] - a["bbox"][1]))

    def adjoins(a, b):
        return (a is not b and a["bbox"][0] <= b["bbox"][2] + 1 and b["bbox"][0] <= a["bbox"][2] + 1
                and a["bbox"][1] <= b["bbox"][3] + 1 and b["bbox"][1] <= a["bbox"][3] + 1)

    if ((strips >= 3 and strips * 2 >= len(tiles) and covered >= page_area * .03)
            or (covered >= page_area * .35 and all(any(adjoins(a, b) for b in tiles) for a in tiles))):
        return tiles
    return []


def _text_panel(asset: dict, blocks: list[dict], page=None) -> bool:
    """A drawn shape that is only the background of the page's live text.

    Word covers, back-cover blurbs and tinted boxes put their prose on a
    filled shape. A crop of it would print the English text again as a
    picture beside its translation. Require nearly all of the page's text on
    the shape, including a sentence, so a chart with labels stays artwork.
    A plain filled or framed box with nothing else drawn in it is a panel
    whatever its text: a call-out round a minority of the page's prose, or a
    page border round labels, a list, verse, a contents page or a title page
    (no sentence there, yet the crop would still repeat the English lines).
    """
    x0, y0, x1, y1 = asset["bbox"]
    inside = [b for b in blocks if x0 < (b["bbox"][0] + b["bbox"][2]) / 2 < x1
              and y0 < (b["bbox"][1] + b["bbox"][3]) / 2 < y1]
    held = sum(len(b["text"]) for b in inside)
    bare = bool(inside) and page is not None and _bare_box(page, asset["bbox"])
    if bare and all(b.get("vertical") for b in inside):
        return True  # a framed vertical text box: its columns are read as text
    if held < 40:
        return False
    return bare or (held >= .9 * sum(len(b["text"]) for b in blocks)
                    and any(len(b["text"].split()) >= 6 and re.search(r"[.!?\u2026][\"'\u201d\u2019)]?$", b["text"])
                            for b in inside if b["type"] == "paragraph"))


def _table_grid(page, bbox: list[float], chars: list[dict]) -> bool:
    """A drawn table: cell rules and row shading behind live table text.

    Its crop would print the English table again as a picture beside the
    translated rows. Every drawing in it is a straight horizontal or vertical
    line or rectangle, nearly every box in it holds text, and most of its
    text lines are rows of several cells. Bar charts (empty bars), plots and
    diagrams (curves, slanted lines, arrowheads) keep their picture.
    """
    import pypdfium2.raw as raw

    x0, y0, x1, y1 = bbox

    def holds(box):
        return any(box[0] <= (c["x0"] + c["x1"]) / 2 <= box[2] and box[1] <= (c["top"] + c["bottom"]) / 2 <= box[3]
                   for c in glyphs)

    glyphs = [c for c in chars if c.get("text", "").strip() and x0 <= (c["x0"] + c["x1"]) / 2 <= x1
              and y0 <= (c["top"] + c["bottom"]) / 2 <= y1]
    lines = _lines(glyphs)
    if len(lines) < 3:
        return False
    rows = 0
    for line in lines:
        cells, reach = 1, None
        for char in sorted(line["chars"], key=lambda c: c["x0"]):
            if reach is not None and char["x0"] - reach >= line["size"] * 1.2:
                cells += 1
            reach = char["x1"] if reach is None else max(reach, char["x1"])
        rows += cells >= 2
    if rows * 2 < len(lines):
        return False
    boxes = empty = 0
    x, y = ctypes.c_float(), ctypes.c_float()
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=15):
        box = _display_box(page, *_object_bounds(obj))
        if not (x0 - 1 <= box[0] and y0 - 1 <= box[1] and box[2] <= x1 + 1 and box[3] <= y1 + 1):
            continue
        last = None
        for n in range(raw.FPDFPath_CountSegments(obj.raw)):
            segment = raw.FPDFPath_GetPathSegment(obj.raw, n)
            kind = raw.FPDFPathSegment_GetType(segment)
            if kind == raw.FPDF_SEGMENT_BEZIERTO:
                return False
            if not raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y)):
                return False
            if kind == raw.FPDF_SEGMENT_LINETO and last and abs(x.value - last[0]) > .5 and abs(y.value - last[1]) > .5:
                return False  # a slanted line: a plot, an arrow, a diagram
            last = (x.value, y.value)
        if box[2] - box[0] >= 3 and box[3] - box[1] >= 3:
            boxes += 1
            empty += not holds(box)
    return empty * 10 <= boxes


def _bare_box(page, bbox: list[float]) -> bool:
    """Whether every drawing in bbox is a simple shape spanning all of it:
    the fill or frame of a box (rounded corners allowed), no chart, rule or
    ornament inside."""
    import pypdfium2.raw as raw

    shapes = 0
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_SHADING], max_depth=15):
        box = _display_box(page, *_object_bounds(obj))
        if not (bbox[0] - 1 <= box[0] and bbox[1] - 1 <= box[1] and box[2] <= bbox[2] + 1 and box[3] <= bbox[3] + 1):
            continue
        if (obj.type != raw.FPDF_PAGEOBJ_PATH or raw.FPDFPath_CountSegments(obj.raw) > 24
                or box[2] - box[0] < .9 * (bbox[2] - bbox[0]) or box[3] - box[1] < .9 * (bbox[3] - bbox[1])):
            return False
        shapes += 1
    return shapes > 0


def _curved_art(page, bbox: list[float], limit: int = 24) -> bool:
    """Whether drawings in bbox hold many curves: lettering converted to
    outlines or an ornament, not just the panel's rectangles and rules."""
    import pypdfium2.raw as raw

    curves = 0
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=15):
        box = _display_box(page, *_object_bounds(obj))
        if not (bbox[0] - 1 <= box[0] and bbox[1] - 1 <= box[1] and box[2] <= bbox[2] + 1 and box[3] <= bbox[3] + 1):
            continue
        for n in range(raw.FPDFPath_CountSegments(obj.raw)):
            segment = raw.FPDFPath_GetPathSegment(obj.raw, n)
            if raw.FPDFPathSegment_GetType(segment) == raw.FPDF_SEGMENT_BEZIERTO:
                curves += 1
                if curves >= limit:
                    return True
    return False


def _outlined_text(page, bbox: list[float]) -> tuple[int, list[float] | None]:
    """Glyphs of running text converted to outlines in a vector drawing (0 if
    it is art), and the box of any chart or drawing joined to that text.

    "Create Outlines" proofs and ``gs -dNoOutputFonts`` print every letter as
    a small filled path: no font, no text layer, yet the drawing is lines of
    print that only OCR can read. A drawing counts as such lettering when
    nearly all its shapes are glyph-sized, varied (letters, not a row of equal
    dots or squares), partly curved, and lined up in rows of closely spaced
    pieces whose bands fill much of its height. Charts, diagrams and
    ornaments keep bars, boxes and large shapes, or leave most of their
    height empty of type (a row of tick labels under a plot). A chart set
    close to outlined paragraphs joins their drawing; its box takes the bars
    and the short label lines beside them, not the paragraphs' full lines.
    """
    import pypdfium2.raw as raw

    width, height = page.get_size()
    tallest = 40 * max(1.0, (width * height) ** .5 / REFERENCE_PAGE_SIDE)
    pieces: list[tuple[list[float], bool]] = []
    art: list[list[float]] = []
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_SHADING], max_depth=15):
        if _paper_path(obj):
            continue
        box = _display_box(page, *_object_bounds(obj))
        if not (bbox[0] - 1 <= box[0] and bbox[1] - 1 <= box[1] and box[2] <= bbox[2] + 1 and box[3] <= bbox[3] + 1):
            continue
        if box[2] - box[0] < .5 or box[3] - box[1] < .5:
            continue  # rules and axes, as in _vector_images
        mode, stroke = ctypes.c_int(), ctypes.c_int()
        if (obj.type != raw.FPDF_PAGEOBJ_PATH or not raw.FPDFPath_GetDrawMode(obj.raw, ctypes.byref(mode),
                                                                             ctypes.byref(stroke))
                or not mode.value or box[3] - box[1] > tallest):
            art.append(box)
            continue
        moves = curves = 0
        for n in range(raw.FPDFPath_CountSegments(obj.raw)):
            kind = raw.FPDFPathSegment_GetType(raw.FPDFPath_GetPathSegment(obj.raw, n))
            moves += kind == raw.FPDF_SEGMENT_MOVETO
            curves += kind == raw.FPDF_SEGMENT_BEZIERTO
        if box[2] - box[0] > tallest and not (moves >= 3 and curves >= 4):
            art.append(box)  # a bar or a band, not a letter (nor a word drawn as one path)
            continue
        pieces.append((box, curves > 0))
    lines: list[list[tuple[list[float], bool]]] = []
    for piece in sorted(pieces, key=lambda p: (p[0][1] + p[0][3]) / 2):
        middle = (piece[0][1] + piece[0][3]) / 2
        line = next((line for line in lines if min(p[0][1] for p in line) <= middle
                     <= max(p[0][3] for p in line)), None)
        if line is None:
            lines.append([piece])
        else:
            line.append(piece)
    text: list[tuple[list[float], bool]] = []
    covered = 0.0
    for line in lines:
        line.sort(key=lambda p: p[0][0])
        tall = max(p[0][3] for p in line) - min(p[0][1] for p in line)
        runs = [[line[0]]]
        for previous, piece in zip(line, line[1:]):
            if piece[0][0] - previous[0][2] > tall:
                runs.append([])
            runs[-1].append(piece)
        if any(len(run) >= 3 for run in runs):
            text.extend(piece for run in runs if len(run) >= 3 for piece in run)
            covered += tall
    if len(text) < 4 or len(text) < .8 * (len(pieces) + len(art)):
        return 0, None
    if sum(curved for _, curved in text) < .2 * len(text):
        return 0, None  # rows of squares or bars: a waffle chart, a grid of swatches
    sizes = [p[0][2] - p[0][0] for p in text]
    mean = sum(sizes) / len(sizes)
    if (sum((size - mean) ** 2 for size in sizes) / len(sizes)) ** .5 < .2 * mean:
        return 0, None  # equal dots or icons in a row
    if covered < .3 * (bbox[3] - bbox[1]):
        return 0, None
    if not art:
        return len(text), None
    figure = [min(b[0] for b in art), min(b[1] for b in art), max(b[2] for b in art), max(b[3] for b in art)]
    reach = 2 * sorted(max(p[0][3] for p in line) - min(p[0][1] for p in line) for line in lines)[len(lines) // 2]
    extents = [[min(p[0][0] for p in line), min(p[0][1] for p in line),
                max(p[0][2] for p in line), max(p[0][3] for p in line)] for line in lines]
    grown = True
    while grown:  # tick labels and legends beside the drawing, not full text lines
        grown = False
        for box in extents:
            if (figure[0] - reach <= box[0] and box[2] <= figure[2] + reach
                    and box[1] <= figure[3] + reach and figure[1] - reach <= box[3]
                    and not (figure[0] <= box[0] and figure[1] <= box[1]
                             and box[2] <= figure[2] and box[3] <= figure[3])):
                figure = [min(figure[0], box[0]), min(figure[1], box[1]),
                          max(figure[2], box[2]), max(figure[3], box[3])]
                grown = True
    return len(text), figure


def _union_coverage(boxes: list[list[float]], width: float, height: float) -> float:
    """Fraction of the page covered by the union of (possibly tiled) rasters."""
    if not width or not height or sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) < .85 * width * height:
        return 0.0  # cheap bound; callers only ask whether coverage exceeds .85
    xs = sorted({min(max(v, 0), width) for box in boxes for v in (box[0], box[2])})
    covered = 0.0
    for left, right in zip(xs, xs[1:]):
        spans = sorted((box[1], box[3]) for box in boxes if box[0] <= left and box[2] >= right)
        top = bottom = None
        for y0, y1 in spans:
            y0, y1 = max(y0, 0), min(y1, height)
            if bottom is None or y0 > bottom:
                if bottom is not None:
                    covered += (right - left) * (bottom - top)
                top, bottom = y0, y1
            else:
                bottom = max(bottom, y1)
        if bottom is not None:
            covered += (right - left) * (bottom - top)
    return covered / (width * height)


def _join_repeats(groups: list[list[float]]) -> list[list[float]]:
    """Join a run of similar drawings in one row or column into one picture.

    Bunting, a border of stars or a row of icons is one decoration; printed
    as separate pictures it becomes a column of fragments down the page.
    A run needs at least four similar shapes (each side within 1.6x), lined
    up with gaps no wider than the shapes themselves.
    """
    def similar(a, b):
        return all(max(x, y) <= 1.6 * min(x, y) for x, y in
                   ((a[2] - a[0], b[2] - b[0]), (a[3] - a[1], b[3] - b[1])))

    def neighbours(a, b, axis):
        across, along = (1, 0) if axis == 0 else (0, 1)
        lo, hi = max(a[across], b[across]), min(a[across + 2], b[across + 2])
        size = min(a[across + 2] - a[across], b[across + 2] - b[across])
        gap = max(a[along], b[along]) - min(a[along + 2], b[along + 2])
        reach = min(a[along + 2] - a[along], b[along + 2] - b[along])
        return hi - lo >= .8 * size and gap <= reach

    groups = [list(g) for g in groups]
    for axis in (0, 1):
        runs: list[list[list[float]]] = []
        for box in sorted(groups, key=lambda g: g[axis]):
            run = next((r for r in runs if similar(r[-1], box) and neighbours(r[-1], box, axis)), None)
            if run is None:
                runs.append([box])
            else:
                run.append(box)
        groups = []
        for run in runs:
            if len(run) >= 4:
                groups.append([min(g[0] for g in run), min(g[1] for g in run),
                               max(g[2] for g in run), max(g[3] for g in run)])
            else:
                groups.extend(run)
    return groups


def _paper_path(obj) -> bool:
    """A path painted only in paper white (filled and/or stroked)."""
    import pypdfium2.raw as raw

    if obj.type != raw.FPDF_PAGEOBJ_PATH:
        return False
    mode, stroke = ctypes.c_int(), ctypes.c_int()
    if not raw.FPDFPath_GetDrawMode(obj.raw, ctypes.byref(mode), ctypes.byref(stroke)):
        return False
    painted = []
    if mode.value:
        painted.append(raw.FPDFPageObj_GetFillColor)
    if stroke.value:
        painted.append(raw.FPDFPageObj_GetStrokeColor)
    for get in painted:
        rgba = [ctypes.c_uint() for _ in range(4)]
        if not get(obj.raw, *(ctypes.byref(v) for v in rgba)) or not all(v.value >= 247 for v in rgba[:3]):
            return False
    return bool(painted)


def _drawing_boxes(page):
    """Displayed boxes of the page's vector shapes that may be artwork."""
    import pypdfium2.raw as raw

    width, height = page.get_size()
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_SHADING], max_depth=15):
        if _paper_path(obj):
            continue  # an editor's whiteout box is invisible on the page, not artwork
        box = _display_box(page, *_object_bounds(obj))
        box = [max(0, box[0]), max(0, box[1]), min(width, box[2]), min(height, box[3])]
        if box[2] - box[0] < .5 or box[3] - box[1] < .5:
            continue  # rules, including footnote separators
        if (box[2] - box[0]) * (box[3] - box[1]) > width * height * .85:
            continue  # page background
        yield box


def _folio_badge(page, bbox) -> bool:
    """A small shape in the top or bottom margin drawn behind the page number.

    Word footers put the folio on a filled box, tab or circle. It is page
    furniture, never artwork to print in the body.
    """
    import pypdfium2.raw as raw

    width, height = page.get_size()
    if (bbox[2] - bbox[0] > width * .2 or bbox[3] - bbox[1] > height * .06
            or (bbox[1] < height * .9 and bbox[3] > height * .1)):
        return False
    text_page = page.get_textpage()
    try:
        inside = ""
        for i in range(text_page.count_chars()):
            box = _display_box(page, *text_page.get_charbox(i))
            if bbox[0] <= (box[0] + box[2]) / 2 <= bbox[2] and bbox[1] <= (box[1] + box[3]) / 2 <= bbox[3]:
                inside += chr(raw.FPDFText_GetUnicode(text_page.raw, i) or 32)
    finally:
        text_page.close()
    return folio_number(inside) is not None


def _vector_images(page, page_no: int, directory: Path, first_index: int,
                   raster_boxes: list[list[float]]) -> list[dict]:
    """Retain vector illustrations, joining nearby drawing components."""
    width, height = page.get_size()
    # Gaps and sizes are judged as on a book page: a poster or banner is a
    # scaled-up sheet, so its drawings' parts lie proportionally further apart.
    scale = max(1.0, (width * height) ** .5 / REFERENCE_PAGE_SIDE)
    gap = 12 * scale
    groups: list[list[float]] = []
    for box in _drawing_boxes(page):
        if any(box[0] >= b[0] and box[1] >= b[1] and box[2] <= b[2] and box[3] <= b[3]
               for b in raster_boxes):
            continue
        touching = [g for g in groups if not (box[2] + gap < g[0] or g[2] + gap < box[0]
                                               or box[3] + gap < g[1] or g[3] + gap < box[1])]
        for group in touching:
            box = [min(box[0], group[0]), min(box[1], group[1]),
                   max(box[2], group[2]), max(box[3], group[3])]
            groups.remove(group)
        groups.append(box)
    images: list[dict] = []
    for bbox in _join_repeats(groups):
        if (bbox[2] - bbox[0] < 18 * scale or bbox[3] - bbox[1] < 18 * scale
                or _decorative_band(bbox, width, height) or _folio_badge(page, bbox)):
            continue
        ident = f"img-p{page_no:04d}-{first_index + len(images):03d}"
        relative = f"assets/{ident}.png"
        _save_crop(page, bbox, directory / relative)
        images.append({"id": ident, "path": relative, "source_page": page_no,
                       "bbox": bbox, "role": "illustration"})
    return images


# "Figure 3.1:", "Table IV", "Obr. 2" - a caption, never a diagram label.
_CAPTION_START = re.compile(r"(?i:fig(?:ure)?|table|chart|diagram|plate|map|exhibit|illustration|scheme|graph"
                            r"|obr(?:ázek)?|tab(?:ulka)?|graf|schéma|abb(?:ildung)?)\b\.?\s*(?:\d|[IVXLC]+\b)")


def _text_runs(chars: list[dict], width: float, height: float) -> list[dict]:
    """Glyph runs: one baseline of one direction, split at gaps wider than an em.

    A run is the text of one diagram box line or arrow label; labels of side
    by side boxes on a shared baseline stay separate runs.
    """
    runs: list[dict] = []
    boxed = list(zip(chars, with_line_boxes(chars)))
    for quarter in range(4):
        pairs = [(framed, char) for char, shown in boxed
                 if shown.get("text", "").strip() and not vertical_writing(shown) and text_orientation(shown) == quarter
                 for framed in to_text_frame([shown], quarter, width, height)]
        lines: list[list[tuple[dict, dict]]] = []
        for framed, char in sorted(pairs, key=lambda pair: (pair[0]["bottom"], pair[0]["x0"])):
            size = float(framed.get("size") or 0) or framed["bottom"] - framed["top"]
            line = next((line for line in lines
                         if abs(line[-1][0]["bottom"] - framed["bottom"]) <= max(1.0, size * .3)), None)
            if line is None:
                lines.append([(framed, char)])
            else:
                line.append((framed, char))
        for line in lines:
            line.sort(key=lambda pair: pair[0]["x0"])
            run: list[tuple[dict, dict]] = []
            for pair in line:
                size = float(pair[0].get("size") or 0) or pair[0]["bottom"] - pair[0]["top"]
                if run and pair[0]["x0"] - run[-1][0]["x1"] > max(size, 2.0):
                    runs.append({**_run(run), "quarter": quarter})
                    run = []
                run.append(pair)
            runs.append({**_run(run), "quarter": quarter})
    return runs


def _run(pairs: list[tuple[dict, dict]]) -> dict:
    text, previous = "", None
    for framed, _ in pairs:
        size = float(framed.get("size") or 0) or framed["bottom"] - framed["top"]
        if previous is not None and framed["x0"] - previous["x1"] > size * .2:
            text += " "
        text += framed["text"]
        previous = framed
    chars = [char for _, char in pairs]
    return {"chars": chars, "text": " ".join(text.split()),
            "size": statistics.median([float(f.get("size") or 0) or f["bottom"] - f["top"] for f, _ in pairs]),
            "box": [min(c["x0"] for c in chars), min(c["top"] for c in chars),
                    max(c["x1"] for c in chars), max(c["bottom"] for c in chars)]}


def _diagram_labels(chars: list[dict], figures: list[dict], width: float, height: float) -> tuple[list[dict], list[dict]]:
    """Leave a drawn diagram's labels in its picture, out of the prose.

    Flowcharts, pipelines and charts carry live text: box labels, arrow labels
    and axis ticks. Read as prose they come out as row-by-row word salad
    between paragraphs, ALL-CAPS labels turn into chapter headings, and the
    reader sees every label twice. A figure owns the text inside its drawing
    when that text is labels: at least three short runs (up to six words, no
    larger than 12 pt on a book page), side by side somewhere, sparse in the
    drawing. A UML or chart drawing may also carry its title (up to 18 pt)
    and a few long code-list entries; those go with the labels as long as
    labels make up three quarters of its text, or the drawing has sideways
    text (an axis title) and its other text is short. Tinted prose boxes,
    boxed lists, cover titles and captions are left as text. Short label-sized runs hugging the drawing (arrow labels
    above boxes, a connector label overhanging it) belong to it too, and the
    picture's crop is widened to include them.

    Returns the glyphs to read as prose and the figures whose box grew.
    """
    if not figures or not chars:
        return chars, []
    scale = max(1.0, (width * height) ** .5 / REFERENCE_PAGE_SIDE)
    runs = _text_runs(chars, width, height)

    def label(run):
        words = run["text"].split()
        return (0 < len(words) <= 6 and run["size"] <= 12 * scale
                and not _CAPTION_START.match(run["text"]))

    def title(run):
        # A diagram's own title or a boxed package name, set a little larger.
        return (0 < len(run["text"].split()) <= 6 and run["size"] <= 18 * scale
                and not _CAPTION_START.match(run["text"]))

    def entry(run):
        # A long code-list entry ("Start and End of Flow = 4:") at label size.
        return (len(run["text"].split()) <= 12 and run["size"] <= 12 * scale
                and run["text"][-1:] not in ".!?" and not _CAPTION_START.match(run["text"]))

    def centre_in(run, box):
        x, y = (run["box"][0] + run["box"][2]) / 2, (run["box"][1] + run["box"][3]) / 2
        return box[0] <= x <= box[2] and box[1] <= y <= box[3]

    owned: set[int] = set()
    grown: list[dict] = []
    for figure in figures:
        box = list(figure["bbox"])
        inside = [run for run in runs if id(run) not in owned and centre_in(run, box)]
        area = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
        inked = sum((r["box"][2] - r["box"][0]) * (r["box"][3] - r["box"][1]) for r in inside)
        side_by_side = any(a["box"][2] < b["box"][0] for a in inside for b in inside)
        if len(inside) < 3 or not side_by_side or inked > area * .35:
            continue
        # One title or long entry does not make a diagram prose: labels must
        # dominate, unless sideways text (a chart's axis title) marks it as a
        # chart whose few words are all short.
        others = [run for run in inside if not label(run)]
        if others and not (len(others) * 4 <= len(inside) and all(title(r) or entry(r) for r in others)
                           or len({r["quarter"] for r in inside}) > 1 and len(others) < len(inside)
                           and all(map(title, others))):
            continue
        biggest = max(run["size"] for run in inside if label(run))
        taken = list(inside)
        for run in runs:
            if id(run) in owned or run in inside or not label(run) or run["size"] > biggest * 1.2:
                continue
            r = run["box"]
            dx = max(box[0] - r[2], r[0] - box[2], 0.0)
            dy = max(box[1] - r[3], r[1] - box[3], 0.0)
            if (dx and dy) or max(dx, dy) > run["size"] or any(f is not figure and centre_in(run, f["bbox"])
                                                                for f in figures):
                continue
            if len(run["text"].split()) >= 3 and run["text"][-1:] in ".!?":
                continue  # the closing line of a paragraph beside the figure
            # A label stands alone; a line with prose just beyond it (away from
            # the drawing) is part of a paragraph.
            reach = run["size"] * 1.8
            if any(other is not run and len(other["text"].split()) > 6
                   and abs(other["size"] - run["size"]) <= run["size"] * .15
                   and (dy and min(r[2], other["box"][2]) > max(r[0], other["box"][0])
                        and (0 <= r[1] - other["box"][3] <= reach if r[3] <= box[1]
                             else 0 <= other["box"][1] - r[3] <= reach)
                        or dx and min(r[3], other["box"][3]) > max(r[1], other["box"][1])
                        and (0 <= r[0] - other["box"][2] <= reach if r[2] <= box[0]
                             else 0 <= other["box"][0] - r[2] <= reach))
                   for other in runs):
                continue
            taken.append(run)
        for run in taken:
            owned.add(id(run))
        new = [max(0.0, min([box[0]] + [r["box"][0] for r in taken])), max(0.0, min([box[1]] + [r["box"][1] for r in taken])),
               min(width, max([box[2]] + [r["box"][2] for r in taken])), min(height, max([box[3]] + [r["box"][3] for r in taken]))]
        if new != box:
            figure["bbox"] = new
            grown.append(figure)
    if not owned:
        return chars, []
    drop = {id(char) for run in runs if id(run) in owned for char in run["chars"]}
    return [char for char in chars if id(char) not in drop], grown


def _pictorial(page_image, crop) -> bool:
    """Whether a page-image region is mostly picture tone rather than paper.

    Type on paper inks well under a fifth of a page even when densely set;
    a photograph or painting covers most of its box with mid and dark tones.
    """
    gray = page_image.convert("L")
    histogram = gray.histogram()
    total, seen, paper = sum(histogram), 0, 255
    for level in range(255, -1, -1):  # paper tone: the brightest 2% of the page
        seen += histogram[level]
        if seen >= total * .02:
            paper = level
            break
    region = gray.crop(crop)
    region.thumbnail((256, 256))
    counts = region.histogram()
    toned = sum(counts[:max(0, round(paper * .8))])
    return toned >= .4 * max(1, sum(counts))


def _normalize_ocr(raw: str, metadata: dict, directory: Path) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned)
    # Old adapters/checkpoints can still return prose. Broken JSON is an error.
    if not cleaned:
        raise BookTrError("bad_pdf", f"Empty OCR response for page {metadata['index']}")
    if not cleaned.startswith("{"):
        text = "" if cleaned == "[EMPTY]" else cleaned
        return {**metadata, "text": text,
                "blocks": [{"type": "paragraph", "text": p} for p in re.split(r"\n\s*\n", text) if p],
                "footnotes": [], "warnings": ["Legacy plain-text OCR did not provide layout metadata."]}
    try:
        data = json.loads(cleaned)
        if not isinstance(data, dict) or not isinstance(data.get("blocks"), list):
            raise ValueError("OCR needs a blocks array")
        notes, figures = data.get("footnotes", []), data.get("figures", [])
        if not isinstance(notes, list) or not isinstance(figures, list):
            raise ValueError("OCR notes and figures must be arrays")
        continuations = data.get("footnote_continuations", [])
        if not isinstance(continuations, list):
            raise ValueError("OCR note continuations must be an array")
        continued = []
        for continuation in continuations:
            text = continuation.get("text")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("empty OCR note continuation")
            continued.append({"text": text.strip(), "source_page": metadata["index"]})
        page_no = metadata["index"]
        footnotes, labels = [], {}
        elsewhere = {}  # key -> printed marker of a note whose body is not on this page
        for note in notes:
            label, text = str(note["label"]).strip(), str(note["text"]).strip()
            key = str(note.get("key", label)).strip()
            if key and label and not text:
                elsewhere.setdefault(key, label)
                continue
            if not key or not label or not text:
                raise ValueError("empty OCR footnote")
            bbox = None
            if note.get("bbox") is not None:
                box = note["bbox"]
                if (not isinstance(box, list) or len(box) != 4
                        or not all(type(v) in (int, float) and 0 <= v <= 1000 for v in box)
                        or box[2] <= box[0] or box[3] <= box[1]):
                    raise ValueError("invalid OCR footnote coordinates")
                bbox = [v / 1000 * (metadata["width"] if k % 2 == 0 else metadata["height"])
                        for k, v in enumerate(box)]

            # Some OCR models emit the same physical definition once per
            # reference. Text equality alone is unsafe: two sections can each
            # print "1 Ibid.". Consolidate only matching physical locations.
            duplicate = None
            for existing in footnotes:
                if (existing["label"] != label or re.sub(r"\s+", " ", existing["text"])
                        != re.sub(r"\s+", " ", text)):
                    continue
                if bbox is None or existing.get("bbox") is None:
                    raise ValueError("identical OCR definitions need physical note coordinates")
                original = existing["bbox"]
                overlap = (max(0, min(original[2], bbox[2]) - max(original[0], bbox[0]))
                           * max(0, min(original[3], bbox[3]) - max(original[1], bbox[1])))
                original_area = (original[2] - original[0]) * (original[3] - original[1])
                area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
                if overlap / (original_area + area - overlap) >= .8:
                    if duplicate is not None:
                        raise ValueError("ambiguous overlapping physical note coordinates")
                    duplicate = existing
                elif overlap:
                    raise ValueError("ambiguous overlapping physical note coordinates")
            if key in labels and (duplicate is None or labels[key] != duplicate["id"]):
                raise ValueError("duplicate OCR footnote key for distinct definitions")
            if duplicate is not None:
                labels[key] = duplicate["id"]
                continue
            ident = footnote_id(page_no, len(footnotes) + 1)
            labels[key] = ident
            normalized_note = {"id": ident, "label": label, "text": text, "source_page": page_no}
            if bbox is not None:
                normalized_note["bbox"] = bbox
            footnotes.append(normalized_note)
        blocks, unmatched = [], 0
        for block in data["blocks"]:
            text = str(block["text"]).strip()
            if not text:
                continue
            for label, ident in labels.items():
                text = text.replace(f"[[FN:{label}]]", f"[[FN:{ident}]]")
            text, missing = _unmatched_markers(text, elsewhere)
            unmatched += missing
            normalized = {"type": "heading" if block.get("type") == "heading" else "paragraph", "text": text}
            if block.get("bbox") is not None:
                box = block["bbox"]
                if (not isinstance(box, list) or len(box) != 4
                        or not all(isinstance(v, (int, float)) and 0 <= v <= 1000 for v in box)
                        or box[2] <= box[0] or box[3] <= box[1]):
                    raise ValueError("invalid OCR paragraph coordinates")
                normalized["bbox"] = [v / 1000 * (metadata["width"] if k % 2 == 0 else metadata["height"])
                                      for k, v in enumerate(box)]
            blocks.append(normalized)
        images = [dict(image) for image in metadata["images"]]
        # Keep the printed cover only with positive visual evidence and a
        # short lettering-only transcription. Never infer it from page number.
        cover = (page_no == 1 and bool(metadata.get("cover"))
                 and data.get("decorative_cover") is True and not footnotes and not continued
                 and len(blocks) <= 6 and sum(len(b["text"].split()) for b in blocks) <= 32
                 and not any(re.search(r"\b(?:chapter|kapitola|chapitre|kapitel)\b|[.!?][”\"]?$",
                                       b["text"], re.I) for b in blocks))
        if cover:
            metadata = {**metadata, "cover_lettering": blocks}
            figures, blocks = [], []
        if figures:
            from PIL import Image

            with Image.open(directory / metadata["ocr_image"]) as page_image:
                for n, figure in enumerate(figures, start=1):
                    box = figure["bbox"]
                    if (not isinstance(box, list) or len(box) != 4
                            or not all(isinstance(v, (int, float)) and 0 <= v <= 1000 for v in box)
                            or box[2] <= box[0] or box[3] <= box[1]):
                        raise ValueError("invalid OCR figure coordinates")
                    ident = f"figure-p{page_no:04d}-{n:03d}"
                    relative = f"assets/{ident}.png"
                    bbox = [v / 1000 * (metadata["width"] if k % 2 == 0 else metadata["height"])
                            for k, v in enumerate(box)]
                    crop = tuple(round(v / 1000 * (page_image.width if k % 2 == 0 else page_image.height))
                                 for k, v in enumerate(box))
                    if blocks or footnotes or continued:
                        whole = (box[2] - box[0]) * (box[3] - box[1]) > 850000
                        inside, unplaced = [], bool(continued)
                        for item in [*blocks, *footnotes]:
                            if not (bounds := item.get("bbox")):
                                unplaced = True
                                continue
                            overlap = (max(0, min(bounds[2], bbox[2]) - max(bounds[0], bbox[0]))
                                       * max(0, min(bounds[3], bbox[3]) - max(bounds[1], bbox[1])))
                            if overlap > .6 * (bounds[2] - bounds[0]) * (bounds[3] - bounds[1]):
                                inside.append(item)
                        # A photograph plate may fill the leaf, or carry its
                        # caption printed inside it. Keep it only when every
                        # text item is placed, what lies inside is a short
                        # caption (not prose or notes) and the crop is a
                        # picture, not a page of type.
                        if whole or inside:
                            figure_area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
                            plate = (not (whole and unplaced)
                                     and not any(item is note for item in inside for note in footnotes)
                                     and sum(len(item["text"].split()) for item in inside) <= 40
                                     and sum((b[2] - b[0]) * (b[3] - b[1]) for b in
                                             (item["bbox"] for item in inside)) <= .08 * figure_area
                                     and _pictorial(page_image, crop))
                            if not plate:
                                raise ValueError("whole-page figure contains source text" if whole
                                                 else "artwork overlaps transcribed text")
                    duplicate = False
                    for existing in images:
                        a = existing["bbox"]
                        overlap = max(0, min(a[2], bbox[2]) - max(a[0], bbox[0])) * max(0, min(a[3], bbox[3]) - max(a[1], bbox[1]))
                        area = (a[2] - a[0]) * (a[3] - a[1])
                        new_area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
                        if (existing["role"] == "scan_background" and (blocks or footnotes or continued)):
                            continue
                        if overlap / max(1, area + new_area - overlap) > .75:
                            existing["role"] = "illustration"
                            duplicate = True
                            break
                    if duplicate:
                        continue
                    page_image.crop(crop).save(directory / relative, "PNG")
                    images.append({"id": ident, "path": relative, "source_page": page_no,
                                   "bbox": bbox, "role": "illustration"})
        text = "\n\n".join(("## " if b["type"] == "heading" else "") + b["text"] for b in blocks)
        references = set(note_tokens(text))
        note_ids = {note["id"] for note in footnotes}
        if references - note_ids:
            raise ValueError("OCR reference has no matching original note")
        warnings = [f"Footnote {note['label']} on source page {page_no} needs visual anchor repair."
                    for note in footnotes if note["id"] not in references]
        if unmatched:
            log.info("OCR page %d: %d note markers without a printed note", page_no, unmatched)
        return {**metadata, "text": text, "blocks": blocks, "footnotes": footnotes,
                "images": images, "warnings": warnings, "footnote_continuations": continued}
    except (ValueError, TypeError, KeyError) as exc:
        raise BookTrError("bad_pdf", f"Invalid OCR layout for page {metadata['index']}: {exc}") from exc


def _unmatched_markers(text: str, elsewhere: dict) -> tuple[str, int]:
    """Markers whose note is not printed on this page, as [[REF:label]] tokens.

    An excerpt or a book with endnotes cites notes printed on other pages.
    _link_endnotes links such a marker to a later note with its label, or
    prints the label back. A key without a known printed label is dropped
    rather than guessed. Returns the text and the number of markers changed.
    """
    count = 0

    def label(raw: str) -> str:
        raw = unicodedata.normalize("NFKC", raw).strip()
        return raw if REF_TOKEN.fullmatch(f"[[REF:{raw}]]") else ""

    def known(match):
        nonlocal count
        count += 1
        printed = label(elsewhere.get(match[1], "")) or label(match[1])
        return f"[[REF:{printed}]]" if printed else ""

    def reference(match):
        if REF_TOKEN.fullmatch(match[0]):
            return match[0]
        printed = label(match[1])
        return f"[[REF:{printed}]]" if printed else match[1]

    text = re.sub(r"\[\[FN:(?!fn-p)([^\]]+)\]\]", known, text)
    return re.sub(r"\[\[REF:([^\]]*)\]\]", reference, text), count


def _repair_anchors(raw: str, metadata: dict) -> dict:
    """Accept visual annotation only when all original prose remains exact."""
    try:
        data = json.loads(raw)
        annotated = data["blocks"]
        notes = {note["id"]: note["label"] for note in metadata["footnotes"]}
        blocks = []
        seen = set()
        for index, block in enumerate(metadata["blocks"]):
            replacement = annotated[str(index)]
            if not isinstance(replacement, str) or not set(note_tokens(replacement)).issubset(notes):
                raise ValueError("unknown note reference")
            # Each token consumes only the original printed marker (or an
            # existing token); nothing else may change during visual repair.
            pieces = []
            cursor = 0
            for match in NOTE_TOKEN.finditer(replacement):
                pieces.append((replacement[cursor:match.start()], match[1]))
                cursor = match.end()
            original = block["text"]
            positions = {0}
            for prefix, ident in pieces:
                positions = {position + len(prefix) for position in positions
                             if original.startswith(prefix, position)}
                label = notes[ident]
                choices = (f"[[FN:{ident}]]", f"[[REF:{label}]]", f"[{label}]", label, "")
                positions = {position + len(choice) for position in positions for choice in choices
                             if original.startswith(choice, position)}
                seen.add(ident)
            suffix = replacement[cursor:]
            if not any(original[position:] == suffix for position in positions):
                raise ValueError("visual anchor repair altered original prose")
            blocks.append({**block, "text": replacement})
        if seen != set(notes):
            raise ValueError("not every original footnote has a reference")
        result = {**metadata, "blocks": blocks, "warnings": [], "anchor_repair": False}
        result["text"] = "\n\n".join(("## " if b["type"] == "heading" else "") + b["text"] for b in blocks)
        return result
    except (ValueError, TypeError, KeyError) as exc:
        raise BookTrError("bad_pdf", f"Cannot confidently locate source footnotes on page {metadata['index']}: {exc}") from exc


def _thin_rules(pl_page) -> list[dict]:
    """Filled hairline rectangles, as pdfTeX draws its footnote rule (`re f`).

    Underlines drawn the same way hug the glyphs above them; they are skipped.
    """
    rules = []
    for rect in pl_page.rects:
        if not rect.get("fill") or rect["bottom"] - rect["top"] >= 2 or _white(rect.get("non_stroking_color")):
            continue
        if not any(c["x0"] < rect["x1"] and c["x1"] > rect["x0"] and c["top"] < rect["top"] < c["bottom"] + 3
                   for c in pl_page.chars if c.get("text", "").strip()):
            rules.append(rect)
    return rules


def _dark_boxes(pl_page) -> list[dict]:
    """Opaque dark filled rectangles (an applied redaction's black box).

    They go with the rules to the layout, which counts a box at the start or
    end of a text line as part of the line: it stands where words were.
    """
    boxes = []
    for shape in [*pl_page.rects, *pl_page.curves]:
        color = shape.get("non_stroking_color")
        if (not shape.get("fill") or shape["x1"] - shape["x0"] < 2 or shape["bottom"] - shape["top"] < 2
                or not isinstance(color, (tuple, list)) or len(color) not in (1, 3, 4)
                or not all(isinstance(v, (int, float)) for v in color)):
            continue
        if len(color) == 4:
            light = sum((1 - c) * (1 - color[3]) for c in color[:3]) / 3
        else:
            light = sum(color) / len(color)
        if light >= .35:
            continue
        if "pts" in shape and shape.get("object_type") == "curve":
            corners = {(round(x, 1), round(y, 1)) for x, y in shape["pts"]}
            if len(corners) != 4 or len({x for x, _ in corners}) != 2 or len({y for _, y in corners}) != 2:
                continue
        boxes.append({"x0": shape["x0"], "x1": shape["x1"], "top": shape["top"], "bottom": shape["bottom"],
                      "opaque_box": True})
    return boxes


def _pend(pending: Counter, page: dict) -> None:
    """Count a page's endnote markers; each cites one note on a later page.

    A note left without a marker on its own page takes up one earlier
    marker of its label: a stray raised "1" (48¹/2) cites no second note.
    """
    cited = set(note_tokens(page.get("text", "")))
    for note in page.get("footnotes", []):
        if note["id"] not in cited and pending[note["label"]] > 0:
            pending[note["label"]] -= 1
    pending.update(REF_TOKEN.findall(page.get("text", "")))


def _print_refs(text: str) -> str:
    """Put unlinked raised markers back as the printed text they were."""
    return REF_TOKEN.sub(lambda m: m[1], text)


def _link_endnotes(pages: list[dict]) -> set[int]:
    """Anchor notes printed away from their markers (endnotes) at those markers.

    A marker links to the first not yet cited note with its label on the same
    or a later page; markers without such a note are printed back as text.
    Returns the indexes of changed pages.
    """
    cited = {ident for page in pages for block in page.get("blocks", []) for ident in note_tokens(block["text"])}
    cited.update(ident for page in pages for ident in page.get("external_footnotes", []))
    uncited = [(index, note) for index, page in enumerate(pages) for note in page.get("footnotes", [])
               if note["id"] not in cited]
    changed = set()
    for index, page in enumerate(pages):
        external = set(page.get("external_footnotes", []))

        def link(match):
            for k, (note_index, note) in enumerate(uncited):
                if note_index >= index and note["label"] == match[1]:
                    del uncited[k]
                    if note_index != index:
                        external.add(note["id"])
                    return f"[[FN:{note['id']}]]"
            return match[1]

        for block in page.get("blocks", []):
            if REF_TOKEN.search(block["text"]):
                block["text"] = REF_TOKEN.sub(link, block["text"])
                changed.add(index)
        if index in changed:
            page["text"] = "\n\n".join(("## " if b["type"] == "heading" else "") + b["text"] for b in page["blocks"])
            if external:
                page["external_footnotes"] = sorted(external)
    return changed


def _native_layout(chars, rules, images, width, height, page_no, annotations, previous_note,
                   margins, *, narration_only=False, typst_text=False, pending_labels=None,
                   page_leadings=()) -> dict:
    """Read native glyphs, one book page at a time on a two-up sheet.

    On a sheet, block and picture boxes use book-page coordinates: x within
    its own book page and the right page stacked below the left one, so
    ordering by y follows the reading order.
    """
    gutter = spread_gutter(chars, width, height)
    if gutter is None:
        return extract_oriented_layout(chars, rules, width, height, page_no, annotations, previous_note,
                                       narration_only=narration_only, typst_text=typst_text,
                                       pending_labels=pending_labels, page_leadings=page_leadings)
    merged: dict | None = None
    for k, (left, right) in enumerate([(0.0, gutter), (gutter, width)]):
        def inside(item):
            return (k == 0) == ((item["x0"] + item["x1"]) / 2 < gutter)

        def local(item):
            return {**item, "x0": item["x0"] - left, "x1": item["x1"] - left}

        notes = merged["footnotes"] if merged else []
        # Each book page carries its own running header and folio.
        layout = extract_oriented_layout(
            without_running_margins([local(c) for c in chars if inside(c)], height, margins),
            [local(rule) for rule in rules if inside(rule)], right - left, height, page_no,
            [local(a) for a in annotations or [] if inside(a)], notes[-1] if notes else previous_note,
            narration_only=narration_only, typst_text=typst_text, note_offset=len(notes), spread_part=True,
            pending_labels=pending_labels, page_leadings=page_leadings)
        opens_unindented = layout.pop("opens_unindented", False)
        for block in layout["blocks"]:
            block["bbox"][1] += k * height
            block["bbox"][3] += k * height
        if merged is None:
            merged = layout
            continue
        previous, first = merged["blocks"][-1:], layout["blocks"][:1]
        if (previous and first and previous[0]["type"] == first[0]["type"] == "paragraph"
                and not previous[0].get("verse") and not first[0].get("verse")
                and not any(image["bbox"][1] < first[0]["bbox"][1] - height
                            if (image["bbox"][0] + image["bbox"][2]) / 2 >= gutter
                            else image["bbox"][1] > previous[0]["bbox"][3] for image in images)
                and (opens_unindented or previous[0]["text"].endswith("\u00ad")
                     or first[0]["text"][:1].islower()
                     and not re.search(r'[.!?:;][”"\u2019]?$', previous[0]["text"]))):
            previous[0]["text"] = _join_lines([previous[0]["text"], first[0]["text"]], typst_text=typst_text)
            layout["blocks"].pop(0)
        for name in ("blocks", "footnotes", "warnings", "footnote_continuations"):
            merged[name] += layout[name]
        # The sheet ends where its right-hand page ends.
        for name in ("ends_full", "ends_run"):
            merged.pop(name, None)
            if name in layout:
                merged[name] = layout[name]
        if layout.get("indents"):
            merged["indents"] = True
        merged["external_footnotes"] = sorted({*merged["external_footnotes"], *layout["external_footnotes"]})
    merged["text"] = "\n\n".join(("## " if b["type"] == "heading" else "") + b["text"]
                                  for b in merged["blocks"])
    merged["images"] = []
    for image in images:
        image = dict(image)
        if (image["bbox"][0] + image["bbox"][2]) / 2 >= gutter:
            box = image["bbox"]
            image["bbox"] = [box[0] - gutter, box[1] + height, box[2] - gutter, box[3] + height]
            image["page_width"] = width - gutter
        else:
            image["page_width"] = gutter
        merged["images"].append(image)
    merged["spread_gutter"] = gutter
    return merged


_BIDI_CONTROLS = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def has_rtl(text: str) -> bool:
    """Whether text contains Hebrew or Arabic letters."""
    return any(unicodedata.bidirectional(c) in ("R", "AL") for c in text)


def _actual_text(obj) -> tuple[int, str] | None:
    """Identity and /ActualText of a marked-content span around a page object."""
    import ctypes

    import pypdfium2.raw as raw

    for index in range(raw.FPDFPageObj_CountMarks(obj.raw)):
        mark = raw.FPDFPageObj_GetMark(obj.raw, index)
        size = ctypes.c_ulong()
        # The string accessor decodes UTF-8 and loses UTF-16 text strings.
        if not (raw.FPDFPageObjMark_GetParamBlobValue(mark, b"ActualText", None, 0, size) and size.value):
            continue
        buffer = (ctypes.c_ubyte * size.value)()
        raw.FPDFPageObjMark_GetParamBlobValue(mark, b"ActualText", buffer, size.value, size)
        data = bytes(buffer)[:size.value]
        if data[:2] in (b"\xfe\xff", b"\xff\xfe"):
            text = data[2:].decode("utf-16-be" if data[:2] == b"\xfe\xff" else "utf-16-le", "replace")
        elif data[:3] == b"\xef\xbb\xbf":
            text = data[3:].decode("utf-8", "replace")
        else:
            text = data.decode("latin-1")
        return ctypes.cast(mark, ctypes.c_void_p).value, text
    return None


def with_actual_text(page, chars: list[dict]) -> list[dict]:
    """Read /ActualText spans and drop explicit bidi controls.

    Word, LibreOffice and Typst export a Hebrew letter with its vowel points
    (or an Arabic ligature) as glyphs inside an /ActualText span; their own
    ToUnicode entries are partial, so pdfminer reads "(cid:N)" or doubled
    letters. Each span becomes one character with the span's text, which is
    already in reading order. Bidi controls (RLE, PDF, LRM, ...) that a
    ToUnicode map attaches to glyphs carry no geometry; document.reading_order
    restores the order from the glyph positions instead.
    """
    import pypdfium2.raw as raw

    spans: dict[int, list] = {}
    origins: list[tuple[float, float, int]] = []
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=15):
        found = _actual_text(obj)
        if found:
            key, text = found
            box = _display_box(page, *_object_bounds(obj))
            span = spans.setdefault(key, [text, box])
            span[1] = [min(span[1][0], box[0]), min(span[1][1], box[1]),
                       max(span[1][2], box[2]), max(span[1][3], box[3])]
            matrix, container = obj.get_matrix(), obj.container
            x, y = matrix.e, matrix.f
            while container is not None:
                x, y = container.get_matrix().on_point(x, y)
                container = container.container
            origins.append((*_display_box(page, x, y, x, y)[:2], key))
    # A zero-advance vowel point has no width of its own; its ink may sit
    # beside its origin, over the next letter. When the point starts a span's
    # text object, that span owns it, whatever its ink box covers.
    owner = {}
    for char in chars:
        if char["x1"] - char["x0"] < .01:
            for x, y, key in origins:
                if abs(char["x0"] - x) < .05 and char["top"] - 1 <= y <= char["bottom"] + 1:
                    owner[id(char)] = key
                    break
    replaced: dict[int, dict] = {}
    dropped: set[int] = set()
    for key, (text, (x0, top, x1, bottom)) in spans.items():
        inside = [c for c in chars if id(c) not in dropped and (
            owner.get(id(c)) == key or id(c) not in owner and x0 - .5 <= (c["x0"] + c["x1"]) / 2 <= x1 + .5
            and c["top"] < bottom and c["bottom"] > top)]
        if not inside or (max(c["bottom"] for c in inside) - min(c["bottom"] for c in inside)
                          > .5 * min(float(c["size"]) for c in inside)):
            continue  # a span across a line break keeps its glyphs on their lines
        first = min(inside, key=lambda c: c["x0"])
        left, right = min(c["x0"] for c in inside), max(c["x1"] for c in inside)
        if all(c["x1"] - c["x0"] < .01 for c in inside):
            # Typst gives a vowel point its own span repeating the whole
            # cluster, beside the letter's span. Only zero-advance mark
            # glyphs here: stay a mark where the span's ink sits, so
            # document.reading_order adds its points to that letter instead
            # of printing the letter twice.
            left = right = (x0 + x1) / 2
        # The span holds logical text: a mirrored bracket glyph is already
        # the character the author typed.
        replaced[id(first)] = {**first, "text": text, "x0": left, "x1": right, "actual_text": True}
        dropped.update(id(c) for c in inside)
    result = []
    for char in chars:
        if id(char) in dropped:
            char = replaced.get(id(char))
            if char is None:
                continue
        text = "".join(c for c in char.get("text", "") if c not in _BIDI_CONTROLS)
        if text:
            result.append(char if text == char.get("text") else {**char, "text": text})
    return result


def _structure_alt_texts(page) -> dict[int, str]:
    """Marked-content id -> /Alt (or /ActualText) of the tagged element holding it."""
    import pypdfium2.raw as raw

    def string(getter, element) -> str:
        size = getter(element, None, 0)
        if size <= 2:
            return ""
        buffer = ctypes.create_string_buffer(size)
        getter(element, buffer, size)
        return buffer.raw[:size].decode("utf-16-le", "replace").rstrip("\x00")

    texts: dict[int, str] = {}

    def walk(element, inherited: str, depth: int) -> None:
        text = (string(raw.FPDF_StructElement_GetAltText, element)
                or string(raw.FPDF_StructElement_GetActualText, element) or inherited)
        if text:
            for n in range(raw.FPDF_StructElement_GetMarkedContentIdCount(element)):
                mcid = raw.FPDF_StructElement_GetMarkedContentIdAtIndex(element, n)
                if mcid >= 0:
                    texts[mcid] = text
        if depth < 64:
            for n in range(raw.FPDF_StructElement_CountChildren(element)):
                child = raw.FPDF_StructElement_GetChildAtIndex(element, n)
                if child:
                    walk(child, text, depth + 1)

    tree = raw.FPDF_StructTree_GetForPage(page.raw)
    if not tree:
        return texts
    try:
        for n in range(raw.FPDF_StructTree_CountChildren(tree)):
            element = raw.FPDF_StructTree_GetChildAtIndex(tree, n)
            if element:
                walk(element, "", 0)
    finally:
        raw.FPDF_StructTree_Close(tree)
    return texts


def _initial_letters(text: str) -> str | None:
    """The letter(s) a decorated initial stands for: "T", "“T", never a word or label."""
    text = unicodedata.normalize("NFC", (text or "").strip())
    if 1 <= len(text) <= 2 and text[-1].isalpha() and not any(c.isspace() or c.isdigit() for c in text):
        return text
    return None


def _decorated_initials(page) -> list[tuple[str, list[float]]]:
    """Pictures and drawings that stand for letters: (letters, display box).

    A historiated initial (Gutenberg/library e-books, InDesign, LaTeX
    lettrine) is artwork of a chapter's first letter; the text layer starts
    with the rest of the word. The letter is in the picture's /ActualText
    span or in the /Alt of the tagged /Figure holding it.
    """
    import pypdfium2.raw as raw

    groups: dict[tuple, list] = {}
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_SHADING],
                                max_depth=15):
        found = _actual_text(obj)
        if found:
            key, text = ("span", found[0]), found[1]
        elif obj.level == 0:  # a form XObject numbers its marked content apart
            mcid = raw.FPDFPageObj_GetMarkedContentID(obj.raw)
            if mcid < 0:
                continue
            key, text = ("mcid", mcid), None
        else:
            continue
        box = _display_box(page, *_object_bounds(obj))
        group = groups.setdefault(key, [text, box])
        group[1] = [min(group[1][0], box[0]), min(group[1][1], box[1]),
                    max(group[1][2], box[2]), max(group[1][3], box[3])]
    if not groups:
        return []
    alts = _structure_alt_texts(page) if any(kind == "mcid" for kind, _ in groups) else {}
    initials = []
    for (kind, ident), (text, box) in groups.items():
        letters = _initial_letters(alts.get(ident, "") if kind == "mcid" else text)
        if letters and box[2] > box[0] and box[3] > box[1]:
            initials.append((letters, box))
    return initials


def _word_counts(pdf) -> Counter:
    """How often each word (case-folded) occurs in the PDF's text layer."""
    counts: Counter = Counter()
    for index in range(len(pdf)):
        text_page = pdf[index].get_textpage()
        try:
            counts.update(re.findall(r"[^\W\d_]+", (text_page.get_text_bounded() or "").casefold()))
        finally:
            text_page.close()
    return counts


def _with_decorated_initials(page, chars: list[dict], assets: list[dict], directory: Path,
                             vocabulary) -> list[dict]:
    """Read a decorated initial as the first letter(s) of the paragraph beside it.

    Like a glyph drop cap (document._with_drop_caps), the picture sits left
    of two or more text lines at most half its height, the first of them at
    its top. Its picture is then text, not an illustration to reprint. A
    one-letter word ("I", "A") stays a word of its own when the book uses
    the rest as a word more often than the letters joined.
    """
    width, height = page.get_size()
    for letters, (x0, y0, x1, y1) in _decorated_initials(page):
        tall, wide = y1 - y0, x1 - x0
        if not (tall <= height * .3 and wide <= width * .4 and tall <= 3 * wide and wide <= 3 * tall):
            continue
        # Assets that are this picture (a raster, or a group of drawings).
        same = [a for a in assets if a.get("role") == "illustration" and (
            (a["bbox"][2] - a["bbox"][0]) * (a["bbox"][3] - a["bbox"][1]) <= 2 * tall * wide
            and (min(a["bbox"][2], x1 + 2) - max(a["bbox"][0], x0 - 2))
            * (min(a["bbox"][3], y1 + 2) - max(a["bbox"][1], y0 - 2))
            >= .8 * (a["bbox"][2] - a["bbox"][0]) * (a["bbox"][3] - a["bbox"][1]))]
        if not same:
            continue  # hidden, covered or decoration: nothing on the page shows it
        lines: list[list[dict]] = []
        for char in sorted(chars, key=lambda c: c["x0"]):
            if (not char.get("text", "").strip() or float(char.get("size") or 0) * 2 > tall
                    or not y0 <= (char["top"] + char["bottom"]) / 2 <= y1 or char["x0"] < x1 - wide * .2):
                continue
            line = next((line for line in lines if abs(line[0]["bottom"] - char["bottom"]) <= 1.8), None)
            if line is None:
                lines.append([char])
            else:
                line.append(char)
        reach = x1 + max(tall * .5, 6.0)
        lines = [line for line in lines if line[0]["x0"] <= reach]
        if len(lines) < 2:
            continue
        first_line = min(lines, key=lambda line: line[0]["top"])
        if first_line[0]["top"] > y0 + tall * .35:
            continue
        first = first_line[0]
        size = float(first.get("size") or 10)
        word = ""
        for previous, char in zip([None] + first_line, first_line):
            if not char["text"].isalpha() or (previous and char["x0"] - previous["x1"] > size * .15):
                break
            word += char["text"]
        gap = 0.0
        if len(letters) == 1 and letters.casefold() in ("a", "i", "o") and len(word) > 1:
            counts = vocabulary()
            rest, joined = word.casefold(), (letters + word).casefold()
            if counts.get(rest, 0) - 1 > counts.get(joined, 0):
                gap = size * .3  # "I had", "A storm": the initial is a word
        start = float(first["x0"])
        advance = size * .6 * len(letters)
        initial = {**first, "text": letters, "x0": start - gap - advance, "x1": start - gap}
        position = next(n for n, char in enumerate(chars) if char is first)
        chars = chars[:position] + [initial] + chars[position:]
        for asset in same:
            assets.remove(asset)
            (directory / asset["path"]).unlink(missing_ok=True)
    return chars


_ACCENTS_CLASS = "[" + re.escape("".join(_SPACING_ACCENTS)) + "]"
_ACCENT_BESIDE_LETTER = re.compile(rf"(?<=[^\W\d_]){_ACCENTS_CLASS}|{_ACCENTS_CLASS}(?=[^\W\d_])")


def _simple_text(page, text: str, width, height, index, margins, *, narration_only=False, page_leadings=()):
    """Use PDFium's existing text runs on uncomplicated, single-column pages.

    Require a one-to-one match between printed baselines and independent text
    lines. A note separator, superscript, small print, form, rotation or any
    discrepancy hands the whole page back to the glyph-level parser.
    """
    import pypdfium2.raw as raw

    if not text.strip() or page.get_rotation() or "\ufffd" in text or "\ufffe" in text or has_rtl(text):
        return None  # PDFium's own Hebrew/Arabic line order is unreliable
    if re.search("[\x00\x01\x03-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufeff\ue000-\uf8ff]", text):
        # Symbol-font, control or BOM text is repaired per font and glyph
        # (a control glyph may print as a word space); whole lines cannot.
        return None
    if has_legacy_words(text):
        return None  # legacy Cyr/Greek quotation: decoded per font and word
    if _ACCENT_BESIDE_LETTER.search(text):
        # TeX's \accent (OT1) draws a spacing accent kerned back over its
        # letter on the same baseline; PDFium reads "Erd˝os", "Tur´an". The
        # glyph parser composes accent and letter by position.
        return None
    if narration_only and re.search(r"[\x02\u00ad]|- *(?:\r|\n)|(?:\r|\n)\s*[–—-]", text):
        # PDFium can collapse both a repeated Czech compound hyphen and
        # automatic hyphenation to U+0002. Read actual glyphs in those cases.
        return None
    rows = []
    # Object bounds are in user space; the page box may not start at 0,0.
    origin_x, origin_y = page.get_bbox()[:2]
    for obj in page.get_objects(max_depth=1):
        if obj.type != raw.FPDF_PAGEOBJ_TEXT:
            return None
        if not hasattr(obj, "get_font_size") or pdfium_text_may_hide(obj, width, height, (origin_x, origin_y)):
            return None
        matrix = obj.get_matrix()
        if (matrix.a, matrix.b, matrix.c, matrix.d) != (1, 0, 0, 1):
            return None
        size = round(obj.get_font_size(), 2)
        left, _, right, _ = obj.get_bounds()
        left, right = left - origin_x, right - origin_x
        baseline = height - (matrix.f - origin_y)
        if rows and abs(baseline - rows[-1]["bottom"]) < .3:
            if (size != rows[-1]["size"] or left < rows[-1]["x1"] - 1
                    or left - rows[-1]["x1"] > size):
                return None
            rows[-1]["x1"] = right
        else:
            if rows and baseline - rows[-1]["bottom"] < .8 * size:
                return None
            rows.append({"x0": matrix.e - origin_x, "x1": right, "size": size, "top": baseline - .8 * size,
                         "bottom": baseline})
    # PDFium replaces a discretionary line hyphen AND the newline with
    # U+0002. Restore that boundary before matching the physical baselines.
    lines = text.replace("\x02", "-\n").splitlines()
    if len(rows) != len(lines) or len(rows) < 3:
        return None
    if any(_spaced_letters(line) for line in lines):
        return None
    common = Counter(row["size"] for row in rows).most_common(1)[0][0]
    if any(row["size"] < common * .95 for row in rows):
        return None
    for row, line in zip(rows, lines):
        # A Chinese or Japanese first-line indent is ideographic spaces (1 em each).
        row["x0"] += (len(line) - len(line.lstrip("\u3000"))) * row["size"]
        row["text"] = line.strip()
        if not row["text"]:
            return None
        if row["x1"] - row["x0"] > 3 * row["size"] * len(row["text"]):
            return None  # Type3 font sized by its FontMatrix: read glyph geometry
        row["bottom"] += .2 * row["size"]
    if _backward_glyphs(page):
        return None
    rows = without_running_margins(rows, height, margins)
    return extract_layout(rows, width, height, index, narration_only=narration_only, page_leadings=page_leadings)


def _spaced_letters(line: str) -> bool:
    """True when a PDFium text line reads as spaced-out single letters.

    PDFium inserts a generated space wherever two glyphs stand apart, so a
    tracked or Word "Distributed" line ("T h e d i t c h a l o n g") loses
    the difference between letter and word gaps. Prose never holds four
    one-letter words in a row; the glyph parser measures the gaps instead.
    """
    run = 0
    for token in line.split():
        word = token.strip(".,;:!?\"'()[]\u2018\u2019\u201c\u201d")
        run = run + 1 if len(word) == 1 and word.isalpha() else 0
        if run >= 4:
            return True
    return False


def _backward_glyphs(page) -> bool:
    """True when glyphs of a line are drawn out of visual order.

    PDFium joins a line's characters in content-stream order. Some drivers
    draw a left-to-right line backwards (last letter first, kerned back), or
    its words from the right margin, so the stream-order text is mirrored or
    shuffled although the page looks normal. The glyph parser orders by
    position; send such pages there.
    """
    import ctypes

    import pypdfium2.raw as raw

    text_page = page.get_textpage()
    try:
        handle = text_page.raw
        x, y = ctypes.c_double(), ctypes.c_double()
        previous = None
        for i in range(raw.FPDFText_CountChars(handle)):
            if raw.FPDFText_IsGenerated(handle, i) == 1 or chr(raw.FPDFText_GetUnicode(handle, i) or 32).isspace():
                continue
            if not raw.FPDFText_GetCharOrigin(handle, i, x, y):
                continue
            size = raw.FPDFText_GetFontSize(handle, i) or 1.0
            if previous is not None and abs(y.value - previous[1]) < .3 * size \
                    and x.value < previous[0] - .3 * size:
                return True
            previous = (x.value, y.value)
        return False
    finally:
        text_page.close()


def _glyph_id_fonts(pl_page) -> bool:
    """The page shows text of a font whose text layer is its glyph ids.

    fontsubst reads such fonts through their embedded cmap; PDFium does not.
    """
    fonts = getattr(pl_page.pdf.rsrcmgr, "glyph_id_fonts", None)
    if fonts is None:
        return False
    chars = pl_page.chars  # loads the page's fonts
    return bool(fonts) and any(c.get("fontname") in fonts for c in chars)


def _opaque_font_names(pl_page) -> set[str]:
    """Names of fonts whose text layer may not map back to Unicode.

    Embedded or Type3 simple fonts and Identity-encoded CID fonts without a
    /ToUnicode CMap are decoded from glyph codes alone, which print drivers
    frequently renumber. Fonts whose names are shared with decodable fonts
    are excluded, so only text from these fonts is judged.
    """
    from pdfminer.pdftypes import resolve1

    def name(value):
        value = resolve1(value)
        value = getattr(value, "name", value)
        return value.decode("latin-1") if isinstance(value, bytes) else value

    opaque, clean, seen = set(), set(), set()

    def visit(resources, depth):
        resources = resolve1(resources)
        if not isinstance(resources, dict) or depth > 4 or id(resources) in seen:
            return
        seen.add(id(resources))
        fonts = resolve1(resources.get("Font"))
        for spec in (fonts.values() if isinstance(fonts, dict) else ()):
            spec = resolve1(spec)
            if not isinstance(spec, dict):
                continue
            descriptor, subtype = spec, name(spec.get("Subtype"))
            if subtype == "Type0":
                descendants = resolve1(spec.get("DescendantFonts")) or [{}]
                descriptor = resolve1(descendants[0]) if isinstance(descendants, list) else {}
                suspect = name(spec.get("Encoding")) in {"Identity-H", "Identity-V"}
            else:
                suspect = subtype == "Type3"
            descriptor = resolve1(descriptor.get("FontDescriptor")) if isinstance(descriptor, dict) else None
            descriptor = descriptor if isinstance(descriptor, dict) else {}
            if subtype not in {"Type0", "Type3"}:
                suspect = any(k in descriptor for k in ("FontFile", "FontFile2", "FontFile3"))
            fontname = name(descriptor.get("FontName", "unknown"))
            (opaque if suspect and "ToUnicode" not in spec else clean).add(str(fontname))
        objects = resolve1(resources.get("XObject"))
        for xobject in (objects.values() if isinstance(objects, dict) else ()):
            xobject = resolve1(xobject)
            attrs = getattr(xobject, "attrs", None)
            if isinstance(attrs, dict) and name(attrs.get("Subtype")) == "Form":
                visit(attrs.get("Resources"), depth + 1)

    try:
        visit(pl_page.page_obj.resources, 0)
    except Exception:  # noqa: BLE001 - a malformed font dictionary is judged by the text itself
        return set()
    return opaque - clean


def _undecodable_text_layer(pl_page, pdfium_text: str) -> bool:
    """True when most visible text comes from fonts that do not decode.

    Such pages render as ordinary prose while every extractor returns glyph
    codes: '(cid:N)' placeholders, control characters or letter salad from a
    renumbered subset ('VXi DzfXBXuJRi'). Real words in any Latin-script
    language contain vowels and rarely switch from lower to upper case.
    """
    # Fonts read through their embedded cmap decode, with or without /ToUnicode.
    opaque = _opaque_font_names(pl_page) - getattr(pl_page.pdf.rsrcmgr, "glyph_id_fonts", set())
    if not opaque:
        return False
    visible = [c for c in pl_page.chars if c.get("text", "").strip()]
    affected = [c for c in visible if c.get("fontname") in opaque]
    if not visible or len(affected) < .5 * len(visible):
        return False
    broken = sum(1 for c in affected if c["text"].startswith("(cid:") or any(
        unicodedata.category(ch) in {"Cc", "Co", "Cs"} or ch in "�￾" for ch in c["text"]))
    if broken > .05 * len(affected):
        return True
    words = []
    for word in re.findall(r"[^\W\d_]{2,}", pdfium_text):
        plain = unicodedata.normalize("NFKD", word).encode("ascii", "ignore").decode("ascii")
        if len(plain) == len(word):  # Latin script only; other scripts are not judged
            words.append(plain)
    if len(words) < 30:
        return False
    mixed_case = sum(1 for w in words if re.search(r"[a-z][A-Z]", w)) / len(words)
    lower = [w for w in words if not w.isupper()]
    vowelless = sum(1 for w in lower if not re.search(r"[aeiouyAEIOUY]", w)) / max(1, len(lower))
    return mixed_case > .4 or vowelless > .3


def _visual_request(engine, system, request, png, parse, *, retry=""):
    """Reparse a paid response after local asset loss or layout upgrades.

    Keys bind the exact page raster, text layer, instructions and model. The
    current parser still validates all coordinates and note references and
    recreates the figure crops. Never cache a failed or unparseable response.
    """
    job, cfg = engine.job, engine.config
    key = checkpoint_key("page", model_settings(cfg, cfg.model_draft), system, request,
                         hashlib.sha256(png).hexdigest())
    if job.has_chunk("visual", key):
        try:
            saved = job.load_chunk("visual", key)
            raw = saved["response"]
            if isinstance(raw, str) and saved["digest"] == fingerprint(key, raw):
                return parse(raw)
        except (ValueError, KeyError, OSError, TypeError):
            pass
        except BookTrError as exc:
            if exc.code != "bad_pdf":
                raise
    for suffix in (("", retry) if retry else ("",)):
        engine.checkpoint_wait()
        raw = engine.api.complete(cfg.model_draft, system, request + suffix, images=[png], json_mode=True)
        try:
            result = parse(raw)
        except BookTrError as exc:
            if suffix or not retry or exc.code != "bad_pdf":
                raise
            continue
        job.save_chunk("visual", key, {"response": raw, "digest": fingerprint(key, raw)})
        return result


def _without_security(pdf, path=None) -> bytes | None:
    """A decrypted copy of an encrypted PDF that opened without a password, else None.

    Owner-password ("restricted", no copy/print) books open in every reader;
    the permission flags are advisory. Tools that ignore the encryption often
    append clear-text strings (document info, link annotations) in an
    incremental update. pdfminer then AES-decrypts those as well and fails
    ("Invalid IV size") or returns random bytes, while PDFium tolerates them.
    Let PDFium write one decrypted copy that both readers share.
    A stream that opts out with its own /Crypt filter is decrypted into
    noise by PDFium (a blank picture), so such books are decrypted here.
    """
    import pypdfium2.raw as raw

    revision = raw.FPDF_GetSecurityHandlerRevision(pdf.raw)
    if revision == -1:
        return None
    if path is not None and revision >= 4:
        data = Path(path).read_bytes()
        if CRYPT_FILTER.search(data):
            copy = decrypted_copy(data)
            if copy is not None and _page_count(copy) == len(pdf):
                return copy
            log.warning("Could not decrypt the per-stream crypt filters of the source PDF")
    buffer = io.BytesIO()
    try:
        pdf.save(buffer, flags=raw.FPDF_REMOVE_SECURITY)
    except Exception:  # noqa: BLE001 - keep reading the encrypted original
        log.warning("Could not write a decrypted copy of the source PDF")
        return None
    return buffer.getvalue()


def _page_count(data: bytes) -> int:
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError:
        return -1
    try:
        return len(document)
    finally:
        document.close()


def _open_source(pdfium, path):
    """The source PDF in PDFium, and the bytes it was read from when not the file itself."""
    try:
        return pdfium.PdfDocument(str(path)), path
    except pdfium.PdfiumError as exc:
        if getattr(exc, "err_code", None) not in PDFIUM_LOCKED:
            raise
        # PDFium asks for a password when strings and streams use different
        # crypt filters, though the empty password opens the book anywhere else.
        data = decrypted_copy(Path(path).read_bytes())
        if data is None:
            raise
        log.warning("Source PDF uses mixed crypt filters; reading a decrypted copy")
        return pdfium.PdfDocument(data), data


def _open_error(exc: Exception) -> BookTrError:
    """Explain why the source PDF cannot be opened; a password lock is not a broken file."""
    err_code = getattr(exc, "err_code", None)
    cause = exc.args[0] if type(exc).__name__ == "PdfminerException" and exc.args else exc
    if err_code in PDFIUM_LOCKED or type(cause).__name__ == "PDFPasswordIncorrect":
        return BookTrError("encrypted", str(exc))
    # FPDF_ERR_FORMAT (3): the file is not a readable PDF and never will be.
    return BookTrError("bad_pdf", str(exc), permanent=err_code == 3)


def run(engine):
    job = engine.job
    # Existing Czech books use this extraction context without running the
    # translation pipeline. Native text is authoritative, including short
    # chapters and illustrated pages which translation mode checks visually.
    narration_only = bool(getattr(engine, "narration_only", False))
    pdf = None
    damage: dict[int, str] = {}  # page index (-1: unknown page) -> what a cut-off download lost
    try:
        import pypdfium2 as pdfium

        pdf, source = _open_source(pdfium, job.source_pdf)
        joined = None if isinstance(source, bytes) else _joined_copy(pdfium, source)
        if joined is not None:
            log.warning("Source PDF holds several joined PDFs; reading all their pages")
            pdf.close()
            pdf = None
            pdf = pdfium.PdfDocument(joined)
            source = joined
        decrypted = None if isinstance(source, bytes) else _without_security(pdf, source)
        if decrypted is not None:
            # PDFium's decrypted copy also has a freshly written
            # cross-reference table, so damaged xref data is repaired too.
            # A cut-off download is repaired as silently: find what it lost
            # in the original file, as below for unencrypted ones.
            cut = _cut_off_object(source)
            if cut is not None:
                log.warning("Source PDF is cut off inside object %d", cut[0])
                decrypted, damage = _cut_off_damage(pdfium, source, pdf, cut, decrypted, decrypt=True)
            pdf.close()
            pdf = None
            pdf = pdfium.PdfDocument(decrypted)
            source = decrypted
        layout_pdf = open_layout_pdf(io.BytesIO(source) if isinstance(source, bytes) else source)
        if not isinstance(source, bytes) and _xref_damaged(layout_pdf, source, len(pdf)):
            # Read the document as viewers repair and show it: PDFium's copy
            # has a fresh cross-reference table that pdfminer reads alike.
            log.warning("Source PDF has damaged cross-reference data; reading the repaired copy")
            layout_pdf.close()
            repaired = _rebuilt_copy(pdfium, source, pdf)
            cut = _cut_off_object(source)
            if cut is not None:
                log.warning("Source PDF is cut off inside object %d", cut[0])
                repaired, damage = _cut_off_damage(pdfium, source, pdf, cut, repaired)
            pdf.close()
            pdf = None
            source = repaired
            pdf = pdfium.PdfDocument(source)
            layout_pdf = open_layout_pdf(io.BytesIO(source))
    except Exception as exc:
        if pdf is not None:
            pdf.close()
        raise _open_error(exc) from exc
    total = len(pdf)
    if not total or len(layout_pdf.pages) != total:
        pdf.close()
        layout_pdf.close()
        # Both readers must see the same pages, or text would land on the
        # wrong page or be lost without a trace.
        detail = "PDF has no pages" if not total else "PDF page tree differs between readers"
        raise BookTrError("bad_pdf", detail, permanent=True)
    if _xfa_shell(pdf):
        pdf.close()
        layout_pdf.close()
        # Translating the stand-in page would pass for a finished book.
        raise BookTrError("xfa_form", "dynamic XFA form: pages are only a placeholder", permanent=True)
    (job.dir / "assets").mkdir(exist_ok=True)
    (job.dir / "ocr-pages").mkdir(exist_ok=True)
    items: list[tuple[str, object]] = []
    cover_candidate: tuple[str, dict] | None = None
    body_needs_ocr = False
    try:
        annotations = _note_annotations(layout_pdf)
        annotation_boxes: dict[int, list[list[float]]] = {}
        flattened = _flatten_text_annotations(pdfium, source, annotations, _needs_appearances(layout_pdf))
        if flattened:
            # Read, render and crop the page as displayed, with annotation and
            # form-field prose; note links stay resolved from the original.
            data, annotation_boxes = flattened
            pdf.close()
            layout_pdf.close()
            pdf = pdfium.PdfDocument(data)
            layout_pdf = open_layout_pdf(io.BytesIO(data))
        repeated_margins = _running_margins(pdf)
        # Read only when a decorated initial may be a one-letter word.
        vocabulary = functools.cache(lambda: _word_counts(pdf))
        # On a page without text of its own in a document of such pages the
        # PDF is a scan and OCR is the only source of its text, however little
        # of the page its rasters cover. A native notice page or a reader's
        # flattened note does not make the other scanned pages native.
        scanned_document = functools.cache(lambda: _mostly_image_only(pdf, annotation_boxes))
        oc_states = ocg_states(layout_pdf)
        typst_text = narration_only and str((layout_pdf.metadata or {}).get("Creator", "")).startswith("Typst ")
        previous_note = None
        # Raised markers without a note on their own page, for later endnotes.
        pending_labels: Counter = Counter()
        # [body size, leading] of each page that showed its line spacing.
        page_leadings: list = []
        for index in range(total):
            engine.checkpoint_wait()
            # A long book takes minutes to read page by page; show it moving.
            engine.report("ingest", index + 1, total)
            key = f"p{index:04d}"
            if job.has_chunk("ingest", key):
                try:
                    cached = job.load_chunk("ingest", key)
                except (OSError, ValueError, TypeError):
                    cached = None
                if _page_valid(cached, job.dir, index + 1):
                    if narration_only and index == 0 and not cached["blocks"] and cached["images"] and cached.get("cover"):
                        # Reconsider a skipped first page if resumed body pages
                        # prove the document is a scan rather than a native book.
                        metadata = {**cached, "source_text": "", "ocr_image": cached["cover"]["path"]}
                        cover_candidate = (key, metadata)
                        items.append((key, metadata))
                        continue
                    if index > 0 and cached.get("ocr_image"):
                        body_needs_ocr = True
                    if cached.get("footnotes"):
                        previous_note = cached["footnotes"][-1]
                    _pend(pending_labels, cached)
                    if cached.get("leading"):
                        page_leadings.append(cached["leading"])
                    items.append((key, None))
                    continue
                job._chunk_path("ingest", key).unlink()  # old text-only extraction
            page = pdf[index]
            try:
                width, height = page.get_size()
                text_page = page.get_textpage()
                try:
                    text = text_page.get_text_bounded() or ""
                finally:
                    text_page.close()
                if text.strip() and _glyph_id_fonts(layout_pdf.pages[index]):
                    # PDFium reads this font's glyph ids as characters; the
                    # layout reader decodes them through the embedded cmap.
                    text = layout_pdf.pages[index].extract_text() or ""
                assets = _extract_images(page, index + 1, job.dir,
                                         hidden_pictures(layout_pdf.pages[index], page, oc_states))
                bilevel = {asset["id"] for asset in assets if asset.pop("bilevel", False)}
                objects = {asset["id"]: asset.pop("object") for asset in assets}
                rasters = list(assets)
                if (len(assets) > 1 and not any(a["role"] == "scan_background" for a in assets)
                        and _union_coverage([a["bbox"] for a in assets], width, height) > .85):
                    # Print drivers (e.g. Microsoft Print to PDF) split one
                    # scanned page into many strips or tiles. Together they are
                    # one page raster that needs OCR, not dozens of pictures.
                    for asset in assets:
                        asset["role"] = "scan_background"
                page_chars: list[list[dict]] = []

                def reader_chars() -> list[dict]:
                    if not page_chars:
                        page_chars.append(reader_page(layout_pdf.pages[index], page, oc_states).chars)
                    return page_chars[0]

                def bodiless() -> bool:
                    """No live prose of its own: at most a print header, footer or folio."""
                    return not text.strip() or _body_chars(reader_chars(), height) < MIN_TEXT_CHARS

                tiles = ([] if any(a["role"] == "scan_background" for a in assets)
                         else _scan_tiles(assets, width, height))
                if tiles and not bodiless():
                    tiles = []
                assets.extend(_vector_images(page, index + 1, job.dir, len(assets) + 1,
                                              [a["bbox"] for a in assets] + annotation_boxes.get(index, [])))
                metadata = {"schema_version": SCHEMA_VERSION, "index": index + 1,
                            "width": width, "height": height, "images": assets, "cover": None}
                painted = _painted_text(page, rasters, objects) if text.strip() else {}
                # Pictures that visible native text proves are not a scan.
                # Faint ones under prose are page decoration, never printed.
                settled: set[str] = set()
                decoration: set[str] = set()
                text_rasters: set[str] = set()

                def text_raster(asset) -> bool:
                    """The raster is printed prose itself, beyond any live text painted over it."""
                    x0, y0, x1, y1 = asset["bbox"]
                    tall = max(y1 - y0, 1e-6)
                    skip = [((c["top"] - y0) / tall, (c["bottom"] - y0) / tall) for c in reader_chars()
                            if c["text"].strip() and x0 <= (c["x0"] + c["x1"]) / 2 <= x1
                            and y0 <= (c["top"] + c["bottom"]) / 2 <= y1]
                    return _text_lines(job.dir / asset["path"], skip) >= TEXT_RASTER_LINES

                for asset in rasters:
                    box = asset["bbox"]
                    over, hidden, beside = painted.get(asset["id"], (0, 0, 0))
                    if hidden or (box[2] - box[0]) * (box[3] - box[1]) < width * height * .35:
                        continue
                    if over >= BACKGROUND_TEXT_CHARS and (asset["role"] == "scan_background"
                                                          or beside >= MIN_TEXT_CHARS):
                        if text_raster(asset):
                            # A scanned page under a short visible stamp (a
                            # licence line, a Bates number): its own lines of
                            # print outnumber what is painted over it.
                            text_rasters.add(asset["id"])
                            continue
                        # Prose printed over a page-sized picture (paper
                        # texture, picture-book art) or a large figure.
                        settled.add(asset["id"])
                    elif asset["role"] == "scan_background" and not over and len(rasters) == 1:
                        # A full-page plate with its own native caption beside it.
                        outside = without_running_margins(
                            reader_page(layout_pdf.pages[index], page, oc_states).chars, height, repeated_margins)
                        if sum(1 for c in outside if c["text"].strip() and not (
                                box[0] <= (c["x0"] + c["x1"]) / 2 <= box[2]
                                and box[1] <= (c["top"] + c["bottom"]) / 2 <= box[3])) >= 10:
                            settled.add(asset["id"])
                for asset in rasters:
                    over, hidden, _ = painted.get(asset["id"], (0, 0, 0))
                    if (not hidden and over >= BACKGROUND_TEXT_CHARS and asset["id"] not in text_rasters
                            and _faint(job.dir / asset["path"])):
                        decoration.add(asset["id"])
                    if asset["id"] in settled:
                        asset["role"] = "illustration"
                full_scan = any(asset.get("role") == "scan_background" for asset in assets)
                if full_scan:
                    # MRC scans: the printed text, stamps and handwriting are
                    # 1-bit stencil layers over the page's paper background.
                    # They are part of the scanned page OCR reads, not artwork;
                    # continuous-tone picture regions stay illustrations.
                    backgrounds = [a["bbox"] for a in rasters if a["role"] == "scan_background"]
                    for asset in rasters:
                        x0, y0, x1, y1 = asset["bbox"]
                        if asset["id"] in bilevel and any(
                                b[0] <= (x0 + x1) / 2 <= b[2] and b[1] <= (y0 + y1) / 2 <= b[3] for b in backgrounds):
                            asset["role"] = "scan_background"
                if index == 0 and assets and (not text.strip() or full_scan):
                    cover_path = "assets/cover.png"
                    (job.dir / cover_path).write_bytes(_render_png(page))
                    metadata["cover"] = {"id": "cover", "path": cover_path, "source_page": 1}
                large_partial_scan = any(
                    (asset["bbox"][2] - asset["bbox"][0]) * (asset["bbox"][3] - asset["bbox"][1])
                    >= width * height * .35 for asset in assets if asset["id"] not in settled
                )
                if large_partial_scan and not full_scan and text.strip():
                    # A large illustration between native paragraphs is not a
                    # scanned page. A hidden text layer *over* it may be one.
                    chars = reader_page(layout_pdf.pages[index], page, oc_states).chars
                    def covers_text(asset):
                        over, hidden, beside = painted.get(asset["id"], (0, 0, 0))
                        if over > hidden and beside >= MIN_TEXT_CHARS:
                            return False  # live labels or a caption printed on a figure
                        if hidden:
                            return True  # its text layer lies under the picture (no longer in chars)
                        x0, y0, x1, y1 = asset["bbox"]
                        return any(x0 < c["x0"] < x1 and y0 < (c["top"] + c["bottom"]) / 2 < y1
                                   and c["text"].strip() for c in chars)
                    # Only a raster can be a scan under live text. A drawn
                    # shape behind it (a Word cover panel, a tinted blurb
                    # box) is not, unless no body text is visible at all.
                    large_partial_scan = any(
                        (a["bbox"][2] - a["bbox"][0]) * (a["bbox"][3] - a["bbox"][1])
                        >= width * height * .35 and covers_text(a) for a in rasters if a["id"] not in settled
                    ) or not any(height * .085 < c["top"] < height * .94 and c["text"].strip()
                                 for c in chars)
                if not full_scan and not large_partial_scan and text.strip():
                    # A pasted screenshot or scan clip of body prose is text to
                    # translate, not a picture to reprint in English: OCR the
                    # page with its native text as the hint.
                    for asset in rasters:
                        box = asset["bbox"]
                        if (asset["id"] not in settled and not painted.get(asset["id"], (0, 0, 0))[1]
                                and (box[2] - box[0]) * (box[3] - box[1]) >= width * height * .03
                                and (asset["id"] in text_rasters or text_raster(asset))):
                            asset["role"] = "scan_background"
                            large_partial_scan = True
                if not full_scan and not large_partial_scan and text.strip():
                    # A scan smaller than the media box (a paperback scanned
                    # at actual size onto Letter) under a hidden OCR layer.
                    for asset in _hidden_ocr_scans(page, rasters, height):
                        asset["role"] = "scan_background"
                        large_partial_scan = True
                if tiles:
                    # OCR the rendered page; its text tiles are never artwork.
                    for asset in tiles:
                        asset["role"] = "scan_background"
                    large_partial_scan = True
                elif large_partial_scan:
                    for asset in assets:
                        if ((asset["bbox"][2] - asset["bbox"][0]) * (asset["bbox"][3] - asset["bbox"][1])
                                >= width * height * .35 and asset["id"] not in settled):
                            asset["role"] = "scan_background"
                own_text = bool(text.strip()) and (index not in annotation_boxes
                                                   or _own_text(page, annotation_boxes[index]))
                if assets and not full_scan and not own_text and scanned_document():
                    # Sparse scanned pages (title, copyright line, dedication)
                    # arrive as small masks trimmed to their ink by JBIG2/CCITT
                    # and MRC compressors. Bilevel rasters and line-shaped
                    # strips are printed text; other pictures stay artwork.
                    large_partial_scan = True
                    for asset in rasters:
                        box = asset["bbox"]
                        if asset["id"] in bilevel or box[2] - box[0] >= 3 * (box[3] - box[1]):
                            asset["role"] = "scan_background"
                if not full_scan and bodiless():
                    # Text converted to outlines ("Create Outlines" proofs,
                    # gs -dNoOutputFonts) is print without a text layer: OCR
                    # the rendered page like a scan and never reprint its
                    # English lettering. Charts and art beside it stay.
                    scale = max(1.0, (width * height) ** .5 / REFERENCE_PAGE_SIDE)
                    for asset in [a for a in assets if a not in rasters]:
                        glyphs, figure = _outlined_text(page, asset["bbox"])
                        if not glyphs:
                            continue
                        asset["role"] = "scan_background"
                        large_partial_scan = True
                        if figure and figure[2] - figure[0] >= 18 * scale and figure[3] - figure[1] >= 18 * scale:
                            ident = f"img-p{index + 1:04d}-{len(assets) + 1:03d}"
                            _save_crop(page, figure, job.dir / f"assets/{ident}.png")
                            assets.append({"id": ident, "path": f"assets/{ident}.png", "source_page": index + 1,
                                           "bbox": figure, "role": "illustration"})
                # A glyph-code text layer looks like prose to every extractor
                # but is not the printed text. Read the rendered page instead.
                # Opaque Type3/subset glyph names without ToUnicode decode to
                # "(cid:N)" or control characters in every extractor.
                # Glyphs inside an /ActualText span (LibreOffice draws each
                # Hebrew vowel point as its own unmapped glyph) are decoded by
                # the span, exactly as the native extraction below reads them.
                undecodable = not full_scan and not large_partial_scan and (
                    bool(text.strip()) and undecodable_share(
                        with_actual_text(page, layout_pdf.pages[index].chars) if has_rtl(text)
                        else layout_pdf.pages[index].chars) >= UNDECODABLE_SHARE
                    or _undecodable_text_layer(layout_pdf.pages[index], text))
                if undecodable:
                    log.info("Source page %d has an undecodable text layer; using OCR", index + 1)
                if not (assets or annotations[index] or undecodable):
                    simple = _simple_text(page, text, width, height, index + 1, repeated_margins,
                                          narration_only=narration_only, page_leadings=page_leadings)
                    if simple is not None and (narration_only or not looks_garbled(simple["text"])):
                        if simple.get("leading"):
                            page_leadings.append(simple["leading"])
                        job.save_chunk("ingest", key, {**metadata, **simple})
                        items.append((key, None))
                        continue
                native_narration = False
                if narration_only:
                    pl_page = reader_page(layout_pdf.pages[index], page, oc_states)
                    native_chars = without_running_margins(
                        with_actual_text(page, pl_page.chars) if has_rtl(text) else pl_page.chars,
                        height, repeated_margins)
                    visible_chars = [char for char in native_chars if char.get("text", "").strip()]
                    native_body_chars = sum(len(char["text"].strip()) for char in visible_chars
                                            if height * .085 <= char["top"] and char["bottom"] <= height * .94)
                    native_body = native_body_chars >= MIN_TEXT_CHARS
                    # A native header or short title over a large scan is not
                    # enough evidence that its prose exists in the text layer.
                    # Ordinary short pages without scan evidence remain local.
                    native_narration = not undecodable and bool(visible_chars) and (
                        native_body or not (full_scan or large_partial_scan))
                    if not visible_chars and index == 0 and assets:
                        # With native body pages this is the decorative cover.
                        # Defer that decision until body extraction establishes
                        # whether the document is scanned, so a first scanned
                        # chapter cannot silently disappear as an assumed cover.
                        metadata["source_text"] = text
                        if not metadata["cover"]:
                            cover_path = "assets/cover.png"
                            (job.dir / cover_path).write_bytes(_render_png(page))
                            metadata["cover"] = {"id": "cover", "path": cover_path, "source_page": 1}
                        metadata["ocr_image"] = metadata["cover"]["path"]
                        _turn_upright(metadata, job.dir)
                        cover_candidate = (key, metadata)
                        items.append((key, metadata))
                        pl_page.close()
                        continue
                    if not visible_chars and not assets:
                        # Genuinely blank pages need neither spoken text nor an
                        # external transcription request.
                        job.save_chunk("ingest", key, {**metadata, "blocks": [], "footnotes": [],
                                                       "text": "", "warnings": []})
                        items.append((key, None))
                        pl_page.close()
                        continue
                native = native_narration or not (full_scan or large_partial_scan or undecodable)
                if native:
                    for asset in assets:
                        if asset["id"] in decoration:
                            asset["role"] = "scan_background"  # not reproduced
                    pl_page = reader_page(layout_pdf.pages[index], page, oc_states)
                    for asset in _cover_assets(assets, getattr(pl_page, "_booktr_covers", []), rasters, job.dir):
                        assets.remove(asset)
                        (job.dir / asset["path"]).unlink(missing_ok=True)
                    # One picture sliced into bands or tiles is printed whole.
                    for whole, pieces in _join_slices(
                            [a for a in rasters if a in assets and a["role"] == "illustration"], job.dir):
                        for target in (assets, rasters):
                            target[target.index(pieces[0])] = whole
                            for piece in pieces[1:]:
                                target.remove(piece)
                    chars = native_chars if narration_only else without_running_margins(
                        with_actual_text(page, pl_page.chars) if has_rtl(text) else pl_page.chars,
                        height, repeated_margins)
                    if assets:
                        # A historiated initial is the paragraph's first letter.
                        try:
                            chars = _with_decorated_initials(page, chars, assets, job.dir, vocabulary)
                        except Exception:  # noqa: BLE001 - a damaged tag tree reads as before
                            log.warning("Decorated initials unreadable on source page %d", index + 1,
                                        exc_info=True)
                    if not narration_only:
                        # A diagram's labels stay in its picture, not the prose.
                        # A drawn table grid is no diagram: its cells are text
                        # (the grid itself is dropped after the layout below).
                        before = len(chars)
                        chars, grown = _diagram_labels(
                            chars, [a for a in assets if a not in rasters and a["role"] == "illustration"
                                    and not _table_grid(page, a["bbox"], chars)],
                            width, height)
                        for asset in grown:
                            _save_crop(page, asset["bbox"], job.dir / asset["path"])
                        if len(chars) < before:
                            # Hundreds of tiny diagram labels made the running
                            # head look heading-sized; judge it by the prose.
                            chars = without_running_margins(chars, height, repeated_margins)
                    layout = _native_layout(chars, pl_page.lines + _thin_rules(pl_page) + _dark_boxes(pl_page), assets, width, height,
                                            index + 1, annotations[index], previous_note, repeated_margins,
                                            narration_only=narration_only, typst_text=typst_text,
                                            pending_labels=None if narration_only else set(+pending_labels),
                                            page_leadings=page_leadings)
                    # Cell rules and row shading are not an illustration either.
                    for asset in [a for a in assets if a not in rasters and (
                            ("spread_gutter" not in layout and _text_panel(a, layout["blocks"], page)
                             and not _curved_art(page, a["bbox"])) or _table_grid(page, a["bbox"], chars))]:
                        assets.remove(asset)
                        (job.dir / asset["path"]).unlink(missing_ok=True)
                    # A mis-mapped 8-bit font (legacy code page other than the
                    # repaired Windows-1251) prints readable text over a text
                    # layer of Western letters. Read the rendered page instead.
                    # Words of such a font left inside readable prose (a Greek
                    # quotation in an unnamed font) are garbage just the same.
                    if not narration_only and (looks_garbled(layout["text"])
                                               or has_legacy_words(layout["text"])):
                        pl_page.close()
                        native = False
                        text = ""  # never offer the garbage to OCR as a hint
                if native:
                    if layout.get("leading"):
                        page_leadings.append(layout["leading"])
                    if layout["footnotes"]:
                        previous_note = layout["footnotes"][-1]
                    if layout["warnings"]:
                        # Vision repairs this page's own anchors from printed prose.
                        for block in layout["blocks"]:
                            block["text"] = _print_refs(block["text"])
                        layout["text"] = _print_refs(layout["text"])
                    _pend(pending_labels, layout)
                    if layout["warnings"]:
                        if narration_only:
                            raise BookTrError("bad_pdf", f"Cannot confidently locate native footnote references "
                                              f"on source page {index + 1}: {'; '.join(layout['warnings'])}")
                        # Vision sees the printed marker while deterministic
                        # validation prevents it from rewriting digital prose.
                        metadata.update(layout)
                        metadata["anchor_repair"] = True
                        metadata["ocr_image"] = f"ocr-pages/{key}.png"
                        (job.dir / metadata["ocr_image"]).write_bytes(_render_png(page))
                        items.append((key, metadata))
                    else:
                        job.save_chunk("ingest", key, {**metadata, **layout})
                        items.append((key, None))
                    pl_page.close()
                else:
                    if undecodable:
                        layout_pdf.pages[index].close()
                    if index > 0:
                        body_needs_ocr = True
                    metadata["source_text"] = "" if undecodable else text
                    if metadata.get("cover"):
                        metadata["ocr_image"] = metadata["cover"]["path"]
                    else:
                        metadata["ocr_image"] = f"ocr-pages/{key}.png"
                        (job.dir / metadata["ocr_image"]).write_bytes(_render_png(page))
                    _turn_upright(metadata, job.dir)
                    items.append((key, metadata))
            finally:
                page.close()
                # Free cached characters; long books otherwise keep every page.
                layout_pdf.pages[index].close()
    finally:
        pdf.close()
        layout_pdf.close()

    if cover_candidate:
        key, metadata = cover_candidate
        if total > 1 and not body_needs_ocr:
            unspoken = {name: value for name, value in metadata.items()
                        if name not in {"source_text", "ocr_image"}}
            job.save_chunk("ingest", key, {**unspoken, "blocks": [], "footnotes": [],
                                           "text": "", "warnings": []})
        elif job.has_chunk("ingest", key):
            cached = job.load_chunk("ingest", key)
            if not cached.get("ocr_image"):
                job._chunk_path("ingest", key).unlink()

    def ocr(metadata: dict) -> dict:
        png = _bounded_png(job.dir / metadata["ocr_image"])
        if not metadata.get("anchor_repair"):
            request = (f"Transcribe source page {metadata['index']} with its footnotes and visible figures.\n"
                       "The optional existing text layer below may help transcription; verify against the image:\n"
                       + metadata.get("source_text", ""))
            metadata = _visual_request(
                engine, OCR_SYSTEM, request, png, lambda raw: _normalize_ocr(raw, metadata, job.dir),
                retry=("\nTry again. Check JSON, note anchors and coordinates. Crop each figure "
                       "tightly to the artwork. Do not include any text blocks in figure bounds."))
            if not metadata["warnings"] or not metadata["footnotes"]:
                return metadata
        user = json.dumps({"blocks": {str(n): b["text"] for n, b in enumerate(metadata["blocks"])},
                           "notes": [{"id": note["id"], "label": note["label"], "text": note["text"]}
                                     for note in metadata["footnotes"]]},
                          ensure_ascii=False)
        return _visual_request(engine, ANCHOR_SYSTEM, user, png, lambda raw: _repair_anchors(raw, metadata))

    results = engine.run_chunks("ingest", items, ocr)
    pages = [results[f"p{index:04d}"] for index in range(total)]
    linked = _link_endnotes(pages)
    # A Word watermark repeats on every page, but a figure may cover it where
    # no prose does. The same picture in the same place as decoration found
    # under prose on another digital page is decoration too.
    native_pages = {id(page) for page in pages if page.get("anchor_repair") or not page.get("ocr_image")}
    decorations = [(asset["bbox"], _asset_hash(job.dir / asset["path"])) for page in pages
                   if id(page) in native_pages for asset in page["images"] if asset["role"] == "scan_background"]
    last_note = None
    for index, page in enumerate(pages):
        changed = index in linked
        for asset in page["images"] if decorations and id(page) in native_pages else []:
            if asset["role"] == "illustration" and any(
                    all(abs(a - b) <= 2 for a, b in zip(asset["bbox"], box))
                    and digest == _asset_hash(job.dir / asset["path"]) for box, digest in decorations):
                asset["role"] = "scan_background"  # not reproduced
                changed = True
        if page.get("cover") and (page["blocks"] or page["footnotes"]):
            page["cover"] = None
            changed = True
        for continuation in page.get("footnote_continuations", []):
            if not continuation.get("id"):
                if not last_note:
                    raise BookTrError("bad_pdf", f"Source page {index + 1} has a continued note without an original body")
                continuation["id"] = last_note["id"]
                changed = True
        if page.get("footnotes"):
            last_note = page["footnotes"][-1]
        lost = damage.get(index, damage.get(-1) if index == total - 1 else None)
        warning = lost and _cut_off_warning(index, lost)
        if warning and warning not in page.setdefault("warnings", []):
            page["warnings"].append(warning)
            changed = True
        if (page["images"] or page.get("cover")) and "asset_hashes" not in page:
            assets = list(page["images"])
            if page.get("cover"):
                assets.append(page["cover"])
            page["asset_hashes"] = {a["path"]: _asset_hash(job.dir / a["path"]) for a in assets}
            changed = True
        if changed:
            job.save_chunk("ingest", f"p{index:04d}", page)
    job.write_json("pages.json", pages)
    job.write_json("extraction-report.json", {
        "source_pages": total,
        "footnotes": sum(len(p.get("footnotes", [])) for p in pages),
        "images": sum(len(p.get("images", [])) for p in pages),
        "warnings": [warning for p in pages for warning in p.get("warnings", [])],
    })
    if damage:
        # The finished screen tells the reader that some places need checking.
        job.write_json("warnings.json", [_CUT_OFF_NOTICE] + [_cut_off_warning(index, lost, czech=True)
                                                              for index, lost in sorted(damage.items())])
    return pages
