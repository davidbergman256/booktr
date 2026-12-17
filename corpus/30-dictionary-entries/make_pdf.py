"""Generate the 30-dictionary-entries corpus PDFs (synthetic, deterministic).

A small English glossary of sailing and coastal terms, as a Word
"Save as PDF" / desktop-publishing export would produce it: US Letter,
embedded Liberation Serif (Times New Roman metrics, full IPA coverage).

  page 1      title page
  page 2      "How to use this glossary" prose + list of abbreviations
              (two aligned columns: "adj." / "adjective") + pronunciation key
  pages 3..   the entries, two columns of 8.5/10 pt type, no space between
              entries, hanging indent (continuation lines indented 1 em),
              bold headwords with raised homograph numbers (bear¹, bear²),
              /IPA/ pronunciation with stress marks, italic part-of-speech
              and usage labels (n., v., adj., Brit., esp.), bold sense numbers,
              run-on sub-entries with a swung dash (~ line), cross references
              in small capitals ("See also ANCHOR"), large letter section
              heads (A, B, C ...), guide words in the running head
              ("abaft | anchor") that change on every page, folio at the foot.

var_a.pdf  the layout above (ragged right).
var_b.pdf  same entries, justified, IPA set in DejaVu Sans 8 pt (a Word
           fallback font), guide words at the outer corners, no rule.
var_c.pdf  three narrow columns (pocket edition, 7.5 pt).

var_X.json is the ground truth: {"front": [...], "entries": [{"head",
"hom", "ipa", "text", "page"}], "letters": [...]} where text is the whole
entry as printed (homograph number as a plain digit after the headword).
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
LIB = Path("/usr/share/fonts/truetype/liberation")
DJV = Path("/usr/share/fonts/truetype/dejavu")
pdfmetrics.registerFont(TTFont("R", str(LIB / "LiberationSerif-Regular.ttf")))
pdfmetrics.registerFont(TTFont("B", str(LIB / "LiberationSerif-Bold.ttf")))
pdfmetrics.registerFont(TTFont("I", str(LIB / "LiberationSerif-Italic.ttf")))
pdfmetrics.registerFont(TTFont("BI", str(LIB / "LiberationSerif-BoldItalic.ttf")))
pdfmetrics.registerFont(TTFont("IPA", str(DJV / "DejaVuSans.ttf")))

W, H = 612, 792

# ------------------------------------------------------------------ content
HEADWORDS = """
abaft aback abeam aboard abreast adrift afloat aft afterdeck aground ahoy aloft amidships anchor
anchorage astern athwartships awash backstay ballast bank bar barge barnacle beacon beam bear
bearing becalm belay bell berth bilge binnacle bitt boatswain bollard bosun bow bowline bowsprit
breakwater brig bulkhead bulwark buoy cabin cable caisson capsize capstan careen cargo catamaran
chart chock cleat clew coaming cockpit compass cove crest current cutter davit deadlight deck
dinghy dock dory downhaul draught dredge drift ebb eddy estuary fathom fender fetch firth flotsam
fluke fore forecastle foremast foul frigate furl gaff galley gangway gunwale gust halyard harbour
hatch hawser headland heave heel helm hitch hold hull inlet jetty jib jetsam keel kedge knot
lagoon lanyard lee leeward ligan list log luff mainsail marina mast mooring mooring line neap
oar offing outboard painter pier pitch port quay rake reef rigging roll rudder sail scull scupper
sextant sheet shoal shroud skiff slack sound spar spinnaker squall stanchion starboard stay stern
swell tack tide tiller topsail trim trough wake watch wave weigh wharf winch windlass yaw yard
""".split()
HOMOGRAPHS = {"bank": 2, "bar": 2, "bear": 2, "list": 2, "log": 2, "sound": 2, "watch": 2, "yard": 2,
              "pitch": 2, "hold": 2}
POS = ["n.", "n.", "n.", "v.", "adj.", "adv.", "n. pl.", "v. tr."]
LABELS = ["Brit.", "US", "esp.", "naut.", "archaic", "informal", "fig.", "Sc."]
SENSES = [
    "a heavy {a} used to hold a vessel steady when the {b} turns against her",
    "the part of a ship nearest the {b}, where the crew keep the {a}",
    "a rope or line that runs from the {a} to the deck and is made fast at a cleat",
    "to bring a boat round so that the wind blows on the other side of the {a}",
    "a sheltered stretch of water where small craft may lie safely in a {b}",
    "the movement of the sea as it rises and falls with the {b} twice a day",
    "a narrow channel between a sandbank and the shore, marked by a {a}",
    "an upright post on a quay or pier to which a ship's {a} is tied",
    "in or towards the rear of the vessel, behind the {a}",
    "to fold or roll a sail neatly and tie it to its {a}",
    "a sudden strong wind that comes with rain or snow and passes quickly",
    "the amount by which a vessel leans to one side because of cargo or {b}",
    "a small open boat carried on a larger ship and used to reach the {a}",
    "the depth of water a ship needs to float, measured from the {a}",
    "goods or wreckage thrown overboard to lighten a ship in a {b}",
    "the officer in charge of the deck crew, the rigging and the {a}",
]
FILL_A = ["mast", "boom", "keel", "hull", "rudder", "anchor", "sail", "shore", "jetty", "harbour", "hawser"]
FILL_B = ["tide", "wind", "current", "storm", "gale", "swell", "weather", "night"]
EXAMPLES = ["the crew were ordered to stand by", "she lay at anchor all night", "we kept well off the shoal",
            "the old man would not leave the helm", "they made fast to the quay before dark"]
COMPOUND = ["line", "light", "watch", "chain", "rope", "boat", "post", "board", "hand", "head", "way", "room"]
ETYM = ["from Old English", "from Middle Dutch", "from Old Norse", "from French", "of uncertain origin"]

IPA_MAP = [("tion", "ʃən"), ("ough", "ɔː"), ("ight", "aɪt"), ("eigh", "eɪ"), ("sh", "ʃ"), ("ch", "tʃ"),
           ("th", "θ"), ("ng", "ŋ"), ("ck", "k"), ("qu", "kw"), ("ph", "f"), ("ee", "iː"), ("ea", "iː"),
           ("oo", "uː"), ("ou", "aʊ"), ("ow", "aʊ"), ("oa", "əʊ"), ("ai", "eɪ"), ("ay", "eɪ"), ("ar", "ɑː"),
           ("or", "ɔː"), ("er", "ə"), ("ur", "ɜː"), ("ir", "ɜː"), ("aw", "ɔː"), ("au", "ɔː"), ("a", "æ"),
           ("e", "ɛ"), ("i", "ɪ"), ("o", "ɒ"), ("u", "ʌ"), ("y", "i"), ("c", "k"), ("x", "ks"),
           ("j", "dʒ"), ("g", "ɡ"), ("r", "ɹ")]


def ipa(word: str) -> str:
    out, i, w = "", 0, word.replace(" ", "")
    while i < len(w):
        for src, dst in IPA_MAP:
            if w.startswith(src, i):
                out += dst
                i += len(src)
                break
        else:
            out += w[i]
            i += 1
    # collapse doubled consonants, stress mark on the first syllable
    out = re.sub(r"([bdfklmnpstvz])\1", r"\1", out)
    return "ˈ" + out if len(out) > 3 else out


SUP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def make_entries(seed: int = 30) -> list[dict]:
    rnd = random.Random(seed)
    base = sorted(set(HEADWORDS))
    compounds = {f"{h} {rnd.choice(COMPOUND)}" for h in base if rnd.random() < .7}
    heads = sorted(set(base) | compounds)
    entries = []
    for head in heads:
        for hom in range(1, HOMOGRAPHS.get(head, 1) + 1):
            homn = hom if head in HOMOGRAPHS else 0
            runs: list[tuple[str, str]] = []  # (style, text); style in R B I BI IPA SC SUP
            runs.append(("B", head))
            if homn:
                runs.append(("SUP", str(homn)))
            pron = ipa(head) if rnd.random() < .85 else ""
            if pron:
                runs.append(("R", " /"))
                runs.append(("IPA", pron))
                runs.append(("R", "/"))
            runs.append(("R", " "))
            runs.append(("I", rnd.choice(POS)))
            if rnd.random() < .25:
                runs += [("R", " ("), ("I", rnd.choice(LABELS)), ("R", ")")]
            nsenses = rnd.choice([1, 1, 2, 2, 3])
            for s in range(nsenses):
                sense = rnd.choice(SENSES).format(a=rnd.choice(FILL_A), b=rnd.choice(FILL_B))
                if nsenses > 1:
                    runs += [("R", " "), ("B", str(s + 1)), ("R", " ")]
                else:
                    runs.append(("R", " "))
                runs.append(("R", sense))
                if rnd.random() < .3:
                    runs += [("R", ": "), ("I", rnd.choice(EXAMPLES))]
                runs.append(("R", "."))
            if rnd.random() < .2:
                runs += [("R", " "), ("B", f"~ {rnd.choice(['line', 'watch', 'light', 'chain', 'rope'])}"),
                         ("R", " "), ("I", "n."), ("R", " " + rnd.choice(SENSES).format(
                             a=rnd.choice(FILL_A), b=rnd.choice(FILL_B)) + ".")]
            if rnd.random() < .25:
                runs += [("R", " – ORIGIN "), ("R", rnd.choice(ETYM) + ".")]
            if rnd.random() < .2:
                ref = rnd.choice(heads)
                runs += [("R", " See also "), ("SC", ref.upper()), ("R", ".")]
            entries.append({"head": head, "hom": homn, "ipa": pron, "runs": runs})
    return entries


def plain(runs) -> str:
    return "".join(t for _, t in runs)


# ------------------------------------------------------------------ layout
class Layout:
    def __init__(self, path, variant):
        self.v = variant
        self.c = canvas.Canvas(str(path), pagesize=(W, H))
        self.c.setTitle("The Coastal Sailor's Glossary")
        self.c.setAuthor("Harbourside Press")
        self.c.setCreator("Microsoft® Word for Microsoft 365")
        self.c.setProducer("Microsoft® Word for Microsoft 365")
        self.size = 8.5 if variant != "c" else 7.5
        self.lead = 10 if variant != "c" else 8.8
        self.ncol = 3 if variant == "c" else 2
        self.margin = 54 if variant != "c" else 42
        self.gap = 18 if variant != "c" else 12
        self.colw = (W - 2 * self.margin - (self.ncol - 1) * self.gap) / self.ncol
        self.top = H - 72
        self.bottom = 60
        self.page = 0

    def font(self, style):
        s = self.size
        if style == "SUP":
            return "R", s * .62, s * .38
        if style == "SC":
            return "R", s * .8, 0
        if style == "IPA":
            return ("IPA", s * .94, 0) if self.v == "b" else ("R", s, 0)
        return style, s, 0

    def tokens(self, runs):
        """Split runs into words (lists of styled fragments) separated by spaces."""
        words, cur = [], []
        for style, text in runs:
            parts = re.split(r"( )", text)
            for p in parts:
                if p == " ":
                    if cur:
                        words.append(cur)
                    cur = []
                elif p:
                    cur.append((style, p))
        if cur:
            words.append(cur)
        return words

    def wwidth(self, word):
        return sum(pdfmetrics.stringWidth(t, *self.font(st)[:2]) for st, t in word)

    def wrap(self, runs, width, indent):
        words = self.tokens(runs)
        space = pdfmetrics.stringWidth(" ", "R", self.size)
        lines, cur, curw = [], [], 0.0
        avail = width
        for w in words:
            ww = self.wwidth(w)
            if cur and curw + space + ww > avail:
                lines.append(cur)
                cur, curw, avail = [], 0.0, width - indent
            curw += (space if cur else 0) + ww
            cur.append(w)
        if cur:
            lines.append(cur)
        return lines

    def draw_line(self, x, y, line, width, justify):
        space = pdfmetrics.stringWidth(" ", "R", self.size)
        natural = sum(self.wwidth(w) for w in line) + space * (len(line) - 1)
        extra = (width - natural) / (len(line) - 1) if justify and len(line) > 1 else 0
        for w in line:
            for st, t in w:
                fn, fs, rise = self.font(st)
                self.c.setFont(fn, fs)
                self.c.drawString(x, y + rise, t)
                x += pdfmetrics.stringWidth(t, fn, fs)
            x += space + extra

    # -------------------------------------------------------------- pages
    def title_page(self, truth):
        c = self.c
        c.setFont("B", 30)
        c.drawCentredString(W / 2, 560, "The Coastal Sailor's Glossary")
        c.setFont("I", 15)
        c.drawCentredString(W / 2, 525, "Sailing, Harbour and Weather Terms with Pronunciation")
        c.setFont("R", 12)
        c.drawCentredString(W / 2, 300, "Compiled by Margaret Ellery")
        c.drawCentredString(W / 2, 282, "Harbourside Press")
        truth["front"] += ["The Coastal Sailor's Glossary", "Sailing, Harbour and Weather Terms with Pronunciation",
                           "Compiled by Margaret Ellery", "Harbourside Press"]
        c.showPage()
        self.page += 1

    def guide_page(self, truth):
        c = self.c
        y = H - 90
        c.setFont("B", 16)
        c.drawString(72, y, "How to Use This Glossary")
        truth["front"].append("How to Use This Glossary")
        y -= 30
        paras = [
            "Each entry begins with the headword in bold type, followed by its pronunciation between "
            "slashes in the International Phonetic Alphabet and an abbreviation for the part of speech. "
            "Where one spelling has two unrelated meanings, the headwords are numbered, as in bear and bank.",
            "Senses are numbered in bold when a word has more than one meaning. A swung dash stands for the "
            "headword in compounds and phrases listed at the end of an entry. Words printed in small capitals "
            "are cross references to other entries in this glossary.",
        ]
        body, self.size = self.size, 10  # front matter is set in 10 pt
        for p in paras:
            for line in self.wrap([("R", p)], W - 144, 0):
                self.draw_line(72, y, line, W - 144, False)
                y -= 14
            y -= 8
            truth["front"].append(p)
        self.size = body
        y -= 10
        c.setFont("B", 12)
        c.drawString(72, y, "Abbreviations")
        truth["front"].append("Abbreviations")
        y -= 20
        abbr = [("abbr.", "abbreviation"), ("adj.", "adjective"), ("adv.", "adverb"), ("archaic", "no longer in use"),
                ("Brit.", "British usage"), ("esp.", "especially"), ("fig.", "figurative"), ("informal", "informal usage"),
                ("n.", "noun"), ("naut.", "nautical"), ("pl.", "plural"), ("Sc.", "Scottish"), ("US", "American usage"),
                ("v.", "verb"), ("v. tr.", "transitive verb")]
        for k, val in abbr:
            c.setFont("I", 10)
            c.drawString(90, y, k)
            c.setFont("R", 10)
            c.drawString(170, y, val)
            truth["abbr"].append([k, val])
            y -= 13
        y -= 14
        c.setFont("B", 12)
        c.drawString(72, y, "Pronunciation Key")
        truth["front"].append("Pronunciation Key")
        y -= 20
        key = [("æ", "as in cat"), ("ɑː", "as in arm"), ("ɛ", "as in bed"), ("ə", "as in ago"), ("ɪ", "as in sit"),
               ("iː", "as in see"), ("ɒ", "as in hot"), ("ɔː", "as in saw"), ("ʊ", "as in put"), ("uː", "as in too"),
               ("ʌ", "as in cup"), ("ɜː", "as in fur"), ("θ", "as in thin"), ("ð", "as in this"), ("ʃ", "as in she"),
               ("ʒ", "as in vision"), ("ŋ", "as in ring"), ("tʃ", "as in chip"), ("dʒ", "as in jar"),
               ("ˈ", "main stress")]
        for i, (sym, ex) in enumerate(key):
            col, row = divmod(i, 10)
            xx, yy = 90 + col * 220, y - row * 13
            c.setFont("IPA" if self.v == "b" else "R", 10)
            c.drawString(xx, yy, sym)
            c.setFont("R", 10)
            c.drawString(xx + 40, yy, ex)
            truth["key"].append([sym, ex])
        c.showPage()
        self.page += 1

    def entries_pages(self, entries, truth):
        c = self.c
        justify = self.v == "b"
        indent = self.size
        col, y = 0, self.top
        on_page: list[str] = []
        letter = None

        def finish_page():
            nonlocal on_page
            c.setFont("B", 9)
            if on_page:
                first, last = on_page[0], on_page[-1]
                truth["guides"].append({"page": self.page + 1, "first": first, "last": last})
                if self.v == "b":
                    c.drawString(self.margin, H - 48, first)
                    c.drawRightString(W - self.margin, H - 48, last)
                else:
                    c.drawCentredString(W / 2, H - 48, f"{first} | {last}")
                    c.setLineWidth(.4)
                    c.line(self.margin, H - 54, W - self.margin, H - 54)
            c.setFont("R", 9)
            c.drawCentredString(W / 2, 36, str(self.page + 1))
            c.showPage()
            self.page += 1
            on_page = []

        for e in entries:
            lines = self.wrap(e["runs"], self.colw, indent)
            need = self.lead * len(lines)
            first_letter = e["head"][0].upper()
            head_need = 3 * self.lead if first_letter != letter else 0
            if y - need - head_need < self.bottom:
                col += 1
                y = self.top
                if col == self.ncol:
                    finish_page()
                    col = 0
            x = self.margin + col * (self.colw + self.gap)
            if first_letter != letter:
                letter = first_letter
                y -= 6
                c.setFont("B", 20)
                c.drawCentredString(x + self.colw / 2, y - 14, letter)
                truth["letters"].append({"letter": letter, "page": self.page + 1})
                y -= 3 * self.lead
            for i, line in enumerate(lines):
                last = i == len(lines) - 1
                xi = x + (indent if i else 0)
                self.draw_line(xi, y - self.size, line, self.colw - (indent if i else 0), justify and not last)
                y -= self.lead
            on_page.append(e["head"])
            truth["entries"].append({"head": e["head"], "hom": e["hom"], "ipa": e["ipa"],
                                     "text": plain(e["runs"]), "page": self.page + 1, "lines": len(lines)})
        finish_page()

    def save(self):
        self.c.save()


def build(variant: str):
    path = HERE / f"var_{variant}.pdf"
    truth = {"front": [], "abbr": [], "key": [], "entries": [], "letters": [], "guides": []}
    lay = Layout(path, variant)
    lay.title_page(truth)
    lay.guide_page(truth)
    lay.entries_pages(make_entries(), truth)
    lay.save()
    truth["pages"] = lay.page
    (HERE / f"var_{variant}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), "utf-8")
    print(path, lay.page, "pages", len(truth["entries"]), "entries")


if __name__ == "__main__":
    for v in "abc":
        build(v)
