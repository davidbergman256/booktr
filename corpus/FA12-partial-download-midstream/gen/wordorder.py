"""Serialize a PDF in the object order of a typical one-pass writer, then optionally truncate.

Usage: wordorder.py IN.pdf OUT.pdf

Order: catalog, page tree, fonts (dicts, descriptors, ToUnicode, font files),
then for every page: page dict, its content stream, its pictures; the
document info dict, xref table and trailer last. Objects are renumbered in
file order, as one-pass writers number them.
"""
import sys

import pikepdf
from pikepdf import Name

src = pikepdf.open(sys.argv[1])
order: list[tuple[int, int]] = []
seen: set = set()


def add(obj):
    if not isinstance(obj, pikepdf.Object) or not obj.is_indirect:
        return
    key = obj.objgen
    if key in seen:
        return
    seen.add(key)
    order.append(key)


def walk(obj, depth=0, stop_types=("/Page", "/Pages")):
    """Add every indirect object reachable from obj (not crossing into other pages)."""
    if isinstance(obj, pikepdf.Dictionary) or isinstance(obj, pikepdf.Stream):
        d = obj.stream_dict if isinstance(obj, pikepdf.Stream) else obj
        for k in list(d.keys()):
            if k == "/Parent":
                continue
            v = d[k]
            if isinstance(v, pikepdf.Object) and v.is_indirect:
                if isinstance(v, pikepdf.Dictionary) and str(v.get("/Type", "")) in stop_types:
                    continue
                if v.objgen not in seen:
                    add(v)
                    walk(v)
            else:
                walk(v)
    elif isinstance(obj, pikepdf.Array):
        for v in obj:
            if isinstance(v, pikepdf.Object) and v.is_indirect:
                if isinstance(v, pikepdf.Dictionary) and str(v.get("/Type", "")) in stop_types:
                    continue
                if v.objgen not in seen:
                    add(v)
                    walk(v)
            else:
                walk(v)


root = src.Root
add(root)
pages_root = root.Pages
add(pages_root)
walk(root)
# fonts first (one-pass writers that embed whole fonts put them up front)
for page in src.pages:
    fonts = page.obj.Resources.get("/Font", {})
    for name in fonts.keys():
        f = fonts[name]
        add(f)
        walk(f)
for page in src.pages:
    add(page.obj)
    add(page.obj.Contents)
    walk(page.obj)
info = src.trailer.get("/Info")
if info is not None:
    info[Name.Producer] = "Microsoft® Word for Microsoft 365"
    info[Name.Creator] = "Microsoft® Word for Microsoft 365"
    add(info)
    walk(info)

renum = {key: i + 1 for i, key in enumerate(order)}


def ref_fix(data: bytes) -> bytes:
    import re

    def sub(m):
        key = (int(m[1]), int(m[2]))
        return b"%d 0 R" % renum[key] if key in renum else b"null"
    return re.sub(rb"(\d+) (\d+) R", sub, data)


out = bytearray(b"%PDF-1.7\r\n%\xb5\xb5\xb5\xb5\r\n")
offsets = []
for key in order:
    obj = src.get_object(key)
    offsets.append(len(out))
    out += b"%d 0 obj\r\n" % renum[key]
    if isinstance(obj, pikepdf.Stream):
        raw = obj.read_raw_bytes()
        d = obj.stream_dict
        d[Name.Length] = len(raw)
        out += ref_fix(d.unparse(resolved=True)) + b"\r\nstream\r\n" + raw + b"\r\nendstream\r\n"
    else:
        out += ref_fix(obj.unparse(resolved=True)) + b"\r\n"
    out += b"endobj\r\n"
xref = len(out)
out += b"xref\r\n0 %d\r\n0000000000 65535 f\r\n" % (len(order) + 1)
for off in offsets:
    out += b"%010d 00000 n\r\n" % off
out += b"trailer\r\n<< /Size %d /Root 1 0 R" % (len(order) + 1)
if info is not None:
    out += b" /Info %d 0 R" % renum[info.objgen]
out += b" >>\r\nstartxref\r\n%d\r\n%%%%EOF\r\n" % xref
open(sys.argv[2], "wb").write(out)
