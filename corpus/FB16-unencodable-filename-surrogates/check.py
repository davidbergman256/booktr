"""Oracle for FB16-unencodable-filename-surrogates (run with --mock pseudo).

Input: an ordinary 3-page digital English booklet (title leaf "The Sunflower Garden" /
"Helen Marsh" + two chapters). Only the FILE NAME is unusual: an emoji was cut in half
by a byte-limited zip tool / downloader, so the name is not valid Unicode. On Windows the
stem holds a lone UTF-16 surrogate ("Pro mamku \\ud83c - Copy (2)"); on the Linux harness
the same accident is an undecodable UTF-8 tail that Python exposes as surrogate escapes
("Pro mamku \\udcf0\\udc9f\\udc8c - Copy (2)"). Variants: primary b (the name becomes the
book title), a ("The Sunflower Garden \\udcf0\\udc9f\\udc8c", name contains printed title),
c ("Zahradn\\udced kniha - The Sunflower Garden", cp1250 byte from a non-UTF-8 zip).

A file name must never cost the user her book, so the only acceptable outcome is:
  * the harness could write report.json (needs surrogate-safe JSON in harness/run_pdf.py);
  * success, status done, an output PDF that exists;
  * every heading/body paragraph translated (pseudo mock: "CZ: " + "š" after Latin words);
  * no lone surrogates, U+FFFD or "ðŸ"-style mojibake in anything user-visible: the output
    file name, the PDF /Title, the job title shown by the GUI, and the PDF text;
  * the title page shows a sensible title (the printed "The Sunflower Garden" or the
    cleaned name "Pro mamku"/"Zahradní kniha"), without the "Copy (2)" tail.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

BODY = [
    "Chapter One",
    "The garden behind the old mill had been empty for eleven years when Clara first pushed open its rusted gate.",
    "She found a wooden box of seeds under the potting bench, each packet labelled in her grandmother's careful hand.",
    "By the end of April the first green shoots had pushed through the dark soil along the southern wall.",
    "Chapter Two",
    "In July the sunflowers stood taller than the fence, and their heavy faces turned slowly to follow the sun.",
    "Neighbours who had never spoken to Clara began to stop at the gate and ask what she had planted.",
    "When the autumn rain came she saved the largest heads to dry in the attic for next spring.",
    "Helen Marsh",
]
BAD = re.compile(r"[\ud800-\udfff\ufffd]|Ã.|ð\S|Å.|Ä.")
TITLES = re.compile(r"Sunflower|Pro mamku|Zahrad", re.I)


def pseudo(text):
    return re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", text)


def norm(text):
    text = unicodedata.normalize("NFC", text).replace("\u00ad\n", "").replace("\u00ad", "")
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", text)


def bad(text):
    m = BAD.search(text or "")
    return ascii(m.group(0)) if m else None


def main():
    try:
        report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: report.json unreadable ({type(exc).__name__}: {exc}); harness/run_pdf.py must write "
              "surrogate-safe JSON (the source path holds lone surrogates)")
        return 1
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: no Czech book for a normal PDF whose file name is not valid Unicode: "
              f"{exc.get('type')} code={exc.get('code')} {ascii(exc.get('message', ''))[:300]}")
        return 1
    problems = []
    status = report.get("job_status") or {}
    if status.get("status") != "done":
        problems.append(f"job status not done: {ascii(status)[:200]}")
    if (b := bad(str(status.get("title", "")))):
        problems.append(f"job title shown in the app holds {b}: {ascii(status.get('title'))}")
    out = Path(report["output_pdf"])
    if not out.is_file():
        print(f"FAIL: reported output missing: {ascii(str(out))}")
        return 1
    if (b := bad(out.name)):
        problems.append(f"output file name holds {b}: {ascii(out.name)}")
    if re.search(r"copy\s*\(\d+\)", out.name, re.I):
        problems.append(f"output file name keeps the 'Copy (2)' tail: {ascii(out.name)}")

    import pymupdf
    doc = pymupdf.open(stream=out.read_bytes(), filetype="pdf")
    pages = [norm(page.get_text()) for page in doc]
    whole = " ".join(pages)
    for source in BODY:
        want = norm(pseudo(source))
        if want not in whole:
            problems.append(f"source text not translated/present: {source!r}")
    if (b := bad(whole)):
        problems.append(f"output PDF text holds {b}")
    meta = doc.metadata.get("title") or ""
    if (b := bad(meta)):
        problems.append(f"PDF /Title holds {b}: {ascii(meta)}")
    if pages:
        first = pages[0]
        if not TITLES.search(re.sub(r"(?<=[A-Za-z])š", "", first)):  # pseudo mock marks names too
            problems.append(f"title page shows no sensible title: {ascii(first[:200])}")
        if re.search(r"copy\s*\(\d+\)|\.pdf\b", first, re.I):
            problems.append(f"title page prints file-name junk: {ascii(first[:200])}")
    else:
        problems.append("output PDF has no pages")
    if problems:
        for p in problems:
            print("FAIL:", p)
        return 1
    print(f"OK: {len(doc)} pages, title page {ascii(pages[0][:80])}, output {ascii(out.name)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
