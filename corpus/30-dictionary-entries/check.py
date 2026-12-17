"""Oracle for 30-dictionary-entries.

Input (case.json's pdf; var_a/var_b/var_c are siblings, see make_pdf.py): a
digital English glossary of ~300 short entries ("The Coastal Sailor's
Glossary"): title page, a front-matter page (prose, list of abbreviations,
IPA pronunciation key), then entry pages in 2 (var_a, var_b) or 3 (var_c)
columns with no space between entries and a hanging indent, bold headwords,
raised homograph numbers (bank¹, bank²), /IPA/ pronunciations, italic
part-of-speech labels, bold sense numbers, large letter section heads
(A, B, C ...), guide words in the running head that change on every page
("abaft | anchor") and a folio. Ground truth: var_X.json next to the PDF.

A Czech reader must get a usable glossary. Judged with --mock pseudo
(TRANSLATE returns "CZ: " + every Latin word of 2+ letters suffixed "š"):
  1. the run succeeds (an ordinary digital book: nothing to refuse);
  2. every entry is its own paragraph: its headword starts an output line
     (entries run together into one wall of text per column fail this),
     entries in source (alphabetical) order, each entry's text continuous
     (no lines from neighbouring columns interleaved);
  3. every entry is translated (mock "š" marks) and its words are all there;
  4. every IPA pronunciation is printed verbatim (mixed script preserved);
  5. homograph numbers survive (bank¹ / bank 1 -- not dropped, so bank and
     bank are still told apart);
  6. letter section heads A, B, C ... appear in order, each on a line of
     its own, never spliced into entry text;
  7. no entry text, abbreviation or pronunciation-key item is printed as a
     heading (a chapter title starting a new page);
  8. the guide-word running heads ("abaft | anchor") are page furniture and
     must not be printed as body text.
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
truth = json.loads((HERE / Path(pdf_name).with_suffix(".json").name).read_text("utf-8"))
entries = truth["entries"]
problems: list[str] = []
SUPS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")


def clean(s: str) -> str:
    s = unicodedata.normalize("NFC", s)
    return re.sub(r"\bCZ:\s*", "", s).replace("š", "")


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).translate(SUPS).casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    return re.findall(r"[^\W\d_]{2,}", clean(s).translate(SUPS).casefold())


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

out_pdf = report.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("no output PDF")
else:
    import pymupdf

    rows: list[dict] = []  # visual lines of the output, in reading order
    with pymupdf.open(out_pdf) as doc:
        for page_no, page in enumerate(doc):
            raw = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    text = "".join(s["text"] for s in line["spans"])
                    raw.append({"x0": line["bbox"][0], "y": line["bbox"][3], "text": text,
                                "size": max(s["size"] for s in spans)})
            raw.sort(key=lambda r: (round(r["y"]), r["x0"]))
            merged: list[dict] = []
            for r in raw:
                if merged and abs(merged[-1]["y"] - r["y"]) < 2:
                    merged[-1]["text"] += " " + r["text"]
                    merged[-1]["size"] = max(merged[-1]["size"], r["size"])
                else:
                    merged.append(dict(r))
            for r in merged:
                if re.fullmatch(r"\s*\d{1,4}\s*", r["text"]):
                    continue  # folio
                r["page"] = page_no
                r["key"] = norm(r["text"])
                rows.append(r)
    body_size = sorted(r["size"] for r in rows)[len(rows) // 2] if rows else 14
    # Typst may hyphenate a word (soft hyphen) at a line end: rejoin it.
    all_text = re.sub(r"\xad\n", "", "\n".join(r["text"] for r in rows)).replace("\xad", "")
    all_clean = unicodedata.normalize("NFC", clean(all_text))
    all_key = "".join(r["key"] for r in rows)

    # 2. Each entry starts its own output line, in order.
    def start_key(e: dict) -> str:
        return norm(e["text"])[:14]

    cursor, starts, unordered, lost = 0, 0, [], []
    found_at: dict[int, int] = {}
    for n, e in enumerate(entries):
        key = start_key(e)
        hit = next((i for i in range(cursor, len(rows)) if rows[i]["key"].startswith(key)), None)
        if hit is None:
            back = next((i for i in range(0, cursor) if rows[i]["key"].startswith(key)), None)
            if back is not None:
                unordered.append(e["head"] + (str(e["hom"]) if e["hom"] else ""))
                found_at[n] = back
            else:
                lost.append(e["head"] + (str(e["hom"]) if e["hom"] else ""))
            continue
        found_at[n] = hit
        cursor = hit + 1
    run_together = len(lost)
    if run_together > len(entries) * .02:
        problems.append(f"{run_together}/{len(entries)} entries do not start a line of their own "
                        f"(run together with the previous entry into one paragraph, or lost), e.g. {lost[:8]}")
    if unordered:
        problems.append(f"{len(unordered)} entries printed out of alphabetical order, e.g. {unordered[:8]}")

    # 2b. Each entry reads as one unbroken text (columns not interleaved
    # line by line, no lines of other entries spliced into it).
    broken = [e["head"] + (str(e["hom"]) if e["hom"] else "") for e in entries if norm(e["text"]) not in all_key]
    if len(broken) > len(entries) * .02:
        problems.append(f"{len(broken)}/{len(entries)} entries are not printed as one continuous text (lines of "
                        f"other entries or columns interleaved into them), e.g. {broken[:8]}")

    # 3. Complete and translated.
    out_words = set(words(all_text))
    missing_words: list[str] = []
    untranslated = []
    for e in entries:
        miss = [w for w in set(words(e["text"])) if w not in out_words]
        missing_words += miss
    if missing_words:
        problems.append(f"{len(set(missing_words))} distinct source words of the entries are missing from the "
                        f"output, e.g. {sorted(set(missing_words))[:10]}")
    for n, i in found_at.items():
        seg = " ".join(r["text"] for r in rows[i:i + entries[n]["lines"] + 2])
        if "š" not in seg:
            untranslated.append(entries[n]["head"])
    if untranslated:
        problems.append(f"{len(untranslated)} entries printed untranslated, e.g. {untranslated[:6]}")
    unmatched_body = sum(1 for w in out_words if w not in set(words(json.dumps(truth, ensure_ascii=False))))
    if unmatched_body > 40:
        problems.append(f"{unmatched_body} output words do not occur in the source (garbage)")

    # 4. IPA verbatim (a line may break, or hyphenate, between words only).
    ipa_hay = re.sub(r"-\n", "", all_clean).replace("\n", "").replace(" ", "")
    no_ipa = [f"{e['head']} /{e['ipa']}/" for e in entries
              if e["ipa"] and f"/{unicodedata.normalize('NFC', e['ipa'])}/" not in ipa_hay]
    if no_ipa:
        problems.append(f"{len(no_ipa)}/{sum(1 for e in entries if e['ipa'])} IPA pronunciations not printed "
                        f"verbatim, e.g. {no_ipa[:5]}")
    key_missing = [sym for sym, _ in truth["key"] if sym not in all_clean]
    if key_missing:
        problems.append(f"pronunciation-key symbols lost: {key_missing}")

    # 5. Homograph numbers.
    homs = [e for e in entries if e["hom"]]
    lost_hom = [f"{e['head']}{e['hom']}" for e in homs
                if not re.search(r"\b" + re.escape(e["head"]) + r"š?\s?" + f"[{e['hom']}{str(e['hom']).translate(str.maketrans('0123456789', '⁰¹²³⁴⁵⁶⁷⁸⁹'))}]"
                                 + r"(?!\d)", all_text)]
    if lost_hom:
        problems.append(f"{len(lost_hom)}/{len(homs)} homograph numbers dropped or detached from their headword (bank¹/bank² no longer told "
                        f"apart), e.g. {lost_hom[:6]}")

    # 6. Letter heads alone on their line, in order.
    letters = [x["letter"] for x in truth["letters"]]
    alone = [clean(r["text"]).strip() for r in rows if re.fullmatch(r"[A-Z]", clean(r["text"]).strip())]
    got, j = [], 0
    for L in alone:
        if j < len(letters) and L == letters[j]:
            got.append(L)
            j += 1
    if got != letters:
        problems.append(f"letter section heads missing, spliced into entry text or out of order: "
                        f"expected {''.join(letters)}, found on their own lines in order {''.join(got)} "
                        f"(all single-letter lines: {''.join(alone)})")

    # 7. No entry / list text as a heading.
    big = [r for r in rows if r["size"] > body_size * 1.12 and not re.fullmatch(r"[A-Z]", clean(r["text"]).strip())]
    front_ok = {norm(t) for t in truth["front"][:5]} | {norm("How to Use This Glossary"), norm("Abbreviations"),
                                                        norm("Pronunciation Key"), norm("The Coastal Sailor's Glossary"),
                                                        norm(Path(pdf_name).stem.replace("_", " "))}
    bad_heads = [r["text"][:80] for r in big if r["key"] and r["key"] not in front_ok
                 and not any(r["key"] in f or f in r["key"] for f in front_ok if len(r["key"]) >= 6)]
    if bad_heads:
        problems.append(f"{len(bad_heads)} lines of entry/abbreviation/key text printed as headings, "
                        f"e.g. {bad_heads[:5]}")

    # 8. Guide words not printed as text.
    leaked = []
    for g in truth["guides"]:
        a, b = norm(g["first"]), norm(g["last"])
        if a == b:
            continue
        for r in rows:
            k = r["key"]
            if k.endswith(a + b) or k == a + b or (a + b) in k:
                leaked.append(f"{g['first']} | {g['last']}")
                break
    if leaked:
        problems.append(f"{len(leaked)}/{len(truth['guides'])} pages' guide-word running heads printed as body "
                        f"text, e.g. {leaked[:4]}")

if problems:
    for p in problems:
        print("FAIL:", p)
    sys.exit(1)
print("OK")
