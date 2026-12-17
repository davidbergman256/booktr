"""Generate FB05-folio-high-bottom-margin PDFs (run with the tools venv).

A short English essay booklet ("Notes from a Lighthouse Keeper") on US Letter
(612 x 792 pt) with generous margins, the way LaTeX's default article/book
classes or a Word document with 1.25" margins and a 0.75" footer place the
page number: a bare arabic folio centred about 50 pt above the bottom edge,
i.e. its glyph box ends near y = 742/792 (0.937 H), inside the 0.95 H band
BookTr treats as "outer margin".

  var_a  LaTeX-like: Latin Modern-ish serif (Liberation Serif 11 pt, 13.6 pt
         leading), justified, 15 pt first-line indents, folio 11 pt centred
         at baseline 740 on every page but the first (\\pagestyle{plain}
         with titlepage-less article: page 1 has folio too).
  var_b  Word-like: Liberation Sans 11 pt body, 1.15 line spacing, 8 pt
         space after paragraphs, no indents; footer folio 12 pt ("Footer"
         style default 12 pt), centred at baseline 738, drawn FIRST in the
         content stream (Word paints header/footer before the body).
  var_c  like var_a but text block runs deep (bottom margin 0.9"), so the
         gap between the last body baseline and the folio is ~1.4 leading.

Each variant gets a truth JSON: units (title, headings, paragraphs in order)
and folios (list of page-number strings printed).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
SANS = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
SANS_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
W, H = 612, 792

TITLE = "Notes from a Lighthouse Keeper"
CHAPTERS = [
    ("The First Winter", [
        "When I arrived at the station in November the sea was already grey and heavy, and the supply boat "
        "left me on the rocks with two crates of tinned food, a box of candles and a letter from the harbour "
        "master. The letter explained my duties in four short lines, and I read it again and again that first "
        "night while the wind pushed at the shutters like a patient animal that wanted to come inside.",
        "The lamp itself was older than the house. It turned on a bath of mercury, and every evening I climbed "
        "the hundred and twelve steps to wind the clockwork that kept it moving. If the weights ran down the "
        "beam would stop, and a stopped beam can look like a different lighthouse altogether to a captain who "
        "is tired and far from home.",
        "I learned to sleep in pieces, two hours at a time, waking before the alarm because the rhythm of the "
        "light had become the rhythm of my own breathing. By December I could tell the hour by the colour of "
        "the window and the weather by the sound of the gulls on the roof.",
        "There were days when no ship passed at all, and on those days I polished the brass until my hands "
        "ached, because a keeper who stops working on quiet days will not be ready on the stormy ones. The old "
        "keeper had written that sentence on the inside of the log book, and I believed him.",
        "In January the ice came. It grew on the railings of the gallery in thick white fingers, and every "
        "morning I chipped it away with a wooden mallet so that the weight would not bend the iron. The old "
        "keeper's log said that the gallery had been rebuilt twice because a keeper had been too lazy to do this.",
        "The radio from the mainland spoke to me twice a day. A calm voice read the weather and the names of "
        "ships expected in the channel, and I wrote each name in the log beside the hour, so that I would know "
        "whom to look for when the evening came and the beam began to turn.",
        "Some nights the fog was so thick that the beam seemed to stop a few yards from the glass, as if it had "
        "struck a wall. Then I started the foghorn, which groaned every thirty seconds until dawn, and I sat "
        "beside the engine with a blanket on my knees and counted the groans to stay awake.",
        "Near Christmas a fishing boat lost its rudder below the cliffs. I watched it drift for an hour with "
        "the signal lamp in my hand, flashing the only message I knew by heart, until a larger boat came out "
        "of the rain and took it in tow. Nobody ever told me whether my signal had helped.",
    ]),
    ("Visitors", [
        "In spring the island was full of birds and, for a few weeks, of people. Students came to count the "
        "puffins, a painter came to paint the cliffs, and once a family arrived by mistake because their map "
        "had shown a café where there had never been anything but wet stone and wind.",
        "I made tea for all of them. The students stayed for nine days and left me a radio that worked only "
        "when the weather was fine, which meant that it worked only when I did not need it. The painter stayed "
        "for one afternoon and left me a small picture of the lamp room at sunset.",
        "One summer a man came to repair the foghorn. He was an engineer from the city and he talked without "
        "stopping for four days, about engines, about his daughters, about a football team that always lost. "
        "When he left, the island seemed twice as large and the silence twice as loud.",
        "Later that year a yacht anchored in the bay for a whole week. The owners never came ashore, but each "
        "evening they flashed a torch at the tower, three short flashes, and each evening I answered them with "
        "three flashes of my own. On the last evening they flashed four times, and then they were gone.",
        "I kept a list of every visitor in the back of the log book, with the date and a few words about the "
        "weather. Looking at it now, I see that most of them came on fine days, which is natural enough, and "
        "that hardly anyone ever came twice.",
        "The family sat in my kitchen for three hours waiting for the tide. The youngest child asked me why "
        "the light turned instead of simply shining, and I explained that a turning light tells a sailor which "
        "lighthouse he is looking at, because each one has its own pattern of flashes and darkness.",
        "She thought about this for a long time and then said that people should have patterns too, so that "
        "you could recognise them from far away in the dark. I have thought about that answer for many years, "
        "and I still do not have a better one.",
        "When the visitors left the island became very quiet again. I found that I missed the noise more than "
        "I had expected, and for a week I talked to the gulls and the kettle and the clockwork as if they were "
        "old friends who had come to stay for the summer.",
    ]),
    ("The Last Night", [
        "The letter that ended my service came in a plain brown envelope. The light was to be automated, "
        "and a small electric lamp with a battery would do the work that I had done for eleven years. The "
        "letter thanked me for my loyalty and asked me to leave the keys under the stone by the door.",
        "On the last night I wound the clockwork for the final time and sat in the lamp room until morning. "
        "The beam went round and round above my head, and the sea below was calm for once, as if it had "
        "decided to be kind to me on my way out.",
        "The new keeper, if you can call a battery a keeper, was installed by two young men in orange jackets. "
        "They worked quickly and politely, and they asked me where the electrical cupboard was, as if the "
        "station had ever had anything so modern as an electrical cupboard.",
        "When they had finished they showed me how the new lamp worked. It did not turn; instead it flashed "
        "on and off by itself, in exactly the same pattern as the old beam, so that no captain would ever "
        "notice that anything had changed at all.",
        "I took nothing with me except the painter's picture and the old log book, which nobody else would "
        "ever read. The supply boat came at nine o'clock, and I did not look back until we were far enough "
        "away that the tower was only a white line against the sky.",
        "People sometimes ask me whether I was lonely out there. I tell them that a lighthouse is never "
        "lonely, because its whole purpose is to be seen by strangers, and a keeper who understands this is "
        "never really alone, even on the longest winter night.",
    ]),
]

CFG = {
    # LaTeX article-like control: folio well clear of a 704 pt text block.
    "a": dict(font=SERIF, bold=SERIF_B, size=11, lead=13.6, left=150, right=462, top=110, bottom=704,
              indent=15, gap=0, justify=True, folio_size=11, folio_base=740, folio_first=False, head=17,
              newpage=True),
    # Word, 11 pt body at 1.15 line spacing (Word 2007-2010 "Normal"), 1" bottom
    # margin so the text runs down to y=720, footer 0.65" from the edge: the
    # folio baseline sits 1.4 lines below the last body baseline.
    "b": dict(font=SERIF, bold=SERIF_B, size=11, lead=15.4, left=108, right=504, top=90, bottom=728,
              indent=0, gap=6, justify=False, folio_size=11, folio_base=741, folio_first=True, head=16,
              newpage=False),
    # Word, body paragraphs formatted 10 pt but the footer's PAGE field left
    # in the 12.5 pt "Footer" style of the template; folio drawn first.
    "c": dict(font=SERIF, bold=SERIF_B, size=10, lead=13.2, left=126, right=486, top=90, bottom=708,
              indent=0, gap=6, justify=False, folio_size=12.5, folio_base=741, folio_first=True, head=16,
              newpage=False),
}


def build(var: str) -> None:
    cfg = CFG[var]
    font, bold = pymupdf.Font(fontfile=cfg["font"]), pymupdf.Font(fontfile=cfg["bold"])
    doc = pymupdf.open()
    pages: list[list] = []  # per page: list of (x, y, text, fontkey, size)
    state = {"y": None}

    def new_page():
        pages.append([])
        state["y"] = cfg["top"]

    def put(x, y, text, key, size):
        pages[-1].append((x, y, text, key, size))

    def width(text, key, size):
        return (bold if key == "B" else font).text_length(text, fontsize=size)

    new_page()
    # title
    state["y"] += 20
    tw = width(TITLE, "B", 20)
    put((W - tw) / 2, state["y"], TITLE, "B", 20)
    state["y"] += 44
    measure = cfg["right"] - cfg["left"]
    size, lead = cfg["size"], cfg["lead"]
    for heading, paras in CHAPTERS:
        if state["y"] > cfg["bottom"] - 5 * lead or (cfg["newpage"] and pages[-1] and state["y"] > cfg["top"] + 100):
            new_page()
        state["y"] += 10
        put(cfg["left"], state["y"], heading, "B", cfg["head"])
        state["y"] += cfg["head"] * 1.6
        for text in paras:
            words = text.split()
            lines, cur = [], []
            first = True
            for w in words:
                avail = measure - (cfg["indent"] if first else 0)
                if cur and width(" ".join(cur + [w]), "R", size) > avail:
                    lines.append((cur, first))
                    cur, first = [w], False
                else:
                    cur.append(w)
            lines.append((cur, first))
            for i, (lw, is_first) in enumerate(lines):
                if state["y"] > cfg["bottom"]:
                    new_page()
                x0 = cfg["left"] + (cfg["indent"] if is_first else 0)
                avail = cfg["right"] - x0
                last = i == len(lines) - 1
                if cfg["justify"] and not last and len(lw) > 1:
                    natural = sum(width(w, "R", size) for w in lw)
                    space = (avail - natural) / (len(lw) - 1)
                    x = x0
                    for w in lw:
                        put(x, state["y"], w, "R", size)
                        x += width(w, "R", size) + space
                else:
                    put(x0, state["y"], " ".join(lw), "R", size)
                state["y"] += lead
            state["y"] += cfg["gap"]
    folios = []
    for n, items in enumerate(pages, 1):
        page = doc.new_page(width=W, height=H)
        page.insert_font(fontname="R", fontfile=cfg["font"])
        page.insert_font(fontname="B", fontfile=cfg["bold"])
        folio = str(n)
        fw = width(folio, "R", cfg["folio_size"])
        fitem = ((W - fw) / 2, cfg["folio_base"], folio, "R", cfg["folio_size"])
        folios.append(folio)
        seq = ([fitem] + items) if cfg["folio_first"] else (items + [fitem])
        for x, y, text, key, sz in seq:
            page.insert_text((x, y), text, fontname=key, fontsize=sz)
    doc.set_metadata({"title": TITLE, "producer": "pdfTeX-1.40.25" if var != "b" else "Microsoft® Word for Microsoft 365",
                      "creator": "LaTeX with hyperref" if var != "b" else "Microsoft® Word for Microsoft 365"})
    out = HERE / f"var_{var}.pdf"
    doc.save(out, garbage=4, deflate=True)
    units = [TITLE] + [u for h, ps in CHAPTERS for u in [h, *ps]]
    (HERE / f"var_{var}.json").write_text(json.dumps({"units": units, "headings": [h for h, _ in CHAPTERS],
                                                       "folios": folios}, indent=1), "utf-8")
    print(out, len(pages), "pages")


if __name__ == "__main__":
    for v in sys.argv[1:] or sorted(CFG):
        build(v)
