"""Oracle for 29-screenplay-dialogue.

Input (var_c.pdf; var_a.pdf and var_b.pdf are siblings, see make_pdf.py):
  var_a  a feature screenplay as screenwriting software exports it (US Letter,
         embedded Courier-metric 12 pt): title page with a left-aligned
         contact block, FADE IN:, scene headings, action, centred CHARACTER
         cues with (V.O.)/(O.S.) extensions, parentheticals on their own
         lines, a narrow dialogue column, right-aligned transitions, a dual
         dialogue (two speeches side by side), a speech broken mid-sentence
         across a page with (MORE) / NAME (CONT'D), page numbers "N." top right;
  var_c  the same story as a BLUE-revision shooting script: plus scene numbers
         in both margins, revision asterisks in the right margin, a coloured
         revision header and (CONTINUED) / "N CONTINUED: N" at scene page turns;
  var_b  an A5 stage play (acting edition): centred ALL-CAPS speaker names,
         full-width speeches, italic stage directions in parentheses.
Ground truth: var_X.json (ordered units).

A script is read as a sequence of who-says-what. Judged with --mock pseudo
(TRANSLATE returns "CZ: " + every Latin word of 2+ letters suffixed "š"), a
correct Czech PDF must show:
  1. a successful run (an ordinary digital document: nothing to refuse);
  2. every scene heading, action paragraph, cue, parenthetical, speech, stage
     direction and transition, in source order (the two halves of a dual
     dialogue may come in either order, but each speech whole);
  3. each speech / action / stage direction as ONE paragraph: not torn into
     pieces (two side-by-side speeches interleaved line by line, a speech cut
     at the source page turn, an action cut by a "CONTINUED:" line);
  4. who speaks stays visible: each character cue printed as its own line, or
     followed by a separator (":" or ".") -- never run into the first words
     of the speech ("MARTA Is this the last crossing");
  5. no screenplay pagination furniture inside the text: no (MORE),
     NAME (CONT'D), (CONTINUED) / CONTINUED:, source page numbers "N.",
     revision asterisks "*", revision header;
  6. title page / contact block / cast list lines each on their own line;
  7. translated (mock marks) and >= 95 % of the output's words are words of
     the source (no garbage).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
pdf_name = Path(str(report.get("pdf") or case["pdf"])).name
truth_name = Path(pdf_name).with_suffix(".json").name
truth_path = HERE / truth_name
if not truth_path.is_file():
    truth_path = HERE / Path(case["pdf"]).with_suffix(".json").name
units: list[dict] = json.loads(truth_path.read_text("utf-8"))["units"]
problems: list[str] = []
SENT = "\x01"


def clean(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = s.replace("š", "")
    return unicodedata.normalize("NFKC", s)


def norm(s: str) -> str:
    return "".join(ch for ch in clean(re.sub(r"\bCZ:\s*", "", s)).casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    return re.findall(r"[^\W_]+", clean(re.sub(r"\bCZ:\s*", "", s)).casefold())


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

out_pdf = report.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("no output PDF")
else:
    import pymupdf

    rows: list[dict] = []  # visual lines of the output, page by page
    with pymupdf.open(out_pdf) as doc:
        n_out_pages = doc.page_count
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
            for i, row in enumerate(page_rows):
                text = " ".join(p["text"] for p in sorted(row["parts"], key=lambda r: r["x0"]))
                folio = re.fullmatch(r"\s*\d{1,4}\s*", text) and i == len(page_rows) - 1
                if folio:
                    continue  # BookTr's own folio
                rows.append({"page": page_no, "text": text, "key": norm(text)})

    # Paragraph-marked character stream: "CZ:" opens each translated paragraph.
    full = "\n".join(r["text"] for r in rows)
    marked = clean(re.sub(r"\bCZ:\s*", SENT, full))
    stream, owner = [], []  # normalized chars; index into `marked`
    for i, ch in enumerate(marked):
        ch = ch.casefold()
        if ch == SENT:
            stream.append(SENT)
            owner.append(i)
        elif ch.isalnum():
            stream.append(ch)
            owner.append(i)
    plain_idx = [k for k, ch in enumerate(stream) if ch != SENT]
    plain = "".join(stream[k] for k in plain_idx)

    # Merge truth halves of a speech cut at the source page turn.
    seq: list[dict] = []
    for u in units:
        if u.get("split") == "after_page_turn" and seq and seq[-1].get("split") == "before_page_turn":
            seq[-1] = dict(seq[-1], text=seq[-1]["text"] + " " + u["text"], split="page_turn")
            continue
        seq.append(dict(u))

    body = [u for u in seq if u["kind"] not in ("title", "front", "cast")]
    missing, torn = [], []
    cursor = 0
    dual_start = None
    for u in body:
        key = norm(u["text"])
        if not key:
            continue
        if u.get("dual"):
            if dual_start is None:
                dual_start = cursor
            start = dual_start
        else:
            dual_start = None
            start = cursor
        found = plain.find(key, start)
        if u["kind"] == "cue" and found >= 0:
            # A name also occurs in action lines: take the occurrence that
            # introduces this cue's own next unit, else one opening a paragraph.
            nxt = body[body.index(u) + 1] if body.index(u) + 1 < len(body) else None
            cands = [m.start() for m in re.finditer(re.escape(key), plain[start:])]
            cands = [c + start for c in cands]
            pick = next((c for c in cands if c - found < 400 and nxt
                         and plain.startswith(norm(nxt["text"]), c + len(key))), None)
            found = found if pick is None else pick
        if found < 0:
            missing.append(f"{u['kind']}:{u['text'][:70]!r}")
            continue
        end = found + len(key)
        cursor = max(cursor, end)
        u["span"] = (found, end)
        if u["kind"] in ("speech", "action", "direction"):
            a, b = plain_idx[found], plain_idx[end - 1]
            breaks = sum(1 for k in range(a, b) if stream[k] == SENT)
            if breaks:
                torn.append(f"{u['kind']}:{u['text'][:60]!r} -> {breaks + 1} paragraphs"
                            + (" (speech cut at the source page turn)" if u.get("split") else ""))
    if missing:
        problems.append(f"{len(missing)}/{len(body)} script units are not printed whole and in order "
                        f"(interleaved, reordered, torn or lost), e.g. {missing[:5]}")
    if torn:
        problems.append(f"{len(torn)} speeches/actions/directions are torn into several paragraphs, "
                        f"e.g. {torn[:4]}")

    # 4. Cues stay visible as cues.
    run_on = []
    cue_units = [u for u in seq if u["kind"] == "cue"]
    for u in cue_units:
        if "span" not in u:
            continue  # reported as missing above
        found, end = u["span"]
        k = plain_idx[end - 1]
        if k + 1 >= len(stream) or stream[k + 1] == SENT:
            continue  # own paragraph
        trail = re.search(r"[^\w]*$", clean(u["text"])).group(0)
        rest = clean(marked[owner[k] + 1:owner[k] + 1 + len(trail) + 4])
        rest = rest[len(trail):] if rest.startswith(trail) else rest
        if re.match(r"\s*[:.\u2014]", rest):
            continue  # "NAME: speech" / "NAME. speech" is a readable play format
        ctx = marked[owner[plain_idx[found]]:owner[k] + 40].replace(SENT, "CZ: ")
        run_on.append(f"{u['text']!r} in {ctx!r}")
    if run_on:
        problems.append(f"{len(run_on)}/{len(cue_units)} character cues are not on their own line "
                        f"(run into the speech or into another cue), e.g. {run_on[:4]}")

    # 5. Pagination furniture.
    furniture = []
    for r in rows:
        t = clean(re.sub(r"\bCZ:\s*", "", r["text"]))
        for pat, label in ((r"\(\s*MORE\s*\)", "(MORE)"), (r"CONT\W?D\b", "CONT'D"),
                           (r"\bCONTINUED\b", "CONTINUED"), (r"(?:^|\s)\*(?:\s|$)", "revision *"),
                           (r"^\s*\d{1,3}\.\s*$", "source page number"),
                           (r"\bRevision\s*-\s*\d", "revision header")):
            if re.search(pat, t):
                furniture.append(f"{label}: {r['text'][:60]!r} (p{r['page'] + 1})")
    if furniture:
        problems.append(f"{len(furniture)} output lines carry screenplay pagination furniture, "
                        f"e.g. {furniture[:5]}")

    # 6. Title page / contact block / cast list lines on their own line.
    front = [u for u in seq if u["kind"] in ("title", "front", "cast")]
    keys = {r["key"] for r in rows}
    fused = [u["text"] for u in front if norm(u["text"]) and norm(u["text"]) not in keys]
    if fused:
        problems.append(f"{len(fused)}/{len(front)} title-page/contact/cast lines are not printed as "
                        f"their own line (merged or lost), e.g. {fused[:4]}")

    # 7. Translated, no garbage.
    src_words = {w for u in units for w in words(u["text"])}
    out_words = [w for w in words(full) if not w.isdigit()]
    foreign = [w for w in out_words if w not in src_words]
    if out_words and len(foreign) > 0.05 * len(out_words):
        problems.append(f"{len(foreign)}/{len(out_words)} output words are not source words, e.g. {foreign[:10]}")
    latin = re.findall(r"\b[A-Za-z]{2,}\w*", re.sub(r"\bCZ:", "", full))
    untranslated = [w for w in latin if not w.endswith("š")]
    if latin and len(untranslated) > 0.03 * len(latin):
        problems.append(f"{len(untranslated)}/{len(latin)} Latin words printed without translation marks, "
                        f"e.g. {untranslated[:10]}")
    src_pages = report.get("source", {}).get("pages") if isinstance(report.get("source"), dict) else None
    n_src = len(src_pages) if isinstance(src_pages, list) else (src_pages or 6)
    if n_out_pages > 3 * int(n_src) + 3:
        problems.append(f"output has {n_out_pages} pages for a {n_src}-page script (page per cue/heading?)")

if problems:
    for p in problems:
        print("FAIL:", p)
    sys.exit(1)
print("OK")
