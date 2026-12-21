"""Fáze 5 — sazba: final.json → Typst → PDF na ploše.

Typst binárka je přibalená v .exe (PyInstaller), případně se vezme z PATH.
"""
from __future__ import annotations

import filecmp
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from itertools import count, groupby
from pathlib import Path

from ..errors import BookTrError
from ..paths import safe_filename
from .contents import contents_rows, minor_headings
from .document import NOTE_TOKEN, display_text
from .publication import compile_checked, title_page_entries
from .validation import source_entries, validate_publication

log = logging.getLogger("booktr.typeset")

_TYPST_SPECIALS = "\\#$*_`[]<>@~=/"


def escape_typst(text: str) -> str:
    out = []
    for c in display_text(text):
        out.append("\\" + c if c in _TYPST_SPECIALS else c)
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


def render_typ(book: dict, final: dict, preamble: str, *, simple=False) -> str:
    article = book.get("layout") == "article"
    parts = [preamble, ""]
    notes = {note["id"]: note for note in book.get("footnotes", [])}
    used_notes: set[str] = set()
    endnotes = {}
    shown_images: set[str] = set()
    shown_captions: set[str] = set()
    assets = book.get("images", [])
    contents_title, contents = (None, {}) if simple else contents_rows(book, final)
    contents_end = next(reversed(contents), None)
    targets = {target for _, target in contents.values() if target}
    minor = minor_headings(book)

    def heading(ident, text, level):
        label = f" <sec-{ident}>" if ident in targets else ""
        return "=" * level + " " + " ".join(text.splitlines()) + label

    # Some text-only exports literally print "[Illustration]" in place of a
    # missing file and leave unmatched closing brackets. Suppress just those
    # artifacts in display, retaining every original entry in the manuscript.
    sources = source_entries(book)
    placeholders = {k for k, s in sources.items() if s.strip().casefold() == "[illustration]"}
    strip_orphans = (not assets and len(placeholders) >= 2
                     and not any("[" in text for k, text in sources.items() if k not in placeholders))
    placements = defaultdict(list)
    for asset in assets:
        for placement in ("before_heading", "after_heading", "before_paragraph", "after_paragraph"):
            if asset.get(placement):
                placements[placement, asset[placement]].append(asset)
                break

    def prose(text, ident):
        escaped = escape_typst(text)
        if "*" in sources.get(ident, "") or "*" not in text:
            return escaped
        # Render only paired emphasis added in translation. Never interpret
        # original asterisks, formulas or arbitrary Typst as formatting.
        return re.sub(r"(?<!\w)\\\*([^\W\d_][^\\\n*]{0,119})\\\*(?!\w)", r"#emph[\1]", escaped)

    def content(text: str, key: str) -> str:
        result = []
        last = 0
        for match in NOTE_TOKEN.finditer(text):
            result.append(prose(text[last:match.start()], key))
            if last and last == match.start():
                # Without spacing the adjacent superscripts 1 and 2 read as 12.
                result.append("#super[,]")
            ident = match[1]
            if ident not in notes or ident not in final:
                raise BookTrError("typeset", f"Footnote {ident} has no translated body")
            if simple:
                number = endnotes.setdefault(ident, len(endnotes) + 1)
                result.append(f"#super[{number}]")
                used_notes.add(ident)
            elif ident in used_notes:
                result.append(f"#footnote(<note-{ident}>)")
            else:
                result.append(f"#footnote[{prose(final[ident], ident)}]<note-{ident}>")
                used_notes.add(ident)
            last = match.end()
        result.append(prose(text[last:], key))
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
            width_percent = min(100, max(28, 100 * width / max(1, area_width)),
                                86 * width / max(1, height))
            if asset.get("standalone"):
                width_percent = min(92, max(width_percent, min(78, 110 * width / max(1, height))))
        sizing = f"width: {max(1, width_percent):.2f}%"
        caption = ""
        if not simple and (ident := asset.get("caption_id")):
            if ident not in final or ident in shown_captions:
                raise BookTrError("typeset", "Invalid picture caption")
            caption = f'\n#v(0.45em)\n#text(size: 0.9em, style: "italic")[{content(final[ident], ident)}]'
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
    front = title_page_entries(book) if book.get("show_title", True) else []
    title = content(final.get("book-title") or book.get("title", "Kniha"), "book-title")
    byline = "".join(f'\n#v(1.1em)\n#text(size: 16pt, style: "italic")[{content(final[key], key)}]'
                     for key in front[1:])
    parts.append(f'#set document(title: [{title}])')
    if article and cover:
        parts.append("#counter(page).update(1)")
    if article and book.get("show_title", True):
        parts.append('#align(center)[#set par(justify: false)\n'
                     f'#text(size: 26pt, weight: "bold", hyphenate: false)[{title}]{byline}]\n#v(0.65em)')
    elif not article:
        parts.append('#page(numbering: none)[#align(center + horizon)[#set par(justify: false)\n'
                     f'#text(size: 26pt, weight: "bold", hyphenate: false)[{title}]{byline}'
                     '\n#v(1.25em)\n#line(length: 14%, stroke: 0.7pt)]]')
        parts.append("#counter(page).update(1)")
    for ch in book["chapters"]:
        if ch.get("heading"):
            ident = f"{ch['id']}-h000"
            place("before_heading", ident)
            parts.append(heading(ident, content(final[ident], ident), 2 if article or ch["id"] in minor else 1))
            parts.append("")
            place("after_heading", ident)
        for _, group in groupby(ch["paragraphs"], key=lambda p: (p["source_page"], p["table"])
                                if "table" in p else p["id"]):
            cells = list(group)
            p = cells[0]
            if simple and "table" in p:
                for cell in cells:
                    place("before_paragraph", cell["id"])
                    parts.extend([content(final[cell["id"]], cell["id"]), ""])
                    place("after_paragraph", cell["id"])
                continue
            if "table" in p:
                cols = p["columns"]
                slots = ["[]"] * ((cells[-1]["slot"] // cols + 1) * cols)
                for cell in cells:
                    place("before_paragraph", cell["id"])
                    slots[cell["slot"]] = "[" + content(final[cell["id"]], cell["id"]) + "]"
                parts.append(f'#book-table({cols}, ' + ", ".join(slots) + ")\n")
                for cell in cells:
                    place("after_paragraph", cell["id"])
                continue
            ident = p["id"]
            if ident == contents_title:
                parts.append("#pagebreak(weak: true)")
            place("before_paragraph", ident)
            if ident not in shown_captions and ident not in placeholders and ident not in front:
                text = final[ident]
                if strip_orphans and "]" in sources[ident] and "[" not in text:
                    text = re.sub(r"(?<!\S)\](?!\S)\s*", "", text).strip()
                if text:
                    body = content(text, ident)
                    if ident in contents:
                        title, target = contents[ident]
                        body = content(title, ident)
                        if target:
                            ref = f"<sec-{target}>"
                            body = (f"#link({ref})[#grid(columns: (1fr, auto), column-gutter: 1em,"
                                    f" [{body}], [#context counter(page).at({ref}).first()])]")
                        body = (f"#block(width: 100%, breakable: false, below: 0.6em)"
                                f"[#set par(justify: false, first-line-indent: 0pt)\n{body}]")
                    elif p.get("style") == "byline":
                        body = f'#align(center)[#text(size: 0.92em, style: "italic")[{body}]]\n#v(0.9em)'
                    elif p.get("style") == "caption":
                        body = f'#text(size: 0.9em, style: "italic")[{body}]'
                    elif p.get("style") == "section":
                        body = heading(ident, body, 2)
                    elif p.get("style") == "equation":
                        body = body.replace("\n", "#linebreak() ")
                        body = f"#align(center)[{body}]"
                    elif "\n" in body:
                        body = body.replace("\n", "#linebreak() ")
                    if strip_orphans:
                        # Plain-text editions often mark italics with paired
                        # underscores. Only convert balanced textual spans.
                        body = re.sub(r"(?<!\w)\\_([^_\n#\[\]]{1,120}?)\\_(?!\w)", r"#emph[\1]", body)
                    parts.append(body)
                    parts.append("")
            place("after_paragraph", ident)
            if ident == contents_end:
                parts.append("#pagebreak(weak: true)")
    # An image-only document may have no text anchors at all.
    for asset in assets:
        image(asset)
    if endnotes:
        parts.extend(["#pagebreak(weak: true)", "== Poznámky", ""])
        for ident, number in endnotes.items():
            parts.extend([f"#strong[{number}.] " + prose(final[ident], ident), ""])
    unused = set(notes) - used_notes
    if unused:
        raise BookTrError("bad_pdf", f"Cannot locate source footnote anchors: {sorted(unused)[:5]}")
    return "\n".join(parts)


def _publish_unique(pending: Path, dest: Path, previous=None) -> Path:
    """Claim an unused export name atomically, even for simultaneous jobs."""
    for number in count(1):
        candidate = dest if number == 1 else dest.with_stem(f"{dest.stem} ({number})")
        if candidate == previous and candidate.is_file():
            try:
                if filecmp.cmp(pending, candidate, shallow=False):
                    return candidate
            except OSError:
                pass
        if candidate.with_suffix(".kontrola.txt").exists() or candidate.exists():
            continue
        try:
            if os.name == "nt":
                # Windows rename fails if a concurrent publisher won the race.
                os.rename(pending, candidate)
            else:
                os.link(pending, candidate)
        except FileExistsError:
            continue
        return candidate


def run(engine) -> Path:
    job, cfg = engine.job, engine.config
    engine.report("typeset", 0, 1)

    book = job.read_json("book.json")
    final = job.read_json("final.json")
    if book.get("chapters"):
        try:
            validate_publication(book, final, job)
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
        try:
            compile_checked(job, book, final, typ_file, out_tmp, compile_typ)
        except BookTrError as exc:
            if exc.code != "typeset" or not (book.get("footnotes") or book.get("images")
                    or contents_rows(book, final)[1] or any("table" in p for ch in book["chapters"]
                                                            for p in ch["paragraphs"])):
                raise
            log.warning("Retrying publication with simpler layout: %s", exc)
            typ_file.write_text(render_typ(book, final, preamble, simple=True), encoding="utf-8")
            compile_checked(job, book, final, typ_file, out_tmp, compile_typ, simple=True)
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
        from . import document_ai
        if document_ai.ENABLED:
            previous = job.progress().get("output") if book.get("chapters") else None
            dest = _publish_unique(publication_tmp, dest, Path(previous) if previous else None)
        else:
            os.replace(publication_tmp, dest)
    except PermissionError as exc:
        raise BookTrError("output_locked", str(exc)) from exc
    finally:
        if publication_tmp is not None:
            publication_tmp.unlink(missing_ok=True)

    if book.get("chapters"):
        from .quality import report
        try:
            report(job, book, dest)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            log.warning("Cannot export the optional review report", exc_info=True)
    engine.report("typeset", 1, 1)
    log.info("book written to %s", dest)
    return dest
