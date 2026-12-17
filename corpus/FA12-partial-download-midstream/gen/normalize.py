"""Rewrite reportlab's output the way Word / Acrobat "Fast Web View" store it.

Usage: normalize.py IN.pdf OUT.pdf

* JPEGs become plain /DCTDecode streams and content streams plain /FlateDecode
  (reportlab wraps both in ASCII85), as Word and Acrobat write them;
* saved linearized (Fast Web View, the usual layout of library / publisher
  downloads), without object streams: catalog and page-1 objects first, then
  each further page with its content and its own pictures, in page order;
  the main cross-reference table is at the very end of the file.
"""
import base64
import sys
import zlib

import pikepdf
from pikepdf import Name

src = pikepdf.open(sys.argv[1])
src.docinfo[Name.Producer] = "Microsoft® Word for Microsoft 365"
src.docinfo[Name.Creator] = "Microsoft® Word for Microsoft 365"
for obj in src.objects:
    if not isinstance(obj, pikepdf.Stream):
        continue
    filters = obj.get(Name.Filter)
    if filters is None:
        continue
    names = [str(f) for f in (filters if isinstance(filters, pikepdf.Array) else [filters])]
    if names == ["/ASCII85Decode", "/DCTDecode"]:
        raw = obj.read_raw_bytes().strip()
        raw = raw[2:] if raw.startswith(b"<~") else raw
        jpeg = base64.a85decode(raw.rstrip(b">").rstrip(b"~"), ignorechars=b" \t\r\n")
        obj.write(jpeg, filter=Name.DCTDecode)
    elif "/ASCII85Decode" in names:
        raw = obj.read_bytes()
        obj.write(zlib.compress(raw, 6), filter=Name.FlateDecode)
src.save(sys.argv[2], linearize=True, object_stream_mode=pikepdf.ObjectStreamMode.disable,
         compress_streams=False, stream_decode_level=pikepdf.StreamDecodeLevel.none,
         deterministic_id=True)
