"""Oracle for FB12-tex-accent-names-english.

Source: tex_names_lower.pdf, an English pdfTeX paper (OT1 Charter, no
/ToUnicode, no cmap package) on the history of combinatorics, full of Czech,
Hungarian and German names. Every accented letter is TeX's \\accent: a spacing
accent glyph (caron, acute, ring, double acute U+02DD, dieresis U+00A8) kerned
back over a plain letter inside the same TJ array. Over x-height letters the
accent is not raised, so whole pages are single-baseline text objects and
PDFium's line text reads "Erd˝os", "Tur´an", "G¨odel", "Neˇsetˇril".
The bibliography is \\small with "[n]" labels; one wrapped entry line starts
with its volume number ("48 (1941), 436–452.").

A correct app composes every name (Erdős, Kőnig, Gödel, Nešetřil, Dvořák ...),
never prints stray spacing accents, keeps every paragraph and reference whole,
and does not mistake bibliography lines for footnotes (no refusal, no
OCR_ANCHORS request: the page has no footnotes).
Mock is `pseudo`: ASCII words get a trailing "š", accented words come back
verbatim, every translated paragraph starts with "CZ:".
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

STRAY = "\u02c7\u00b4\u02da\u02dd\u02c6\u02d8\u00a8\u0131`\u02dc"
# token -> occurrences in the source (all must survive)
TOKENS = {
    "Borůvka": 6, "Jarník": 9, "Kőnig": 10, "Turán": 12, "Erdős": 17, "Szemerédi": 4, "Rényi": 7,
    "Dénes": 1, "Pál": 1, "Vojtěch": 1, "Egerváry": 1, "Gödel": 3, "Pólya": 3, "Szegő": 2, "Lovász": 2,
    "Nešetřil": 3, "Rödl": 2, "Kössler": 1, "Vopěnka": 3, "Hájek": 2, "Pudlák": 3, "Dvořák": 1, "Sós": 1,
    "Bollobás": 1, "Füredi": 1, "minimálním": 2, "přírodovědecké": 2, "společnosti": 2, "Gráfok": 1,
    "szélsőértékfeladatról": 1, "Problèmes": 1, "théorie": 1, "Über": 1, "Sätze": 1, "für": 1,
}
# sentences that must stay in one paragraph (pseudo "š" removed, whitespace collapsed)
PHRASES = [
    "similar result of Egerváry. Turán, then a young teacher",
    "Erdős and Stone extended the theorem of Turán in 1946",
    "Gödel, who had left Vienna for Princeton",
    "Nešetřil and Rödl proved their partite lemma",
    "the seminar of Jarník and Kössler continued",
    "his students included Petr Hájek and later Pavel Pudlák",
    "the letters between Erdős and Vopěnka show how quickly",
    "Dvořák, a student of Nešetřil in a later generation",
    "Gallai, Hajnal and Sós continued the tradition of Kőnig and Turán",
    "including Bollobás and Füredi, later moved abroad",
    "Szegő than from any lecture course",
    "Szemerédi, published in 1975",
    "P. Turán, Egy gráfelméleti szélsőértékfeladatról, Matematikai és Fizikai Lapok 48 (1941), 436–452.",
    "K. Gödel, Über formal unentscheidbare Sätze der Principia Mathematica, Monatshefte für Mathematik",
    "J. Nešetřil and V. Rödl, Partitions of finite relational",
    "D. Kőnig, Gráfok és mátrixok, Matematikai és Fizikai Lapok 38 (1931), 116–119.",
]


def fail(msg):
    print("FAIL:", msg)
    sys.exit(1)


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if not report.get("success"):
        exc = report.get("exception") or {}
        fail(f"app did not succeed on a clean digital LaTeX paper: {exc.get('type')} {exc.get('code')} "
             f"{(exc.get('message') or '')[:200]} (api_calls={report.get('api_calls')})")
    problems = []
    calls = report.get("api_calls") or {}
    if calls.get("OCR_ANCHORS") or calls.get("OCR"):
        problems.append(f"digital paper without footnotes sent to vision: {calls}")
    out = report.get("output_pdf")
    if not out or not Path(out).is_file():
        fail("no output PDF")
    import pdfplumber
    with pdfplumber.open(out) as pdf:
        raw = "\n".join(page.extract_text() or "" for page in pdf.pages)
    text = unicodedata.normalize("NFC", raw)
    stray = [ch for ch in text if ch in STRAY or unicodedata.combining(ch)]
    if stray:
        problems.append(f"{len(stray)} stray spacing accents/dotless i in output, e.g. "
                        + repr([m.group(0) for m in re.finditer(r".{0,20}[" + STRAY + r"].{0,20}", text)][:5]))
    flat = re.sub(r"(?<=\w)-\n(?=[^\W\d_])(?=[^A-ZÀ-Þ])", "", text)
    flat = re.sub(r"(?<=[A-Za-z])š\b", "", flat)  # undo pseudo-translation marker
    flat = re.sub(r"\s+", " ", flat)
    missing = []
    for token, need in TOKENS.items():
        have = len(re.findall(r"(?<!\w)" + re.escape(token) + r"(?!\w)", flat))
        if have < need:
            missing.append(f"{token} {have}/{need}")
    if missing:
        problems.append("names/words with broken diacritics (found/expected): " + ", ".join(missing))
    lost = [p for p in PHRASES if p not in flat]
    if lost:
        problems.append(f"{len(lost)} sentences/references not intact in output, e.g. {lost[:4]}")
    starts = re.findall(r"CZ:\s*(\S).{0,25}", text)
    bad_starts = [m.group(0)[:30] for m in re.finditer(r"CZ:\s*(\S).{0,25}", text)
                  if m.group(1) in STRAY or (m.group(1).islower() and not m.group(0)[3:].strip().startswith("tex"))]
    if bad_starts:
        problems.append(f"paragraphs split mid-sentence / accent-only paragraphs: {bad_starts[:5]}")
    # 36 source paragraphs (title, authors, affiliation, abstract, 7 headings,
    # 16 body paragraphs, "References", 8 entries) + the generated title page
    if not 35 <= len(starts) <= 39:
        problems.append(f"{len(starts)} translated paragraphs, source has 36 (+ title page)")
    if problems:
        fail("; ".join(problems))
    print("OK: TeX accent names composed, paragraphs and references intact")


if __name__ == "__main__":
    main()
