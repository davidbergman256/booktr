"""Generate the 31-monster-paragraph variants (deterministic, synthetic).

A chapter from a "Word Save-as-PDF" novel manuscript: page 1 has a chapter
heading, then ONE ~15,000-word paragraph runs unbroken over ~30 A4 pages
(Liberation Serif 11 pt, justified, folio at the bottom).  The paragraph
embeds long URLs, SHA-256/SHA-512 hex digests, a Windows path, an e-mail
address and one 5,000-character "word" that Word wrapped character by
character across many lines (no spaces, no hyphens).

  var_a: ordinary sentences + a 5,000-char lowercase hex "word" (reel fingerprint)
  var_b: stream of consciousness with NO punctuation at all + the same hex word
  var_c: ordinary sentences + a 5,000-char letters-only DNA "word" (ACGT...)

Writes var_X.pdf and var_X.json (ground truth: paragraph text, long tokens).
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).resolve().parent
FONTS = Path("/usr/share/fonts/truetype/liberation")
pdfmetrics.registerFont(TTFont("LibSerif", str(FONTS / "LiberationSerif-Regular.ttf")))
pdfmetrics.registerFont(TTFont("LibSerifBold", str(FONTS / "LiberationSerif-Bold.ttf")))

TARGET_WORDS = 15000
MONSTER_LEN = 5000

SUBJECTS = ["the archivist", "she", "the night porter", "old Mr Halloran", "the reading-room clock",
            "the catalogue", "the server in the basement", "her sister in Leeds", "the harbour fog",
            "the third ledger", "the migration script", "the brass lamp", "the microfilm reader",
            "the trustees", "the rain on the skylight", "nobody", "the index cards"]
VERBS = ["remembered", "copied", "ignored", "whispered about", "counted", "checked again",
         "compared", "misplaced", "found", "wrote down", "doubted", "carried upstairs",
         "read aloud", "folded", "searched for", "listened to", "forgave", "argued with"]
OBJECTS = ["the shipping manifests of 1887", "a damp box of letters", "the corrupted backup",
           "every broken link in the old site", "the customs register", "the photograph of the pier",
           "a list of drowned sailors", "the minutes of the harbour board", "her mother's recipe",
           "the checksum file", "the night timetable", "a postcard from Bergen", "the cold tea",
           "the donation receipts", "a map with no legend", "the visitor book", "the last reel of film"]
TAILS = ["because nothing else would keep her awake", "while the radiators knocked like distant hammers",
         "as if the building itself were listening", "and the hour slipped past without a sound",
         "though nobody would ever ask her about it", "until the numbers blurred into a kind of tide",
         "and she thought of the sea at Whitby in winter", "for the third time that night",
         "without once looking at the window", "even though the trustees had said it did not matter",
         "and the fog pressed its grey face to the glass", "the way her father had taught her to do it"]
LINKERS = ["and then", "and after that", "and somewhere in between", "and meanwhile", "and still",
           "and of course", "and yet", "and later", "and before that"]


def url(rng: random.Random, n: int) -> str:
    stamp = f"20{rng.randint(10, 23)}{rng.randint(1, 12):02d}{rng.randint(1, 28):02d}{rng.randint(0, 235959):06d}"
    path = "/".join(rng.choice(["collections", "maritime", "manuscripts", "ledger_vol_IV", "harbour-board",
                                "customs", "minutes", "1887", "scans", "page_0137", "letters",
                                "photographs", "pier-and-lighthouse", "catalogue", "items"])
                    for _ in range(rng.randint(4, 7)))
    query = "&".join(f"{k}={hashlib.md5(f'{n}{k}'.encode()).hexdigest()[:rng.randint(6, 20)]}"
                     for k in ("session", "highlight", "ref", "utm_source", "token")[:rng.randint(2, 5)])
    return (f"https://web.archive.org/web/{stamp}/http://www.harbour-library-catalogue.example.org/"
            f"{path}/record.aspx?{query}")


def digest(n: int, kind: str) -> str:
    return (hashlib.sha512 if kind == "512" else hashlib.sha256)(f"reel-{n}".encode()).hexdigest()


def monster(kind: str) -> str:
    out = ""
    n = 0
    while len(out) < MONSTER_LEN:
        if kind == "dna":
            h = hashlib.sha256(f"dna-{n}".encode()).digest()
            out += "".join("ACGT"[b & 3] + "ACGT"[(b >> 2) & 3] + "ACGT"[(b >> 4) & 3] + "ACGT"[b >> 6] for b in h)
        else:
            out += hashlib.sha512(f"fingerprint-{n}".encode()).hexdigest()
        n += 1
    return out[:MONSTER_LEN]


def build(variant: str) -> dict:
    rng = random.Random(f"31-monster-{variant}")
    punct = variant != "b"
    kind = "dna" if variant == "c" else "hex"
    big = monster(kind)
    tokens: list[str] = []
    pieces: list[str] = []
    words = 0
    n = 0
    monster_at = TARGET_WORDS * 0.45
    placed = False
    while words < TARGET_WORDS:
        n += 1
        clause = f"{rng.choice(SUBJECTS)} {rng.choice(VERBS)} {rng.choice(OBJECTS)} {rng.choice(TAILS)}"
        r = rng.random()
        extra = ""
        if r < 0.08:
            tok = url(rng, n)
            extra = f" and the address was {tok}"
        elif r < 0.13:
            tok = digest(n, rng.choice(["256", "512"]))
            extra = f" and the checksum read {tok}"
        elif r < 0.15:
            tok = rf"C:\Users\archive\AppData\Roaming\HarbourCatalogue\exports\{n:05d}_manifest_{digest(n, '256')[:16]}.xml"
            extra = f" and the file sat in {tok}"
        elif r < 0.16:
            tok = f"m.halloran.trustees.harbourlibrary.{n}@example.org"
            extra = f" and she wrote to {tok}"
        else:
            tok = ""
        if tok:
            tokens.append(tok)
        if not placed and words > monster_at:
            extra += f" and the whole fingerprint of the last reel was {big}"
            placed = True
        sentence = clause + extra
        if punct:
            sentence = sentence[0].upper() + sentence[1:] + rng.choice([".", ".", ".", ";", ",", "?", " -"])
        else:
            sentence = rng.choice(LINKERS) + " " + sentence
        pieces.append(sentence)
        words += len(sentence.split())
    text = " ".join(pieces)
    if punct:
        text = text.rstrip(";,? -") + "."
    else:
        text = text.split(" ", 2)[2]  # drop the first linker
    for tok in tokens:
        assert tok in text
    return {"variant": variant, "heading": "Eleven: The Night Shift", "paragraph": text,
            "words": len(text.split()), "monster": big, "tokens": tokens}


def escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("LibSerif", 10)
    canvas.drawCentredString(A4[0] / 2, 15 * mm, str(doc.page))
    canvas.restoreState()


def render(truth: dict, path: Path) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=25.4 * mm, rightMargin=25.4 * mm,
                            topMargin=25.4 * mm, bottomMargin=25.4 * mm,
                            title="The Long Night of the Harbour Library - Chapter 11",
                            author="M. Halloran", creator="Microsoft® Word for Microsoft 365",
                            producer="Microsoft® Word for Microsoft 365")
    head = ParagraphStyle("h", fontName="LibSerifBold", fontSize=16, leading=20, spaceAfter=14)
    body = ParagraphStyle("b", fontName="LibSerif", fontSize=11, leading=13.4, alignment=TA_JUSTIFY,
                          firstLineIndent=12.7 * mm, splitLongWords=1)
    doc.build([Paragraph(escape(truth["heading"]), head), Spacer(1, 4),
               Paragraph(escape(truth["paragraph"]), body)],
              onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    for v in sys.argv[1:] or ["a", "b", "c"]:
        t = build(v)
        (HERE / f"var_{v}.json").write_text(json.dumps(t, ensure_ascii=False, indent=1), "utf-8")
        render(t, HERE / f"var_{v}.pdf")
        print(v, t["words"], "words", len(t["tokens"]), "tokens")
