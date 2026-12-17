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
    if has_widths or name in FONT_METRICS:
        return
    standard = _substitute(name, font)
    metrics = FONT_METRICS[standard][1]
    font.widths = dict(metrics)
    if not font.default_width:
        font.default_width = metrics.get("n", 500)
    log.debug("Font %r has no /Widths; using %s metrics", name, standard)


@functools.cache
def _manager_class():
    from pdfminer.pdfinterp import PDFResourceManager

    class SubstitutingResourceManager(PDFResourceManager):
        def get_font(self, objid, spec):
            known = bool(objid) and objid in self._cached_fonts
            font = super().get_font(objid, spec)
            if not known:
                try:
                    repair_font(font, spec)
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
