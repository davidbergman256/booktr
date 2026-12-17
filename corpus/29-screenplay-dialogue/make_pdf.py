"""Generate the 29-screenplay-dialogue corpus PDFs (synthetic, deterministic).

var_a.pdf  feature screenplay as exported by screenwriting software (Final
           Draft / WriterDuet "Save as PDF"): US Letter, embedded Courier-
           metric monospace 12 pt, title page, FADE IN:, scene headings,
           action, centred CHARACTER cues with extensions (V.O.)/(O.S.)/
           (CONT'D), parentheticals on their own lines, narrow dialogue
           column, right-aligned transitions (CUT TO:), dual dialogue (two
           speeches side by side), a speech broken across a page with
           (MORE) / NAME (CONT'D), page numbers "N." at top right.
var_b.pdf  stage play in acting-edition style: Liberation Serif, centred
           ALL-CAPS character names, speeches at full width, italic stage
           directions in parentheses (own indented paragraphs and inline
           inside speeches), ACT / Scene headings, a cast list.
var_c.pdf  shooting script of var_a's story: as var_a plus scene numbers in
           both margins, revision asterisks in the right margin, a coloured
           revision header and (CONTINUED) / CONTINUED: at scene page breaks.

Each var_X.json is the ground truth: ordered units
{kind, text, speaker?, dual?} where kind is one of
title, front, transition, scene, action, cue, paren, speech, direction, act.
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

from reportlab.lib.colors import Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONTS = Path("/usr/share/fonts/truetype/liberation")
pdfmetrics.registerFont(TTFont("CourierPrime", str(FONTS / "LiberationMono-Regular.ttf")))
pdfmetrics.registerFont(TTFont("CourierPrimeBold", str(FONTS / "LiberationMono-Bold.ttf")))
pdfmetrics.registerFont(TTFont("Serif", str(FONTS / "LiberationSerif-Regular.ttf")))
pdfmetrics.registerFont(TTFont("SerifItalic", str(FONTS / "LiberationSerif-Italic.ttf")))
pdfmetrics.registerFont(TTFont("SerifBold", str(FONTS / "LiberationSerif-Bold.ttf")))

W, H = 612, 792
LH = 12  # 6 lines per inch
TOP = H - 72
BOTTOM = 72
X_ACTION, X_DIALOGUE, X_PAREN, X_CUE, X_RIGHT = 108, 180, 223, 266, 540

# ---------------------------------------------------------------- the story
SCRIPT = [
    ("transition_left", "FADE IN:"),
    ("scene", "EXT. HARBOUR FERRY TERMINAL - NIGHT"),
    ("action", "Rain needles the floodlights. A single ferry, the ST. AGNES, idles against the pier, "
               "her engines coughing grey smoke into the dark."),
    ("action", "MARTA KOWALSKI (60s, oilskin coat, a suitcase held together with string) hurries "
               "along the wet planks. She stops at the ticket booth."),
    ("dialogue", "MARTA", None, ["Is this the last crossing tonight? I was told there would be one more "
                                 "after midnight, but the timetable has been torn down."]),
    ("action", "Behind the glass, the TICKET CLERK (20s, headphones around his neck) does not look up "
               "from his phone."),
    ("dialogue", "TICKET CLERK", None, ["Last one. Captain says she leaves when she leaves."]),
    ("dialogue", "MARTA", "(pressing a coin to the glass)",
     ["Then I will wait for her. I have waited thirty years for this boat, and a little more rain "
      "will not hurt me now."]),
    ("dialogue", "OLD CAPTAIN (O.S.)", None, ["All aboard who are coming aboard!"]),
    ("action", "Marta turns. On the gangway stands the OLD CAPTAIN (70s, white beard, a lantern "
               "swinging from one fist). Their eyes meet. Something passes between them."),
    ("dialogue", "MARTA", "(barely a whisper)", ["Tomas?"]),
    ("scene", "INT. ST. AGNES - PASSENGER SALOON - CONTINUOUS"),
    ("dialogue", "OLD CAPTAIN", "(quietly)",
     ["She came to the harbour the morning you left. She told me you had married a doctor in "
      "Gdansk and that you never wanted to see me again. I believed her, because I was young and "
      "proud and very stupid. I sailed south that same week and did not come back for eleven "
      "years. By then the house was sold and nobody would tell me where you had gone. I asked at "
      "every church in the county. I asked the postman, the baker, the priest. I even asked your "
      "sister, who slammed the door in my face and set the dog on me. So I stopped asking. I took "
      "this old boat because it crosses the only water you ever loved, and I told myself that one "
      "day you would buy a ticket."]),
    ("action", "Marta sits heavily on a bench. She opens the suitcase. Inside: a bundle of letters, "
               "yellowed, tied with the same string."),
    ("dual",
     ("MARTA", None, ["You never wrote. Not one letter in all those years, not even when my "
                      "father died."]),
     ("OLD CAPTAIN", None, ["I wrote every week. Your mother burned them before you could read "
                            "a single line."])),
    ("action", "Silence. The engines shudder. The deck tilts as the ferry pulls away from the pier."),
    ("dialogue", "MARTA", None, ["She did not burn all of them."]),
    ("dialogue", "MARTA (V.O.)", None, ["I found them in her attic the week she died. Two hundred "
                                        "and twelve letters. I read every one on the train."]),
    ("action", "The Old Captain finally turns around. His hands are shaking."),
    ("dialogue", "OLD CAPTAIN", "(beat)", ["Then you know.", "(he sits beside her)",
                                           "You know everything I could never say out loud."]),
    ("transition", "DISSOLVE TO:"),
    ("scene", "EXT. ST. AGNES - OPEN DECK - DAWN"),
    ("action", "The rain has stopped. A pale sun rises over a flat grey sea. Marta and the Old "
               "Captain stand at the rail, the bundle of letters between them."),
    ("dialogue", "MARTA", None, ["Where does this boat go after the island?"]),
    ("dialogue", "OLD CAPTAIN", None, ["Nowhere. It comes back."]),
    ("dialogue", "MARTA", "(smiling for the first time)", ["Good. Then we have time."]),
    ("action", "She unties the string. One by one, she begins to read the letters aloud as gulls "
               "wheel above the wake."),
    ("transition", "FADE OUT."),
    ("end", "THE END"),
]


def wrap(text: str, chars: int) -> list[str]:
    return textwrap.wrap(text, chars, break_long_words=False, break_on_hyphens=False)


class Screenplay:
    """Lay out SCRIPT on Letter pages like screenwriting software."""

    def __init__(self, path: Path, shooting: bool):
        self.c = canvas.Canvas(str(path), pagesize=(W, H), pageCompression=1)
        self.c.setTitle("THE LAST FERRY - Draft 3" if not shooting else "LAST_FERRY_SHOOTING_BLUE.fdx")
        self.c.setAuthor("Hana Novak")
        self.c.setCreator("Final Draft 13")
        self.shooting = shooting
        self.page = 1
        self.y = TOP
        self.units: list[dict] = []
        self.scene_no = 0
        self.in_scene = False
        self.starred = {3, 9, 17, 24, 31}
        self.line_count = 0

    # -- primitives
    def font(self, bold=False):
        self.c.setFont("CourierPrimeBold" if bold else "CourierPrime", 12)

    def text(self, x, s, bold=False, right=False):
        self.font(bold)
        if right:
            self.c.drawRightString(x, self.y, s)
        else:
            self.c.drawString(x, self.y, s)

    def star(self):
        self.line_count += 1
        if self.shooting and self.line_count in self.starred:
            self.font()
            self.c.drawString(564, self.y, "*")

    def new_page(self, continued_scene: bool):
        if self.shooting and continued_scene:
            self.font()
            self.c.drawRightString(X_RIGHT, BOTTOM - LH, "(CONTINUED)")
        self.c.showPage()
        self.page += 1
        self.y = TOP
        self.header()
        if self.shooting and continued_scene:
            self.font()
            self.c.drawString(72, self.y, f"{self.scene_no}")
            self.c.drawString(X_ACTION, self.y, "CONTINUED:")
            self.c.drawString(X_RIGHT + 12, self.y, f"{self.scene_no}")
            self.y -= 2 * LH

    def header(self):
        self.font()
        if self.page >= 3:
            self.c.drawRightString(X_RIGHT, H - 36, f"{self.page - 1}.")
        if self.shooting:
            self.c.setFillColor(Color(0.1, 0.2, 0.7))
            self.c.drawString(X_ACTION, H - 36, "BLUE Revision - 12/03/26")
            self.c.setFillColor(Color(0, 0, 0))

    def room(self, lines: int) -> bool:
        return self.y - (lines - 1) * LH >= BOTTOM

    def need(self, lines: int):
        if not self.room(lines):
            self.new_page(self.in_scene)

    def gap(self):
        self.y -= LH

    # -- elements
    def title_page(self):
        c = self.c
        self.font()
        y = 480
        for s in ("THE LAST FERRY",):
            c.drawCentredString(W / 2, y, s)
            self.units.append({"kind": "title", "text": s})
        y -= 3 * LH
        for s in ("Written by", "", "Hana Novak"):
            if s:
                c.drawCentredString(W / 2, y, s)
                self.units.append({"kind": "front", "text": s})
            y -= LH
        y = 150
        for s in (("Draft 3 - March 2026" if not self.shooting else "Shooting Script - Blue Revision"),
                  "Lighthouse Pictures", "14 Quay Street, Leith", "+44 131 555 0199"):
            c.drawString(X_ACTION, y, s)
            self.units.append({"kind": "front", "text": s})
            y -= LH
        c.showPage()
        self.page += 1
        self.header()

    def lines(self, x, rows, bold=False):
        for r in rows:
            self.text(x, r, bold)
            self.star()
            self.y -= LH

    def scene(self, s):
        self.need(4)
        self.scene_no += 1
        self.in_scene = True
        if self.shooting:
            self.font()
            self.c.drawString(72, self.y, f"{self.scene_no}")
            self.c.drawString(X_RIGHT + 12, self.y, f"{self.scene_no}")
        self.text(X_ACTION, s)
        self.y -= LH
        self.gap()
        self.units.append({"kind": "scene", "text": s})

    def action(self, s):
        rows = wrap(s, 61)
        self.need(min(len(rows), 2))
        if not self.room(len(rows)):
            # split action at line level (software splits at sentence end)
            fit = int((self.y - BOTTOM) / LH) + 1
            self.lines(X_ACTION, rows[:fit])
            self.new_page(self.in_scene)
            self.lines(X_ACTION, rows[fit:])
        else:
            self.lines(X_ACTION, rows)
        self.gap()
        self.units.append({"kind": "action", "text": s})

    def transition(self, s, left=False):
        self.need(2)
        if left:
            self.text(X_ACTION, s)
        else:
            self.text(X_RIGHT, s, right=True)
        self.y -= LH
        self.gap()
        self.units.append({"kind": "transition", "text": s})
        if not left:
            self.in_scene = False

    def dialogue(self, cue, paren, parts):
        # parts: speech strings, with "(...)" strings as mid-speech parentheticals
        speaker = cue.split(" (")[0]
        blocks = []
        if paren:
            blocks.append(("paren", paren))
        for p in parts:
            blocks.append(("paren" if p.startswith("(") else "speech", p))
        rendered = []  # (kind, row_text, unit_index)
        units = [{"kind": "cue", "text": cue, "speaker": speaker}]
        for kind, s in blocks:
            rows = wrap(s, 25 if kind == "paren" else 35)
            units.append({"kind": kind, "text": s, "speaker": speaker})
            for r in rows:
                rendered.append((kind, r, len(units) - 1))
        self.need(3)
        self.text(X_CUE, cue)
        self.y -= LH
        self.units.append(units[0])
        avail = int((self.y - BOTTOM) / LH) + 1
        if len(rendered) <= avail:
            for kind, r, _ in rendered:
                self.text(X_PAREN if kind == "paren" else X_DIALOGUE, r)
                self.star()
                self.y -= LH
            self.units.extend(units[1:])
        else:
            # break the speech at a sentence end that fits, add (MORE) / CONT'D
            cut = avail - 1
            while cut > 1 and not rendered[cut - 1][1].endswith((".", "?", "!")):
                cut -= 1
            if cut <= 2:  # no sentence end fits: break mid-sentence
                cut = avail - 1
            first, rest = rendered[:cut], rendered[cut:]
            for kind, r, _ in first:
                self.text(X_PAREN if kind == "paren" else X_DIALOGUE, r)
                self.star()
                self.y -= LH
            self.text(X_CUE, "(MORE)")
            self.new_page(self.in_scene)
            self.text(X_CUE, f"{speaker} (CONT'D)")
            self.y -= LH
            for kind, r, _ in rest:
                self.text(X_PAREN if kind == "paren" else X_DIALOGUE, r)
                self.star()
                self.y -= LH
            # truth: the speech unit split in two at the page turn
            for u in units[1:]:
                if u["kind"] != "speech":
                    self.units.append(u)
                    continue
                n = units.index(u)
                a = " ".join(r for _, r, i in first if i == n)
                b = " ".join(r for _, r, i in rest if i == n)
                if a:
                    self.units.append(dict(u, text=a, split="before_page_turn"))
                if b:
                    self.units.append(dict(u, text=b, split="after_page_turn"))
        self.gap()

    def dual(self, left, right):
        cols = []
        for (cue, paren, parts), x0 in ((left, X_ACTION), (right, 324)):
            rows = [(x0 + 60, cue)]
            for p in parts:
                rows += [(x0, r) for r in wrap(p, 24)]
            cols.append(rows)
            speaker = cue.split(" (")[0]
            self.units.append({"kind": "cue", "text": cue, "speaker": speaker, "dual": True})
            self.units.append({"kind": "speech", "text": " ".join(parts), "speaker": speaker, "dual": True})
        n = max(len(c) for c in cols)
        self.need(n)
        y0 = self.y
        for rows in cols:
            self.y = y0
            for x, r in rows:
                self.text(x, r)
                self.y -= LH
        self.y = y0 - n * LH
        self.gap()

    def build(self, script):
        self.title_page()
        for el in script:
            kind = el[0]
            if kind == "transition_left":
                self.transition(el[1], left=True)
            elif kind == "transition":
                self.transition(el[1])
            elif kind == "scene":
                self.scene(el[1])
            elif kind == "action":
                self.action(el[1])
            elif kind == "dialogue":
                self.dialogue(el[1], el[2], el[3])
            elif kind == "dual":
                self.dual(el[1], el[2])
            elif kind == "end":
                self.need(2)
                self.c.drawCentredString(W / 2, self.y, el[1])
                self.units.append({"kind": "transition", "text": el[1]})
        self.c.showPage()
        self.c.save()
        return self.units


# ------------------------------------------------------------ the stage play
PLAY = [
    ("act", "ACT ONE"),
    ("act", "Scene 1"),
    ("direction", "(A lighthouse keeper's kitchen on a small island. Evening. A storm outside. A table, "
                  "two chairs, a stove with a kettle. A radio crackles on the dresser. EDITH, sixty, "
                  "sits mending a net. The door bangs open and JONAH, her son, thirty, enters, "
                  "soaked to the skin.)"),
    ("speech", "JONAH", "The boat's gone. The mooring line snapped clean through."),
    ("speech", "EDITH", "Then you'll have to stay the night. (She does not look up from the net.) "
                        "There's soup on the stove and your old bed is made."),
    ("speech", "JONAH", "I didn't come back to stay, Mother. I came back to sell the light."),
    ("direction", "(A long pause. EDITH puts the net down.)"),
    ("speech", "EDITH", "Sell it. To whom? The gulls?"),
    ("speech", "JONAH", "The trust has a buyer. A hotel company. They want to turn the tower into "
                        "a suite for honeymooners. Forty thousand pounds, Mother. Enough for a flat "
                        "in town, near the hospital, near me."),
    ("speech", "EDITH", "(rising) Your father kept this light burning for thirty-one years. Not one "
                        "night dark. Not one ship lost on the reef while he was keeper."),
    ("speech", "JONAH", "Father is dead. And the light has been automatic since nineteen ninety-eight."),
    ("direction", "(EDITH crosses to the window. Lightning. She stands very still.)"),
    ("speech", "EDITH", "Automatic. (Beat.) Do you know what automatic means out here? It means "
                        "nobody watching. It means a bulb that fails on a Tuesday and a boy from the "
                        "mainland who comes to change it on a Friday."),
    ("speech", "JONAH", "(softening) Mum."),
    ("speech", "EDITH", "Don't."),
    ("direction", "(The radio crackles: a garbled voice, a ship's call sign. They both freeze.)"),
    ("speech", "RADIO", "Mayday, mayday, mayday. This is the fishing vessel Morning Star. We have "
                        "lost power two miles west of the reef."),
    ("direction", "(EDITH is already pulling on her oilskin. JONAH stares at her, then at the "
                  "door.)"),
    ("speech", "EDITH", "Well? Are you going to stand there, or are you going to help me?"),
    ("direction", "(Blackout.)"),
    ("act", "Scene 2"),
    ("direction", "(The same. Dawn. The storm has passed. JONAH sits at the table, wrapped in a "
                  "blanket. EDITH pours tea.)"),
    ("speech", "JONAH", "Six men. If the lamp had been dark they would have hit the reef."),
    ("speech", "EDITH", "I know."),
    ("speech", "JONAH", "(after a moment) I'll ring the trust in the morning. I'll tell them the "
                        "light is not for sale."),
    ("direction", "(EDITH sets the teapot down. She allows herself the smallest smile.)"),
    ("speech", "EDITH", "Drink your tea."),
    ("direction", "(Lights fade.)"),
    ("act", "END OF PLAY"),
]

CAST = [("EDITH", "a lighthouse keeper's widow, sixty"),
        ("JONAH", "her son, thirty"),
        ("RADIO", "the voice of a fishing skipper, heard only")]


def play_pdf(path: Path) -> list[dict]:
    from reportlab.lib.pagesizes import A5
    pw, ph = A5
    c = canvas.Canvas(str(path), pagesize=A5, pageCompression=1)
    c.setTitle("The Keeper")
    c.setAuthor("Hana Novak")
    c.setCreator("Microsoft Word for Microsoft 365")
    units: list[dict] = []
    left, right = 48, pw - 48
    size, lead = 10.5, 13.5
    state = {"y": ph - 60, "page": 1}

    def newpage():
        c.setFont("Serif", 9)
        c.drawCentredString(pw / 2, 30, str(state["page"]))
        c.showPage()
        state["page"] += 1
        state["y"] = ph - 60

    def need(n):
        if state["y"] - n * lead < 50:
            newpage()

    def wrap_w(text, font, width):
        words, rows, cur = text.split(), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if pdfmetrics.stringWidth(t, font, size) > width and cur:
                rows.append(cur)
                cur = w
            else:
                cur = t
        if cur:
            rows.append(cur)
        return rows

    # title page
    c.setFont("SerifBold", 22)
    c.drawCentredString(pw / 2, ph - 200, "THE KEEPER")
    units.append({"kind": "title", "text": "THE KEEPER"})
    c.setFont("SerifItalic", 12)
    c.drawCentredString(pw / 2, ph - 230, "A Play in One Act")
    units.append({"kind": "front", "text": "A Play in One Act"})
    c.setFont("Serif", 12)
    c.drawCentredString(pw / 2, ph - 260, "by Hana Novak")
    units.append({"kind": "front", "text": "by Hana Novak"})
    c.showPage()
    state["page"] += 1
    # cast list
    c.setFont("SerifBold", 12)
    c.drawCentredString(pw / 2, state["y"], "CHARACTERS")
    units.append({"kind": "act", "text": "CHARACTERS"})
    state["y"] -= 2 * lead
    for name, desc in CAST:
        c.setFont("Serif", size)
        c.drawString(left + 20, state["y"], name)
        c.setFont("SerifItalic", size)
        c.drawString(left + 90, state["y"], desc)
        units.append({"kind": "cast", "text": f"{name} {desc}", "speaker": name})
        state["y"] -= lead
    state["y"] -= lead
    c.setFont("SerifItalic", size)
    for r in wrap_w("The action takes place in the kitchen of a lighthouse on a small island "
                    "off the coast of Scotland. The present day.", "SerifItalic", right - left - 40):
        c.drawString(left + 20, state["y"], r)
        state["y"] -= lead
    units.append({"kind": "direction", "text": "The action takes place in the kitchen of a lighthouse on "
                  "a small island off the coast of Scotland. The present day."})
    newpage()

    for el in PLAY:
        if el[0] == "act":
            need(3)
            state["y"] -= lead / 2
            c.setFont("SerifBold", 12)
            c.drawCentredString(pw / 2, state["y"], el[1])
            state["y"] -= 2 * lead
            units.append({"kind": "act", "text": el[1]})
        elif el[0] == "direction":
            rows = wrap_w(el[1], "SerifItalic", right - left - 60)
            need(len(rows))
            c.setFont("SerifItalic", size)
            for r in rows:
                c.drawString(left + 60, state["y"], r)
                state["y"] -= lead
            state["y"] -= lead / 2
            units.append({"kind": "direction", "text": el[1]})
        else:
            _, name, speech = el
            # tokens: italic for parenthesised runs
            import re
            pieces = re.split(r"(\([^)]*\))", speech)
            words = []
            for p in pieces:
                if not p.strip():
                    continue
                font = "SerifItalic" if p.startswith("(") else "Serif"
                words += [(w, font) for w in p.split()]
            rows, cur, width = [], [], 0.0
            for w, f in words:
                ww = pdfmetrics.stringWidth(w + " ", f, size)
                if width + ww > right - left and cur:
                    rows.append(cur)
                    cur, width = [], 0.0
                cur.append((w, f))
                width += ww
            if cur:
                rows.append(cur)
            need(len(rows) + 1)
            c.setFont("Serif", size)
            c.drawCentredString(pw / 2, state["y"], name)
            state["y"] -= lead
            for row in rows:
                x = left
                for w, f in row:
                    c.setFont(f, size)
                    c.drawString(x, state["y"], w)
                    x += pdfmetrics.stringWidth(w + " ", f, size)
                state["y"] -= lead
            state["y"] -= lead / 2
            units.append({"kind": "cue", "text": name, "speaker": name})
            units.append({"kind": "speech", "text": speech, "speaker": name})
    newpage()
    c.save()
    return units


def main():
    for name, shooting in (("var_a", False), ("var_c", True)):
        units = Screenplay(HERE / f"{name}.pdf", shooting).build(SCRIPT)
        (HERE / f"{name}.json").write_text(json.dumps({"units": units}, indent=1, ensure_ascii=False), "utf-8")
    units = play_pdf(HERE / "var_b.pdf")
    (HERE / "var_b.json").write_text(json.dumps({"units": units}, indent=1, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main()
