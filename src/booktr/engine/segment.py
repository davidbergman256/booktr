"""Fáze 0b — segmentace: stránky → odstavce se stabilními ID, detekce kapitol.

ID odstavců (chNN-pMMM) jsou páteří celé pipeline — po této fázi se už nikdy nemění.
"""
from __future__ import annotations

import html
import logging
import re
import unicodedata
from collections import Counter, defaultdict

from ..errors import BookTrError
from .document import _CJK, SCHEMA_VERSION, ends_wrapped, is_folio, join_wrapped, token_break

log = logging.getLogger("booktr.segment")

LANG_SYSTEM = "[LANG] Identify the language of the text. Reply with a two-letter ISO 639-1 code only."

_CHAPTER_WORDS = (
    "chapter|kapitola|kapitel|chapitre|capitolo|cap[ií]tulo|глава|rozdzia[łl]|fejezet|hoofdstuk"
)
# Roman numerals count in capitals only: a lower-case "i" / "ii" numbers the
# parts of a poem or a list, it never opens a chapter.
_CHAPTER_RE = re.compile(
    rf"^(?:##\s+.+|(?i:{_CHAPTER_WORDS})\b[\s\.:]*\w*.{{0,60}}|[IVXLC]+\.?|\d{{1,3}}\.?)$",
)


def split_paragraphs(page_text: str) -> list[str]:
    """Rozdělí text stránky na odstavce; spojí řádky zalomené uvnitř odstavce."""
    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", page_text):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        joined = ""
        for ln in lines:
            if joined.endswith("-") and not joined.endswith(" -"):
                joined = joined[:-1] + ln  # slovo rozdělené spojovníkem
            elif joined:
                joined += " " + ln
            else:
                joined = ln
        paragraphs.append(joined)
    return paragraphs


_QUOTES = "„“”\"'‘’«»"

# "This page intentionally left blank", "[This page is intentionally blank]",
# "Page left blank intentionally": a duplex printing notice on an otherwise
# empty page, not text of the book.
_BLANK_NOTICE = re.compile(
    r"(?:this )?(?:page )?(?:is |has been |was )?(?:left )?"
    r"(?:(?:intentionally|deliberately|purposely|purposefully) (?:left )?blank"
    r"|left blank(?: (?:intentionally|deliberately|purposely|on purpose))?)"
    r"(?: page)?(?: for (?:duplex|double sided) printing)?"
)


def is_blank_page_notice(text: str) -> bool:
    words = " ".join(re.findall(r"[^\W\d_]+", text.casefold()))
    # A bare "Left blank" may be a form's entry; the notice names the page or the intent.
    return (len(words) <= 80 and bool(_BLANK_NOTICE.fullmatch(words))
            and bool(re.search(r"\b(?:page|intentionally|deliberately|purposely|purposefully|purpose)\b", words)))


def looks_like_heading(paragraph: str) -> bool:
    p = paragraph.strip()
    if len(p) > 80:
        return False
    if p.startswith("## "):
        # OCR občas označí křičenou větu jako nadpis; věta pokračující za ! nebo ? nadpis není
        return not re.search(r"[!?]['’”\"]?\s+\S", p[3:])
    if p[:1] in _QUOTES:
        return False  # citovaná řeč — i křičená VELKÝMI PÍSMENY není nadpis
    if _CHAPTER_RE.match(p):
        return True
    # krátký řádek celý velkými písmeny (bez interpunkce na konci, ani před uvozovkou)
    core = p.strip(_QUOTES + " ")
    letters = [c for c in p if c.isalpha()]
    # Číselný řádek s krátkou zkratkou (ISBN 978-…, EAN, US $16.99) nadpisem není.
    if (2 <= len(letters) and len(p) <= 40 and len(letters) >= sum(c.isdigit() for c in p)
            and all(c.isupper() for c in letters) and not core.endswith((".", ",", "!", "?", ":", ";"))):
        return True
    return False


def _is_cover(page: dict) -> bool:
    """A first-page bitmap is evidence for OCR, not necessarily cover art."""
    if page.get("index", 1) != 1 or not page.get("cover") or page.get("footnotes"):
        return False
    # Do not reproduce native or scanned prose, headings, or captions as an
    # untranslated picture. A genuine art-only front page can stay intact.
    return not page.get("blocks") and not page.get("text", "").strip()


def _place_images(chapters, images, cover):
    """Order art by its printed position, including pages with multiple sections."""
    units = defaultdict(list)
    for chapter in chapters:
        if chapter["heading"]:
            units[chapter.get("source_page", 1)].append(
                ("heading", chapter["id"] + "-h000", chapter.get("bbox"), chapter["heading"]))
        for p in chapter["paragraphs"]:
            for page in p["source_pages"]:
                units[page].append(("paragraph", p["id"], p["source_bboxes"].get(str(page)), p["text"]))

    def order(image):
        box = image.get("bbox") or [0, 0]
        return image["source_page"], box[1], box[0]

    images.sort(key=order)
    captions = set()
    plate_counts = Counter(image["source_page"] for image in images if image.get("role") != "scan_background")
    # "Fig. 1." lines per page: with a single figure on the page, its only
    # such line is its caption wherever OCR placed or listed it.
    labelled_lines = defaultdict(list)
    for page, page_units in units.items():
        for kind, ident, _, text in page_units:
            if kind == "paragraph" and len(text) <= 180 and _CAPTION_LABEL.match(text):
                labelled_lines[page].append(ident)
    for image in images:
        page = image["source_page"]
        if page == 1 and cover:
            image["role"] = "cover_artwork"
            continue
        if image.get("role") == "scan_background":
            continue
        box = image.get("bbox")
        local = units.get(page, [])
        # A paragraph carried past a leading figure has no position here.
        local = [unit for unit in local if unit[2]] or local
        before = [unit for unit in local if box and unit[2] and unit[2][3] <= box[1] + 2]
        after = [unit for unit in local if box and unit[2] and unit[2][1] >= box[3] - 2]
        if before:
            kind, ident, _, _ = before[-1]
            image["after_" + kind] = ident
        elif local:
            kind, ident, _, _ = local[0]
            image["before_" + kind] = ident
        else:
            # A plate on a page of its own belongs between its actual neighbors.
            earlier = max((n for n in units if n < page), default=None)
            later = min((n for n in units if n > page), default=None)
            if earlier is not None:
                kind, ident, _, _ = units[earlier][-1]
                image["after_" + kind] = ident
            elif later is not None:
                kind, ident, _, _ = units[later][0]
                image["before_" + kind] = ident
        if (not local and box and plate_counts[page] == 1
                and box[2] - box[0] > image.get("page_width", 540) * .3):
            image["standalone"] = True
        lone = labelled_lines[page] if plate_counts[page] == 1 and len(labelled_lines[page]) == 1 else []
        if lone and lone[0] not in captions:
            image["caption_id"] = lone[0]
            captions.add(lone[0])
            continue
        if not after or not box:
            continue
        # The nearest text below the picture and across its width; OCR may
        # list a caption after the prose that follows it on the page.
        below = [unit for unit in after
                 if min(unit[2][2], box[2]) - max(unit[2][0], box[0]) > 0]
        nearest = min(below or after, key=lambda unit: unit[2][1])
        kind, ident, bounds, text = nearest
        # A caption remains an ordinary translated entry. Only typesetting
        # joins it to its picture, so it cannot turn into an orphan next page.
        gap = bounds[1] - box[3]
        centered = abs((bounds[0] + bounds[2]) - (box[0] + box[2])) < 18
        labelled = _CAPTION_LABEL.match(text)
        if (kind == "paragraph" and ident not in captions and len(text) <= 180
                and gap <= 24 and (labelled or (centered and len(text) <= 95))
                and (local.index(nearest) == len(before) or labelled)):
            image["caption_id"] = ident
            captions.add(ident)
            if (len(local) == 1 and plate_counts[page] == 1
                    and box[2] - box[0] > image.get("page_width", 540) * .3):
                image["standalone"] = True
    _keep_captions_with_art(chapters, images)


_CAPTION_LABEL = re.compile(r"^(?:fig(?:ure)?\.?|plate|obr(?:ázek)?\.?)\s+\d", re.I)
_ANCHORS = ("before_heading", "after_heading", "before_paragraph", "after_paragraph")


def _keep_captions_with_art(chapters, images):
    """Move each caption entry next to its picture in the manuscript.

    Typesetting prints a caption under its picture, and the published PDF
    must read in manuscript order. OCR may list a caption after the prose
    that follows the figure, even in a later section; then the entry moves
    to where the picture is printed and the picture anchors at it.
    """
    entries = {p["id"]: (ch, p) for ch in chapters for p in ch["paragraphs"]}
    moved = False
    # Captions moved to one place keep the pictures' order (two columns
    # each opening with a figure): the published PDF is audited in it.
    stacked: dict[tuple, str] = {}
    for image in images:
        ident = image.get("caption_id")
        kind = next((k for k in _ANCHORS if image.get(k)), None)
        if ident not in entries or kind is None:
            continue
        home, caption = entries[ident]
        target = image[kind]
        if (kind == "before_paragraph" and target == ident
                or kind == "after_heading" and target == f"{home['id']}-h000" and home["paragraphs"][0] is caption
                or kind == "after_paragraph" and target in entries and entries[target][0] is home
                and home["paragraphs"].index(entries[target][1]) + 1 == home["paragraphs"].index(caption)):
            stacked.setdefault((kind, target), ident)
            continue
        if not home["heading"] and len(home["paragraphs"]) == 1:
            continue  # would leave an empty section behind
        if kind.endswith("paragraph"):
            if target not in entries:
                continue
            chapter, anchor = entries[target]
            position = chapter["paragraphs"].index(anchor) + (kind == "after_paragraph")
        else:
            heading = next((n for n, ch in enumerate(chapters) if f"{ch['id']}-h000" == target), None)
            if heading is None:
                continue
            if kind == "before_heading" and heading > 0:
                chapter = chapters[heading - 1]
                position = len(chapter["paragraphs"])
            else:
                chapter, position = chapters[heading], 0
        if (kind, target) in stacked:
            chapter, last = entries[stacked[kind, target]]
            position = chapter["paragraphs"].index(last) + 1
        stacked[kind, target] = ident
        removed = home["paragraphs"].index(caption)
        home["paragraphs"].pop(removed)
        if chapter is home and removed < position:
            position -= 1
        chapter["paragraphs"].insert(position, caption)
        entries[ident] = (chapter, caption)
        del image[kind]
        image["before_paragraph"] = ident
        moved = True
    if not moved:
        return
    for ch in chapters:
        for n, p in enumerate(ch["paragraphs"], start=1):
            p["id"] = f"{ch['id']}-p{n:03d}"
    # Map by the entries' previous IDs, recorded before renumbering.
    previous = {old: entry[1]["id"] for old, entry in entries.items()}
    for image in images:
        for key in (*_ANCHORS, "caption_id"):
            if image.get(key) in previous:
                image[key] = previous[image[key]]


_TITLE_BREAKS = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
# Lone surrogates: half of an emoji cut by a byte-limited zip tool or download
# (Windows file names), or undecodable file-name bytes elsewhere.
_TITLE_INVISIBLE = re.compile(r"[\u00ad\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff\ud800-\udfff]")
# File names and metadata titles that producers and scanners invent; they say
# nothing about the book ("Microsoft Word - Document1", "scan0001", "download (3)").
_UNTITLED = r"untitled|unbenannt|sans\s+titre|senza\s+titolo|sin\s+t[ií]tulo|bez\s+n[aá]zvu|nov[yý]|new|blank"
_MONTHS = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
           r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
_PLACEHOLDER_TITLE = re.compile(
    r"(?:microsoft\s+(?:office\s+)?(?:word|powerpoint|excel|publisher)\s*-.*"
    rf"|(?:(?:{_UNTITLED})[\s_\-]*)?(?:document|dokument|documento|scan(?:ned)?(?:\s*document)?|img|image|"
    r"download|file|doc|pdf|print|output|presentation|powerpoint\s+presentation|layout|book|title)"
    r"[\s_\-]*[\d_\-\s()]*(?:\.(?:docx?|odt|rtf|pptx?|pdf|tiff?|jpe?g|png))?"
    rf"|(?:{_UNTITLED})[\s_\-]*[\d_\-\s()]*"
    r"|[\da-f]{16,}|\d[\d_\-.\s]{5,}"
    # ISBN names: "014143951X", "ISBN 9780141439518", "978-0-14-143951-8_epub".
    r"|(?:isbn[\s:_\-]*)?(?:\d[\s_\-]?){8,}[\dx](?:[\s_\-]*(?:e?pub|ebook|pdf|mobi|azw3?|retail|print))*"
    # Phone scanner apps and messengers name files after the moment of the scan:
    # "Adobe Scan May 14, 2023", "CamScanner 05-14-2023 10.22", "WhatsApp Image 2023-05-14 at 10.22.31".
    r"|(?:adobe\s*scan|cam\s*scanner|office\s*lens|genius\s*scan|tiny\s*scanner|scanner\s*pro|"
    r"microsoft\s*lens|whats\s*app\s+(?:image|document|video)|screenshot|screen\s*shot)"
    rf"(?:[\s_\-,.:()#\d]|\b(?:at|am|pm|{_MONTHS})\b)*"
    # Camera and copier names: "PXL_20230514_102233123", "SKMBT_C25823051410220", "SCN_0001", "DSC01234".
    r"|(?:pxl|skmbt|kmbt|scn|dsc[nf]?|mvimg|rnp|img)[\s_\-]?[a-z]{0,4}\d[\d_\-.\s]*)",
    re.IGNORECASE)


def clean_title(text) -> str:
    """Single-line title without control, bidi-override or zero-width characters."""
    text = unicodedata.normalize("NFC", str(text or ""))
    return " ".join(_TITLE_INVISIBLE.sub("", _TITLE_BREAKS.sub(" ", text)).split())


def placeholder_title(text: str) -> bool:
    return not re.search(r"\w", text) or bool(_PLACEHOLDER_TITLE.fullmatch(text.strip()))


def _usable_title(text) -> str:
    text = clean_title(text)
    if not text or "\ufffd" in text or len(text) > 150 or placeholder_title(text):
        return ""
    return text


def _metadata_titles(path):
    """Info /Title and XMP dc:title, decoded leniently; damaged metadata yields nothing."""
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import resolve1
    from pdfminer.utils import decode_text

    titles = []
    try:
        with open(path, "rb") as stream:
            document = PDFDocument(PDFParser(stream))
            for info in reversed(document.info):
                value = resolve1(info.get("Title"))
                if isinstance(value, bytes):
                    titles.append(decode_text(value))
            metadata = resolve1(document.catalog.get("Metadata"))
            xmp = metadata.get_data()[:1_000_000].decode("utf-8", "replace") if hasattr(metadata, "get_data") else ""
    except Exception:  # noqa: BLE001 - metadata is optional decoration
        return titles
    match = re.search(r"<dc:title\b[^>]*>(.*?)</dc:title>", xmp, re.DOTALL)
    if match:
        items = re.findall(r"<rdf:li\b([^>]*)>(.*?)</rdf:li>", match[1], re.DOTALL)
        items.sort(key=lambda item: "x-default" not in item[0])
        titles.extend(html.unescape(re.sub(r"<[^>]*>", "", value)) for _, value in items[:1])
    return titles


def _printed_titles(pages) -> list[str]:
    """Lines of a title leaf (page 1 with at most three short blocks), largest first."""
    first = pages[0] if pages and isinstance(pages[0], dict) else None
    if not first or first.get("cover") or first.get("footnotes"):
        return []
    blocks = [b for b in first.get("blocks") or [] if b.get("type") in ("paragraph", "heading")
              and b.get("text", "").strip()]
    if not 1 <= len(blocks) <= 3 or any(len(b["text"]) > 100 or "[[FN:" in b["text"]
                                        or _CHAPTER_RE.match(b["text"].strip()) for b in blocks):
        return []  # not a title leaf (a chapter opening or prose)
    blocks.sort(key=lambda b: (b.get("bbox") or [0, 0, 0, 0])[1] - (b.get("bbox") or [0, 0, 0, 0])[3])
    return [title for b in blocks if (title := _usable_title(b["text"].strip()))]


_COPY_TAIL = re.compile(r"\s*(?:[-–—]\s*(?:copy|kopie)(?:\s*\(\d+\))?|\(\d+\)|\[\d+\])$", re.I)
_SHORT_NAME = re.compile(r"[A-Z0-9]{1,6}~\d+")


def filename_title(stem: str) -> str:
    """Readable title from a file name: no URL escapes, underscores or copy tails.

    Windows keeps ebook-download names such as "My_Book_%5BEbook%5D_MYBOOK~1"
    or "My Book - Copy (2)"; that encoding is not part of the book's title.
    """
    from urllib.parse import unquote

    text = unicodedata.normalize("NFC", stem)
    if re.search(r"%[0-9A-Fa-f]{2}", text):
        try:
            text = unquote(text, errors="strict")
        except UnicodeDecodeError:
            pass
    text = clean_title(text.replace("_", " "))
    previous = None
    while text != previous:
        previous = text
        text = re.sub(rf"(?:\s+{_SHORT_NAME.pattern}|~\d+)$", "", _COPY_TAIL.sub("", text)).strip(" .-–—")
    return text


def _title_words(text: str) -> list[str]:
    text = re.sub(r"['’‘`´]", "", unicodedata.normalize("NFKC", text).casefold())
    return re.findall(r"[^\W_]+", text)


def _names_title(printed: str, name: str) -> bool:
    """Does a file name name this printed title (ignoring case, quotes, extra words)?"""
    title, named = _title_words(printed), _title_words(name)
    if not title or not named:
        return False

    def within(part, whole):
        return any(whole[i:i + len(part)] == part for i in range(len(whole) - len(part) + 1))

    return (title == named or (len(title) >= 2 and within(title, named))
            or (2 * len(named) >= len(title) and within(named, title)))


_FRONT_MATTER = re.compile(
    r"(?:preface|foreword|introduction|prologue|contents|table of contents|acknowledg(?:e)?ments?|"
    r"abstract|dedication|epigraph|copyright|about the author|author'?s? note|předmluva|úvod|obsah)\W*",
    re.I)


def _folded_words(text: str) -> set[str]:
    """Words of four or more letters, without accents or case (Qālūnyā = qalunya)."""
    text = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    return {word for word in re.findall(r"[^\W\d_]+", text.casefold()) if len(word) >= 4}


def _opening_heading(pages) -> str:
    """The heading that opens page 1 (an article or book title above its text)."""
    first = pages[0] if pages and isinstance(pages[0], dict) else None
    if not first or first.get("cover"):
        return ""
    blocks = [b for b in first.get("blocks") or [] if b.get("type") in ("paragraph", "heading")
              and b.get("text", "").strip()]
    if len(blocks) < 2 or blocks[0].get("type") != "heading":
        return ""
    text = blocks[0]["text"].strip().lstrip("# ").strip()
    if (len(text) > 100 or "[[" in text or _CHAPTER_RE.match(text) or _FRONT_MATTER.fullmatch(text)
            or is_blank_page_notice(text)):
        return ""
    return _usable_title(text)


def book_title(job, pages) -> str:
    """Book title: the file name unless it is producer boilerplate.

    A name that contains the printed page-1 title ("The_Title_-_A_Novel_%5BEbook%5D",
    a straight apostrophe for a curly one) yields the printed title, so the title page
    folds it; other names are cleaned of download/copy artifacts. For boilerplate or
    an 8.3 short name prefer the title printed on page 1 that the PDF's title
    metadata confirms, the largest such line, the metadata title, or the file name
    without its producer prefix.
    """
    stem = clean_title(job.title)
    name = filename_title(stem)
    if name and not placeholder_title(name) and not _SHORT_NAME.fullmatch(stem):
        printed = _printed_titles(pages)[:1]
        if printed and _names_title(printed[0], name):
            return printed[0]
        # "Moza-Qalunya-1-2.pdf" opening with "An Interdisciplinary Study of
        # Qālūnyā": a file name without spaces that shares a word with the
        # printed title only abbreviates it.
        opening = _opening_heading(pages)
        if opening and " " not in name and _folded_words(opening) & _folded_words(name):
            return opening
        return name
    stem = name or stem
    printed = _printed_titles(pages)
    metadata = [t for t in map(_usable_title, _metadata_titles(job.source_pdf)) if t]
    def key(text):
        return "".join(ch for ch in text.casefold() if ch.isalnum())

    confirmed = [t for t in printed if key(t) in {key(m) for m in metadata}]
    stripped = re.sub(r"^microsoft\s+\w+(?:\s+\w+)?\s*-\s*|\.\w{2,4}$", "", stem, flags=re.I)
    candidates = [*confirmed, *printed, *metadata, _usable_title(stripped)]
    return next((t for t in candidates if t), stem or job.title)


# Chinese and Japanese paragraphs end with a full stop, a question or
# exclamation mark, an ellipsis or a closing quotation mark.
_CJK_PARAGRAPH_END = re.compile(r"[。．！？!?…‥」』”’）)】》〉][\s\u3000]*$")
_CJK_OPENING = ("「", "『", "“", "‘", "（", "(", "《", "〈", "【")


def _cjk_carries(previous: str, para: str, opens_unindented) -> bool:
    """Chinese or Japanese text at the top of a page continues the last paragraph.

    These scripts have no lower case to tell a continuation by. The previous
    page stopped in mid-sentence, or this page opens flush left although its
    paragraphs are indented (and not with dialogue, which is set flush left).
    """
    last, first = previous[-1:], para[:1]
    if not (_CJK.match(last) and (_CJK.match(first) or first.isalnum())
            or _CJK.match(first) and last.isalnum()):
        return False
    if not _CJK_PARAGRAPH_END.search(previous):
        return True
    return bool(opens_unindented) and not para.startswith(_CJK_OPENING)


def _parallel_streams(pages: list[str | dict]) -> list[str | dict]:
    """Read a parallel text one column at a time, through the whole book.

    A parallel edition sets the same story in two languages side by side;
    the left column goes on at the top of the next page's left column, the
    right column in the right one. Read page by page, the two languages
    would interleave: chapters of one under headings of the other, and a
    paragraph broken at the page foot joined to the other language's text
    overleaf. When most two-column pages hold two languages, the left
    column (with the page-wide title and captions) is read through every
    page first and the right column after it, each continuing only itself.
    Pictures, notes and warnings stay with the first reading of a page.
    """
    columned = [page for page in pages if isinstance(page, dict)
                and any(block.get("column") is not None for block in page.get("blocks") or [])]
    if (not columned or sum(bool(page.get("parallel")) for page in columned) * 2 < len(columned)
            or any((block.get("column") or 0) > 1 for page in columned for block in page["blocks"])):
        return pages
    # A page where only one language goes on (its last page) has no gutter:
    # text lying wholly right of the gutter is still the right column.
    lefts = [block["bbox"][2] for page in columned for block in page["blocks"]
             if block.get("column") == 0 and block.get("bbox")]
    rights = [block["bbox"][0] for page in columned for block in page["blocks"]
              if block.get("column") == 1 and block.get("bbox")]
    middle = (max(lefts) + min(rights)) / 2 if lefts and rights and max(lefts) < min(rights) else None

    def stream(block):
        if block.get("column") is None and middle is not None and block.get("bbox"):
            return 1 if block["bbox"][0] >= middle else 0
        return block.get("column")

    first: list[str | dict] = []
    second: list[str | dict] = []
    for position, page in enumerate(pages, start=1):
        if not isinstance(page, dict) or not page.get("blocks"):
            first.append(page)
            continue
        index = page.get("index", position)
        # Whether the page ended in a full line or opens flush left was
        # measured on the page as a whole, not on one column.
        own = {key: value for key, value in page.items()
               if key not in ("ends_full", "ends_run", "opens_flush", "opens_unindented")}
        left = [block for block in page["blocks"] if stream(block) != 1]
        first.append({**own, "index": index, "blocks": left,
                      "text": "\n\n".join(block.get("text", "") for block in left)})
        right = [block for block in page["blocks"] if stream(block) == 1]
        if right:
            second.append({"index": index, "width": page.get("width"), "blocks": right})
    return first + second


def _fold_title_leaf(chapters: list[dict], title: str, images: list[dict], cover) -> list[dict]:
    """A page-1 title leaf set in large type is the title page, not a chapter.

    Its title (and a large-type subtitle or author) reads as headings. When the
    first heading is the book title and page 1 holds nothing else but up to two
    more short lines, they become one heading-less opening the generated title
    page folds (publication.title_page_entries), so each is printed once.
    """
    if cover or not chapters or not title.strip():
        return chapters
    leaf = []
    for ch in chapters:
        if ch.get("source_page") != 1 or not ch["heading"]:
            break
        leaf.append(ch)
    entries = [entry for ch in leaf
               for entry in [{"text": ch["heading"], "source_page": 1, "source_pages": [1],
                              "bbox": ch.get("bbox"), "source_bboxes": {"1": ch.get("bbox")}},
                             *ch["paragraphs"]]]
    if (not leaf or len(leaf) == len(chapters) or not 1 <= len(entries) <= 3
            or leaf[0]["heading"].strip().casefold() != title.strip().casefold()
            or any(entry["source_pages"] != [1] or entry.get("verse") or len(entry["text"]) > 100
                   or "[[FN:" in entry["text"] for entry in entries)
            or any(image.get("source_page") == 1 and image.get("role") != "scan_background" for image in images)):
        return chapters
    folded = [{"id": "", "heading": "", "paragraphs": [{"id": "", **entry} for entry in entries]},
              *chapters[len(leaf):]]
    for n, ch in enumerate(folded, start=1):
        ch["id"] = f"ch{n:02d}"
    return folded


def _flush_right(block: dict, blocks: list[dict]) -> bool:
    """A body-size capitals line set against the right margin: a signature.

    "ROBERT HALLORAN" closing a preface (or an attribution under a quote) is
    a line of that section, not a chapter title. Headings are centred or
    flush left; a chapter label ("CHAPTER IV") stays a heading wherever it is.
    """
    text = block.get("text", "").strip()
    box = block.get("bbox")
    if block.get("type") != "paragraph" or not box or text.startswith("#") or _CHAPTER_RE.match(text):
        return False
    boxes = [b["bbox"] for b in blocks if b.get("bbox") and b.get("type") in ("paragraph", "heading")]
    left, right = min(b[0] for b in boxes), max(b[2] for b in boxes)
    if right - left <= (box[2] - box[0]) * 1.5:
        return False  # nothing wider on the page to measure the line against
    return box[0] > (left + right) / 2 and box[2] >= right - (right - left) * .1


def build_book(pages: list[str | dict], title: str, source_lang: str = "unknown") -> dict:
    """Postaví book.json: kapitoly a odstavce se stabilními ID."""
    chapters: list[dict] = []
    current: dict | None = None
    images: list[dict] = []
    footnotes: list[dict] = []
    notes_by_id: dict[str, dict] = {}
    cover = None
    warnings: list[str] = []
    floats: set[int] = set()  # id() of full-width captions/footers on column pages
    more = False  # the previous page's last speech goes on overleaf ("(MORE)")
    pages = _parallel_streams(pages)

    def new_chapter(heading: str):
        nonlocal current
        current = {"id": f"ch{len(chapters) + 1:02d}", "heading": heading.lstrip("# ").strip(), "paragraphs": []}
        chapters.append(current)

    # Pages whose paragraphs open with a first-line indent: there a page
    # that opens flush left after a full last line continues the paragraph.
    book_indents = any(isinstance(page, dict) and page.get("indents") for page in pages)
    # Pages left blank (at most a "this page intentionally left blank"
    # notice): a sentence cut by such a verso, or a removed foldout, goes on
    # past it on the next page with text.
    empty_pages: set[int] = set()
    prior = None  # the last page with text or pictures
    for page_index, page in enumerate(pages, start=1):
        ended_full = isinstance(prior, dict) and bool(prior.get("ends_full"))
        if isinstance(page, dict):
            page_no = page.get("index", page_index)
            for original_note in page.get("footnotes", []):
                note = dict(original_note)
                if note["id"] in notes_by_id:
                    raise BookTrError("bad_pdf", f"Duplicate original footnote ID: {note['id']}")
                notes_by_id[note["id"]] = note
                footnotes.append(note)
            for continuation in page.get("footnote_continuations", []):
                note = notes_by_id.get(continuation["id"])
                if note is None:
                    raise BookTrError("bad_pdf", f"Missing original footnote for continuation: {continuation['id']}")
                previous = note["text"].rstrip()
                continued = continuation["text"].strip()
                note["text"] = join_wrapped(previous, continued).strip()
                source_pages = note.setdefault("source_pages", [note.get("source_page", page_no)])
                continuation_page = continuation.get("source_page", page_no)
                if continuation_page not in source_pages:
                    source_pages.append(continuation_page)
            for image in page.get("images", []):
                asset = dict(image)
                if page.get("width"):
                    # A two-up sheet records the width of the picture's own book page.
                    asset.setdefault("page_width", page["width"])
                images.append(asset)
            if page_no == 1 and _is_cover(page):
                cover = page["cover"]
            warnings.extend(page.get("warnings", []))
            blocks = page.get("blocks") or [
                {"type": "paragraph", "text": p} for p in split_paragraphs(page.get("text", ""))
            ]
        else:
            page_no = page_index
            blocks = [{"type": "paragraph", "text": p} for p in split_paragraphs(page)]
        blocks = [block for block in blocks if not (block.get("type") in ("paragraph", "heading")
                                                    and is_blank_page_notice(block.get("text", "")))]
        if (not any(block.get("type") in ("paragraph", "heading") and block.get("text", "").strip()
                    for block in blocks)
                and not (isinstance(page, dict) and any(a.get("role") != "scan_background"
                                                        for a in page.get("images", [])))):
            empty_pages.add(page_no)
            continue
        prior = page
        first_in_page = True
        floated = False
        resumed, more = more, isinstance(page, dict) and bool(page.get("more"))
        for block in blocks:
            if block.get("type") not in ("paragraph", "heading"):
                continue
            para = block.get("text", "").strip()
            if not para:
                continue
            if resumed and first_in_page and block.get("continued"):
                continue  # "NAME (CONT'D)" repeats the speaker of the speech it resumes
            verse = block.get("verse")
            # A verse line in capitals ("NOTHING ELSE TO DECLARE") is no heading.
            # A pull quote or margin note in capitals is no chapter title either.
            if block.get("type") == "heading" or (not verse and not block.get("aside") and looks_like_heading(para)
                                                  and not _flush_right(block, blocks)):
                new_chapter(para)
                current["source_page"] = page_no
                current["bbox"] = block.get("bbox")
                if not first_in_page and not _CHAPTER_RE.match(current["heading"]):
                    # Printed below text of the same page and not labelled as a
                    # chapter: a section heading of an article, which does not
                    # open a new page of the translation either.
                    current["mid_page"] = True
                first_in_page = False
                continue
            if current is None:
                new_chapter("")  # text před první kapitolou
                current["heading"] = ""
            para = para.lstrip("# ").strip()  # zamítnutý ## nadpis je běžný odstavec
            if block.get("float") and current["paragraphs"]:
                # A column page's full-width caption or footer does not end the
                # paragraph flowing around it; it stays after that paragraph.
                current["paragraphs"].append({"id": "", "text": para,
                    "source_page": page_no, "source_pages": [page_no], "bbox": block.get("bbox"),
                    "source_bboxes": {str(page_no): block.get("bbox")}})
                floats.add(id(current["paragraphs"][-1]))
                floated = True
                continue
            target = len(current["paragraphs"]) - 1
            while target > 0 and id(current["paragraphs"][target]) in floats:
                target -= 1
            previous = current["paragraphs"][target]["text"] if current["paragraphs"] else ""
            # Page turns often fall before a capitalized name (even between
            # "Mr." and its surname). Do not join across a plate or caption.
            carries = (ends_wrapped(previous)
                       or para[:1].islower() and not re.search(r'[.!?:;][”"\u2019]?$', previous)
                       or para[:1].isupper() and re.search(
                           r"\b(?:(?:Mr|Mrs|Ms|Dr|Prof|St|Mme)\.|the|of|from|into|at|with|by|to|in|and|for)$",
                           previous)
                       or _cjk_carries(previous, para, isinstance(page, dict) and page.get("opens_unindented")))
            # The last page ended in a full line, inside a URL or digest or
            # before a page that opens flush left in a book that indents.
            in_token = ended_full and token_break(previous, para, whole_line=bool(prior.get("ends_run")))
            carries = carries or in_token or (ended_full and book_indents and isinstance(page, dict)
                                              and bool(page.get("opens_flush")))
            # Verse continues only verse, line by line; prose only prose.
            if (first_in_page and previous and carries
                    and bool(verse) == bool(current["paragraphs"][target].get("verse"))
                    and id(current["paragraphs"][target]) not in floats
                    and set(range(current["paragraphs"][target]["source_pages"][-1] + 1, page_no)) <= empty_pages
                    and page_no - current["paragraphs"][target]["source_pages"][-1] <= 3
                    and (floated or not any(a.get("source_page") == page_no and a.get("role") != "scan_background"
                                            and (a.get("bbox") or [0, 0])[1] < (block.get("bbox") or [0, 0])[1]
                                            for a in images))):
                # odstavec rozříznutý koncem stránky — pokračování malým písmenem
                carried = current["paragraphs"][target]
                if verse:
                    carried["text"] = previous + "\n" + para
                    carried["verse"] = [*carried["verse"], *verse]
                elif in_token:
                    carried["text"] = previous + para
                else:
                    carried["text"] = join_wrapped(previous, para)
                carried["source_pages"].append(page_no)
                # Past a leading figure caption, this page's part sits below the
                # figure; only the caption may claim the picture's position.
                if block.get("bbox") and not floated:
                    carried["source_bboxes"][str(page_no)] = block["bbox"]
            else:
                current["paragraphs"].append({"id": "", "text": para,
                    "source_page": page_no, "source_pages": [page_no], "bbox": block.get("bbox"),
                    "source_bboxes": {str(page_no): block.get("bbox")}})
                if verse and len(verse) == len(para.split("\n")):
                    current["paragraphs"][-1]["verse"] = list(verse)
                    if block.get("centred"):
                        current["paragraphs"][-1]["centred"] = True
            first_in_page = False

    # Part/section headings may introduce another heading without intervening prose.
    chapters = [ch for ch in chapters if ch["paragraphs"] or ch["heading"]]
    chapters = _fold_title_leaf(chapters, title, images, cover)
    if not chapters:
        chapters = [{"id": "ch01", "heading": "", "paragraphs": []}]
    for ch in chapters:
        for n, p in enumerate(ch["paragraphs"], start=1):
            p["id"] = f"{ch['id']}-p{n:03d}"
    _place_images(chapters, images, cover)
    return {"schema_version": SCHEMA_VERSION, "title": title, "source_lang": source_lang,
            "chapters": chapters, "footnotes": footnotes, "images": images,
            "cover": cover, "extraction_warnings": warnings}


def all_ids(book: dict) -> list[str]:
    """Všechna ID v pořadí knihy — včetně titulu a nadpisů kapitol (překládají se také)."""
    ids: list[str] = []
    if book.get("title"):
        ids.append("book-title")
    for ch in book["chapters"]:
        if ch.get("heading"):
            ids.append(f"{ch['id']}-h000")
        ids.extend(p["id"] for p in ch["paragraphs"])
    ids.extend(note["id"] for note in book.get("footnotes", []))
    return ids


def language_samples(pages: list[str | dict], max_chars: int = 2000) -> list[str]:
    """Sample substantial prose at the start, middle and end of the source.

    Headings and author notes do not determine whether the entire book can safely
    bypass translation. A short source uses its complete prose as one sample.
    """
    paragraphs: list[str] = []
    for page in pages:
        if isinstance(page, dict):
            blocks = page.get("blocks") or [
                {"type": "paragraph", "text": text} for text in split_paragraphs(page.get("text", ""))
            ]
            paragraphs.extend(block.get("text", "").strip() for block in blocks
                              if block.get("type") == "paragraph" and not looks_like_heading(block.get("text", "")))
        else:
            paragraphs.extend(text for text in split_paragraphs(page) if not looks_like_heading(text))
    text = "\n\n".join(paragraph for paragraph in paragraphs if paragraph)
    if not text.strip():
        return []
    if len(text) <= max_chars:
        return [text]
    starts = [0, (len(text) - max_chars) // 2, len(text) - max_chars]
    return [text[start:start + max_chars] for start in starts]


_ENGLISH_WORDS = frozenset("""
the and of to in was were for from that they them this with which is are at by
she her he his him their there would should could had have been did not but who
what when then said about into you your you will shall how both after before
""".split())


def _clearly_english(sample):
    words = re.findall(r"[^\W\d_]+", sample.lower())
    matches = _ENGLISH_WORDS.intersection(words)
    return (len(words) >= 90 and len(matches) >= 14
            and sum(w in matches for w in words) >= .16 * len(words))


def _source_language(engine, pages: list[str | dict]) -> str:
    samples = language_samples(pages)
    if not samples:
        return "unknown"
    # A positive local match still goes through full translation and review.
    # Only unanimous provider evidence can ever bypass them for Czech books.
    engine.checkpoint_wait()
    if all(_clearly_english(sample) for sample in samples):
        return "en"
    from .checkpoints import cached_call, checkpoint_key, model_settings

    settings = model_settings(engine.config, engine.config.model_draft)
    key = checkpoint_key("samples", settings, LANG_SYSTEM, samples)

    def validate(result):
        if not isinstance(result, str) or not re.fullmatch(r"[a-z]{2}|unknown", result):
            raise ValueError("Invalid language checkpoint")

    return cached_call(engine, "language", key, lambda: _detect_samples(engine, samples), validate)


def _detect_samples(engine, samples):
    languages = []
    for sample in samples:
        engine.checkpoint_wait()
        try:
            answer = engine.api.complete(engine.config.model_draft, LANG_SYSTEM, sample).strip().lower()
            languages.append(answer if re.fullmatch(r"[a-z]{2}", answer) else "unknown")
        except BookTrError:
            # An account or transport failure affects every subsequent call.
            raise
        except (ValueError, TypeError, AttributeError):
            languages.append("unknown")
    return languages[0] if all(lang == languages[0] for lang in languages) else "unknown"


def run(engine):
    from .validation import source_entries, suspect_entries

    job = engine.job
    engine.report("segment", 0, 1)
    pages = job.read_json("pages.json")

    lang = _source_language(engine, pages)

    book = build_book(pages, title=book_title(job, pages), source_lang=lang)
    texts = [text for ch in book["chapters"]
             for text in [ch["heading"], *(p["text"] for p in ch["paragraphs"])] if text.strip()]
    if not book["footnotes"] and all(is_folio(text) for text in texts):
        # Only the file name (and stray page numbers) would be translated.
        # Never report that as a finished Czech book (e.g. a scan whose pages
        # yielded no text, or an empty Word export with page numbers). The
        # same PDF can never become readable: do not offer it for resuming.
        raise BookTrError("bad_pdf", f"No readable text found on any of {len(pages)} source pages",
                          permanent=True)
    try:
        entries = source_entries(book)
    except ValueError as exc:
        raise BookTrError("bad_pdf", str(exc)) from exc
    if lang == "cs" and suspect_entries(entries, entries, "unknown"):
        # Front, middle and end samples can be Czech in a bilingual book
        # while an unsampled chapter or note still contains English prose.
        book["source_lang"] = "unknown"
    job.write_json("book.json", book)
    engine.report("segment", 1, 1)
    return book
