"""Generate clean native-text English PDFs written in a terse, telegraphic
register (sea log, bird field guide, recipe notebook) as produced by
Word "Save as PDF". Prose is plain English, but almost every paragraph avoids
the function words BookTr's copied-English detector keys on, so an echoing
model (output == English input) is not recognised as untranslated.

Run: /home/user/harden/toolsvenv/bin/python make_pdf.py
Writes var_a.pdf, var_b.pdf, var_c.pdf and var_*.json (paragraph truth).
"""
import json
import re
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, PageBreak

HERE = Path(__file__).resolve().parent
FONTS = "/usr/share/fonts/truetype/crosextra"
pdfmetrics.registerFont(TTFont("Carlito", f"{FONTS}/Carlito-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Carlito-Bold", f"{FONTS}/Carlito-Bold.ttf"))

GRAMMAR = set("""
the an their them this those these which they with his her there where when him
had has have been being would could will should shall must can may she he is was
were are did not do you your and but from into for that through out
on at of by in to as it about after said no we what who all then how why just
""".split())

H = ParagraphStyle("h", fontName="Carlito-Bold", fontSize=15, leading=19, spaceBefore=10, spaceAfter=8)
T = ParagraphStyle("t", fontName="Carlito-Bold", fontSize=24, leading=30, spaceAfter=18)
B = ParagraphStyle("b", fontName="Carlito", fontSize=11.5, leading=15, spaceAfter=9)

SEA_LOG = ("Schooner Marigold: Sea Log, 1907", [
    ("12 May 1907", [
        "Wind SW, fresh breeze. Heavy swell westward. Weighed anchor 0600; cleared harbour mouth before 0730 under reefed mainsail.",
        "Barometer steady, 29.8 inches. Sky overcast, visibility fair. Course set WNW toward Fastnet light.",
        "Cook down sick; mate took galley duty. Supper: salt pork, ship biscuit, strong tea. Crew cheerful despite rain squalls.",
        "Midnight: wind backing south. Shortened sail, double watch posted. Lamps trimmed, bilge pumped dry.",
    ]),
    ("13 May 1907", [
        "Dawn grey, sea moderate. Sighted a steamer far off starboard bow, hull down, heading east. Exchanged no signals.",
        "Noon sight: latitude 51 degrees 02 minutes north. Logged 142 miles since departure. Good progress.",
        "Afternoon calm. Sails slatting, boom lashed. Men mending canvas, splicing worn halyards, scraping rust off anchor chain.",
        "Evening breeze freshening again. Flying jib set. Porpoises playing alongside near sunset, a fine sight.",
    ]),
    ("14 May 1907", [
        "Gale rising overnight. Hove to under storm trysail until first light. Green water over foredeck twice; one dory stove.",
        "Young Harris hurt, wrist sprained, now resting below. Bandaged, given rum ration early.",
        "Wind easing past noon. Resumed course WNW. Damage: dory lost, two sheets parted, galley stove cracked.",
        "Fresh water check: four casks full, one half. Rationing begun as precaution. Morale steady.",
    ]),
    ("15 May 1907", [
        "Fine morning, blue sky, long easy swell. Every stitch drawn. Speed seven knots, sometimes eight.",
        "Whales spouting ahead, perhaps six or more. Passed well clear. Harris better, back up on deck.",
        "Repaired galley stove using sheet copper. Hot dinner again: pea soup, fresh bread, tinned peaches.",
        "Captain pleased. Expect landfall Newfoundland inside eleven days if weather holds.",
    ]),
    ("16 May 1907", [
        "Fog dense since dawn. Foghorn sounded every two minutes. Lookout doubled, speed reduced.",
        "Iceberg reported 1015, close aboard port side, very large, grey-white, glistening. Altered course two points north.",
        "Fog lifting toward evening. Ice field visible southward, wide, broken. Keeping well clear overnight.",
        "Temperature falling sharply. Extra blankets issued. Galley fire kept going till dawn.",
    ]),
    ("17 May 1907", [
        "Clear cold morning. Ice astern, sea open ahead. Course restored WNW.",
        "Sounding taken: ninety fathoms, grey sand, broken shell. Banks near.",
        "Fishing schooners sighted, three, maybe four, anchored, dories out. Gulls everywhere.",
        "Final entry this passage: ship sound, crew well, spirits high. Landfall expected soon.",
    ]),
])

FIELD_GUIDE = ("Garden Birds: Pocket Field Guide", [
    ("Robin", [
        "Size 14 cm. Plump, upright, orange-red face plus breast edged pale grey. Upperparts olive brown. Sexes alike.",
        "Habitat: gardens, parks, hedgerows, woodland edges. Often tame, perching near gardeners hoping worms turn up.",
        "Voice: sweet, wistful warble, heard year-round, even night-time near streetlights. Alarm: sharp 'tic'.",
        "Similar species: Redstart (rusty tail, shy). Juvenile Robin spotted brown, lacking red breast.",
    ]),
    ("Blackbird", [
        "Size 25 cm. Male glossy black, bright orange-yellow bill, yellow eye-ring. Female dark brown, faintly mottled breast.",
        "Habitat: lawns, shrubberies, orchards, open woodland. Feeds running across grass, pausing, head cocked.",
        "Voice: rich, mellow, fluting song, usually dusk or dawn. Loud rattling alarm when disturbed.",
        "Nest: neat cup lined mud, hidden low inside hedge or ivy. Three or four eggs, blue-green, freckled.",
    ]),
    ("Blue Tit", [
        "Size 11.5 cm. Small, lively, blue crown, white cheeks, black eye-stripe, yellow underparts, greenish back.",
        "Habitat: gardens, deciduous woodland. Acrobatic feeder, hanging upside-down beneath twigs or nut feeders.",
        "Voice: high 'tsee-tsee-tsu-hu-hu' trill; scolding churr. Very vocal during spring.",
        "Readily uses nest boxes, hole size 25 mm. Large broods, eight or ten chicks typical.",
    ]),
    ("House Sparrow", [
        "Size 14.5 cm. Male grey crown, chestnut nape, black bib, pale cheeks. Female plain buff-brown, streaked back.",
        "Habitat: towns, villages, farmyards. Sociable, noisy flocks, dust-bathing beside paths.",
        "Voice: constant chirping, cheeping chatter. No true song.",
        "Numbers declining sharply across many cities. Dense hedges, insect-rich gardens help greatly.",
    ]),
    ("Wren", [
        "Size 9.5 cm. Tiny, round, warm brown, finely barred, short tail usually cocked upright. Thin bill.",
        "Habitat: almost anywhere offering dense low cover: gardens, woodland, cliffs, moorland.",
        "Voice: astonishingly loud, fast, trilling song ending a rattle. Hard 'tek' calls.",
        "Hard winters hit Wren populations badly. Roosting together inside nest boxes keeps small bodies warm.",
    ]),
    ("Goldfinch", [
        "Size 12 cm. Red face, black-white head pattern, broad golden wing bar, pale buff body.",
        "Habitat: gardens, wasteland, orchards. Loves thistle, teasel, sunflower heart feeders.",
        "Voice: liquid, tinkling twitter, often given flying. Flocks called a 'charm'.",
        "Increasingly common garden visitor. Nyjer seed feeders attract small groups quickly.",
    ]),
])

RECIPES = ("Grandma Ellen's Kitchen Notebook", [
    ("Pancakes", [
        "Ingredients: 250 g plain flour, 2 eggs, pinch salt, 300 ml milk, butter or oil frying.",
        "Whisk eggs, milk, salt together. Sift flour over, beat until smooth, lump-free. Rest batter half an hour.",
        "Heat heavy pan, grease lightly, pour thin layer, tilt pan quickly. Cook until edges lift, flip once.",
        "Serve warm, sugar plus lemon, or apricot jam. Makes twelve. Leftover batter keeps one day, covered, chilled.",
    ]),
    ("Potato Soup", [
        "Ingredients: 1 kg floury potatoes, 2 carrots, 1 onion, 2 garlic cloves, 1.5 litres stock, marjoram, caraway.",
        "Peel, dice vegetables. Fry onion gently, butter, until soft, golden. Add garlic, stir one minute.",
        "Pour over stock, add potatoes, carrots, caraway. Simmer twenty minutes, lid on, until tender.",
        "Season well: salt, pepper, generous marjoram. Mash a few pieces, thickening broth. Dried mushrooms optional.",
    ]),
    ("Apple Strudel", [
        "Ingredients: 1 pack puff pastry, 1 kg tart apples, 100 g sugar, cinnamon, raisins, walnuts, breadcrumbs, butter.",
        "Preheat oven 190 °C. Peel, core, slice apples thinly. Mix sugar, cinnamon, raisins, chopped walnuts.",
        "Roll pastry thin. Scatter toasted breadcrumbs, spread apple mixture evenly, roll up tightly, seam underneath.",
        "Brush melted butter, bake forty minutes until deep golden. Dust icing sugar. Best served still warm, whipped cream.",
    ]),
    ("Christmas Biscuits", [
        "Ingredients: 300 g flour, 200 g butter, 100 g icing sugar, 2 yolks, lemon zest, vanilla.",
        "Rub butter into flour quickly, cold hands. Add sugar, yolks, zest, vanilla. Knead briefly, wrap, chill overnight.",
        "Roll dough 3 mm thick, cut stars, hearts, moons. Bake 170 °C, eight or nine minutes, barely coloured.",
        "Sandwich pairs using redcurrant jam. Store tin, layered paper. Flavour improves over several days.",
    ]),
    ("Plum Dumplings", [
        "Ingredients: 500 g cooked potatoes, 150 g flour, 1 egg, salt, 12 ripe plums, sugar cubes, poppy seed, melted butter.",
        "Mash potatoes while warm; cool. Knead quickly using flour, egg, salt. Dough soft, slightly sticky.",
        "Stone plums, push one sugar cube inside each. Wrap dough round every plum, sealing well.",
        "Simmer salted water ten minutes, dumplings floating. Drain, roll ground poppy seed, sugar, drizzle butter.",
    ]),
])


def check(text):
    words = re.findall(r"[^\W\d_]+", text.casefold())
    return sorted(GRAMMAR.intersection(words))


def build(name, spec, producer):
    title, sections = spec
    path = HERE / f"{name}.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2.5 * cm, rightMargin=2.5 * cm,
                            topMargin=2.5 * cm, bottomMargin=2.5 * cm, title=title,
                            author="E. Whitlock", creator="Microsoft\u00ae Word for Microsoft 365",
                            producer=producer)
    story = [Paragraph(title, T)]
    truth = {"title": title, "headings": [], "paragraphs": []}
    worst = 0
    for i, (head, paras) in enumerate(sections):
        if i and i % 2 == 0:
            story.append(PageBreak())
        story.append(Paragraph(head, H))
        truth["headings"].append(head)
        for p in paras:
            hits = check(p)
            worst = max(worst, len(hits))
            assert len(hits) <= 1, (p, hits)
            story.append(Paragraph(p, B))
            truth["paragraphs"].append(p)
        story.append(Spacer(1, 6))
    assert len(check(title)) <= 1, title
    doc.build(story)
    (HERE / f"{name}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False))
    print(name, path.stat().st_size, "max grammar words/para:", worst)


if __name__ == "__main__":
    prod = "Microsoft\u00ae Word for Microsoft 365"
    build("var_a", SEA_LOG, prod)
    build("var_b", FIELD_GUIDE, prod)
    build("var_c", RECIPES, prod)
