"""Oracle for O08-pikepdf-resources: VA Form 21-0966, a static (hybrid) XFA form whose PDF pages
carry the complete printed form with a real text layer, as every non-Adobe viewer shows it.

A correct Windows app must translate it like any other born-digital document:
  * success (the pages ARE the document; telling the reader it is an Adobe-only electronic
    form whose pages are a placeholder is false, and so is any other refusal),
  * >= 85% of the distinct source words (3+ letters) appear translated (pseudo mock: word + "š"),
    and >= 85% of the words of each source page, so neither page is lost,
  * the form title on page 1 survives (first page kept),
  * the VA logo banner (the only picture) appears at most once,
  * every output page after the title page carries translated text.
Running headers/footers/form numbers are not demanded individually (threshold only).
"""
import json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASE = json.loads((HERE / "case.json").read_text("utf-8"))


def words(text):
    return {w.casefold() for w in re.findall(r"\b[A-Za-z]{3,}\b", text)}


def main():
    rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    if not rep.get("success"):
        exc = rep.get("exception") or {}
        print(f"FAIL: readable static XFA form refused: {exc.get('type')}/{exc.get('code')}: "
              f"{(exc.get('detail') or exc.get('message') or '')[:300]}")
        if exc.get("code") == "xfa_form":
            print("  the PDF pages hold the full printed form (7400+ chars of text); they are not a "
                  "'Please wait' placeholder. The XFA template's base64 logo image inflates the "
                  "template word set in ingest._xfa_shell.")
        return 1
    import pymupdf
    src = pymupdf.open(HERE / CASE["pdf"])
    out = pymupdf.open(rep["output_pdf"])
    pages = [p.get_text() for p in out]
    text = "\n".join(pages).replace("\xad\n", "").replace("\xad", "")
    got = {w[:-1].casefold() for w in re.findall(r"\b[A-Za-z]{2,}š", text)}
    fails = []
    all_src = set()
    for i, page in enumerate(src):
        sw = words(page.get_text())
        all_src |= sw
        cov = len(sw & got) / max(1, len(sw))
        if cov < .85:
            fails.append(f"source page {i + 1}: only {cov:.0%} of its {len(sw)} distinct words translated; "
                         f"missing e.g. {sorted(sw - got)[:15]}")
    cov = len(all_src & got) / max(1, len(all_src))
    if cov < .85:
        fails.append(f"only {cov:.0%} of {len(all_src)} distinct source words translated")
    if "INTENTš TOš FILEš" not in text.replace("\n", " "):
        fails.append("form title 'INTENT TO FILE A CLAIM' missing from the output (first page lost)")
    big = [(i, im[2], im[3]) for i, p in enumerate(out) for im in p.get_images(full=True)
           if im[2] >= 1000 and im[3] >= 150]
    if len(big) > 1:
        fails.append(f"VA logo banner reproduced {len(big)} times: {big}")
    for i, t in enumerate(pages):
        if i > 0 and "CZ:" not in t:
            fails.append(f"output page {i} has no translated text: {t[:120]!r}")
    if fails:
        for f in fails:
            print("FAIL:", f)
        return 1
    print(f"OK: {cov:.0%} of {len(all_src)} source words translated across {len(out)} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
