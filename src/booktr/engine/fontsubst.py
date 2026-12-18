"""Read text drawn in fonts that a viewer has to supply itself.

PDF printers with "do not embed fonts" and many report writers refer to
system fonts by name only ("Times New Roman", "Arial,Bold", a Japanese
font name in UTF-8) and often omit their /Widths. Viewers take the glyph
advances from the substituted system font; pdfminer gives every glyph a
zero width, so a whole string is stacked on one x position and the line
reader drops "overprinted" letters and spaces ("mills" -> "mils").

The standard-14 Symbol and ZapfDingbats fonts have their own built-in
encodings: code 0x61 is alpha, 0x6D mu, 0xBB the approx sign and a
ZapfDingbats 0x34 a check mark. pdfminer reads them as StandardEncoding
Latin letters and digits ("P = a m g Q h", "4 photograph ...").

``open_layout_pdf`` opens a document for pdfplumber with a resource manager
that repairs both, as a viewer would: missing widths come from the metrics
of the nearest standard family (Times, Helvetica or Courier), and the two
symbol fonts decode through their built-in encodings.

Embedded TrueType CID fonts (Identity-H, glyph ids as codes) from print
drivers and xdvipdfmx sometimes carry an "identity" /ToUnicode that maps
each glyph id to the same number, or none at all while the font's only
cmap is a Windows symbol (3,0) table. Every extractor then reads glyph
ids as text ("7KH WLGH" for "The tide") although the page prints fine.
Such fonts are read back through the embedded font's own cmap, the way a
viewer finds the glyph; a symbol cmap yields U+F0xx codes, which
codepoints decodes like any other symbol-font text.
"""
from __future__ import annotations

import functools
import logging
import re

log = logging.getLogger("booktr.ingest")

# Built-in encodings of the standard Symbol and ZapfDingbats fonts, codes
# 0x20-0xFF (Adobe Symbol.afm / ZapfDingbats.afm with the Adobe Glyph List;
# NUL marks an undefined code). Private-use entries are Adobe's own
# bracket/radical pieces, which the glyph reader later drops.
_SYMBOL = (
    ' !∀#∃%&∋()∗+,−./0123456789:;<=>?'
    '≅ΑΒΧ∆ΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ[∴]⊥_'
    '\uf8e5αβχδεφγηιϕκλμνοπθρστυϖωξψζ{|}∼\x00'
    '\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
    '\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
    '€ϒ′≤⁄∞ƒ♣♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…\uf8e6\uf8e7↵'
    'ℵℑℜ℘⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇\uf6da\uf6d9\uf6db∏√⋅¬∧∨⇔⇐⇑⇒⇓'
    '◊〈\uf8e8\uf8e9\uf8ea∑\uf8eb\uf8ec\uf8ed\uf8ee\uf8ef\uf8f0\uf8f1\uf8f2\uf8f3\uf8f4\x00'
    '〉∫⌠\uf8f5⌡\uf8f6\uf8f7\uf8f8\uf8f9\uf8fa\uf8fb\uf8fc\uf8fd\uf8fe\x00'
)
_DINGBATS = (
    ' ✁✂✃✄☎✆✇✈✉☛☞✌✍✎✏✐✑✒✓✔✕✖✗✘✙✚✛✜✝✞✟'
    '✠✡✢✣✤✥✦✧★✩✪✫✬✭✮✯✰✱✲✳✴✵✶✷✸✹✺✻✼✽✾✿'
    '❀❁❂❃❄❅❆❇❈❉❊❋●❍■❏❐❑❒▲▼◆❖◗❘❙❚❛❜❝❞\x00'
    '❨❩❪❫❬❭❮❯❰❱❲❳❴❵\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
    '\x00❡❢❣❤❥❦❧♣♦♥♠①②③④⑤⑥⑦⑧⑨⑩❶❷❸❹❺❻❼❽❾❿'
    '➀➁➂➃➄➅➆➇➈➉➊➋➌➍➎➏➐➑➒➓➔→↔↕➘➙➚➛➜➝➞➟'
    '➠➡➢➣➤➥➦➧➨➩➪➫➬➭➮➯\x00➱➲➳➴➵➶➷➸➹➺➻➼➽➾\x00'
)
_BUILTIN = {"Symbol": _SYMBOL, "ZapfDingbats": _DINGBATS, "Dingbats": _DINGBATS}
# TeX's math extension fonts (CMEX, its clones) name each size of a big
# operator or delimiter apart: "summationdisplay", "parenleftBig". The Adobe
# Glyph List knows only the base names; these few it lacks.
_TEX_SIZE = re.compile(r"(?:text|display|big|Big|bigg|Bigg|BIG|BIGG)$")
_TEX_GLYPHS = {"contintegral": "∮", "coproduct": "∐", "circledot": "⨀", "circleplus": "⨁",
               "circlemultiply": "⨂", "unionsq": "⨆", "unionmulti": "⨄",
               "angbracketleft": "⟨", "angbracketright": "⟩", "radical": "√"}
_SUBSET = re.compile(r"^[A-Z]{6}\+")
_FIXED = re.compile(r"courier|mono|consol|typewriter", re.I)
_SANS = re.compile(r"arial|helvetica|sans|gothic|verdana|tahoma|calibri|segoe|univers|frutiger|futura", re.I)
_SERIF = re.compile(r"times|roman|serif|georgia|garamond|cambria|book|palatino|mincho|ming|song", re.I)
_BOLD = re.compile(r"bold|black|heavy|demi", re.I)
_ITALIC = re.compile(r"italic|oblique|kursiv", re.I)
_STANDARD = {
    "Times": ("Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"),
    "Helvetica": ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique"),
    "Courier": ("Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique"),
}


def _substitute(name: str, font) -> str:
    """The standard-14 font whose metrics stand in for a missing system font."""
    flags = int(getattr(font, "flags", 0) or 0)
    if flags & 1 or _FIXED.search(name):
        family = "Courier"
    elif _SANS.search(name):
        family = "Helvetica"
    elif _SERIF.search(name) or flags & 2:
        family = "Times"
    else:
        family = "Helvetica"
    weight = (getattr(font, "descriptor", None) or {}).get("FontWeight")
    bold = bool(_BOLD.search(name) or flags & (1 << 18)
                or isinstance(weight, (int, float)) and weight >= 600)
    italic = bool(_ITALIC.search(name) or flags & (1 << 6) or getattr(font, "italic_angle", 0))
    return _STANDARD[family][bold + 2 * italic]


def _builtin_encoding(table: str, encoding) -> dict[int, str] | None:
    """Code-to-text map of a symbol font, with any /Differences applied."""
    from pdfminer.encodingdb import name2unicode
    from pdfminer.psparser import PSLiteral
    from pdfminer.pdftypes import resolve1

    if encoding is not None and not (isinstance(encoding, dict) and "BaseEncoding" not in encoding):
        return None  # an explicit named encoding replaces the built-in one
    result = {code: ch for code, ch in enumerate(table, 0x20) if ch != "\x00"}
    code = 0
    for item in (resolve1(encoding.get("Differences")) or []) if isinstance(encoding, dict) else []:
        item = resolve1(item)
        if isinstance(item, int):
            code = item
        elif isinstance(item, PSLiteral):
            try:
                result[code] = name2unicode(item.name if isinstance(item.name, str) else item.name.decode())
            except (KeyError, ValueError, UnicodeDecodeError):
                result.pop(code, None)
            code += 1
    return result


def repair_font(font, spec) -> None:
    """Give a simple font the encoding and advances a viewer would use."""
    from pdfminer.fontmetrics import FONT_METRICS
    from pdfminer.pdffont import PDFType1Font
    from pdfminer.pdftypes import resolve1

    if not isinstance(font, PDFType1Font):  # TrueType is a subclass; Type3 and CID fonts are not
        return
    name = _SUBSET.sub("", str(getattr(font, "basefont", "") or ""))
    descriptor = font.descriptor if isinstance(font.descriptor, dict) else {}
    embedded = any(key in descriptor for key in ("FontFile", "FontFile2", "FontFile3"))
    has_widths = "Widths" in spec and name not in FONT_METRICS
    table = _BUILTIN.get(name)
    if table is not None and not embedded and "ToUnicode" not in spec:
        encoding = _builtin_encoding(table, resolve1(spec.get("Encoding")))
        if encoding is not None:
            font.cid2unicode = encoding
            if not has_widths:
                metrics = FONT_METRICS["Symbol"][1] if table is _SYMBOL else {}
                widths = {}
                for code, ch in encoding.items():
                    width = metrics.get(ch, metrics.get("µ" if ch == "μ" else ""))
                    widths[code] = 250 if ch == " " else width if width is not None else 800
                font.widths = widths
            return
    if embedded and "Encoding" not in spec and "ToUnicode" not in spec:
        _read_tex_sizes(font)
    if has_widths or name in FONT_METRICS:
        return
    standard = _substitute(name, font)
    metrics = FONT_METRICS[standard][1]
    font.widths = dict(metrics)
    if not font.default_width:
        font.default_width = metrics.get("n", 500)
    log.debug("Font %r has no /Widths; using %s metrics", name, standard)


def _cmap_subtable(data: bytes, offset: int) -> dict[int, int]:
    """Character -> glyph id of one cmap subtable (formats 0, 4, 6 and 12).

    pdfminer's own format 4 reader takes glyph-array offsets from the wrong
    position, which loses every glyph not reachable by a plain delta.
    """
    import struct

    (fmt,) = struct.unpack_from(">H", data, offset)
    result: dict[int, int] = {}
    if fmt == 0:
        result.update(enumerate(data[offset + 6:offset + 262]))
    elif fmt == 4:
        (segments,) = struct.unpack_from(">H", data, offset + 6)
        segments //= 2
        ends = struct.unpack_from(f">{segments}H", data, offset + 14)
        starts = struct.unpack_from(f">{segments}H", data, offset + 16 + 2 * segments)
        deltas = struct.unpack_from(f">{segments}h", data, offset + 16 + 4 * segments)
        ranges_at = offset + 16 + 6 * segments
        ranges = struct.unpack_from(f">{segments}H", data, ranges_at)
        for i, (first, last, delta, rng) in enumerate(zip(starts, ends, deltas, ranges)):
            for char in range(first, min(last, 0xFFFE) + 1):
                if rng:
                    at = ranges_at + 2 * i + rng + 2 * (char - first)
                    if at + 2 > len(data):
                        break
                    (gid,) = struct.unpack_from(">H", data, at)
                    gid = (gid + delta) & 0xFFFF if gid else 0
                else:
                    gid = (char + delta) & 0xFFFF
                result[char] = gid
    elif fmt == 6:
        first, count = struct.unpack_from(">HH", data, offset + 6)
        result.update(zip(range(first, first + count), struct.unpack_from(f">{count}H", data, offset + 10)))
    elif fmt == 12:
        (groups,) = struct.unpack_from(">L", data, offset + 12)
        for n in range(min(groups, 65536)):
            first, last, gid = struct.unpack_from(">LLL", data, offset + 16 + 12 * n)
            for char in range(first, min(last, first + 65535) + 1):
                result[char] = gid + char - first
    return result


def _font_cmap(data: bytes) -> dict[int, int]:
    """Glyph id -> character of an embedded TrueType font's cmap.

    Unicode subtables win; a Windows symbol (3,0) subtable gives U+F0xx
    (codes below U+F000 are single-byte codes and are moved there).
    """
    import io
    import struct

    from pdfminer.pdffont import TrueTypeFont

    tables = TrueTypeFont("embedded", io.BytesIO(data)).tables
    if b"cmap" not in tables:
        return {}
    base = tables[b"cmap"][0]
    _version, count = struct.unpack_from(">HH", data, base)
    subtables = [struct.unpack_from(">HHL", data, base + 4 + 8 * n) for n in range(min(count, 64))]
    gid2char: dict[int, int] = {}
    # Symbol tables first, so Unicode tables overwrite them.
    for platform, encoding, offset in sorted(subtables, key=lambda t: (t[0], t[1]) != (3, 0)):
        symbol = (platform, encoding) == (3, 0)
        if not (symbol or platform == 0 or (platform == 3 and encoding in (1, 10))):
            continue
        for char, gid in sorted(_cmap_subtable(data, base + offset).items(), reverse=True):
            # The lowest code of a glyph wins.
            if not gid or (symbol and not (0x20 <= char & 0xFF and char >> 8 in (0, 0xF0))):
                continue
            gid2char[gid] = 0xF000 | char & 0xFF if symbol else char
    return gid2char


def _read_tex_sizes(font) -> None:
    """Read the sized operators of an embedded Type1 font's built-in encoding.

    pdfminer drops glyph names outside the Adobe Glyph List, so a TeX
    summation sign reads as "(cid:88)".
    """
    from io import BytesIO

    from pdfminer.encodingdb import name2unicode
    from pdfminer.pdffont import Type1FontHeaderParser
    from pdfminer.psparser import PSEOF

    fontfile = getattr(font, "fontfile", None)
    if fontfile is None:
        return
    parser = Type1FontHeaderParser(BytesIO(fontfile.get_data()[:int(fontfile["Length1"])]))
    while True:
        try:
            code, name = parser.nextobject()
        except PSEOF:
            break
        if code in font.cid2unicode or not isinstance(name, str) or not _TEX_SIZE.search(name):
            continue
        base = _TEX_SIZE.sub("", name)
        try:
            font.cid2unicode[code] = _TEX_GLYPHS.get(base) or name2unicode(base)
        except (KeyError, ValueError):
            pass


def repair_glyph_ids(font, spec) -> bool:
    """Read an Identity CID TrueType font whose text layer is its glyph ids.

    True when the font's reading was replaced: its /ToUnicode maps (nearly)
    every glyph id to the same number, or it has none and pdfminer found no
    Unicode cmap, while the embedded font's cmap says otherwise.
    """
    from pdfminer.cmapdb import FileUnicodeMap, IdentityCMap, IdentityUnicodeMap
    from pdfminer.pdffont import PDFCIDFont
    from pdfminer.pdftypes import resolve1

    if not isinstance(font, PDFCIDFont) or getattr(font, "_booktr_glyph_ids", None) is not None:
        return False
    font._booktr_glyph_ids = False
    gid_map = resolve1(spec.get("CIDToGIDMap"))
    if (not isinstance(font.cmap, IdentityCMap) or getattr(font, "fontfile", None) is None
            or getattr(gid_map, "name", "Identity") != "Identity"):
        return False
    current = font.unicode_map
    identity = None
    if isinstance(current, FileUnicodeMap) and not isinstance(current, IdentityUnicodeMap):
        entries = current.cid2unichr
        identity = {cid for cid, text in entries.items() if text == chr(cid)}
        if len(identity) < 3 or len(identity) < .9 * len(entries):
            return False
    elif not (current is None or isinstance(current, IdentityUnicodeMap)):
        return False
    cmap = _font_cmap(font.fontfile.get_data())
    if not cmap:
        return False
    if current is None:
        # pdfminer already reads Unicode cmaps; only a symbol table is new.
        if not any(0xF020 <= char <= 0xF0FF for char in cmap.values()):
            return False
    else:
        # A named Identity /ToUnicode reads every code as itself.
        # A symbol cmap's U+F0xx is its single-byte code.
        ids = list(cmap) if identity is None else [gid for gid in cmap if gid in identity]
        if len(ids) < .5 * len(cmap) or sum(
                gid not in (char, char - 0xF000) for gid, char in ((g, cmap[g]) for g in ids)) < .5 * len(ids):
            return False  # the font really numbers its glyphs by their characters
    reading = FileUnicodeMap()
    if isinstance(current, FileUnicodeMap):
        # Real entries (ligatures, characters the cmap lacks) stay.
        reading.cid2unichr.update({cid: text for cid, text in current.cid2unichr.items() if text != chr(cid)})
    for gid, char in cmap.items():
        reading.cid2unichr.setdefault(gid, chr(char))
    font.unicode_map = reading
    font._booktr_glyph_ids = True
    return True


@functools.cache
def _manager_class():
    from pdfminer.pdfinterp import PDFResourceManager

    class SubstitutingResourceManager(PDFResourceManager):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            # Names of fonts read through their embedded cmap (glyph-id text layers).
            self.glyph_id_fonts: set[str] = set()

        def get_font(self, objid, spec):
            known = bool(objid) and objid in self._cached_fonts
            font = super().get_font(objid, spec)
            if not known:
                try:
                    repair_font(font, spec)
                    if repair_glyph_ids(font, spec):
                        self.glyph_id_fonts.add(str(font.fontname))
                except Exception:  # noqa: BLE001 - a malformed font keeps pdfminer's own reading
                    log.debug("Font repair failed", exc_info=True)
            return font

    return SubstitutingResourceManager


def open_layout_pdf(source):
    """``pdfplumber.open`` whose glyphs use substituted font metrics and encodings."""
    import pdfplumber

    pdf = pdfplumber.open(source)
    pdf.rsrcmgr = _manager_class()()
    return pdf
