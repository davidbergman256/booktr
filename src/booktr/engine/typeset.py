"""Fáze 5 — sazba: final.json → Typst → PDF na ploše.

Typst binárka je přibalená v .exe (PyInstaller), případně se vezme z PATH.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from collections import defaultdict
from pathlib import Path

from ..errors import BookTrError
from ..paths import safe_filename
from .document import NOTE_TOKEN
from .publication import compile_checked, title_page_entries
from .validation import validate_publication

log = logging.getLogger("booktr.typeset")

_TYPST_SPECIALS = "\\#$*_`[]<>@~=/"


# Kontrolní znaky, soukromá oblast Unicode, BOM a nenaznaky: Typst je tiskne
# jako šestnáctkové čtverečky (tofu), čtenář je nikdy nemá vidět.
_UNPRINTABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufeff\ufffe\uffff"
                          "\ud800-\udfff\ue000-\uf8ff\U000f0000-\U0010ffff]")


# Výslovnost v IPA mezi lomítky (/ˈbɛlwætʃ/): české dělení slov by do ní
# vložilo spojovník, který čtenář vezme za součást výslovnosti.
_IPA_SPAN = re.compile(r"(?<![\w/])/[^/\s][^/\n]{0,80}?/(?![\w/])")
_IPA_LETTERS = re.compile("[\u0250-\u02af\u02c8\u02cc\u02d0\u02d1\u03b8\u00e6\u00f0\u014b\u00e7]")


def _escape_chars(text: str) -> str:
    return "".join("\\" + c if c in _TYPST_SPECIALS else c for c in _UNPRINTABLE.sub("", text))


_LONG_RUN = re.compile(r"[^\s\u200b]{20,}")
# Where a URL, path or address may wrap: after its separators (not between
# two of the same, "https://"), never before the end of the run.
_RUN_BREAK = re.compile(r"(?<=[/\\?&=.,;:@#%~|+])(?![/\\?&=.,;:@#%~|+]|$)")
# Scripts Typst wraps by itself (Thai, Lao, Myanmar, Khmer, Chinese, Japanese,
# Korean, emoji) and right-to-left scripts, whose pieces a row of boxes would
# print in the wrong order: their runs are left to Typst.
_OWN_WRAP = ("\u0590-\u08ff\u0e00-\u0eff\u1000-\u109f\u1100-\u11ff\u1780-\u17ff"
             "\u2600-\u27bf\u2e80-\ua4cf\uac00-\ud7ff\uf900-\ufaff\ufb1d-\ufdff"
             "\ufe30-\ufe4f\ufe70-\uffef\U00010800-\U00010fff\U0001e800-\U0001efff"
             "\U0001f000-\U0001faff\U00020000-\U0003ffff")
# Combining marks that belong to the letter before them (accents, titlos,
# Indic vowel signs and viramas): a piece keeps them.
_MARKS = "\u0300-\u036f\u0483-\u0489\u0900-\u0dff\u135d-\u135f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe00-\ufe0f\ufe20-\ufe2f"
# Letters and digits of any other script: Latin, Greek, Cyrillic, Armenian,
# Georgian, Ethiopic, Indic, math alphanumerics...
_RUN_PIECE = re.compile(f"[^\\W_{_OWN_WRAP}](?:[^\\W_{_OWN_WRAP}]|[{_MARKS}])" + "{12,}")
# A row of underscores, dots, rules or other signs (an answer line, a form
# field, a divider): no letter, no separator Typst may end a line after.
_RUN_SIGNS = re.compile(f"(?:[^\\w\\s\u200b-\u200d{_OWN_WRAP}]|_)" + "{24,}")


def _chunks(piece: str, step: int) -> str:
    """Split every `step` characters, never before a mark or around a virama/joiner."""
    out, start = [], 0
    while len(piece) - start > step:
        cut = start + step
        while cut < len(piece) and (unicodedata.category(piece[cut])[0] == "M"
                                    or unicodedata.combining(piece[cut - 1]) == 9
                                    or piece[cut] in "\u200c\u200d" or piece[cut - 1] in "\u200c\u200d"):
            cut += 1
        out.append(piece[start:cut])
        start = cut
    out.append(piece[start:])
    return "\u200b".join(part for part in out if part)


def _breakable(run: str) -> str:
    """Give a run without a break opportunity places where a line may end.

    Typst only wraps at spaces, hyphens and hyphenatable words, so a hex
    digest, a long URL, a 5,000-character "word", a Greek or Georgian line
    in scriptio continua or a row of underscores would run off the paper.
    A break after a URL's separators, every 8 characters of a long piece
    with digits (or every 12 of a letters-only piece longer than any real
    word, in any script) and every 12 signs of a long row of signs lets
    such a run wrap inside the text area. The breaks are marked with
    U+200B here; escape_typst sets the pieces as boxes.
    """
    def pieces(match):
        piece = match[0]
        if piece.isdigit() and len(piece) < 20:
            return piece  # an ISBN or a phone number stays whole if it fits
        if any(c.isdigit() for c in piece):
            step = 8
        elif len(piece) > 45:
            step = 12
        else:
            return piece
        return _chunks(piece, step)

    run = _RUN_PIECE.sub(pieces, _RUN_BREAK.sub("\u200b", run))
    return _RUN_SIGNS.sub(lambda match: _chunks(match[0], 12), run)


def _escape_runs(text: str) -> str:
    out, last = [], 0
    for match in _LONG_RUN.finditer(text):
        broken = _breakable(match[0])
        if broken != match[0]:
            out.append(_escape_chars(text[last:match.start()]))
            # A line may end between two boxes, and nothing is added to the
            # PDF's text: copied from it, a URL or digest reads as printed,
            # with no ligature glyphs and no hyphens added inside it.
            boxes = "".join(f"#box[{_escape_chars(piece)}]" for piece in broken.split("\u200b"))
            out.append(f"#text(ligatures: false, hyphenate: false)[{boxes}];")
            last = match.end()
    out.append(_escape_chars(text[last:]))
    return "".join(out)


def escape_typst(text: str) -> str:
    out, last = [], 0
    text = _UNPRINTABLE.sub("", text)
    for match in _IPA_SPAN.finditer(text):
        if _IPA_LETTERS.search(match[0]):
            # ";" ends the call, so a following "(" or "." stays plain text.
            out += [_escape_runs(text[last:match.start()]),
                    f"#text(hyphenate: false)[{_escape_chars(match[0])}];"]
            last = match.end()
    out.append(_escape_runs(text[last:]))
    return "".join(out)


def find_typst() -> Path | None:
    """Cesta k typst binárce; None = použije se python balíček `typst` (vývoj)."""
    # 1) přibalená binárka vedle .exe (PyInstaller onefile rozbaluje do _MEIPASS)
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidate = Path(bundle) / "typst" / ("typst.exe" if sys.platform == "win32" else "typst")
        if candidate.is_file():
            return candidate
    # 2) PATH (vývoj)
    on_path = shutil.which("typst")
    if on_path:
        return Path(on_path)
    return None


def compile_typ(typ_file: Path, out_pdf: Path) -> None:
    typst_bin = find_typst()
    if typst_bin is not None:
        proc = subprocess.run(
            [str(typst_bin), "compile", str(typ_file), str(out_pdf)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not out_pdf.is_file():
            log.error("typst failed: %s", proc.stderr[-2000:])
            raise BookTrError("typeset", proc.stderr[-500:])
        return
    try:  # vývojový fallback: python balíček typst
        import typst

        typst.compile(str(typ_file), output=str(out_pdf))
    except ImportError as exc:
        raise BookTrError("typeset", "typst binary not found") from exc
    except Exception as exc:  # noqa: BLE001
        log.error("typst (python) failed: %s", exc)
        raise BookTrError("typeset", str(exc)) from exc


# Source characters below which a headed section is "short": well under one
# printed page. Manuals and FAQs put a heading above nearly every paragraph.
SHORT_SECTION_CHARS = 1500


def _page_starting_chapters(book: dict, illustrated: set[str]) -> set[str]:
    """Chapters whose heading opens a new page.

    Chapters of ordinary length each start a page. When most headed sections
    are short (a manual or FAQ with a heading above every paragraph), a page
    per heading would print a near-empty page for each: there a heading
    opens a page only after a long or illustrated section, and a heading set
    below text on its source page (a section of an article) never does.
    """
    chapters = book["chapters"]
    lengths = [sum(len(p.get("text", "")) for p in ch["paragraphs"]) for ch in chapters]
    headed = sorted(lengths[n] for n, ch in enumerate(chapters) if ch.get("heading"))
    dense = len(headed) >= 6 and headed[(len(headed) - 1) // 2] < SHORT_SECTION_CHARS
    # A heading printed below text on its source page is a section heading:
    # the source did not start a page there, nor does the translation.
    return {ch["id"] for n, ch in enumerate(chapters)
            if not ch.get("mid_page") and (not dense or n == 0 or lengths[n - 1] >= SHORT_SECTION_CHARS
                                           or chapters[n - 1]["id"] in illustrated)}


# A verse line starting like Typst list/enum/term markup stays text.
_LINE_MARKUP = re.compile(r"^(?:[-+/]|\d+[.)])(?=\s|$)")


def _verse(lines: list[str], indents: list, centred: bool) -> str:
    """A stanza: each line its own printed line, never justified or reflowed.

    Every line is a paragraph of its own so that a line too long for the
    page wraps with a hanging indent; the paragraph spacing equals the line
    spacing and the stanza is set off by a blank line's worth of space.
    """
    if len(indents) != len(lines):
        indents = [0] * len(lines)
    out = []
    for line, indent in zip(lines, indents):
        line = _LINE_MARKUP.sub(lambda m: m[0][:-1] + "\\" + m[0][-1], line)
        indent = max(0.0, min(12.0, float(indent or 0)))
        if indent and not centred:
            out.append(f"#par(hanging-indent: {indent + 1.5:g}em)[#h({indent:g}em);{line}]")
        else:
            out.append(line)
    body = "\n\n".join(out)
    if centred:
        body = f"#align(center)[{body}]"
    breakable = "true" if len(lines) > 6 else "false"
    return (f"#block(width: 100%, above: 1.4em, below: 1.4em, breakable: {breakable})"
            "[#set par(justify: false, first-line-indent: 0pt, hanging-indent: 1.5em, spacing: 0.58em)\n"
            f"{body}]")


def render_typ(book: dict, final: dict, preamble: str) -> str:
    parts = [preamble, ""]
    notes = {note["id"]: note for note in book.get("footnotes", [])}
    used_notes: set[str] = set()
    shown_images: set[str] = set()
    shown_captions: set[str] = set()
    assets = book.get("images", [])
    # Some text-only exports literally print "[Illustration]" in place of a
    # missing file and leave unmatched closing brackets. Suppress just those
    # artifacts in display, retaining every original entry in the manuscript.
    sources = {p["id"]: p.get("text", "") for ch in book["chapters"] for p in ch["paragraphs"]}
    placeholders = {k for k, s in sources.items() if s.strip().casefold() == "[illustration]"}
    strip_orphans = (not assets and len(placeholders) >= 2
                     and not any("[" in text for k, text in sources.items() if k not in placeholders))
    placements = defaultdict(list)
    for asset in assets:
        for placement in ("before_heading", "after_heading", "before_paragraph", "after_paragraph"):
            if asset.get(placement):
                placements[placement, asset[placement]].append(asset)
                break
    anchors = {ident: ch["id"] for ch in book["chapters"]
               for ident in [f"{ch['id']}-h000"] + [p["id"] for p in ch["paragraphs"]]}
    illustrated = {anchors.get(anchor) for _, anchor in placements}
    page_starting = _page_starting_chapters(book, illustrated)

    def content(text: str) -> str:
        result = []
        last = 0
        for match in NOTE_TOKEN.finditer(text):
            result.append(escape_typst(text[last:match.start()]))
            if last and last == match.start():
                # Without spacing the adjacent superscripts 1 and 2 read as 12.
                result.append("#super[,]")
            ident = match[1]
            if ident not in notes or ident not in final:
                raise BookTrError("typeset", f"Footnote {ident} has no translated body")
            if ident in used_notes:
                result.append(f"#footnote(<note-{ident}>)")
            else:
                result.append(f"#footnote[{escape_typst(final[ident])}]<note-{ident}>")
                used_notes.add(ident)
            last = match.end()
        result.append(escape_typst(text[last:]))
        content = "".join(result)
        if last:
            # Typst can reserve the note and subsequently move its reference
            # to the next page to avoid a single line. Relax this constraint
            # only for prose carrying a note. Keep ordinary paragraphs intact.
            return f"#text(costs: (widow: 0%, orphan: 0%))[{content}]"
        return content

    def image(asset: dict):
        if asset["id"] in shown_images or asset.get("role") in ("scan_background", "cover_artwork"):
            return
        shown_images.add(asset["id"])
        path = json.dumps(asset["path"], ensure_ascii=False)
        bbox = asset.get("bbox")
        width_percent = 100
        if bbox:
            width, height = bbox[2] - bbox[0], bbox[3] - bbox[1]
            # Preserve the source's fraction of the type area across A4/A5.
            # A tall plate must leave room for its caption. A single dimension
            # keeps the embedded art's aspect ratio intact.
            area_width = .78 * asset.get("page_width", 540)
            width_percent = min(100, 100 * width / max(1, area_width),
                                86 * width / max(1, height))
            if asset.get("standalone"):
                width_percent = min(92, max(width_percent, min(78, 110 * width / max(1, height))))
        sizing = f"width: {max(1, width_percent):.2f}%"
        caption = ""
        if ident := asset.get("caption_id"):
            if ident not in final or ident in shown_captions:
                raise BookTrError("typeset", "Invalid picture caption")
            caption = f'\n#v(0.45em)\n#text(size: 0.9em, style: "italic")[{content(final[ident])}]'
            shown_captions.add(ident)
        if asset.get("standalone"):
            parts.append(f'#page[#align(center + horizon)[#image({path}, {sizing}){caption}]]')
        else:
            parts.append(f'#block(width: 100%, breakable: false, above: 0.9em, below: 0.9em)'
                         f'[#align(center)[#image({path}, {sizing}){caption}]]')
        parts.append("")

    def place(position, ident):
        for asset in placements[position, ident]:
            image(asset)

    cover = book.get("cover")
    if cover:
        path = json.dumps(cover["path"], ensure_ascii=False)
        parts.append(f'#page(margin: 0pt, numbering: none)[#image({path}, width: 100%, height: 100%, fit: "contain")]')
    front = title_page_entries(book)
    title = content(final.get("book-title") or book.get("title", "Kniha"))
    byline = "".join(f'\n#v(1.1em)\n#text(size: 16pt, style: "italic")[{content(final[key])}]'
                     for key in front[1:])
    parts.append(f'#set document(title: [{title}])')
    parts.append('#page(numbering: none)[#align(center + horizon)['
                 f'#text(size: 26pt, weight: "bold")[{title}]{byline}'
                 '\n#v(1.25em)\n#line(length: 14%, stroke: 0.7pt)]]')
    parts.append("#counter(page).update(1)")
    for ch in book["chapters"]:
        # A poem's title and section number ("i") stay with its first lines.
        sticky: dict[str, int] = {}  # paragraph -> how many lines it leads
        for p, q in reversed(list(zip(ch["paragraphs"], ch["paragraphs"][1:]))):
            if not p.get("verse") and "\n" not in p["text"] and len(p["text"]) <= 80:
                depth = 1 if q.get("verse") else sticky.get(q["id"], 2) + 1
                if depth <= 2:
                    sticky[p["id"]] = depth
        if ch.get("heading"):
            ident = f"{ch['id']}-h000"
            place("before_heading", ident)
            # Level 2: a section heading that keeps to the running page.
            marker = "=" if ch["id"] in page_starting else "=="
            parts.append(f"{marker} {content(final[ident])}")
            parts.append("")
            place("after_heading", ident)
        for p in ch["paragraphs"]:
            ident = p["id"]
            place("before_paragraph", ident)
            if ident not in shown_captions and ident not in placeholders and ident not in front:
                text = final[ident]
                if strip_orphans and "]" in sources[ident] and "[" not in text:
                    text = re.sub(r"(?<!\S)\](?!\S)\s*", "", text).strip()
                if text and p.get("verse"):
                    lines = [line.strip() for line in text.split("\n") if line.strip()]
                    parts.append(_verse([content(line) for line in lines], p["verse"], bool(p.get("centred"))))
                    parts.append("")
                elif text:
                    body = content(text)
                    if strip_orphans:
                        # Plain-text editions often mark italics with paired
                        # underscores. Only convert balanced textual spans.
                        body = re.sub(r"(?<!\w)\\_([^_\n#\[\]]{1,120}?)\\_(?!\w)", r"#emph[\1]", body)
                    if ident in sticky:
                        body = f"#block(sticky: true)[{body}]"
                    parts.append(body)
                    parts.append("")
            place("after_paragraph", ident)
    # An image-only document may have no text anchors at all.
    for asset in assets:
        image(asset)
    unused = set(notes) - used_notes
    if unused:
        raise BookTrError("bad_pdf", f"Cannot locate source footnote anchors: {sorted(unused)[:5]}")
    return "\n".join(parts)


def run(engine) -> Path:
    job, cfg = engine.job, engine.config
    engine.report("typeset", 0, 1)

    book = job.read_json("book.json")
    final = job.read_json("final.json")
    if book.get("chapters"):
        try:
            validate_publication(book, final)
        except ValueError as exc:
            raise BookTrError("validation", f"PDF publication stopped: {exc}") from exc

    preamble_path = Path(__file__).resolve().parent.parent / "assets" / "book.typ"
    preamble = preamble_path.read_text(encoding="utf-8")
    preamble = preamble.replace("{{PAPER}}", "a5" if cfg.page_format == "a5" else "a4")
    font_size = max(12, min(24, int(getattr(cfg, "font_size", 14))))
    preamble = preamble.replace("{{FONT_SIZE}}", str(font_size))

    typ_file = job.dir / "book.typ"
    typ_file.write_text(render_typ(book, final, preamble), encoding="utf-8")

    out_tmp = job.dir / "book.pdf"
    if book.get("chapters"):
        compile_checked(job, book, final, typ_file, out_tmp, compile_typ)
    else:
        compile_typ(typ_file, out_tmp)

    output_dir = cfg.output_path
    output_dir.mkdir(parents=True, exist_ok=True)
    dest = output_dir / f"Kniha – {safe_filename(book.get('title', 'kniha'), output_dir)} (česky).pdf"
    publication_tmp = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".booktr-", suffix=".pdf", dir=dest.parent,
                                         delete=False) as pending:
            publication_tmp = Path(pending.name)
        shutil.copyfile(out_tmp, publication_tmp)
        os.replace(publication_tmp, dest)
    except PermissionError as exc:
        raise BookTrError("output_locked", str(exc)) from exc
    finally:
        if publication_tmp is not None:
            publication_tmp.unlink(missing_ok=True)

    engine.report("typeset", 1, 1)
    log.info("book written to %s", dest)
    return dest
