"""A whole book in horizontal (yokogaki) Japanese or Chinese native text.

Such text has no word spaces and no lower case. Ruby (furigana) lines became
paragraphs of their own and cut the prose below them apart; the U+3000
first-line indent and flush-left dialogue after a short line went unseen, so
whole pages became one paragraph; paragraphs were cut at every page turn;
"- N -" and "第 N 页" folios were printed as prose; and chunks were sized by
whitespace words, so a CJK chapter went to the translator as one request.
"""
from __future__ import annotations

import io

import pdfplumber
import pypdfium2 as pdfium

from booktr.engine import ingest, translate
from booktr.engine.document import extract_oriented_layout, is_folio, join_wrapped, word_count
from booktr.engine.segment import build_book

WIDTH, HEIGHT = 419.5, 595.3
LEFT, SIZE, LEADING, PER_LINE = 50.0, 10.5, 18.0, 30
HANG = set("、。，」")

HEADING = "第一章　海辺の町"
# (paragraph, indented, ruby readings over base words)
PARAGRAPHS = [
    ("春の終わりになると、町の坂道には潮の匂いと花の香りが混じり合って流れてきた。美咲は駅の改札を抜けると、"
     "重い鞄を肩にかけ直して灯台の方角を見つめた。", True, {"灯台": "とうだい"}),
    ("「嵐の夜にはね、昔からあの灯台が勝手に光るって言われているんだよ」", False, {"灯台": "とうだい"}),
    ("十年ぶりに戻った故郷は、記憶の中よりもずっと小さく、そして静かに見えた。祖母の家は岬の手前にあり、"
     "庭の椿が今年も赤い花を落としていた。スマートフォンの地図アプリを開いても、GPSの電波は岬の近くで"
     "何度も途切れた。", True, {"岬": "みさき", "椿": "つばき"}),
    ("消印は昭和四十年代のもので、紙は黄ばみ、角は柔らかく丸くなっていた。", True, {}),
]
RUBY = {"とうだい", "みさき", "つばき"}


def _wrap(text: str, indented: bool) -> list[str]:
    lines, line = [], "\u3000" if indented else ""
    for ch in text:
        if len(line) >= PER_LINE and ch not in HANG:  # punctuation hangs past the measure
            lines.append(line)
            line = ""
        line += ch
    return lines + [line]


def _pdf(pages: list[bytes], chars: str) -> bytes:
    cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
            "/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n"
            "1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
            f"{len(chars)} beginbfchar\n"
            + "".join(f"<{n + 1:04X}> <{ord(ch):04X}>\n" for n, ch in enumerate(chars))
            + "endbfchar endcmap CMapName currentdict /CMap defineresource pop end end").encode("ascii")
    first_page = 6
    kids = " ".join(f"{first_page + 2 * n} 0 R" for n in range(len(pages))).encode("ascii")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % len(pages),
               b"<< /Type /Font /Subtype /Type0 /BaseFont /MSMincho /Encoding /Identity-H "
               b"/DescendantFonts [4 0 R] /ToUnicode 5 0 R >>",
               b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /MSMincho /CIDToGIDMap /Identity "
               b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /DW 1000 >>",
               b"<< /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream"]
    for n, content in enumerate(pages):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 419.5 595.3] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (first_page + 2 * n + 1))
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _book_pdf(lines_per_page: int, *, ruby=True, folio_size=9.0) -> bytes:
    chars: list[str] = []

    def show(x: float, top: float, size: float, text: str) -> bytes:
        codes = []
        for ch in text:
            if ch not in chars:
                chars.append(ch)
            codes.append(f"{chars.index(ch) + 1:04X}")
        baseline = HEIGHT - top - size * .88
        return b"BT /F1 %.2f Tf 1 0 0 1 %.2f %.2f Tm <%s> Tj ET\n" % (size, x, baseline, "".join(codes).encode("ascii"))

    # (text, ruby) for every printed line, page breaks falling where they may.
    furigana = ruby
    printed = [(line, ruby) for text, indented, ruby in PARAGRAPHS for line in _wrap(text, indented)]
    # A full page's last line sits just above the folio at the foot.
    top = 536.0 - (lines_per_page - 1) * LEADING
    pages, ops, count = [], [show(LEFT, top - 42, 16, HEADING)], 0
    for line, ruby in printed:
        if count == lines_per_page:
            ops.append(show(WIDTH / 2 - 15, 553.0, folio_size, f"- {len(pages) + 1} -"))
            pages.append(b"".join(ops))
            ops, top, count = [], 536.0 - (lines_per_page - 1) * LEADING, 0
        ops.append(show(LEFT, top, SIZE, line))
        for base, reading in (ruby.items() if furigana else ()):
            at = line.find(base)
            if at >= 0:  # furigana: half-size kana centred over the base word
                centre = LEFT + (at + len(base) / 2) * SIZE
                ops.append(show(centre - len(reading) * SIZE / 4, top - SIZE / 2 - 1, SIZE / 2, reading))
        top += LEADING
        count += 1
    ops.append(show(WIDTH / 2 - 15, 553.0, folio_size, f"- {len(pages) + 1} -"))
    pages.append(b"".join(ops))
    return _pdf(pages, "".join(chars))


def _pages(data: bytes) -> list[dict]:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return [{"index": n, **extract_oriented_layout(page.chars, page.lines, page.width, page.height, n)}
                for n, page in enumerate(pdf.pages, start=1)]


def test_horizontal_japanese_paragraphs_survive_ruby_indents_dialogue_and_page_turns():
    for lines_per_page in (4, 6, 7, 9):  # page turns mid-sentence and after a full stop
        pages = _pages(_book_pdf(lines_per_page))
        assert len(pages) >= 2
        book = build_book(pages, "灯台守の娘", "ja")
        chapters = [ch for ch in book["chapters"] if ch["paragraphs"]]
        assert [ch["heading"] for ch in chapters] == [HEADING]
        assert [p["text"] for p in chapters[0]["paragraphs"]] == [text for text, _, _ in PARAGRAPHS], lines_per_page
        text = "\n".join(block["text"] for page in pages for block in page["blocks"])
        assert not any(reading in text for reading in RUBY)
        assert "- " not in text


def test_whole_line_text_objects_keep_ideographic_indents_and_dialogue():
    """Uniform type takes the PDFium whole-line fast path (ingest._simple_text)."""
    for lines_per_page in (4, 7):
        pdf = pdfium.PdfDocument(_book_pdf(lines_per_page, ruby=False, folio_size=SIZE))
        pages = []
        for n in range(len(pdf)):
            page = pdf[n]
            layout = ingest._simple_text(page, page.get_textpage().get_text_range(), WIDTH, HEIGHT, n + 1, set())
            assert layout is not None
            pages.append({"index": n + 1, **layout})
        book = build_book(pages, "灯台守の娘", "ja")
        assert [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]] == [t for t, _, _ in PARAGRAPHS]


def test_cjk_page_turn_and_line_joins():
    assert join_wrapped("她叹了口气。", "“外面下雨了。”") == "她叹了口气。“外面下雨了。”"
    assert join_wrapped("“外面下雨了。”", "车窗上全是水。") == "“外面下雨了。”车窗上全是水。"
    assert join_wrapped("he said “yes”", "and left") == "he said “yes” and left"
    assert is_folio("第 3 页") and is_folio("第12頁") and is_folio("- 7 -")
    assert not is_folio("第三章")


def test_cjk_chunks_stay_near_the_word_contract():
    sentence = "她打开手机上的地图，可是一靠近海角，信号就断了。"  # 24 characters, ~12 words
    assert word_count(sentence) == 12
    assert word_count("GPS信号 is weak") == 4
    paragraphs = [{"id": f"ch01-p{n:03d}", "text": sentence * 10} for n in range(1, 41)]
    book = {"title": "", "chapters": [{"id": "ch01", "heading": "", "paragraphs": paragraphs}], "footnotes": []}
    chunks = translate.build_chunks(book, 1200)
    sizes = [sum(len(p["text"]) for p in chunk["paragraphs"]) for chunk in chunks]
    assert len(chunks) == 4 and max(sizes) <= 2400
    assert 0 < len(chunks[1]["context_before"]) <= 2 * translate.CONTEXT_WORDS + 10
    # One huge paragraph is split at full stops.
    parts = list(translate._split_long({"id": "p", "text": sentence * 300}, 1200))
    assert len(parts) == 3 and all(part["text"].endswith("。") for part in parts)
    assert "".join(part["text"] for part in parts) == sentence * 300


def test_english_chunking_is_unchanged():
    words = [f"word{n}{'.' if n % 9 == 0 else ''}" for n in range(500)]
    text = " ".join(words)
    paragraphs = [{"id": "a", "text": text}]
    assert translate._neighbor_text(paragraphs) == " ".join(text.split()[:translate.CONTEXT_WORDS])
    assert translate._neighbor_text(paragraphs, tail=True) == " ".join(text.split()[-translate.CONTEXT_WORDS:])
    parts = list(translate._split_long({"id": "a", "text": text}, 120))
    assert [len(p["text"].split()) for p in parts] == [100, 99, 99, 99, 103]  # as before CJK sizing
    assert " ".join(p["text"] for p in parts) == text
    assert word_count(text) == 500
