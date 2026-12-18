"""Keep only the glyphs a reader of the PDF actually sees.

A PDF text layer may carry text that no viewer displays: optional-content
layers switched off by default (a second language on the same baselines),
glyphs clipped away or placed outside the page, white text on a white page,
sub-point licence stamps, and text painted over later by an opaque box
(an editor's "whiteout" or a filled comment box), shape, thick pen stroke or
picture, or by a pen, shape or stamp comment (a home-made "redaction"). Old and corrected glyphs
under and over a whiteout share baselines. Reading them as prose interleaves foreign
letters into every visible line. Invisible OCR text (render mode 3) is a
separate case handled by scan detection and is deliberately kept here.
Diagonal text is a watermark or stamp ("DRAFT", "CONFIDENTIAL") laid over
the page, not part of the book, and is dropped as well.
"""
from __future__ import annotations

import ctypes
import hashlib
import logging
import math

log = logging.getLogger("booktr.ingest")

MIN_VISIBLE_SIZE = 1.0  # points; smaller glyphs cannot be read on screen or paper
DIAGONAL = (20.0, 70.0)  # degrees off the page axes: watermark / stamp text, never prose
INK = 230  # 8-bit grey: darker pixels under a white glyph mean it is printed on something
BAND = 24.0  # points: height of the glyph index bands used to find glyphs under a cover


def _objid(value) -> int | None:
    return getattr(value, "objid", None)


def _resolve(value):
    from pdfminer.pdftypes import resolve1

    return resolve1(value)


def _view_state(group) -> bool | None:
    """The group's own /Usage /View /ViewState: None when it has none."""
    usage = _resolve(group.get("Usage")) if isinstance(group, dict) else None
    view = _resolve(usage.get("View")) if isinstance(usage, dict) else None
    state = getattr(_resolve(view.get("ViewState")), "name", None) if isinstance(view, dict) else None
    return {"ON": True, "OFF": False}.get(state)


def ocg_states(layout_pdf) -> dict[int, bool] | None:
    """Default-view state of every optional content group, keyed by object id.

    Besides /D BaseState, /ON and /OFF, viewers apply the /D /AS auto-state for
    the View event: a group whose /Usage /View /ViewState is OFF (Acrobat's
    "Never visible" layers, print-only watermarks) is not displayed even when
    /D lists it ON. PDFium, which renders our covers, crops and OCR pages,
    hides such a group even without /AS, so its ViewState OFF hides it here too.
    """
    try:
        properties = _resolve(layout_pdf.doc.catalog.get("OCProperties"))
        if not isinstance(properties, dict):
            return None
        config = _resolve(properties.get("D")) or {}
        base = getattr(_resolve(config.get("BaseState")), "name", "ON")
        states = {}
        groups = {}
        for group in _resolve(properties.get("OCGs")) or []:
            if _objid(group) is not None:
                states[_objid(group)] = base != "OFF"
                groups[_objid(group)] = _resolve(group)
        for name, visible in (("ON", True), ("OFF", False)):
            for group in _resolve(config.get(name)) or []:
                if _objid(group) is not None:
                    states[_objid(group)] = visible
        auto = set()
        for usage in _resolve(config.get("AS")) or []:
            usage = _resolve(usage)
            if not isinstance(usage, dict) or getattr(_resolve(usage.get("Event")), "name", "") != "View":
                continue
            category = _resolve(usage.get("Category"))
            category = category if isinstance(category, list) else [category]
            if "View" not in {getattr(_resolve(c), "name", "") for c in category}:
                continue
            for group in _resolve(usage.get("OCGs")) or []:
                if _objid(group) is not None:
                    auto.add(_objid(group))
        for objid, group in groups.items():
            view = _view_state(group)
            if view is False or (view is True and objid in auto):
                states[objid] = view
        return states if any(not visible for visible in states.values()) else None
    except Exception:  # malformed optional content must not stop a readable book
        log.warning("Ignoring unreadable optional content configuration", exc_info=True)
        return None


def _hidden_group(ref, states: dict[int, bool]) -> bool:
    """Is an /OC group or membership dictionary off in the default view?"""
    group = _resolve(ref)
    if not isinstance(group, dict):
        return False
    kind = getattr(_resolve(group.get("Type")), "name", "")
    if kind != "OCMD":
        return states.get(_objid(ref), True) is False
    members = _resolve(group.get("OCGs"))
    members = members if isinstance(members, list) else [members] if members is not None else []
    shown = [states.get(_objid(member), True) for member in members if _objid(member) is not None]
    if not shown:
        return False  # visibility expressions alone: never guess a page away
    policy = getattr(_resolve(group.get("P")), "name", "AnyOn")
    return not {"AllOn": all(shown), "AnyOff": not all(shown),
                "AllOff": not any(shown)}.get(policy, any(shown))


def picture_key(data: bytes | None) -> str | None:
    """Identify an image by its stored (still encoded) stream bytes.

    pdfminer and PDFium both expose them, so a picture PDFium lists can be
    matched to the one the layer-aware parser saw painted.
    """
    return hashlib.sha256(data).hexdigest() if data else None


def _bbox(points, ctm) -> tuple[float, float, float, float] | None:
    from pdfminer.utils import apply_matrix_pt

    mapped = [apply_matrix_pt(ctm, point) for point in points]
    if not mapped:
        return None
    xs, ys = [p[0] for p in mapped], [p[1] for p in mapped]
    return min(xs), min(ys), max(xs), max(ys)


def _actual_text(value) -> str | None:
    """Decode a marked-content /ActualText string (UTF-16 or PDFDocEncoding)."""
    from pdfplumber.utils import decode_text

    value = _resolve(value)
    if isinstance(value, bytes) and value.startswith(b"\xef\xbb\xbf"):
        return value[3:].decode("utf-8", "replace")
    if isinstance(value, (bytes, str)):
        return decode_text(value)
    return None


def _apply_actual_text(objs: list, start: int, text: str) -> None:
    """Print a glyph cluster's /ActualText instead of its glyph codes.

    Word and LibreOffice draw a letter with stacked diacritics (polytonic
    Greek, Latin scansion) as a base glyph plus separate mark glyphs inside
    ``/Span <</ActualText (...)>> BDC ... EMC``. Their own ToUnicode codes are
    meaningless (stray "`", "a", "d"); viewers copy the ActualText. Merge the
    span's glyphs into one character carrying that text, but only when they sit
    on one baseline, so a paragraph-wide span never becomes a single "glyph".
    """
    from pdfminer.layout import LTChar

    chars = [obj for obj in objs[start:] if isinstance(obj, LTChar)]
    if not chars or not text.strip() or "".join(c.get_text() for c in chars) == text:
        return
    a, b, c, d = chars[0].matrix[:4]
    norm = (a * a + b * b) ** .5
    size = max(float(getattr(ch, "size", 0) or 0) for ch in chars)
    if not norm or not size:
        return
    offsets = []
    for ch in chars:
        if any(abs(x - y) > .01 * norm for x, y in zip(ch.matrix[:4], (a, b, c, d))):
            return  # mixed directions or sizes: not one cluster
        e, f = ch.matrix[4:]
        offsets.append((a * f - b * e) / norm)  # distance of the origin across the baseline
    if max(offsets) - min(offsets) > .3 * size:
        return
    first = chars[0]
    first._text = text
    first.set_bbox((min(ch.x0 for ch in chars), min(ch.y0 for ch in chars),
                    max(ch.x1 for ch in chars), max(ch.y1 for ch in chars)))
    first.adv = sum(getattr(ch, "adv", 0) or 0 for ch in chars)
    drop = {id(ch) for ch in chars[1:]}
    objs[start:] = [obj for obj in objs[start:] if id(obj) not in drop]


def _numeric_color(color) -> bool:
    if isinstance(color, (int, float)):
        return True
    return (isinstance(color, (tuple, list)) and len(color) in (1, 3, 4)
            and all(isinstance(v, (int, float)) for v in color))


def _rectangular(curve) -> bool:
    """Is a filled path an axis-aligned rectangle ("re f", "re h f", four lines)?"""
    path = getattr(curve, "original_path", None) or []
    if any(segment[0] not in ("m", "l", "h") for segment in path):
        return False
    corners = {(round(x, 2), round(y, 2)) for x, y in curve.pts}
    xs, ys = {x for x, _ in corners}, {y for _, y in corners}
    return len(corners) == 4 and len(xs) == 2 and len(ys) == 2


def _covers(box, char) -> bool:
    """Does an opaque box hide most of a glyph's cell?"""
    width, height = char.x1 - char.x0, char.y1 - char.y0
    across = min(box[2], char.x1) - max(box[0], char.x0)
    up = min(box[3], char.y1) - max(box[1], char.y0)
    if width <= 0 or height <= 0:
        return box[0] <= char.x0 <= box[2] and box[1] <= char.y0 <= box[3]
    return across > 0 and up > 0 and across * up >= .6 * width * height


def _covering_annotations(page_obj, ctm) -> list[tuple[float, float, float, float]]:
    """Boxes of displayed, opaquely filled Square comments (a reviewer's white box)."""
    boxes = []
    annots = _resolve(page_obj.attrs.get("Annots"))
    for ref in annots if isinstance(annots, list) else []:
        try:
            annot = _resolve(ref)
            if not isinstance(annot, dict) or getattr(_resolve(annot.get("Subtype")), "name", "") != "Square":
                continue
            flags = _resolve(annot.get("F"))
            if isinstance(flags, int) and flags & (2 | 32):  # Hidden, NoView
                continue
            opacity = _resolve(annot.get("CA"))
            interior = _resolve(annot.get("IC"))
            rect = _resolve(annot.get("Rect"))
            if (isinstance(opacity, (int, float)) and opacity < .999 or not _numeric_color(interior)
                    or not isinstance(rect, list) or len(rect) != 4):
                continue
            rect = [float(_resolve(v)) for v in rect]
            box = _bbox([(rect[0], rect[1]), (rect[2], rect[3]), (rect[0], rect[3]), (rect[2], rect[1])], ctm)
            if box is not None:
                boxes.append(box)
        except (TypeError, ValueError, AttributeError, RecursionError):
            continue  # an unreadable comment never hides text
    return boxes


# Comments drawn on the page that viewers paint over the text: shapes, pen
# strokes and stamps. Markup (highlights), note icons, links and form or
# typewriter text are not covers.
COVER_ANNOTATIONS = {"Square", "Circle", "Polygon", "PolyLine", "Line", "Ink", "Stamp"}


def _cell_points(char) -> list[tuple[float, float]]:
    """A 3 x 3 grid of sample points inside a glyph's cell."""
    xs = [char.x0 + (char.x1 - char.x0) * f for f in (1 / 6, .5, 5 / 6)]
    ys = [char.y0 + (char.y1 - char.y0) * f for f in (1 / 6, .5, 5 / 6)]
    return [(x, y) for x in xs for y in ys]


def _flatten_path(path, ctm) -> list[list[tuple[float, float]]]:
    """Device-space polylines of a path's subpaths, Bezier curves flattened."""
    from pdfminer.utils import apply_matrix_pt

    def bezier(p0, p1, p2, p3):
        return [tuple((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * d
                      for a, b, c, d in zip(p0, p1, p2, p3)) for t in (i / 8 for i in range(1, 9))]

    subpaths: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    for segment in path:
        op, args = segment[0], [float(v) for v in segment[1:]]
        points = list(zip(args[0::2], args[1::2]))
        if op == "m" and points:
            if len(current) > 1:
                subpaths.append(current)
            current = [points[-1]]
        elif not current:
            continue
        elif op == "l" and points:
            current.append(points[-1])
        elif op == "c" and len(points) == 3:
            current.extend(bezier(current[-1], *points))
        elif op == "v" and len(points) == 2:
            current.extend(bezier(current[-1], current[-1], *points))
        elif op == "y" and len(points) == 2:
            current.extend(bezier(current[-1], points[0], points[1], points[1]))
        elif op == "h":
            current.append(current[0])
    if len(current) > 1:
        subpaths.append(current)
    return [[apply_matrix_pt(ctm, point) for point in sub] for sub in subpaths]


def _inside(point, subpaths, evenodd: bool) -> bool:
    """Is a point inside a filled path (nonzero or even-odd rule)?"""
    x, y = point
    winding = crossings = 0
    for sub in subpaths:
        ring = sub if sub[0] == sub[-1] else sub + [sub[0]]  # fills close every subpath
        for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
            if (y0 <= y) != (y1 <= y):
                cross = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
                if cross > x:
                    crossings += 1
                    winding += 1 if y1 > y0 else -1
    return bool(crossings % 2) if evenodd else winding != 0


def _near(point, subpaths, reach: float, butt: bool) -> bool:
    """Is a point under a stroke ``2 * reach`` wide? Butt caps end at the open ends."""
    x, y = point
    for sub in subpaths:
        last = len(sub) - 2
        closed = sub[0] == sub[-1]
        for n, ((x0, y0), (x1, y1)) in enumerate(zip(sub, sub[1:])):
            dx, dy = x1 - x0, y1 - y0
            length = dx * dx + dy * dy
            t = 0.0 if not length else ((x - x0) * dx + (y - y0) * dy) / length
            if butt and not closed and (n == 0 and t < 0 or n == last and t > 1):
                continue
            t = max(0.0, min(1.0, t))
            if math.hypot(x - x0 - t * dx, y - y0 - t * dy) <= reach:
                return True
    return False


def _appearances(page_obj, states: dict[int, bool] | None) -> list[tuple[object, tuple]]:
    """Normal appearance streams and their page-space matrices of shown cover comments."""
    from pdfminer.pdftypes import PDFStream
    from pdfminer.utils import apply_matrix_pt, mult_matrix

    shown = []
    annots = _resolve(page_obj.attrs.get("Annots"))
    for ref in annots if isinstance(annots, list) else []:
        try:
            annot = _resolve(ref)
            if (not isinstance(annot, dict)
                    or getattr(_resolve(annot.get("Subtype")), "name", "") not in COVER_ANNOTATIONS):
                continue
            flags = _resolve(annot.get("F"))
            opacity = _resolve(annot.get("CA"))
            if (isinstance(flags, int) and flags & (1 | 2 | 32)  # Invisible, Hidden, NoView
                    or isinstance(opacity, (int, float)) and opacity < .999
                    or states and "OC" in annot and _hidden_group(annot.get("OC"), states)):
                continue
            appearance = _resolve((_resolve(annot.get("AP")) or {}).get("N"))
            if isinstance(appearance, dict) and not isinstance(appearance, PDFStream):
                state = getattr(_resolve(annot.get("AS")), "name", None)
                appearance = _resolve(appearance.get(state)) if state else None
            rect = [float(_resolve(v)) for v in _resolve(annot.get("Rect")) or []]
            if not isinstance(appearance, PDFStream) or len(rect) != 4:
                continue
            bbox = [float(_resolve(v)) for v in _resolve(appearance.get("BBox")) or []]
            matrix = tuple(float(_resolve(v)) for v in _resolve(appearance.get("Matrix")) or (1, 0, 0, 1, 0, 0))
            if len(bbox) != 4 or len(matrix) != 6:
                continue
            # PDF 32000 12.5.5: the transformed BBox is fitted onto the Rect.
            corners = [apply_matrix_pt(matrix, (x, y)) for x in bbox[0::2] for y in bbox[1::2]]
            bx0, by0 = min(p[0] for p in corners), min(p[1] for p in corners)
            bx1, by1 = max(p[0] for p in corners), max(p[1] for p in corners)
            if bx1 - bx0 < 1e-6 or by1 - by0 < 1e-6:
                continue
            rx0, ry0, rx1, ry1 = min(rect[0], rect[2]), min(rect[1], rect[3]), max(rect[0], rect[2]), max(rect[1], rect[3])
            sx, sy = (rx1 - rx0) / (bx1 - bx0), (ry1 - ry0) / (by1 - by0)
            shown.append((appearance, mult_matrix(matrix, (sx, 0, 0, sy, rx0 - bx0 * sx, ry0 - by0 * sy))))
        except (TypeError, ValueError, AttributeError, RecursionError):
            continue  # an unreadable comment never hides text
    return shown



def _sfnt_advances(data: bytes) -> list[float] | None:
    """Glyph advance widths (1000 units per em) from a TrueType font's hmtx."""
    import struct

    try:
        count = struct.unpack_from(">H", data, 4)[0]
        tables = {}
        for i in range(count):
            tag, _, offset, length = struct.unpack_from(">4sLLL", data, 12 + 16 * i)
            tables[tag] = (offset, length)
        units = struct.unpack_from(">H", data, tables[b"head"][0] + 18)[0]
        metrics = struct.unpack_from(">H", data, tables[b"hhea"][0] + 34)[0]
        offset, length = tables[b"hmtx"]
        if not 16 <= units <= 16384 or not metrics or metrics * 4 > length or offset + length > len(data):
            return None
        widths = [struct.unpack_from(">H", data, offset + 4 * i)[0] * 1000 / units for i in range(metrics)]
    except (KeyError, struct.error):
        return None
    return widths if any(widths) else None


def _glyph_widths(font, spec) -> None:
    """Record a widthless CIDFont's real glyph advances on the font.

    A CIDFont without /W positions every glyph 1 em apart unless each glyph
    has its own text matrix, which print-to-PDF drivers emit. Viewers draw
    the embedded glyphs at those positions, so the page looks normal, but a
    1 em glyph box closes every word gap and hides repeated letters as
    overprints. The embedded TrueType program has the real widths.
    """
    if hasattr(font, "_booktr_widths"):
        return
    font._booktr_widths = None
    try:
        spec = _resolve(spec)
        if not isinstance(spec, dict) or getattr(_resolve(spec.get("Subtype")), "name", "") != "Type0":
            return
        descendant = _resolve((_resolve(spec.get("DescendantFonts")) or [None])[0])
        if (not isinstance(descendant, dict) or "W" in descendant or font.widths
                or getattr(font, "fontfile", None) is None or font.is_vertical()):
            return
        advances = _sfnt_advances(font.fontfile.get_data())
        if advances is None:
            return
        gid_map = _resolve(descendant.get("CIDToGIDMap"))
        table = gid_map.get_data() if hasattr(gid_map, "get_data") else None

        def width(cid: int) -> float | None:
            gid = cid
            if table is not None:
                if 2 * cid + 2 > len(table):
                    return None
                gid = int.from_bytes(table[2 * cid:2 * cid + 2], "big")
            return advances[min(gid, len(advances) - 1)]

        font._booktr_widths = width
    except Exception:  # noqa: BLE001 - keep the font's own metrics
        log.debug("Embedded glyph widths unreadable", exc_info=True)


def _true_box(char, font, fontsize: float, scaling: float, rise: float, cid: int) -> None:
    """Give an upright glyph the box a reader sees.

    pdfminer boxes a glyph by its font advance and, for sheared (synthetic
    italic) text matrices, by the whole slanted em box, which is wider than
    the glyph by a quarter em at the usual slant and swallows the word gap
    and the next repeated letter. Use the real advance of a widthless
    CIDFont and the glyph's extent at mid-height instead.
    """
    a, b, c, d, e, _ = char.matrix
    if b or a <= 0 or d <= 0 or fontsize <= 0 or scaling <= 0 or font.is_vertical():
        return
    width = getattr(font, "_booktr_widths", None)
    advance = width(cid) if width is not None else None
    if not c and advance is None:
        return
    extent = char.adv if advance is None else advance * .001 * fontsize * scaling
    x0 = e + c * (font.get_descent() * fontsize + rise + fontsize / 2)
    char.set_bbox((x0, char.y0, x0 + a * extent, char.y1))


def _signed_size(char, fontsize: float) -> None:
    """Fold a negative font size into the glyph's matrix and advance.

    A negative size (-15 Tf) turns the glyph half round. pdfminer keeps the
    sign out of the char matrix but in its advance, so the matrix of text an
    OCR layer sets upright with -Tf on a /Rotate 180 scan reads upside down,
    and upright text drawn so reads as vertical writing. The box is
    unchanged.
    """
    if fontsize < 0:
        a, b, c, d, e, f = char.matrix
        char.matrix = (-a, -b, -c, -d, e, f)
        char.adv = -char.adv


def _visible_layout(pl_page, states: dict[int, bool] | None):
    """Interpret the page like pdfplumber, omitting off layers, clipped-out and covered glyphs."""
    from pdfminer.layout import LTChar, LTContainer, LTCurve
    from pdfminer.pdfinterp import PDFPageInterpreter
    from pdfminer.psparser import PSLiteral, literal_name
    from pdfminer.pdftypes import stream_value
    from pdfminer.utils import apply_matrix_pt, mult_matrix
    from pdfplumber.page import PDFPageAggregatorWithMarkedContent

    class Device(PDFPageAggregatorWithMarkedContent):
        interpreter = None
        page_ctm = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.painted: list = []  # visible glyphs in paint order
            self.covered: set[int] = set()
            self.pictures: dict[bool, set[str]] = {True: set(), False: set()}  # shown?: stream keys
            self.covers: list[tuple[tuple[float, float, float, float], str]] = []  # (box, "path" | "image")
            self.nested = False
            self.bands: dict[int, list] = {}
            self.indexed = 0

        def begin_page(self, page, ctm):
            self.page_ctm = ctm
            super().begin_page(page, ctm)

        def cover(self, box, kind: str = "path") -> None:
            """Hide every glyph painted so far that an opaque box covers."""
            hid = False
            for char in self.painted:
                if id(char) not in self.covered and _covers(box, char):
                    self.covered.add(id(char))
                    hid = True
            if hid:
                self.covers.append((tuple(box), kind))

        def cover_shape(self, box, inside, kind: str) -> None:
            """Hide every glyph painted so far whose cell lies mostly inside an opaque shape."""
            clip = self.interpreter.clip if self.interpreter is not None else None
            hid = False
            # Glyphs by horizontal band, so pages of many drawn shapes stay fast.
            for char in self.painted[self.indexed:]:
                low = int(char.y0 // BAND)
                for band in range(low, min(int(char.y1 // BAND), low + 100) + 1):
                    self.bands.setdefault(band, []).append(char)
            self.indexed = len(self.painted)
            low, high = int(box[1] // BAND), int(box[3] // BAND)
            seen: set[int] = set()
            for band in ([b for b in self.bands if low <= b <= high] if high - low > len(self.bands)
                         else range(low, high + 1)):
                for char in self.bands.get(band, ()):
                    if (id(char) in seen or id(char) in self.covered or char.x1 < box[0] or char.x0 > box[2]
                            or char.y1 < box[1] or char.y0 > box[3]):
                        continue
                    seen.add(id(char))
                    points = _cell_points(char)
                    hits = sum(1 for x, y in points if inside((x, y)) and (
                        clip is None or clip[0] <= x <= clip[2] and clip[1] <= y <= clip[3]))
                    if hits >= .6 * len(points):
                        self.covered.add(id(char))
                        hid = True
            if hid:
                self.covers.append((tuple(box), kind))

        def _keep_visible(self, before: int) -> None:
            interpreter = self.interpreter
            if interpreter is None or len(self.cur_item._objs) <= before:
                return
            kept = [obj for obj in self.cur_item._objs[before:] if interpreter.shows(obj)]
            del self.cur_item._objs[before:]
            self.cur_item._objs.extend(kept)

        def render_char(self, *args, **kwargs):
            before = len(self.cur_item._objs)
            advance = super().render_char(*args, **kwargs)
            if len(args) >= 6:
                for obj in self.cur_item._objs[before:]:
                    if isinstance(obj, LTChar):
                        _true_box(obj, args[1], args[2], args[3], args[4], args[5])
                        _signed_size(obj, args[2])
            self._keep_visible(before)
            self.painted.extend(obj for obj in self.cur_item._objs[before:] if isinstance(obj, LTChar))
            return advance

        def render_image(self, name, stream):
            before = len(self.cur_item._objs)
            super().render_image(name, stream)
            if self.interpreter is not None:
                shown = not self.interpreter.hidden()
                for obj in self.cur_item._objs[before:]:
                    key = picture_key(getattr(getattr(obj, "stream", None), "rawdata", None))
                    if key:
                        self.pictures[shown].add(key)
            self._keep_visible(before)
            interpreter = self.interpreter
            if (not self.painted or interpreter is None or len(self.cur_item._objs) <= before
                    or not interpreter.opaque()):
                return
            try:
                attrs = stream.attrs if hasattr(stream, "attrs") else {}
                if (_resolve(attrs.get("ImageMask")) or attrs.get("SMask") is not None
                        or attrs.get("Mask") is not None or _resolve(attrs.get("SMaskInData"))):
                    return  # stencils and transparent pictures show what is under them
            except Exception:  # noqa: BLE001 - an unreadable picture hides nothing
                return
            # An opaque picture painted after text hides it in every viewer
            # (a black bar or a note pasted "in front of text", a scan
            # pasted over the old text layer).
            try:
                corners = [apply_matrix_pt(interpreter.ctm, p) for p in ((0, 0), (1, 0), (1, 1), (0, 1))]
                xs, ys = [p[0] for p in corners], [p[1] for p in corners]
                if max(xs) - min(xs) >= 2 and max(ys) - min(ys) >= 2:
                    ring = [corners + corners[:1]]
                    self.cover_shape((min(xs), min(ys), max(xs), max(ys)),
                                     lambda point: _inside(point, ring, False), "image")
            except (TypeError, ValueError, ArithmeticError):
                log.debug("Unreadable picture placement ignored for occlusion", exc_info=True)

        def paint_path(self, gstate, stroke, fill, evenodd, path):
            if self.nested:  # pdfminer paints each subpath on its own
                super().paint_path(gstate, stroke, fill, evenodd, path)
                return
            before = len(self.cur_item._objs)
            self.nested = True
            try:
                super().paint_path(gstate, stroke, fill, evenodd, path)
            finally:
                self.nested = False
            self._keep_visible(before)
            interpreter = self.interpreter
            drawn = self.cur_item._objs[before:]
            if not self.painted or interpreter is None or not drawn:
                return
            try:
                self._cover_with_path(interpreter, drawn, gstate, stroke, fill, evenodd, path)
            except (TypeError, ValueError, ArithmeticError, IndexError):
                log.debug("Unreadable path ignored for occlusion", exc_info=True)

        def _cover_with_path(self, interpreter, drawn, gstate, stroke, fill, evenodd, path) -> None:
            if fill and interpreter.opaque() and _numeric_color(gstate.ncolor):
                if (len(drawn) == 1 and isinstance(drawn[0], LTCurve) and _rectangular(drawn[0])):
                    # A filled rectangle painted after text hides it in every
                    # viewer (whiteout, redaction box); translucent or blended
                    # fills (highlights) do not.
                    if drawn[0].width >= 2 and drawn[0].height >= 2:
                        self.cover(drawn[0].bbox)
                else:
                    # Rounded rectangles, ellipses and other drawn shapes (a
                    # Word shape placed in front of text), holes respected.
                    subpaths = _flatten_path(path, interpreter.ctm)
                    points = [p for sub in subpaths for p in sub]
                    if points:
                        box = (min(p[0] for p in points), min(p[1] for p in points),
                               max(p[0] for p in points), max(p[1] for p in points))
                        if box[2] - box[0] >= 2 and box[3] - box[1] >= 2:
                            self.cover_shape(box, lambda point: _inside(point, subpaths, evenodd), "path")
            dash = gstate.dash
            if (stroke and interpreter.opaque(stroke=True) and _numeric_color(gstate.scolor)
                    and not (isinstance(dash, tuple) and _resolve(dash[0]))):
                # A thick pen or line stroke (a marker drawn over a name).
                a, b, c, d = interpreter.ctm[:4]
                reach = float(gstate.linewidth or 0) * math.sqrt(abs(a * d - b * c)) / 2
                if reach >= 1:
                    subpaths = _flatten_path(path, interpreter.ctm)
                    points = [p for sub in subpaths for p in sub]
                    if points:
                        box = (min(p[0] for p in points) - reach, min(p[1] for p in points) - reach,
                               max(p[0] for p in points) + reach, max(p[1] for p in points) + reach)
                        butt = not gstate.linecap  # 0: butt cap; round and projecting caps reach past the ends
                        self.cover_shape(box, lambda point: _near(point, subpaths, reach, butt), "path")

    class Interpreter(PDFPageInterpreter):
        inherited_clip = None
        inherited_hidden = False
        inherited_paint = (1.0, True, False, 1.0)  # fill alpha, normal blend, soft mask, stroke alpha

        def dup(self):
            child = super().dup()
            child.inherited_clip = self.clip
            child.inherited_hidden = self.hidden()
            child.inherited_paint = self.paint
            return child

        def init_resources(self, resources):
            super().init_resources(resources)
            properties = _resolve((resources or {}).get("Properties"))
            self.properties = properties if isinstance(properties, dict) else {}
            fonts = _resolve((resources or {}).get("Font"))
            if isinstance(fonts, dict):
                for fontid, font in self.fontmap.items():
                    _glyph_widths(font, fonts.get(fontid))
            states = _resolve((resources or {}).get("ExtGState"))
            self.extgstates = states if isinstance(states, dict) else {}

        def init_state(self, ctm):
            super().init_state(ctm)
            self.clip = self.inherited_clip
            self.paint = self.inherited_paint
            self.clips = []
            self.marks: list[bool] = []
            self.spans: list[tuple | None] = []

        def render_contents(self, resources, streams, ctm=None):
            previous, self.device.interpreter = self.device.interpreter, self
            try:
                if ctm is None:
                    super().render_contents(resources, streams)
                else:
                    super().render_contents(resources, streams, ctm=ctm)
            finally:
                self.device.interpreter = previous

        def hidden(self) -> bool:
            return self.inherited_hidden or any(self.marks)

        def shows(self, obj) -> bool:
            if self.hidden():
                return False
            if self.clip is None:
                return True
            x0, y0, x1, y1 = self.clip
            return obj.x0 < x1 and obj.x1 > x0 and obj.y0 < y1 and obj.y1 > y0

        def opaque(self, stroke: bool = False) -> bool:
            fill_alpha, normal, masked, stroke_alpha = self.paint
            return (stroke_alpha if stroke else fill_alpha) >= .999 and normal and not masked

        def do_q(self):
            self.clips.append((self.clip, self.paint))
            super().do_q()

        def do_Q(self):
            if self.clips:
                self.clip, self.paint = self.clips.pop()
            super().do_Q()

        def do_gs(self, name):
            try:
                state = _resolve(self.extgstates.get(literal_name(name)))
            except Exception:  # noqa: BLE001 - an unknown state only loses occlusion
                state = None
            if isinstance(state, dict):
                alpha, normal, masked, stroke_alpha = self.paint
                value = _resolve(state.get("ca"))
                if isinstance(value, (int, float)):
                    alpha = float(value)
                value = _resolve(state.get("CA"))
                if isinstance(value, (int, float)):
                    stroke_alpha = float(value)
                if "BM" in state:
                    blend = _resolve(state.get("BM"))
                    blend = _resolve(blend[0]) if isinstance(blend, list) and blend else blend
                    normal = getattr(blend, "name", "Normal") in ("Normal", "Compatible")
                if "SMask" in state:
                    masked = getattr(_resolve(state.get("SMask")), "name", "") != "None"
                self.paint = (alpha, normal, masked, stroke_alpha)
            super().do_gs(name)

        def _set_clip(self):
            points = [(seg[i], seg[i + 1]) for seg in self.curpath for i in range(1, len(seg) - 1, 2)]
            box = _bbox(points, self.ctm)
            if box is None:
                return
            if self.clip is not None:
                box = (max(box[0], self.clip[0]), max(box[1], self.clip[1]),
                       min(box[2], self.clip[2]), min(box[3], self.clip[3]))
            self.clip = box

        def do_W(self):
            self._set_clip()
            super().do_W()

        def do_W_a(self):
            self._set_clip()
            super().do_W_a()

        def do_BMC(self, tag):
            self.marks.append(False)
            self.spans.append(None)
            super().do_BMC(tag)

        def do_BDC(self, tag, props):
            hidden = False
            ref = self.properties.get(props.name) if isinstance(props, PSLiteral) else props
            if states and isinstance(tag, PSLiteral) and tag.name == "OC":
                hidden = _hidden_group(ref, states)
            self.marks.append(hidden)
            span = None
            properties = _resolve(ref)
            if isinstance(properties, dict) and "ActualText" in properties:
                text = _actual_text(properties["ActualText"])
                if text is not None:
                    item = self.device.cur_item
                    span = (item, len(item._objs), text)
            self.spans.append(span)
            super().do_BDC(tag, props)

        def do_EMC(self):
            if self.marks:
                self.marks.pop()
            span = self.spans.pop() if self.spans else None
            if span is not None and span[0] is self.device.cur_item:
                _apply_actual_text(span[0]._objs, span[1], span[2])
            super().do_EMC()

        def do_Do(self, xobjid):
            hidden = False
            if states:
                try:
                    xobj = stream_value(self.xobjmap[literal_name(xobjid)])
                    hidden = "OC" in xobj and _hidden_group(xobj.get("OC"), states)
                except (KeyError, TypeError, ValueError):
                    pass
            # Interpret a hidden XObject as hidden content: nothing of it is
            # kept, but its pictures are known to be off.
            self.marks.append(hidden)
            try:
                super().do_Do(xobjid)
            finally:
                self.marks.pop()

    device = Device(pl_page.pdf.rsrcmgr, pageno=pl_page.page_number, laparams=pl_page.pdf.laparams)
    Interpreter(pl_page.pdf.rsrcmgr, device).process_page(pl_page.page_obj)
    layout = device.get_result()
    if device.painted and device.page_ctm is not None:
        for box in _covering_annotations(pl_page.page_obj, device.page_ctm):
            device.cover(box)
        # Viewers paint comment appearances (pen strokes, stamps, shapes)
        # over the page: interpret each to hide the glyphs it covers.
        for appearance, matrix in _appearances(pl_page.page_obj, states):
            try:
                sub = Device(pl_page.pdf.rsrcmgr, pageno=pl_page.page_number, laparams=pl_page.pdf.laparams)
                sub.painted, sub.covered = list(device.painted), device.covered
                sub.begin_page(pl_page.page_obj, device.page_ctm)
                Interpreter(pl_page.pdf.rsrcmgr, sub).render_contents(
                    _resolve(appearance.get("Resources")), [appearance],
                    ctm=mult_matrix(matrix, device.page_ctm))
            except Exception:  # noqa: BLE001 - an unreadable comment hides nothing more
                log.debug("Comment appearance unreadable on page %s", pl_page.page_number, exc_info=True)
    layout._booktr_covers = device.covers
    if device.covered:
        def prune(container):
            container._objs = [obj for obj in container._objs if id(obj) not in device.covered]
            for obj in container._objs:
                if isinstance(obj, LTContainer):
                    prune(obj)
        prune(layout)
    layout._booktr_hidden_pictures = frozenset(device.pictures[False] - device.pictures[True])
    return layout


def _white(color) -> bool:
    if not isinstance(color, (tuple, list)) or not color:
        return False
    if not all(isinstance(v, (int, float)) for v in color):
        return False  # patterns and named separations: assume ink
    if len(color) == 4:
        return all(v <= .03 for v in color)  # CMYK paper
    return len(color) in (1, 3) and all(v >= .97 for v in color)


def _on_ink(chars: list[dict], pdfium_page) -> list[dict]:
    """White glyphs that are printed on something darker than paper."""
    scale = 2
    image = pdfium_page.render(scale=scale, may_draw_forms=False).to_pil().convert("L")
    shown = []
    for char in chars:
        inset_x = (char["x1"] - char["x0"]) * .2
        inset_y = (char["bottom"] - char["top"]) * .2
        box = (max(0, int((char["x0"] + inset_x) * scale)), max(0, int((char["top"] + inset_y) * scale)),
               min(image.width, int((char["x1"] - inset_x) * scale) + 1),
               min(image.height, int((char["bottom"] - inset_y) * scale) + 1))
        if box[2] <= box[0] or box[3] <= box[1] or image.crop(box).getextrema()[0] < INK:
            shown.append(char)
    return shown


def _display_frame(pl_page, pdfium_page) -> tuple[float, float, float, float, float]:
    """Offsets from pdfplumber's frame to the displayed (CropBox) frame.

    pdfplumber reports x in user space and ``top`` measured from a MediaBox
    origin that may be negative, and never applies the CropBox. PDFium page
    sizes, renders and picture boxes use the visible CropBox, top-left at 0,0.
    Returns (dx, dtop, dy, width, height) of that displayed frame.
    """
    from pdfminer.utils import apply_matrix_rect

    page = pl_page.page_obj
    x0, y0, x1, y1 = page.mediabox
    rotate = (page.rotate or 0) % 360
    ctm = {90: (0, -1, 1, 0, -y0, x1), 180: (-1, 0, 0, -1, x1, y1),
           270: (0, 1, -1, 0, y1, -x0)}.get(rotate, (1, 0, 0, 1, -x0, -y0))  # as pdfminer's process_page
    if pdfium_page is not None:
        box = pdfium_page.get_bbox()  # CropBox clipped to the MediaBox, as rendered
    else:
        crop = page.cropbox
        box = (max(min(crop[0], crop[2]), min(x0, x1)), max(min(crop[1], crop[3]), min(y0, y1)),
               min(max(crop[0], crop[2]), max(x0, x1)), min(max(crop[1], crop[3]), max(y0, y1)))
    ax, ay, bx, by = apply_matrix_rect(ctm, (box[0], box[1], box[2], box[3]))
    cx0, cy0, cx1, cy1 = min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)
    if cx1 - cx0 < 1 or cy1 - cy0 < 1:
        return 0.0, 0.0, 0.0, float(pl_page.width), float(pl_page.height)
    dx = -(float(pl_page.mediabox[0]) + cx0)
    dtop = cy1 - float(pl_page.height) - float(pl_page.mediabox[1])
    return dx, dtop, -cy0, cx1 - cx0, cy1 - cy0


def _shift(obj: dict, dx: float, dtop: float, dy: float) -> None:
    for key in ("x0", "x1"):
        if key in obj:
            obj[key] += dx
    for key in ("top", "bottom", "doctop"):
        if key in obj:
            obj[key] += dtop
    for key in ("y0", "y1"):
        if key in obj:
            obj[key] += dy
    if "pts" in obj:
        obj["pts"] = [(x + dx, top + dtop) for x, top in obj["pts"]]
    if "path" in obj:
        obj["path"] = [(cmd, *((x + dx, top + dtop) for x, top in pts)) for cmd, *pts in obj["path"]]


def diagonal(char: dict) -> bool:
    """A glyph written at a slant across the page (a watermark or stamp).

    Upright, sideways and upside-down text, slightly skewed lines of a
    crooked scan and sheared (synthetic italic) glyphs are not diagonal.
    """
    matrix = char.get("matrix") or (1, 0)
    a, b = float(matrix[0]), float(matrix[1])
    if not (a or b):
        return False
    angle = math.degrees(math.atan2(abs(b), abs(a)))
    return DIAGONAL[0] <= angle <= DIAGONAL[1]


def reader_page(pl_page, pdfium_page, states: dict[int, bool] | None):
    """Restrict a pdfplumber page's objects to what a viewer shows.

    Returns the same page object; later ``.chars`` / ``.lines`` access sees
    only visible content, in the displayed CropBox frame that PDFium page
    sizes, renders and picture boxes use (top-left 0,0), so pages whose
    MediaBox is not at the origin or whose CropBox is smaller (printer's
    files with slug lines) read like any other. Any interpreter failure keeps
    pdfplumber's own parse, so a damaged file reads exactly as before.
    """
    if getattr(pl_page, "_booktr_visible", False) and "_objects" in vars(pl_page):
        return pl_page  # close() flushes the filtered objects; then filter again
    try:
        layout = _visible_layout(pl_page, states)
    except Exception:
        log.warning("Visible-text filter failed on page %s; using all text", pl_page.page_number,
                    exc_info=True)
        layout = None
    if layout is not None:
        pl_page.flush_cache()
        pl_page._layout = layout
    pl_page._booktr_hidden_pictures = getattr(layout, "_booktr_hidden_pictures", frozenset())
    objects = pl_page.objects
    try:
        dx, dtop, dy, width, height = _display_frame(pl_page, pdfium_page)
    except Exception:
        log.warning("Page box check failed on page %s", pl_page.page_number, exc_info=True)
        dx = dtop = dy = 0.0
        width, height = float(pl_page.width), float(pl_page.height)
    if dx or dtop or dy:
        for kind in objects.values():
            for obj in kind:
                _shift(obj, dx, dtop, dy)
    # Boxes of the opaque shapes and pictures that hide text, in the same
    # displayed frame: they are covers, not artwork.
    mb_x0, mb_top = float(pl_page.mediabox[0]), float(pl_page.mediabox[1])
    pl_page._booktr_covers = [
        {"bbox": [x0 + mb_x0 + dx, pl_page.height - y1 + mb_top + dtop,
                  x1 + mb_x0 + dx, pl_page.height - y0 + mb_top + dtop], "kind": kind}
        for (x0, y0, x1, y1), kind in getattr(layout, "_booktr_covers", None) or []]
    for kind in ("line", "rect", "curve", "image"):
        if kind in objects:  # crop marks and pictures outside the CropBox
            objects[kind] = [o for o in objects[kind] if not (
                o["x1"] < 0 or o["x0"] > width or o["bottom"] < 0 or o["top"] > height)]
    chars = [c for c in objects.get("char", [])
             if not (c["x1"] <= 0 or c["x0"] >= width or c["bottom"] <= 0 or c["top"] >= height)
             # Type3 glyphs may report a sub-point size with a normal advance.
             and max(float(c.get("size") or 0), c["x1"] - c["x0"], c["bottom"] - c["top"]) >= MIN_VISIBLE_SIZE
             # A diagonal watermark's letters would land in body lines and
             # read as one-letter headings or splice into words.
             and not diagonal(c)]
    white = [c for c in chars if c.get("text", "").strip() and _white(c.get("non_stroking_color"))]
    if white and pdfium_page is not None:
        try:
            pw, ph = pdfium_page.get_size()
            if abs(pw - width) < 1 and abs(ph - height) < 1:
                unseen = {id(c) for c in white} - {id(c) for c in _on_ink(white, pdfium_page)}
                chars = [c for c in chars if id(c) not in unseen]
        except Exception:
            log.warning("White-text check failed on page %s", pl_page.page_number, exc_info=True)
    objects["char"] = chars
    pl_page._booktr_visible = True
    return pl_page


def hidden_pictures(pl_page, pdfium_page, states: dict[int, bool] | None) -> frozenset[str]:
    """Picture keys (see picture_key) painted on this page only in layers that are off.

    A hidden layer may hold a second-language copy of a figure over the
    original, or a page scan of an old edition under re-typeset text. PDFium
    lists those image objects like any other, but no viewer displays them.
    """
    if not states:
        return frozenset()
    page = reader_page(pl_page, pdfium_page, states)
    return getattr(page, "_booktr_hidden_pictures", frozenset())


def _mark_names(obj) -> list[str]:
    import pypdfium2.raw as raw

    names = []
    for index in range(raw.FPDFPageObj_CountMarks(obj.raw)):
        mark = raw.FPDFPageObj_GetMark(obj.raw, index)
        length = ctypes.c_ulong()
        if not raw.FPDFPageObjMark_GetName(mark, None, 0, ctypes.byref(length)) or not length.value:
            continue
        buffer = (ctypes.c_ushort * (length.value // 2 + 1))()
        raw.FPDFPageObjMark_GetName(mark, buffer, length.value, ctypes.byref(length))
        names.append(ctypes.string_at(buffer, length.value).decode("utf-16-le", "replace").rstrip("\x00"))
    return names


def _clip_box(obj) -> tuple[float, float, float, float] | None:
    import pypdfium2.raw as raw

    clip = raw.FPDFPageObj_GetClipPath(obj.raw)
    if not clip:
        return None
    xs, ys = [], []
    for path in range(raw.FPDFClipPath_CountPaths(clip)):
        for index in range(raw.FPDFClipPath_CountPathSegments(clip, path)):
            segment = raw.FPDFClipPath_GetPathSegment(clip, path, index)
            x, y = ctypes.c_float(), ctypes.c_float()
            if segment and raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y)):
                xs.append(x.value)
                ys.append(y.value)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def pdfium_text_may_hide(obj, width: float, height: float, origin: tuple[float, float] = (0.0, 0.0)) -> bool:
    """Could this PDFium text object be invisible to the reader?

    A cheap screen for the PDFium fast path: anything doubtful goes to the
    glyph parser, which then removes exactly the invisible glyphs. ``origin``
    is the lower-left corner of the visible page box in user space.
    """
    import pypdfium2.raw as raw

    left, bottom, right, top = obj.get_bounds()
    left, right, bottom, top = left - origin[0], right - origin[0], bottom - origin[1], top - origin[1]
    if right <= 0 or left >= width or top <= 0 or bottom >= height:
        return True
    if "OC" in _mark_names(obj):
        return True
    rgba = [ctypes.c_uint() for _ in range(4)]
    if raw.FPDFPageObj_GetFillColor(obj.raw, *(ctypes.byref(v) for v in rgba)):
        if all(v.value >= 247 for v in rgba[:3]):
            return True
    clip = _clip_box(obj)
    if clip and not (left < clip[2] and right > clip[0] and bottom < clip[3] and top > clip[1]):
        return True
    return False
