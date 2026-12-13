"""Build the offline illustrated test inputs from Gutenberg HTML archive 1342.

The JPEGs are extracted from the supplied archive. No book text, model keys
or downloaded artwork are bundled with BookTr. Requires beautifulsoup4.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from zipfile import ZipFile

import typst
from bs4 import BeautifulSoup
from PIL import Image

from booktr.engine.typeset import escape_typst

# The prepared edition includes chapter art and seven selectable captions.
# These fractions describe the lower edge of the art above the reproduced
# handwritten captions on six plates. The original JPEG is left untouched.
PLATES = {
    "031",
    "034",
    "035_a",
    "038",
    "039_a",
    "041",
    "044",
    "047_a",
    "055",
    "056_a",
    "089_a",
    "104_a",
    "107_a",
    "113_a",
    "118_a",
    "124_a",
    "142_a",
    "168_a",
    "175_a",
    "183_a",
    "197_a",
    "204_a",
    "238_a",
    "244_a",
    "250_a",
    "264_a",
    "282_a",
    "307_a",
    "347_a",
    "363_a",
    "397_a",
    "460_a",
    "501_a",
}
CLIP_AT = {
    "034": 0.919,
    "035_a": 0.815,
    "038": 0.913,
    "039_a": 0.941,
    "041": 0.918,
    "044": 0.918,
}
PREAMBLE = """#set page(paper: "a5", margin: (x: 18mm, y: 18mm))
#set text(size: 11pt, lang: "en", hyphenate: false, ligatures:false)
#set par(justify: false, spacing: 1.03em, leading: 0.54em)
#show heading: it => {pagebreak(weak: true); v(8pt); align(center, it.body); v(6pt)}
#set footnote.entry(gap: 0.4em)
"""


def figure(archive: ZipFile, directory: Path, key: str, caption="", large=False):
    if key not in PLATES:
        raise ValueError("Unexpected illustration")
    src = f"images/i_{key}.jpg"
    path = directory / src
    if not path.exists():
        path.write_bytes(archive.read(src))
    with Image.open(path) as image:
        w, h = image.size
    view = CLIP_AT.get(key, 1)
    width = min(245 if large else 221, (221 if large else 203) * w / (h * view))
    height = width * h / w * view
    content = (
        f"#block(width: {width:.2f}pt, height: {height:.2f}pt, clip:true)["
        f'#place(top+left, image("{src}",width:{width:.2f}pt,height:{width * h / w:.2f}pt))]'
    )
    if caption:
        content += (
            f'\n#v(2pt)\n#text(size:9.5pt,style:"italic")[{escape_typst(caption)}]'
        )
    return (
        "#block(width:100%,above:12pt,below:16pt,breakable:false)[#align(center)["
        + content
        + "]]"
    )


def make(directory, name, body):
    file = directory / (name + ".typ")
    file.write_text("\n\n".join(body) + "\n", encoding="utf-8")
    pdf = directory / (name + ".pdf")
    pdf.write_bytes(typst.compile(str(file)))
    print(pdf)


def short_story(archive, directory):
    # Two adjacent notes, repeated references and a restarted counter.
    proof = [
        PREAMBLE,
        "= The morning coach",
        "At first light Clara heard the wheels on the stones. She had been waiting since six for the coach from Bath#footnote[The morning coach left Bath at half past five in the summer of 1814.]<coach>#footnote[At the time, clocks in the two towns differed by seven minutes.]. Her mother had already sent the groom down to the gate twice.",
        figure(archive, directory, "031", "The coach arrives at the gate", True),
        "“Is that my brother on the step?” she asked. No one answered. A tall man stepped down, took off his hat, and handed her a letter.",
        "The seal was broken. Inside lay a single ticket for the same coach#footnote(<coach>), dated the previous day.",
        "= A place at the table",
        "#counter(footnote).update(0)",
        "By supper the letter had passed through every hand in the house. Her father set it beside the blue bowl#footnote[The bowl was a wedding gift from Clara’s aunt, who lived near York.]<bowl> and pulled up an empty chair.",
        figure(archive, directory, "089_a", "Two places, one letter", True),
        "“Read the last line again,” he said. Clara turned the paper over. On the back her brother had written, “Keep a place for me.”",
        "Just then the dog barked twice in the passage. Her father moved the bowl#footnote(<bowl>) out of the way, rose without a word, and went to the door.",
    ]
    make(directory, "A place at the table", proof)


def clean(element):
    for number in element.select(".pagenum"):
        number.decompose()
    for image in element.select("img"):
        image.replace_with(image.get("alt", ""))
    for br in element.select("br"):
        br.replace_with(" ")
    return " ".join(element.get_text().split())


def novel(archive, directory):
    html = BeautifulSoup(archive.read("pg1342-images.html"), "html.parser")
    anchor = html.find(id="Chapter_I")
    if not anchor:
        raise ValueError(
            "This archive does not contain the expected illustrated edition."
        )
    book = [PREAMBLE]
    chapters = paragraphs = captions = 0
    plates = set()
    start = anchor.parent
    for element in [start, *start.find_next_siblings()]:
        if element.name == "footer" or "fint" in element.get("class", []):
            break
        if element.name == "h2":
            numeral = element.a["id"].split("_")[-1]
            if not re.fullmatch("[IVXLCDM]+", numeral):
                raise ValueError("Unexpected chapter number")
            book.append("= Chapter " + numeral + ".")
            chapters += 1
        if element.name == "p" or "blockquot" in element.get("class", []):
            items = (
                [element]
                if element.name == "p"
                else element.find_all(["p"], recursive=False)
            )
            for item in items:
                text = clean(item)
                if text:
                    text = re.sub(r"^([A-Z]{2,})\b", lambda m: m[1].title(), text)
                    book.append(escape_typst(text))
                    paragraphs += 1
        elif element.img:
            key = element.img["src"].split("i_")[-1].split(".")[0]
            if key not in PLATES:
                continue
            node = element.select_one(".caption")
            caption = clean(node.find("p") or node) if node else ""
            caption = caption.replace("Mr.& Mrs.Bennet", "Mr. & Mrs. Bennet").strip()
            book.append(figure(archive, directory, key, caption))
            captions += bool(caption)
            plates.add(key)
    if (chapters, paragraphs, captions) != (61, 2058, 7) or plates != PLATES:
        raise ValueError("Archive content differs from the benchmark edition.")
    make(directory, "Pride and Prejudice", book)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive", type=Path, help="Local copy of Gutenberg pg1342-h.zip"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="New directory for PDFs and source assets",
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    (args.output_dir / "images").mkdir()
    with ZipFile(args.archive) as archive:
        short_story(archive, args.output_dir)
        novel(archive, args.output_dir)


if __name__ == "__main__":
    main()
