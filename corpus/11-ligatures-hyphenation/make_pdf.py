"""Generate a justified, hyphenated A5 book chapter with typographic ligatures.

Usage: toolsvenv/bin/python make_pdf.py VARIANT OUT.pdf   (VARIANT: ascii | shy | u2010)
  ascii : line-end hyphens are U+002D (LaTeX / Word style)
  shy   : discretionary line-end hyphens are U+00AD, compound hyphens U+002D (InDesign/ebook style)
  u2010 : every hyphen glyph is mapped to U+2010 HYPHEN (Pages/Quark style ToUnicode)
  shyall: every hyphen glyph, compound ones too, is mapped to U+00AD (reverse-cmap ToUnicode)
Ligatures fi/fl/ff/ffi/ffl are emitted as U+FB00..U+FB04 glyphs (font cmap -> ToUnicode).
Writes OUT.pdf and OUT.json (truth: title, heading, paragraphs as plain text).
"""
import json
import os
import re
import sys

from reportlab.lib.pagesizes import A5
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

VARIANT, OUT = sys.argv[1], sys.argv[2]
FONT = "/System/Library/Fonts/Supplemental/STIXTwoText.ttf"
pdfmetrics.registerFont(TTFont("Stix", FONT))
pdfmetrics.registerFont(TTFont("StixIt", "/System/Library/Fonts/Supplemental/STIXTwoText-Italic.ttf"))
SIZE = float(os.environ.get("SIZE", 11)); LEAD = round(SIZE * 1.25, 2)
W, H = 4.33 * 72, 6.75 * 72
import os
LM, RM, TOP, BOTTOM = 42, float(os.environ.get("RM", 42)), 62, 50
MEASURE = MEASURE0 = W - LM - RM
LINES_PER_PAGE = int((H - TOP - BOTTOM) // LEAD)

HEADING = "Chapter Three: The Office of Affliction"
PARAS = [
    "The first difficulty confronting the official historian of the Anglo-Saxon chancery is that its surviving records are fragmentary, inflected by later copyists, and frequently falsified by monks who were anxious to establish the antiquity of their own estates. Scholars have offered conflicting interpretations of these fluctuating sources, and the effort to reconcile them has filled entire shelves of scientific monographs.",
    "Nevertheless, the officials themselves were not without self-confidence. They reflected on the efficiency of their offices with considerable satisfaction, and their correspondence shows an affluent class of clerks who regarded the trafficking of influence as an ordinary and justifiable perquisite. Their successors in the Franco-Prussian era would have recognised the same unselfconscious confidence in bureaucratic sufficiency.",
    "What is most difficult to establish is the influence of these offices on the countryside. Fieldwork in the fenland parishes suggests that the official presence was fleeting and superficial: a reeve, a scribe, perhaps a magnificent seal affixed to a document that few could read. The financial burden, however, was anything but superficial, and contemporaries complained bitterly about the inflexible collection of the hide-geld.",
    "Historians influenced by the pre-Victorian antiquaries were inclined to dismiss these complaints as the conventional grumbling of the afflicted. More recent studies, drawing on the evidence of coin hoards and on the archaeology of fortified settlements, have reached a different conclusion. The fiscal system was efficient precisely because it was inflexible, and its efficiency was purchased at the cost of considerable suffering among the smallholders of the non-European frontier of the Christian world.",
    "It is therefore insufficient to speak of the chancery simply as an instrument of royal authority. It was also an office of affliction, a machine for the identification, classification and extraction of wealth, and the officials who staffed it were fully conscious of the difficulties their work created. The surviving fragments of their letters reveal a profound ambivalence: pride in the magnificent efficiency of the system, and an uneasy awareness of its effect on the families who financed it.",
    "The difficulty is compounded by the fact that the officials wrote for one another rather than for posterity. Their memoranda are laconic, full of abbreviations and half-forgotten formulae, and they rarely explain the purpose of the offices they describe. The well-informed reader of the eleventh century needed no such explanation; the modern scholar, by contrast, must reconstruct the whole apparatus from scattered fragments and from the reflections of later chroniclers who were themselves often baffled.",
    "Some of these chroniclers were frankly hostile. The Anglo-Norman monk who described the offices of the old regime as a fortress of affliction was writing a century after the events he described, and his testimony reflects the grievances of his own house as much as any reliable tradition. Yet his account is not wholly fanciful. The officials whom he vilified were real, their influence was considerable, and the fiscal demands they enforced fell heaviest on those least able to bear them.",
    "The officials of the shire court occupied a curious position in this system. They were neither royal servants in the full sense nor independent magnates, and their loyalty fluctuated with the fortunes of the crown. In the fifty years before the Conquest they acquired a self-sufficient authority that later writers found difficult to classify, and their offices became, in effect, hereditary benefices of a few influential families.",
    "Their influence is most clearly visible in the matter of the coinage. Every few years the coin types were recalled and reissued, and the profit from this recoinage flowed to the officials who supervised the mints. The efficiency of the operation was remarkable: within a few months a new issue could be found in circulation from the Scottish border to the south-western peninsula, a feat that no other kingdom of the period could match.",
    "The financial sophistication of the system should not, however, be confused with fairness. The officials who profited from the recoinage were the same men who assessed the geld, and the conflict of interest was obvious even to contemporaries. A celebrated letter of the early eleventh century, preserved in a twelfth-century cartulary, complains of the affliction suffered by the poor at the hands of officials who were at once tax-gatherers, moneyers and judges.",
    "Modern scholars have offered two explanations for the persistence of these abuses. The first emphasises the weakness of the crown, which depended on the officials for its revenue and could ill afford to offend them. The second, more persuasive, emphasises the strength of the system itself: the officials were indispensable precisely because their offices were so efficient, and no king could dispense with them without crippling his own finances.",
    "Whichever explanation is preferred, the effect on the countryside was the same. The smallholder who could not pay the geld forfeited his land, and the land flowed into the hands of the officials and their kinsmen. The fieldwork of the last thirty years has identified dozens of estates that changed hands in this way, and the pattern is too consistent to be dismissed as the product of chance or of the selective survival of documents.",
    "It would be a mistake, nevertheless, to conclude that the officials were universally hated. The same fieldwork reveals that many of them were generous benefactors of local churches, and their names appear in the confraternity books of the great monasteries alongside those of kings and bishops. The afflicted smallholder and the grateful abbot saw the same official from very different perspectives, and both perspectives must be reflected in any fair assessment of his office.",
    "The chancery itself, finally, should be understood not as a single office but as a loose confederation of scribes, many of them attached to the households of individual officials. The identification of their hands is one of the most difficult problems in the field, and the conclusions offered in this chapter rest on palaeographical arguments that remain controversial. The reader who wishes to pursue them further will find a full discussion in the appendix.",
    "The final chapter of this story belongs to the twelfth century, when the old offices were absorbed into the Anglo-Norman administration. The influx of French-speaking officials transformed the chancery once again, but the fundamental structure of the fiscal machine survived, unaffected by the change of dynasty, for another two hundred years. Its afterlife, in the offices of the Exchequer, is the subject of the following chapter.",
    "Few institutions of the medieval world have been studied so thoroughly and understood so imperfectly. The reflections offered here are necessarily provisional, and the reader should regard them as an invitation to further fieldwork rather than as a definitive conclusion to a difficult and still unfinished inquiry.",
]

LIGS = [("ffi", "ﬃ"), ("ffl", "ﬄ"), ("ff", "ﬀ"), ("fi", "ﬁ"), ("fl", "ﬂ")]


def lig(s):
    for a, b in LIGS:
        s = s.replace(a, b)
    return s


HYPH_LINE = {"ascii": "-", "shy": "\u00ad", "u2010": "\u2010", "shyall": "\u00ad"}[VARIANT]
HYPH_COMPOUND = {"ascii": "-", "shy": "-", "u2010": "\u2010", "shyall": "\u00ad"}[VARIANT]


def show(s):  # mapping of literal compound hyphens for printing
    return lig(s.replace("-", HYPH_COMPOUND))


def width(s):
    return pdfmetrics.stringWidth(show(s), "Stix", SIZE)


VOW = set("aeiouy")
FORCE = {"twelfth-century", "south-western", "self-sufficient", "Anglo-Saxon", "Anglo-Norman", "non-European", "Franco-Prussian", "pre-Victorian", "self-confidence", "half-forgotten"}


def split_points(word):
    """Plausible hyphenation points (index i: word[:i] + '-' / word[i:])."""
    core = re.match(r"^([A-Za-z]+)", word)
    if not core:
        return []
    n = len(core.group(1))
    pts = []
    for i in range(3, n - 2):
        a, b = word[i - 1].lower(), word[i].lower()
        c = word[i + 1].lower() if i + 1 < len(word) else ""
        if a not in VOW and b not in VOW and a != b and b + c not in ("ch", "sh", "th", "ph") and a + b not in ("ch", "sh", "th", "ph", "ck", "gh"):
            pts.append(i)  # between consonants: con-text
        elif a == b and a not in VOW:
            pts.append(i)  # dif-fi-cult
        elif a in VOW and b not in VOW and c in VOW and i >= 3:
            pts.append(i)  # o-pen style
    return pts


def break_lines(words, indent=0):
    lines, cur = [], []  # cur: list of display tokens (plain text)
    i = 0
    words = list(words)
    while i < len(words):
        w = words[i]
        MEASURE = MEASURE0 - (indent if not lines else 0)
        if (w.rstrip(".,;:") in FORCE and cur and width(" ".join(cur + [w.split("-")[0] + "-"])) <= MEASURE
                and width(" ".join(cur)) >= 0.5 * MEASURE):
            k = w.index("-")
            lines.append((cur + [w[:k + 1]], "compound"))
            cur = []
            words[i] = w[k + 1:]
            continue
        trial = cur + [w]
        if width(" ".join(trial)) <= MEASURE:
            cur = trial
            i += 1
            continue
        # try compound hyphen first, then syllable split
        done = False
        if "-" in w:
            k = w.index("-")
            head = w[:k + 1]
            if width(" ".join(cur + [head])) <= MEASURE:
                lines.append((cur + [head], "compound"))
                cur = []
                words[i] = w[k + 1:]
                done = True
        if not done:
            for p in sorted(split_points(w), reverse=True):
                head = w[:p] + "\x00"  # discretionary hyphen marker
                if width(" ".join(cur + [w[:p] + "-"])) <= MEASURE:
                    lines.append((cur + [head], "hyphen"))
                    cur = []
                    words[i] = w[p:]
                    done = True
                    break
        if not done:
            lines.append((cur, "plain"))
            cur = []
    if cur:
        lines.append((cur, "last"))
    return lines


def render_token(tok):
    if tok.endswith("\x00"):
        return lig(tok[:-1].replace("-", HYPH_COMPOUND)) + HYPH_LINE
    return show(tok)


# Build the full line stream: (paragraph index, tokens, kind)
stream = []
for pi, p in enumerate(PARAS):
    for toks, kind in break_lines(p.split(), 14 if pi > 0 else 0):
        stream.append((pi, toks, kind))

# Page breaks: fill each page, but pull the break back (at most 3 lines) so
# every page ends inside a word broken at a hyphen. Page 2 prefers a compound
# hyphen before a capital ("Anglo-|Saxon" style) when one is available.
pages = []
start = 0
first_page_lines = LINES_PER_PAGE - 5  # heading space
pno = 0
while start < len(stream):
    cap = first_page_lines if pno == 0 else LINES_PER_PAGE
    end = min(start + cap, len(stream))
    if end < len(stream):
        cands = [e for e in range(end, max(start + 1, end - 4), -1) if stream[e - 1][2] in ("hyphen", "compound")
                 and stream[e - 1][0] == stream[e][0]]
        caps = [e for e in cands if stream[e - 1][2] == "compound" and stream[e][1][0][:1].isupper()]
        caps += [e for e in range(end - 6, max(start + 1, end - 9), -1) if stream[e - 1][2] == "compound"
                 and stream[e][1][0][:1].isupper() and stream[e - 1][0] == stream[e][0]]
        if caps and pno == 2:
            end = caps[0]
        elif caps and not cands:
            end = caps[0]
        elif cands:
            end = cands[0]
    pages.append(stream[start:end])
    start = end
    pno += 1

c = canvas.Canvas(OUT, pagesize=(W, H))
c.setTitle("The Office of Affliction")
c.setAuthor("")
c.setCreator("Microsoft® Word for Microsoft 365")
c.setProducer("Microsoft® Word for Microsoft 365")
page_end_kinds = []
for n, page in enumerate(pages, start=1):
    # running header + folio
    c.setFont("StixIt", 8.5)
    hdr = "The Office of Affliction" if n % 2 else lig("Fiscal Officials and the Anglo-Saxon Chancery").replace("-", HYPH_COMPOUND)
    if n > 1:
        c.drawCentredString(W / 2, H - 36, hdr)
    c.setFont("Stix", 9)
    c.drawCentredString(W / 2, float(os.environ.get("FOLIO_Y", 28)), str(n + 40))
    y = H - TOP
    if n == 1:
        c.setFont("Stix", 15)
        c.drawCentredString(W / 2, y - 6, show(HEADING))
        y -= 5 * LEAD
    prev_para = None
    for idx, (pi, toks, kind) in enumerate(page):
        first_line = idx == 0 and (not pages[n - 2] or pages[n - 2][-1][0] != pi) if n > 1 else idx == 0 or prev_para != pi
        if n > 1 and idx == 0:
            first_line = pages[n - 2][-1][0] != pi
        elif idx > 0:
            first_line = prev_para != pi
        prev_para = pi
        indent = 14 if first_line and pi > 0 else 0
        texts = [render_token(t) for t in toks]
        avail = MEASURE - indent
        tw = sum(pdfmetrics.stringWidth(t, "Stix", SIZE) for t in texts)
        gaps = len(texts) - 1
        sp = pdfmetrics.stringWidth(" ", "Stix", SIZE)
        if kind != "last" and gaps > 0:
            sp = (avail - tw) / gaps
        x = LM + indent
        for t in texts:
            c.setFont("Stix", SIZE)
            c.drawString(x, y, t)
            x += pdfmetrics.stringWidth(t, "Stix", SIZE) + sp
        y -= LEAD
    page_end_kinds.append((page[-1][2], page[-1][1][-1]))
    c.showPage()
c.save()

truth = {"variant": VARIANT, "heading": HEADING, "paragraphs": PARAS,
         "page_ends": page_end_kinds, "pages": len(pages)}
open(OUT[:-4] + ".json", "w").write(json.dumps(truth, indent=1, ensure_ascii=False))
print(len(pages), "pages; page ends:", page_end_kinds)
