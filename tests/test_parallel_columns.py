"""A parallel text: Czech in the left column, English in the right (corpus FB10).

A Czech/English reader sets each paragraph pair side by side, and both
halves of a pair go on at the top of the next page's columns. Read page by
page, column after column, the languages interleaved: the English paragraph
broken at the page foot was joined to the Czech column's continuation
overleaf, and the chapters of both languages alternated, so English chapter
text sat under the Czech heading of the next chapter. The running head on
every page but the title page of the short reader was printed as text.
Each language must be read as its own continuous text. The fixture is set
with Typst as a two-column grid whose rows break across pages.
"""
import json
import re

import typst

from booktr.engine import ingest
from booktr.engine.segment import build_book

HEAD = "Mlynářova dcera / The Miller's Daughter"
CS_WORDS = ["mlynář", "řeka", "kolo", "večer", "chalupa", "strýc", "dívka", "cesta", "les", "most"]
CS_VERBS = ["tiše čekal", "dlouho mlčel", "přešla přes", "viděla", "zavřel", "hledala", "slyšel"]
CS_TAILS = ["u studené řeky", "za tmavým lesem", "když se stmívalo", "a nikdo nic neřekl",
            "před první zimou", "s lucernou v ruce", "na staré lavici"]
EN_WORDS = ["the miller", "the river", "the wheel", "the evening", "the cottage", "her uncle", "the girl",
            "the road", "the forest", "the bridge"]
EN_VERBS = ["waited quietly by", "kept silent about", "walked across", "looked at", "closed",
            "searched for", "heard"]
EN_TAILS = ["near the cold river", "beyond the dark forest", "as it was getting dark",
            "and nobody said a word", "before the first winter", "with a lantern in hand", "on the old bench"]


def _pairs(chapter: int) -> list[tuple[str, str]]:
    pairs = []
    for k in range(4):
        cs, en = [], []
        for i in range(5 + (k + chapter) % 3):
            n = chapter * 31 + k * 7 + i
            cs.append(f"{CS_WORDS[n % 10].capitalize()} {CS_VERBS[n % 7]} {CS_WORDS[(n + 3) % 10]} "
                      f"{CS_TAILS[(n * 3) % 7]}.")
            en.append(f"{EN_WORDS[n % 10].capitalize()} {EN_VERBS[n % 7]} {EN_WORDS[(n + 3) % 10]} "
                      f"{EN_TAILS[(n * 3) % 7]}.")
        pairs.append((" ".join(cs), " ".join(en)))
    return pairs


CHAPTERS = [("Kapitola první", "Chapter One"), ("Kapitola druhá", "Chapter Two"),
            ("Kapitola třetí", "Chapter Three")]


def _source(left_lang_pairs=None) -> tuple[bytes, list, list]:
    cells, content = [], []
    for c, headings in enumerate(CHAPTERS):
        cells += [f"[#text(size: 13pt, weight: \"bold\")[{h}]]" for h in headings]
        pairs = _pairs(c)
        if left_lang_pairs:
            pairs = [(en, en2) for (_cs, en), (_cs2, en2) in zip(pairs, pairs[1:] + pairs[:1])]
        content.append(pairs)
        for cs, en in pairs:
            cells += [f"[{json.dumps(cs, ensure_ascii=False)[1:-1]}]", f"[{json.dumps(en)[1:-1]}]"]
    markup = f"""
#set page(paper: "a5", margin: (x: 1.6cm, top: 2cm, bottom: 2cm),
  header: context if counter(page).get().first() > 1 [#align(center, text(size: 8pt)[{HEAD}])])
#set text(size: 10pt, hyphenate: false)
#set par(justify: true)
#align(center, text(size: 16pt)[Mlynářova dcera • The Miller's Daughter])
#v(1em)
#grid(columns: (1fr, 1fr), column-gutter: 1.4em, row-gutter: 1.8em,
{", ".join(cells)})
"""
    return typst.compile(markup.encode("utf-8")), content, CHAPTERS


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def test_parallel_columns_read_as_two_continuous_texts(fake_engine):
    data, content, chapters = _source()
    fake_engine.job.source_pdf.write_bytes(data)

    pages = ingest.run(fake_engine)
    assert len(pages) >= 3
    assert sum(bool(page.get("parallel")) for page in pages) >= 2
    book = build_book(pages, "Mlynářova dcera", "en")

    heading_of = {}
    for chapter in book["chapters"]:
        for paragraph in chapter["paragraphs"]:
            heading_of[_norm(paragraph["text"])] = chapter["heading"]
    texts = list(heading_of)
    assert not any(HEAD in text for text in texts), texts
    for (cs_heading, en_heading), pairs in zip(chapters, content):
        for cs, en in pairs:
            # Each paragraph is one paragraph of the book, under its own chapter.
            assert heading_of.get(cs) == cs_heading, (cs[:40], [t[:40] for t in texts])
            assert heading_of.get(en) == en_heading, (en[:40], [t[:40] for t in texts])
    # A page turn never splices the two languages.
    for text in texts:
        assert not (re.search(r"\bthe\b", text) and re.search(r"[ěščřžů]", text)), text


def test_two_columns_of_one_language_are_no_parallel_text(fake_engine):
    data, content, _ = _source(left_lang_pairs=True)
    fake_engine.job.source_pdf.write_bytes(data)

    pages = ingest.run(fake_engine)
    assert not any(page.get("parallel") for page in pages)


def test_short_document_head_on_every_page_but_the_first_is_furniture(tmp_path):
    import pypdfium2 as pdfium

    from booktr.engine.document import margin_key

    def body(page):
        return " ".join(f"{EN_WORDS[n % 10].capitalize()} {EN_VERBS[n % 7]} {EN_WORDS[(n + 3) % 10]} "
                        f"{EN_TAILS[(n * 3) % 7]}." for n in range(page * 12, page * 12 + 12))

    markup = f"""
#set page(paper: "a6", header: context if counter(page).get().first() > 1 [#align(center, text(size: 7pt)[{HEAD}])])
#set text(size: 9pt)
= The Miller's Daughter
{body(0)}
#pagebreak()
{body(1)}
#pagebreak()
{body(2)}
"""
    path = tmp_path / "short.pdf"
    path.write_bytes(typst.compile(markup.encode("utf-8")))
    pdf = pdfium.PdfDocument(str(path))
    try:
        assert len(pdf) == 3
        repeated = ingest._running_margins(pdf)
    finally:
        pdf.close()
    # Typst sets the apostrophe as a typographic one.
    assert repeated == {margin_key(HEAD.replace("'", "\u2019"))}, repeated
