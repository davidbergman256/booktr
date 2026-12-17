"""Split the one-pass book into an original revision plus an appended update, as
Acrobat's plain "Save" writes it after "Insert pages": revision 1 holds pages
1-4 (complete, with xref and trailer), revision 2 appends pages 5-8 (new page
tree first, then each new page with its content stream and its pictures),
its own xref section and a trailer with /Prev.

Usage: incremental.py WORDORDER.pdf OUT.pdf
WORDORDER.pdf must come from wordorder.py (objects numbered in file order).
"""
import re
import sys

data = open(sys.argv[1], "rb").read()
spans = {}
for m in re.finditer(rb"(\d+) 0 obj\r\n", data):
    end = data.index(b"endobj\r\n", m.start()) + len(b"endobj\r\n")
    if int(m[1]) not in spans:
        spans[int(m[1])] = data[m.start():end]
pages_obj = spans[2]
kids = re.search(rb"/Kids \[([^\]]*)\]", pages_obj)[1].split(b"R")
kids = [k.strip() + b" R" for k in kids if k.strip()]
first_new_page = int(kids[4].split()[0])
info = max(spans)


def pages(count):
    body = re.sub(rb"/Count \d+", b"/Count %d" % count, pages_obj)
    return re.sub(rb"/Kids \[[^\]]*\]", b"/Kids [ " + b" ".join(kids[:count]) + b" ]", body)


def xref_section(entries):
    out = b"xref\r\n"
    for num, off in sorted(entries.items()):
        out += b"%d 1\r\n%010d 00000 n\r\n" % (num, off)
    return out


out = bytearray(data[:data.index(b"1 0 obj")])
rev1 = {}
xref1 = {0: 0}
for num in sorted(spans):
    if first_new_page <= num < info:
        continue
    rev1[num] = len(out)
    out += pages(4) if num == 2 else spans[num]
start1 = len(out)
out += b"xref\r\n0 %d\r\n0000000000 65535 f\r\n" % (max(spans) + 1)
for num in range(1, max(spans) + 1):
    out += (b"%010d 00000 n\r\n" % rev1[num]) if num in rev1 else b"0000000000 00000 f\r\n"
out += b"trailer\r\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\r\nstartxref\r\n%d\r\n%%%%EOF\r\n" % (
    max(spans) + 1, info, start1)
rev2 = {2: len(out)}
out += pages(8)
for num in range(first_new_page, info):
    rev2[num] = len(out)
    out += spans[num]
start2 = len(out)
out += xref_section(rev2)
out += b"trailer\r\n<< /Size %d /Root 1 0 R /Info %d 0 R /Prev %d >>\r\nstartxref\r\n%d\r\n%%%%EOF\r\n" % (
    max(spans) + 1, info, start1, start2)
open(sys.argv[2], "wb").write(out)
