"""Oracle for 28-poetry-linebreaks.

Input (var_a.pdf; var_b.pdf is a sibling, see make_pdf.py): a five-page
digital poetry collection, "The Salt Road" -- centered title page and
two-line italic dedication, six poems with centered titles, stanzas
separated by a blank line, short verse lines (many without end punctuation
or starting in lower case), significant indentation (a staircase poem with
levels 0/1/2, a ballad with every second line indented), a sequence with
centered section numbers i / ii / iii, a one-line ALL-CAPS stanza
("NOTHING ELSE TO DECLARE"), one-word lines ("Wait.") and a stanza that
continues across a page break. Ground truth: var_X.json.

A poem's line breaks ARE its text: a reader of the Czech book must see the
poems as poems. Judged with --mock pseudo (TRANSLATE returns "CZ: " + every
Latin word of 2+ letters suffixed "š"), the output PDF must show:
  1. a successful run (an ordinary digital book: nothing to refuse);
  2. every verse line, poem title, section number, dedication line and
     title-page line as its OWN printed line (a long verse may wrap onto one
     more line), never reflowed into prose with its neighbours;
  3. verse lines in source order and translated (mock "š" marks);
  4. stanza breaks kept: the gap between the last line of a stanza and the
     first line of the next is visibly larger than the line spacing inside
     stanzas;
  5. indentation kept: within a poem, indented verse lines start to the
     right of the poem's unindented lines, and deeper levels further right;
  6. a poem stays together: its title sits on the same page as its first
     line, a section number on the page of its section's first line, and a
     short poem (<= 16 lines) spans at most 2 pages -- a verse line or a
     section number promoted to a page-starting chapter breaks this;
  7. >= 95 % of the output's words are words of the source (no garbage).
"""
from __future__ import annotations

import json
import re
import statistics
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
pdf_name = Path(str(report.get("pdf") or case["pdf"])).name
truth_name = Path(pdf_name).with_suffix(".json").name
truth = json.loads((HERE / (truth_name if (HERE / truth_name).is_file() else case["truth"])).read_text("utf-8"))
units: list[dict] = truth["units"]
problems: list[str] = []


def clean(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    return unicodedata.normalize("NFKC", s)


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    return re.findall(r"[^\W_]+", clean(s).casefold())


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

out_pdf = report.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("no output PDF")
else:
    import pymupdf

    # Visual lines of the output: spans sharing a baseline, left to right.
    rows: list[dict] = []
    with pymupdf.open(out_pdf) as doc:
        for page_no, page in enumerate(doc):
            raw = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(span["text"] for span in line["spans"])
                    if text.strip():
                        raw.append({"x0": line["bbox"][0], "y": line["bbox"][3], "text": text})
            raw.sort(key=lambda r: (r["y"], r["x0"]))
            page_rows: list[dict] = []
            for r in raw:
                if page_rows and abs(page_rows[-1]["y"] - r["y"]) < 2:
                    page_rows[-1]["parts"].append(r)
                else:
                    page_rows.append({"y": r["y"], "parts": [r]})
            for row in page_rows:
                parts = sorted(row["parts"], key=lambda r: r["x0"])
                text = " ".join(p["text"] for p in parts)
                if re.fullmatch(r"\s*\d{1,4}\s*", text):
                    continue  # folio
                rows.append({"page": page_no, "y": row["y"], "x0": parts[0]["x0"], "text": text,
                             "key": norm(text)})

    # 2. Each unit is its own printed line (or one line + its wrapped rest).
    def locate(unit_key: str, start: int) -> int | None:
        for i in range(start, len(rows)):
            if rows[i]["key"] == unit_key:
                return i
            if (i + 1 < len(rows) and rows[i]["key"] and unit_key.startswith(rows[i]["key"])
                    and rows[i]["key"] + rows[i + 1]["key"] == unit_key):
                return i
        return None

    where: dict[int, int] = {}
    missing: list[str] = []
    cursor = 0
    for n, unit in enumerate(units):
        key = norm(unit["text"])
        found = locate(key, cursor)
        if found is None and unit["kind"] in ("front",):
            found = locate(key, 0)  # a generated title page may repeat or reorder these
        if found is None:
            missing.append(f"{unit['kind']}:{unit['text']!r}")
            continue
        where[n] = found
        if unit["kind"] != "front":
            cursor = found + 1
    verse = [n for n, u in enumerate(units) if u["kind"] == "line"]
    lost_verse = [units[n]["text"] for n in verse if n not in where]
    if missing:
        problems.append(f"{len(missing)}/{len(units)} units are not printed as their own line "
                        f"(reflowed into neighbours, merged, reordered or lost), "
                        f"{len(lost_verse)}/{len(verse)} of them verse lines; e.g. {missing[:6]}")
        merged = [r["text"] for r in rows if sum(1 for n in verse if norm(units[n]["text"]) and
                                                  norm(units[n]["text"]) in r["key"]) >= 2]
        if merged:
            problems.append(f"{len(merged)} output lines hold 2+ verse lines run together as prose, "
                            f"e.g. {merged[0][:160]!r}")

    # 3. Translated: matched verse lines carry the mock's marks.
    untranslated = [units[n]["text"] for n in verse if n in where
                    and re.search(r"[A-Za-z]{2,}", units[n]["text"]) and "š" not in rows[where[n]]["text"]]
    if untranslated:
        problems.append(f"{len(untranslated)} verse lines printed untranslated, e.g. {untranslated[:3]}")

    # 4. Stanza breaks.
    inner, breaks = [], []
    for a, b in zip(verse, verse[1:]):
        ua, ub = units[a], units[b]
        if a not in where or b not in where or ua["poem"] != ub["poem"]:
            continue
        ra, rb = rows[where[a]], rows[where[b]]
        if ra["page"] != rb["page"] or where[b] != where[a] + 1:
            continue  # page turn, wrapped verse or a section number in between
        gap = rb["y"] - ra["y"]
        if (ua["section"], ua["stanza"]) == (ub["section"], ub["stanza"]):
            inner.append(gap)
        elif ua["section"] == ub["section"]:
            breaks.append((gap, ua["text"], ub["text"]))
    if inner and breaks:
        leading = statistics.median(inner)
        lost = [(round(g, 1), t1, t2) for g, t1, t2 in breaks if g < leading * 1.3]
        if lost:
            problems.append(f"{len(lost)}/{len(breaks)} stanza breaks not visible (line spacing "
                            f"{leading:.1f}pt), e.g. {lost[:2]}")

    # 5. Indentation.
    bad_indent = []
    for poem in sorted({u["poem"] for u in units if u["kind"] == "line"}):
        members = [n for n in verse if units[n]["poem"] == poem and n in where]
        levels = {u["indent"] for u in (units[n] for n in members)}
        if len(levels) < 2:
            continue
        x_by_level = {}
        for level in sorted(levels):
            # min: a stanza's first line may carry the paragraph style's indent.
            xs = [rows[where[n]]["x0"] for n in members if units[n]["indent"] == level]
            x_by_level[level] = min(xs) if xs else None
        known = [(lvl, x) for lvl, x in sorted(x_by_level.items()) if x is not None]
        for (l1, x1), (l2, x2) in zip(known, known[1:]):
            if x2 < x1 + 4:
                title = next(u["text"] for u in units if u["kind"] == "title" and u["poem"] == poem)
                bad_indent.append(f"{title!r}: level {l2} at x={x2:.1f} not right of level {l1} at x={x1:.1f}")
    if bad_indent:
        problems.append(f"verse indentation lost: {bad_indent}")

    # 6. Poems stay together.
    apart = []
    for poem in sorted({u["poem"] for u in units if u.get("kind") == "title"}):
        ids = [n for n, u in enumerate(units) if u.get("poem") == poem]
        title = units[ids[0]]["text"]
        pages = {rows[where[n]]["page"] for n in ids if n in where}
        lines = [n for n in ids if units[n]["kind"] == "line"]
        if len(lines) <= 16 and len(pages) > 2:
            apart.append(f"{title!r} spread over {len(pages)} pages")
        if ids[0] in where and lines and lines[0] in where and rows[where[ids[0]]]["page"] != rows[where[lines[0]]]["page"]:
            apart.append(f"title {title!r} on page {rows[where[ids[0]]]['page'] + 1}, "
                         f"its first line on page {rows[where[lines[0]]]['page'] + 1}")
        for n in ids:
            if units[n]["kind"] == "section" and n in where and n + 1 in where \
                    and rows[where[n]]["page"] != rows[where[n + 1]]["page"]:
                apart.append(f"section {units[n]['text']!r} of {title!r} apart from its lines")
    if apart:
        problems.append(f"poems torn apart: {apart}")

    # 7. No garbage.
    source_words = {w for u in units for w in words(u["text"])}
    out_words = [w for r in rows for w in words(r["text"])]
    if out_words:
        known = sum(1 for w in out_words if w in source_words)
        if known / len(out_words) < .95:
            stray = sorted({w for w in out_words if w not in source_words})[:12]
            problems.append(f"only {known}/{len(out_words)} output words are source words: {stray}")

if problems:
    print("FAIL 28-poetry-linebreaks:")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("OK 28-poetry-linebreaks: every verse line, stanza break, indent and title kept")
