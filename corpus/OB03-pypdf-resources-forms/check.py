"""Oracle for OB03-pypdf-resources-forms (GeoBase_NHNC1_Data_Model_UML_EN.pdf, run with --mock pseudo).

Source: py-pdf/pypdf resources/GeoBase_NHNC1_Data_Model_UML_EN.pdf - a real 19-page
Natural Resources Canada technical report exported from Microsoft Word 2010 (text layer,
Arial). Cover (GeoBase logo, bilingual French agency block, Canada wordmark), copyright
notice, revision-history table, TOC, abbreviations, numbered sections 1 Overview / 2 LRS /
2.1 / 3 Model / 3.1 ... 3.1.6.2 with prose, and 14 diagrams: Figure 1 (vector chart with
live labels), Figure 2 (vector package diagram), one raster UML picture (p9) and 11 Word
EMF UML class diagrams (p10-p19) drawn as vector boxes with hundreds of tiny live text
labels ("<<CodeList>>", "+ Pond = 9", "+ nid: DT_UUID", ...). Every page from iii on has
a running header "National Hydro Network, Data Model - Edition 1.0  2004-06" and footer
"GeoBase(R)  <folio>".

What a correct Windows app does (judged as the Czech reader of the output):
  * succeeds (ordinary digital Word report);
  * translates the body: >= 90% of the words of the text outside diagrams and outside the
    header/footer bands are present translated (pseudo mock: word + U+0161), and every
    numbered section heading and both figure captions are found translated;
  * keeps each diagram as ONE intact picture (14 large pictures, none twice) and does NOT
    also spill its labels into the prose: diagram-only vocabulary (words that occur in the
    source only inside a diagram) may appear outside the output's pictures at most 15 times
    (a fix that overlays translated labels inside the picture area is still accepted);
  * drops the running header/footer, or at least does not print them as body text/headings
    (<= 1 stray copy tolerated).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

import pymupdf

BODY_WORDS = """
national hydro network canada level data model edition gouvernement du canada ressources
naturelles canada centre canadien de la cartographie et observation de la terre service la
clientèle de géogratis téléphone canada et états unis télécopieur courriel geoginfo rncan gc ca
url www geogratis gc ca copyright notice her majesty the queen in right of canada department of
natural resources all rights reserved geobase revision history date version description
september draft first draft for discussion with nova scotia january draft second draft after
discussion with nova scotia and major review of the hydro network model through proposal of
options march alpha draft version after discussion and decisions made concerning nhnc scope and
content with nova scotia and british columbia july draft draft version after discussion and
decisions made concerning the detailed nhnc model and content with nova scotia british columbia
and the yukon meeting in victoria may december draft integration of uml model for both lrs and
segmented views of the nhnc february draft english review remove the uml model for the segmented
view may draft update from the march workshop comments august the object metadata attribute date
is renamed validity date in section and at all other parts referring to object metadata new
feature type value is added for inland water see section future work key word description table
of contents overview lrs lrs model model lrs model logical view hydro network hydro events
hydrographic toponymy external package metadata abbreviations lrm linear reference method lrs
linear reference system nhnc national hydro network canada level nid national identifier nrcan
natural resources canada terms and definitions overview the data model can and must extend
beyond the smallest common denominator obtained with the partners the model must therefore
contain two levels of information mandatory data black boxes and optional data grey boxes data
homogeneity will thereby be ensured by minimum set of data beyond the minimum level the model
serves as target for all partners over the years we will therefore work towards raising the
minimum and redefining new targets minimum content will be defined for attributive and geometric
data see figure specifications expansion figure specifications expansion lrs the linear
reference system lrs is considered the most viable approach for managing and distributing
geospatial information when several distinct organizations are involved distributed approach
this method makes it possible to divide standard spatial object into two parts the geometric and
attribute parts the geometric part network linear component in the nhnc describes the position
of the feature without describing its nature the attribute part or event describes specific
information observed along its linear geometric representation event information does not alter
the geometric representation in any way the event position is given relatively from the
beginning of the linear geometric representation point event is determined by specific location
while linear event is defined by starting and ending measurement several linear methods lrms can
be used they are not discussed in this document by using this approach we can share common
geometry while each application can add their set of attributes events in relationship with the
water network geometry lrs model four packages constitute the nhnc hydro network hydrographic
hydro events and metadata the hydro network package contains the set of classes that form the
linear network the hydrographic package contains the set of classes that form the graphical
representation of features related to the linear network the hydro event package contains
attributive information that are referenced to hydro network geometry the metadata package
contains information that describes the data themselves date accuracy and so on the portion of
toponymy associated to hydro feature data is part of the national toponymy model this model
associates geometries with official names and the classes used from the toponymy model are
described in an external package called toponymy for better understanding issues involving text
placement on paper or computer screen are excluded from consideration at this point model the
model presented below include descriptions of five packages including the description of
relationships between classes belonging to different packages and the toponymy external package
lrs model logical view hydro network hydro events point events line events hydrographic there
are implied associations with all hydrographic features and the hydro network could be defined
explicitly through spatial analysis hydrographic water areas hydrographic obstacle manmade
hydrographic toponymy external package metadata polygon metadata
""".split()
LABEL_ONLY = set("""
abandoned abstract according accuracyinterval acquisitiontechnique associationdate atposition
author bank boat boolean bound boundary breakwater canal char characteristics coastalisland
coastline code codelist completelycover compositecurve concernedfeatures conduit connected
constructed contiguous created creationmetadata curve dam datasetname dateinterval defines
definition delimiter delimitertype descriptiveevol descriptiveevolution dike direction
directionflag disappearing ditch dock element end endposition ends entity eventname exposed
externaid externalagency externalgeometryevent externalid externallineevent externalpointevent
falls faultline featurename featuretype fish flow flowdirection flowpropertyevent ford formed
gate global hydrographicentity hydrographicentityclassname hydrographicobstacleentity
hydrographicobstacleentitynid hydrographicobstaclelineentity hydrographicobstaclepointentity
hydrographicobstaclepolygonentity hydrography hydrojunction hydrolineevent hydropointevent
hydrotraversal inferred inlandwater inner int intermittent island islandnid isolated
junctiontype ladder lake landscape levee levelpriority limit linearevent lineevents liquid list
littoral lock manmadehydrographic manmadehydrographicentity manmadehydrographicentitynid
manmadehydrographiclineentity manmadehydrographicpointentity manmadehydrographicpolygonentity
manmadelineevent manmadepointevent manmadestatus manmadetype marinewaterbody massice maxscale
michelle minscale mountains name namedfeature namedlinefeature namedpointfeature
namedpolygonfeature navprovter networkcomponent networkflowtype networklinearelement
networklinearflow networkpointelement nhn nominalscale none nrn number objectmetadata
obstaclelineevent obstaclepointevent obstacletype operational opposite outer permanency
permanent phenomenon planimetricaccuracy pointevent pointevents poirier polygonmetadata polygons
pond positionexpression primary profile projectionofland provider provincename provterr quantity
ramp rapids reef references region relatednid reservoir resultantaltimetricaccuracy
resultantplanimetricaccuracy revisionmetadata ring river rocks same sandisland secondary
shipwreck shoreline shorelinewaterlevel singlelinewatercourse slip spatialdescriptiveevol
standardversion start startposition starts status stream surface surfaceboundary team tidal
toponymycollection traversal underseafeature unit unknown updated uses uuid
validitydateofgeometry waste waterbody waterbodynid waterboundaryentity waterboundaryfeatures
watercourse waterdefinition waterregion wharf working yes
""".split())
HEADINGS = ["1 Overview", "2 LRS", "2.1 LRS model", "3 Model", "3.1 LRS model", "3.1.1 Logical view",
            "3.1.2 Hydro network", "3.1.3 Hydro events", "3.1.3.1 Point Events", "3.1.3.2 Line Events",
            "3.1.4 Hydrographic", "3.1.4.1 Hydrographic Water Areas", "3.1.4.2 Hydrographic Obstacle",
            "3.1.4.3 Manmade Hydrographic", "3.1.5 Toponymy (external package)", "3.1.6 Metadata",
            "3.1.6.1 Polygon Metadata", "3.1.6.2 Object Metadata",
            "Figure 1 - Specifications expansion", "Figure 2 - Packages in the NHNC1 LRS model",
            "There are implied associations with all hydrographic features and the Hydro Network"]
DIAGRAMS = 14
WORD = re.compile(r"[^\W\d_]{2,}")

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
problems: list[str] = []


def done():
    if problems:
        print("FAIL OB03-pypdf-resources-forms [GeoBase_NHNC1_Data_Model_UML_EN.pdf]:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print("OK OB03-pypdf-resources-forms [GeoBase_NHNC1_Data_Model_UML_EN.pdf]")
    sys.exit(0)


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append("no Czech book: run failed with "
                    f"{exc.get('type')}({exc.get('code')}): {exc.get('detail') or exc.get('message')}"
                    " - an ordinary 19-page Word report must be translated")
    done()
out_path = report.get("output_pdf") or (report.get("output") or {}).get("path")
if not out_path or not Path(out_path).is_file():
    problems.append(f"success reported but output PDF missing: {out_path!r}")
    done()

doc = pymupdf.open(out_path)
pictures = []          # (page, rect) of large pictures
prose_words = []       # words printed outside any picture
texts = []
for i, page in enumerate(doc):
    rects = [pymupdf.Rect(info["bbox"]) for info in page.get_image_info()]
    pictures += [(i, r) for r in rects if min(r.width, r.height) >= 90]
    texts.append(unicodedata.normalize("NFC", page.get_text()))
    for w in page.get_text("words"):
        r = pymupdf.Rect(w[:4])
        centre = pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
        if not any(p.contains(centre) for p in rects):
            prose_words.append(unicodedata.normalize("NFC", w[4]))
full = "\n".join(texts)
if "\ufffd" in full:
    problems.append("output contains U+FFFD replacement characters")

# 1. body translated
flat = re.sub(r"\s+", " ", full)
translated = [w.casefold() for w in re.findall(r"([^\W\d_]{2,})\u0161", flat)]
pool: dict[str, int] = {}
for w in translated:
    pool[w] = pool.get(w, 0) + 1
hit = 0
for w in BODY_WORDS:
    if pool.get(w, 0) > 0:
        pool[w] -= 1
        hit += 1
if hit < 0.9 * len(BODY_WORDS):
    problems.append(f"only {hit}/{len(BODY_WORDS)} body words (outside diagrams/headers) appear translated")
seq = " " + " ".join(translated) + " "
missing = [h for h in HEADINGS
           if " " + " ".join(w.casefold() for w in re.findall(r"\b[^\W\d_]{2,}\b", h)) + " " not in seq]
if missing:
    problems.append(f"{len(missing)} section headings/captions not found translated: {missing[:5]}")

# 2. diagrams: once, as pictures, labels not spilled into prose
if len(pictures) != DIAGRAMS:
    problems.append(f"{len(pictures)} large pictures in the output, source has {DIAGRAMS} diagrams (each exactly once)")
leaked = [t for w in prose_words for t in WORD.findall(w.replace("\u0161", " ")) if t.casefold() in LABEL_ONLY]
if len(leaked) > 15:
    pages = sorted({i + 1 for i, t in enumerate(texts)
                    if any(x.casefold() in LABEL_ONLY for x in WORD.findall(t.replace("\u0161", " ")))})
    problems.append(f"UML diagram labels spilled into the prose: {len(leaked)} diagram-only words "
                    f"({len(set(x.casefold() for x in leaked))} distinct, e.g. {sorted(set(leaked))[:8]}) printed "
                    f"outside the pictures on output pages {pages} - the diagrams are already printed "
                    "with these labels, the reader gets pages of label salad")

# 3. running header/footer not printed as body text
# drop each output page's own trailing folio first, so the cover-page "GeoBase(R)" logo text
# followed by the Czech book's page number is not mistaken for a source footer
plain = re.sub(r"\s+", " ", "\n".join(re.sub(r"\s\d{1,3}\s*$", " ", t) for t in texts).replace("\u0161", ""))
headers = re.findall(r"Data Model\s*[\u2013-]\s*Edition 1\.0", plain)
footers = re.findall(r"GeoBase\s*\u00ae\s*(?:\d{1,2}|[ivx]{1,4})\b", plain)
if len(headers) > 1 or len(footers) > 1:
    problems.append(f"running header printed {len(headers)}x and footer 'GeoBase(R) <folio>' {len(footers)}x "
                    "as book text (e.g. 'CZ: GeoBase(R) 10' set as a heading)")
done()
