"""Generate 42-footnote-edge variants: a 6x9 in book chapter with footnote edge cases.

usage: make_pdf.py VARIANT OUT_DIR     VARIANT in: sym, num, endnote

Common to all variants (a typeset book chapter, Liberation Serif 10.5/13.5 pt,
notes 8.5/10.5 pt, raised 6.5 pt markers, folio at the bottom):
  sym     - Chicago symbol notes restarting on every page (* † ‡ § ‖ ¶),
            LaTeX-style footnote rule drawn as a filled rectangle (pdfTeX
            \\footnoterule = "re f"), one long note split onto the next page.
  num     - numeric notes restarting at 1 on every page, Word-style
            separator as a stroked line, continuation notice drawn with a
            full-width continuation separator (Word), a raised reference with
            no printed note (publisher omission).
  endnote - numeric footnotes plus Word "end of document" endnotes: raised
            lowercase roman markers (i, ii, iii) in the prose, endnote text
            printed right after the last paragraph below a short rule.

Writes VARIANT.pdf and VARIANT.json (truth: paragraphs and notes).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from reportlab.lib.pagesizes import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

pdfmetrics.registerFont(TTFont("Serif", "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("SerifB", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"))

W, H = 6 * inch, 9 * inch
ML, MR, MT, MB = 0.75 * inch, 0.75 * inch, 0.8 * inch, 0.85 * inch
TW = W - ML - MR
BODY, LEAD = 10.5, 13.5
NOTE, NLEAD = 8.5, 10.5
SUP, RISE = 6.5, 4.0

# Paragraph text: "{n}" marks a note reference (key into NOTES); "{?x}" is a
# printed reference whose note was never printed (label x).
PARAS = [
    "The keepers of the northern lights were seldom remembered by name. Their logs survive in county archives,{a} "
    "written in a steady hand that recorded wind, weather and the passing of ships, but almost never the keepers "
    "themselves. What follows is an attempt to recover a few of those lives from the margins of the record.",
    "The northern lights were never glamorous postings. The pay was modest, the work was relentless and the "
    "isolation was complete, yet the Board seldom struggled to fill a vacancy.",
    "Thomas Harrow took charge of the Skerry light in the autumn of 1851, after his predecessor had drowned while "
    "rowing supplies across the sound.{b} Harrow was thirty-four, a former ship's carpenter with a wife and two "
    "small daughters, and he kept the lamp burning for the next twenty-two years without a single recorded failure.",
    "The station itself was a squat granite tower on a rock barely large enough to hold it. Supplies came by boat "
    "once a fortnight in summer and whenever the weather allowed in winter,{c} which in some years meant not at all "
    "between December and March. The keepers learned to salt fish, to store rainwater and to wait.",
    "Harrow's wife Margaret kept her own diary, and it is far more forthcoming than the official log.{d} She wrote "
    "about the children's lessons, about the gulls that nested on the gallery rail, and about the long silences "
    "that settled over the family during the winter storms, when nobody could step outside for days at a time.",
    "In February 1857, according to her diary, the supply boat failed to arrive for seven weeks.{e} By the end the family was living on "
    "oatmeal and salted pollack, and Margaret recorded that the girls had begun to invent stories about a ship "
    "made entirely of bread that would one day sail into the cove and rescue them.",
    "The Board's inspectors visited twice a year and were generally satisfied.{f} Their reports praise the "
    "cleanliness of the lens and the precision of the clockwork, and say nothing at all about the people who "
    "polished the one and wound the other every four hours through the night.",
    "When the second keeper's post was finally created in 1862, it went to a young man from the mainland named "
    "Daniel Fife.{g} Fife lasted barely a year. His letters home, which his family preserved, describe the rock as "
    "a prison and the Harrows as kind but strange, people who had forgotten how to speak to strangers.",
    "Fife's replacement, an older widower called Ezra Bell, was a better match for the place. He and Harrow "
    "seldom spoke, but the log entries in the two hands alternate with a regularity that suggests a deep, if "
    "wordless, understanding between them.{h} They kept the watch together for eleven years.",
    "Margaret Harrow died in the spring of 1869 and was buried on the mainland, because the rock had no soil deep "
    "enough for a grave.{i} Her husband rowed the coffin across the sound himself, with Bell at the second pair "
    "of oars, and returned to the tower the same evening to light the lamp.",
    "Thomas Harrow left the service in 1873. The final entry in his hand records a north-westerly gale, a "
    "schooner sheltering in the lee of the rock, and the words lamp lit at sunset as usual.{j} He lived another "
    "nine years in a cottage within sight of the light, and his daughters said he never once failed to look "
    "out at it before going to bed.",
    "The light was automated in 1928 and the tower has stood empty ever since.{?k} Visitors who make the crossing "
    "in summer can still see the iron rings in the rock where the supply boats tied up, and the shallow trough "
    "Margaret cut to collect the rain.",
]

NOTES = {
    "a": "County Record Office, Lighthouse Board papers, series LB/4, boxes 1-38.",
    "b": "The inquest returned a verdict of accidental death; the boat was never recovered.",
    "c": "Board minutes for 1853 complain repeatedly of the cost of winter relief voyages.",
    "d": "The official log seldom gives more than a line a day: wind, weather, ships sighted.",
    # The long note falls at the foot of page 1 and is split onto page 2 (TeX / Word behaviour).
    "e": "Margaret Harrow's diary, in private hands, was transcribed by her granddaughter in 1931 and deposited "
         "with the Record Office in 1968. The transcription is careful but omits several passages that the "
         "granddaughter judged too personal; where the original survives, I have restored them. The original "
         "volumes were damaged by damp at some point before 1931, and a number of entries from the winter of "
         "1855 are now illegible. The official log gives six weeks, not seven. Where the transcription and the "
         "original disagree I have followed the original, and I have marked conjectural readings with square "
         "brackets throughout.",
    "f": "Inspection reports survive for every year except 1859 and 1860.",
    "g": "Fife later emigrated to New Zealand, where he became a schoolmaster.",
    "h": "Compare the entries for the night of 3 November 1866, written alternately by both men.",
    "i": "St Ninian's churchyard, plot 112. The headstone was replaced in 1902.",
    "j": "Log of the Skerry light, final volume, entry for 30 September 1873.",
}

ENDNOTES = {
    "b": "The Coroner's rolls for 1851 name the drowned keeper as William Orr.",
    "c": "Winter relief voyages are discussed at length in the Board's annual reports for 1853 to 1857.",
    "h": "Ezra Bell's own letters, if he wrote any, have not survived.",
}

SYMBOLS = ["*", "\u2020", "\u2021", "\u00a7", "\u2016", "\u00b6"]
ROMAN = ["i", "ii", "iii", "iv", "v"]


def sw(text, size, font="Serif"):
    return pdfmetrics.stringWidth(text, font, size)


def tokens(par):
    """Yield ('w', word, note_keys_after_word, dangling_label)."""
    import re
    out = []
    for raw in par.split(" "):
        keys = re.findall(r"\{(\??\w)\}", raw)
        word = re.sub(r"\{\??\w\}", "", raw)
        out.append((word, keys))
    return out


def plan(variant):
    """Lay out body lines with their note keys; assign pages greedily like TeX."""
    lines = []  # (paragraph index, first_line?, [(word, keys)])
    for p, par in enumerate(PARAS):
        cur, width, first = [], BODY * 1.5, True  # first-line indent
        for word, keys in tokens(par):
            wlen = sw(word, BODY) + sum(sw("ii", SUP) for _ in keys)
            space = sw(" ", BODY) if cur else 0
            if cur and width + space + wlen > TW:
                lines.append((p, first, cur))
                cur, width, first = [], 0, False
                space = 0
            cur.append((word, keys))
            width += space + wlen
        lines.append((p, first, cur))
    return lines


def wrap(text, size, width, indent=0):
    out, cur = [], ""
    for word in text.split():
        cand = (cur + " " + word) if cur else word
        if sw(cand, size) > width - (indent if not out else 0):
            out.append(cur)
            cur = word
        else:
            cur = cand
    out.append(cur)
    return out


EXTRA_LAST = (" Fishermen who knew him remembered a quiet, courteous man who would talk for hours about the "
              "sea but almost never about the rock, and who kept the brass telescope from the gallery on his "
              "windowsill until the day he died.")


def build(variant, out_dir: Path):
    if variant == "endnote":
        # Two endnotes replace footnotes on page 1; lengthen page 1 so the long note still splits.
        PARAS[1] += (" Applicants came from fishing villages, from the navy and from the merchant fleet, and most of "
                     "them stayed for decades.")
        PARAS[-2] += EXTRA_LAST
    c = canvas.Canvas(str(out_dir / f"{variant}.pdf"), pagesize=(W, H))
    c.setTitle("The Keepers of the Northern Lights")
    c.setAuthor("A. Writer")
    c.setCreator("Microsoft Word" if variant != "sym" else "LaTeX with hyperref")
    c.setProducer("Microsoft: Print To PDF" if variant != "sym" else "pdfTeX-1.40.25")
    lines = plan(variant)
    truth = {"variant": variant, "paragraphs": [], "notes": [], "endnotes": [], "dangling": []}
    import re
    for par in PARAS:
        truth["paragraphs"].append(re.sub(r"\{\??\w\}", "", par))
    page_no = 1
    top_of_page = H - MT
    y = top_of_page
    carry: list[str] = []  # continued note lines from the previous page
    carry_key = None
    page_notes: list[tuple[str, str]] = []  # (label, key)
    counter = 0

    def label_for(n):
        if variant == "sym":
            return SYMBOLS[n] if n < len(SYMBOLS) else SYMBOLS[n % len(SYMBOLS)] * 2
        return str(n + 1)

    pending_lines = list(lines)
    # Chapter heading on page 1.
    c.setFont("SerifB", 18)
    c.drawString(ML, y - 18, "1")
    c.drawString(ML, y - 44, "The Keepers of the Northern Lights")
    y -= 80

    def note_block(page_notes_keys, carry_lines):
        """Return list of (kind, label, text_line) note lines for the page."""
        out = [("cont", None, t) for t in carry_lines]
        for label, key in page_notes_keys:
            for k, t in enumerate(wrap(NOTES[key], NOTE, TW, indent=sw(label, SUP) + 4)):
                out.append(("first" if k == 0 else "cont", label if k == 0 else None, t))
        return out

    def finish_page(body_bottom, notes_lines, carry_from_prev):
        nonlocal page_no
        if notes_lines:
            n_h = len(notes_lines) * NLEAD
            rule_y = MB + n_h + 6
            if variant == "sym":
                c.rect(ML, rule_y, 2 * inch, 0.4, stroke=0, fill=1)  # pdfTeX \footnoterule
            else:
                c.setLineWidth(0.5)
                if carry_from_prev:
                    c.line(ML, rule_y, ML + TW, rule_y)  # Word continuation separator: full width
                else:
                    c.line(ML, rule_y, ML + 2 * inch, rule_y)
            ny = rule_y - NLEAD
            for kind, label, text in notes_lines:
                x = ML
                if label:
                    c.setFont("Serif", SUP)
                    c.drawString(ML, ny + RISE * .8, label)
                    x = ML + sw(label, SUP) + 4
                c.setFont("Serif", NOTE)
                c.drawString(x, ny, text)
                ny -= NLEAD
            assert body_bottom > rule_y + 6, (page_no, body_bottom, rule_y)
        c.setFont("Serif", 9)
        c.drawCentredString(W / 2, MB - 24, str(page_no))
        c.showPage()
        page_no += 1

    # Greedy page fill
    split_done = False
    while pending_lines or carry:
        page_notes = []
        carry_lines = carry
        carry_from_prev = bool(carry)
        carry = []
        counter = 0
        placed = []
        while pending_lines:
            p, first, words = pending_lines[0]
            extra_gap = 0
            new_keys = [k for _, ks in words for k in ks if not k.startswith("?")
                        and not (variant == "endnote" and k in ENDNOTES)]
            trial = page_notes + [(label_for(counter + i), k) for i, k in enumerate(new_keys)]
            nlines = note_block(trial, carry_lines)
            need_notes = len(nlines) * NLEAD + (12 if nlines else 0)
            if variant == "endnote" and len(pending_lines) <= 3:
                # The last lines must leave room for the endnotes printed after them.
                need_notes += LEAD + 4 + NLEAD * sum(len(wrap(t, NOTE, TW, indent=14)) for t in ENDNOTES.values())
            if y - LEAD - extra_gap < MB + need_notes + 4:
                # Split a long note like TeX if this is the long one and the page has room for 3 lines.
                if new_keys and not split_done and NOTES[new_keys[-1]] and len(NOTES[new_keys[-1]]) > 300:
                    room = int((y - LEAD - MB - 16 - len(note_block(page_notes, carry_lines)) * NLEAD) // NLEAD)
                    full = note_block([(label_for(counter + len(new_keys) - 1), new_keys[-1])], [])
                    if room >= 3:
                        keep = full[:room]
                        carry = [t for _, _, t in full[room:]]
                        truth.setdefault("split", {"key": new_keys[-1], "page": page_no})
                        split_done = True
                        page_notes_lines = note_block(page_notes, carry_lines) + keep
                        _draw_line(c, y - LEAD, first, words, label_for, counter, variant)
                        for i, k in enumerate(new_keys):
                            page_notes.append((label_for(counter + i), k))
                            truth["notes"].append({"key": k, "label": label_for(counter + i), "page": page_no,
                                                   "text": NOTES[k]})
                        counter += len(new_keys)
                        pending_lines.pop(0)
                        y -= LEAD
                        placed.append(p)
                        finish_page(y, page_notes_lines, carry_from_prev)
                        y = top_of_page
                        break
                finish_page(y, note_block(page_notes, carry_lines), carry_from_prev)
                y = top_of_page
                break
            if first and placed:
                y -= 0  # indented paragraphs, no extra space
            _draw_line(c, y - LEAD, first, words, label_for, counter, variant)
            for i, k in enumerate(new_keys):
                page_notes.append((label_for(counter + i), k))
                truth["notes"].append({"key": k, "label": label_for(counter + i), "page": page_no,
                                       "text": NOTES[k]})
            counter += len(new_keys)
            for _, ks in words:
                for k in ks:
                    if k.startswith("?"):
                        truth["dangling"].append({"label": label_for(counter), "page": page_no})
            y -= LEAD
            placed.append(p)
            pending_lines.pop(0)
        else:
            # Ran out of body text: end of chapter.
            if variant == "endnote":
                y -= LEAD
                c.setLineWidth(0.5)
                c.line(ML, y, ML + 2 * inch, y)
                y -= NLEAD + 4
                for n, (key, text) in enumerate(ENDNOTES.items()):
                    for k, t in enumerate(wrap(text, NOTE, TW, indent=14)):
                        if k == 0:
                            c.setFont("Serif", SUP)
                            c.drawString(ML, y + RISE * .8, ROMAN[n])
                        c.setFont("Serif", NOTE)
                        c.drawString(ML + 14, y, t)
                        y -= NLEAD
                    truth["endnotes"].append({"label": ROMAN[n], "text": text})
            finish_page(y, note_block(page_notes, carry_lines), carry_from_prev)
            break
    # fix truth notes for the split one (recorded only when placed fully above)
    keys = {n["key"] for n in truth["notes"]}
    if "split" in truth and truth["split"]["key"] not in keys:
        k = truth["split"]["key"]
        truth["notes"].append({"key": k, "label": "?", "page": truth["split"]["page"], "text": NOTES[k]})
    anchors = {m[2]: m[1] for par in PARAS for m in re.finditer(r"(\S+?)\{(\??\w)\}", par)}
    for entry in truth["notes"]:
        entry["anchor"] = anchors[entry["key"]]
    for key, entry in zip(ENDNOTES, truth["endnotes"]):
        entry["key"], entry["anchor"] = key, anchors[key]
    for entry in truth["dangling"]:
        entry["anchor"] = next(a for k, a in anchors.items() if k.startswith("?"))
    c.save()
    (out_dir / f"{variant}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")


ENDNOTE_INDEX = {k: ROMAN[n] for n, k in enumerate(ENDNOTES)}


def _draw_line(c, baseline, first, words, label_for, counter, variant):
    x = ML + (BODY * 1.5 if first else 0)
    n = counter
    for i, (word, keys) in enumerate(words):
        if i:
            x += sw(" ", BODY)
        c.setFont("Serif", BODY)
        c.drawString(x, baseline, word)
        x += sw(word, BODY)
        for k in keys:
            if k.startswith("?"):
                label = label_for(n)  # printed, but its note is missing
            elif variant == "endnote" and k in ENDNOTES:
                label = ENDNOTE_INDEX[k]
            else:
                label = label_for(n)
                n += 1
            c.setFont("Serif", SUP)
            c.drawString(x + .3, baseline + RISE, label)
            x += sw(label, SUP) + .3


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
