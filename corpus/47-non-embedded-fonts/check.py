"""Oracle for 47-non-embedded-fonts.

Input: tidal-mills-nowidths.pdf, a 4-page A4 local-history society paper
("Tidal Mills of the Severn Estuary") printed to PDF WITHOUT embedding fonts:
  * body/italic/headings in non-embedded TrueType "Times New Roman",
    "Times New Roman,Italic" (BaseFont with spaces) and "Arial,Bold";
    figure caption and pull quote in a non-embedded TrueType font whose
    BaseFont is the UTF-8 name of Yu Mincho (/#E6#B8#B8#E6#98#8E#E6#9C#9D);
  * none of these TrueType fonts has /Widths (viewers, PDFium included, take
    the advances from the substituted system font and show a normal page);
  * Greek letters (alpha, mu), the approx sign and list bullets in the
    standard-14 Symbol font, check marks in standard-14 ZapfDingbats,
    running header/folio in standard-14 Helvetica (WinAnsi).
PDFium's own text is perfect ("P = α µ g Q h", "✔ photograph ...").

Correct behaviour (run with --mock pseudo, which prefixes "CZ: " and appends
"š" to every Latin word): success, and the Czech PDF carries every source
paragraph word for word (no dropped letters/words), the Greek letters and
the approx sign survive, the check marks are not turned into the digit "4",
the two-line pull quote stays one paragraph, the title page is kept and the
single figure appears exactly once.
"""
import json
import re
import sys
from pathlib import Path

PARAS = [
    "Tidal Mills of the Severn Estuary",
    "M. J. Pritchard",
    "Abstract",
    "Tidal mills once ground corn along both banks of the Severn estuary. This paper gathers the surviving leases, estate maps and a single photograph to describe four of them, and argues that their decline after 1850 owed more to the railway than to the silting of their ponds.",
    "1. Introduction",
    "Few visitors to the estuary today notice the low banks of stone that once enclosed the mill ponds at Lydney, Purton and Awre. At high water the ponds filled through a flap gate; as the tide fell the miller released the stored water through his wheel, working for perhaps four hours in every twelve. The arrangement was ancient, cheap to build and entirely dependent on the moon.",
    "The documentary record is thin. Estate surveys mention the mills only as rent-paying tenements, and the parish registers name a miller now and then without saying which mill he worked. What follows is therefore a reconstruction, assembled from leases held at Gloucester, two printed county histories and the recollections of families who lived beside the ponds within living memory.",
    "2. The mill at Lydney",
    "The mill at Lydney stood at the mouth of the Pill, where a stone dam closed a natural creek. A lease of 1712 describes it as a water corn mill driven by the flowing of the sea, with a pond of roughly three acres. Measured from the estate map, the usable head was small: a fall of ≈ 1.8 metres at the start of each ebb, declining to almost nothing as the pond emptied.",
    "Using the simple relation P = α μ g Q h, with an overall efficiency α of about 0.6 for an undershot wheel of this kind, the mill could have delivered between three and five horsepower for the first hour of each working tide. That is enough for a single pair of stones, which agrees with the inventory of 1748.",
    "The surviving accounts list three regular kinds of work done at the mill:",
    "grinding barley and oats for the farms of the manor, paid in multure;",
    "grinding wheat for the bakers of Lydney town, paid in coin;",
    "occasional fulling of cloth, recorded only in the years before 1760.",
    "3. Decline after 1850",
    "By the middle of the nineteenth century the mill was let to the same family for three generations. The census of 1851 records the miller, his wife, two sons and a servant; the census of 1871 lists the building as uninhabited. Between those dates the South Wales Railway opened along the shore, and with it came cheap flour milled by steam in Bristol and Gloucester.",
    "Figure 1. The Lydney tidal mill about 1890, from a glass negative in a private collection.",
    "Silting has often been blamed for the end of the tidal mills, and the pond at Purton certainly filled with mud once its gate was neglected. Yet the leases show that the ponds were dredged regularly while the mills paid their way. Silting followed abandonment; it did not cause it.",
    "“The old mill pond was full of eels, and we children were told never to go near the gate when the tide was making.” — Mrs. E. Harper, recorded at Purton in 1978.",
    "4. Conclusions",
    "Four conclusions may be drawn. First, the tidal mills of the estuary were small, each with a single pair of stones. Second, they were profitable for as long as local grain was ground locally. Third, the railway removed that condition within twenty years. Fourth, the physical remains are now so slight that they deserve recording before the next sea defence scheme removes them altogether.",
    "Checklist for field recording, as used by the society’s volunteers:",
    "photograph the dam and the gate opening from both sides;",
    "measure the pond area from the current Ordnance Survey map;",
    "note any surviving stones, iron work or timber in the wheel pit."
]

rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
exc = rep.get("exception") or {}
fail = []

if not rep.get("success"):
    print(f"FAIL: app did not succeed on an ordinary digital paper with non-embedded fonts: "
          f"{exc.get('type')} code={exc.get('code')} detail={str(exc.get('detail'))[:300]!r}")
    sys.exit(1)
out = rep.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but no output PDF")
    sys.exit(1)

import pymupdf  # noqa: E402

doc = pymupdf.open(out)
raw = "\n".join(p.get_text() for p in doc)
doc.close()


def tokens(text):
    text = text.replace("\u00ad", "").replace("š", "").replace("CZ:", " ")
    text = re.sub(r"-\s*\n\s*", "", text).replace("-", "")
    text = text.replace("µ", "μ")
    return re.findall(r"\w+", text.lower())


out_tokens = tokens(raw)
out_joined = " " + " ".join(out_tokens) + " "
missing = []
for para in PARAS:
    want = " " + " ".join(tokens(para)) + " "
    if want not in out_joined:
        missing.append(para)
if missing:
    examples = "; ".join(repr(p[:70]) for p in missing[:4])
    fail.append(f"{len(missing)}/{len(PARAS)} source paragraphs are not reproduced word for word "
                f"(letters/words dropped or text altered), e.g. {examples}")
    # Concrete evidence of glyph loss: words that do not exist in the source.
    src_vocab = {t for p in PARAS for t in tokens(p)}
    # The book title line comes from the file name ("Kniha – <stem> (česky)").
    names = set(tokens(Path(str(rep.get("pdf") or "")).stem.replace("_", " ")))
    names |= set(tokens(str((rep.get("job_status") or {}).get("title") or "").replace("_", " ")))
    alien = sorted({t for t in out_tokens if t.isalpha() and t not in src_vocab
                    and t not in names | {"kniha", "česky", "a", "m"}})
    if alien:
        fail.append(f"{len(alien)} output words do not occur in the source, e.g. {alien[:12]}")

text = raw.replace("µ", "μ")
if text.count("α") < 2 or "μ" not in text or "≈" not in text:
    fail.append(f"Symbol-font characters lost: output has α x{text.count('α')}, μ x{text.count('μ')}, "
                f"≈ x{text.count('≈')} (source: α x2, μ x1, ≈ x1)"
                + ("; found 'P = a m g Q h'" if re.search(r"P = a\s+m\s+g", text.replace("š", "")) else ""))
plain = re.sub(r"š", "", text)
if re.search(r"(^|\s)4\s+(photograph|measure|note)\b", plain):
    fail.append("ZapfDingbats check marks became the digit '4' ('volunteers: 4 photograph the dam ...')")

quote = re.search(r"The old mill pond(.*?)Purton in 1978", plain, re.S)
if quote and "CZ:" in quote.group(1):
    fail.append("the two-line pull quote was split into two separately translated paragraphs")

images = sum(int(p.get("images") or 0) for p in (rep.get("output") or {}).get("pages", []))
if images != 1:
    fail.append(f"expected the single figure exactly once in the output, found {images} images")
if (rep.get("book") or {}).get("cover"):
    fail.append("text title page was treated as a decorative cover")

if fail:
    for f in fail:
        print("FAIL:", f)
    sys.exit(1)
print("OK")
