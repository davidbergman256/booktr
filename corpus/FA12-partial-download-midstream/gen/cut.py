"""Simulate an interrupted download: keep the file only up to FRACTION of the last object's stream.

Usage: cut.py IN.pdf OUT.pdf FRACTION

The last object written before the final xref section is the last page's last
object (its content stream, or its picture when the page has one). The file is
cut inside that stream's data, so the last xref section, trailer, startxref and
%%EOF are missing too, exactly as a browser leaves a ".pdf" whose transfer died.
"""
import re
import sys

data = open(sys.argv[1], "rb").read()
fraction = float(sys.argv[3])
last_xref = data.rindex(b"\r\nxref\r\n")
last_obj = list(re.finditer(rb"\d+ 0 obj\r\n", data[:last_xref]))[-1]
start = data.index(b"stream\r\n", last_obj.start()) + len(b"stream\r\n")
end = data.index(b"\r\nendstream", start)
cut = start + int((end - start) * fraction)
open(sys.argv[2], "wb").write(data[:cut])
print(f"{sys.argv[2]}: object {last_obj.group().split()[0].decode()} stream {start}-{end}, cut at {cut} of {len(data)}")
