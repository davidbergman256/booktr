"""Damage base.pdf the way real files get damaged; usage: corrupt.py DIR (reads DIR/base.pdf)."""
import re
import sys
from pathlib import Path

import pikepdf

D = Path(sys.argv[1])
base = D / "base.pdf"


def objstm_truncated():
    """Acrobat-style PDF 1.5 (object + xref streams), download cut just before the xref stream."""
    tmp = D / "_objstm.pdf"
    with pikepdf.open(base) as pdf:
        pdf.save(tmp, object_stream_mode=pikepdf.ObjectStreamMode.generate, compress_streams=True)
    data = tmp.read_bytes()
    tmp.unlink()
    xref = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    return data[:xref]  # last byte of the final object stream's "endobj" survives


def linear_truncated():
    """Fast-Web-View (linearized) file, interrupted download that lost the main xref at the end."""
    tmp = D / "_lin.pdf"
    with pikepdf.open(base) as pdf:
        pdf.save(tmp, linearize=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
    data = tmp.read_bytes()
    tmp.unlink()
    xref = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    return data[:xref]


def classic_notrailer():
    """Classic xref table, every offset shifted (CRLF header rewrite) and the trailer dict lost."""
    data = base.read_bytes()
    data = data.replace(b"%PDF-1.4\n", b"%PDF-1.4\r\n%\xe2\xe3\xcf\xd3\r\n", 1)
    data = re.sub(rb"trailer\s*<<.*?>>\s*", b"", data, flags=re.S)
    return data


def _xref_table(entries, size):
    out = [b"xref\n"]
    for num in sorted(entries):
        out.append(b"%d 1\n%010d 00000 n \n" % (num, entries[num]))
    return b"".join(out)


def incremental_broken():
    """Edited later in a PDF editor (incremental update reorders the last two pages); the
    update's startxref is off (editor bug), so readers must rebuild from the object bodies."""
    data = base.read_bytes()
    kids = re.findall(rb"(\d+) 0 R", re.search(rb"/Kids \[([^\]]*)\]", data).group(1))
    kids = kids[:4] + [kids[5], kids[4]]
    at = data.index(b"/Type /Pages")
    pages_num = int([mm for mm in re.finditer(rb"(\d+) 0 obj", data) if mm.start() < at][-1].group(1))
    size = int(re.search(rb"/Size (\d+)", data).group(1))
    root = re.search(rb"/Root (\d+) 0 R", data).group(1)
    info = re.search(rb"/Info (\d+) 0 R", data).group(1)
    prev = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    body = b"%d 0 obj\n<< /Count 6 /Kids [ %s ] /Type /Pages >>\nendobj\n" % (
        pages_num, b" ".join(k + b" 0 R" for k in kids))
    off = len(data)
    xref_off = off + len(body)
    tail = _xref_table({pages_num: off}, size) + b"trailer\n<< /Size %d /Root %s 0 R /Info %s 0 R /Prev %d >>\n" % (
        size, root, info, prev) + b"startxref\n%d\n%%%%EOF\n" % (xref_off + 37)
    return data + body + tail


def info_grown(fix_startxref):
    """A metadata tool rewrote the Info dictionary in place with a longer title and did not
    rebuild the xref table: every object after Info is now 26 bytes later than the table says."""
    data = base.read_bytes()
    new = data.replace(b"/Title (The Orchard Years)", b"/Title (The Orchard Years: A Country Memoir)", 1)
    if fix_startxref:
        old = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
        new = new[:new.rindex(b"startxref")] + b"startxref\n%d\n%%%%EOF\n" % (old + len(new) - len(data))
    return new


VARIANTS = {"a_objstm_truncated": objstm_truncated, "b_linear_truncated": linear_truncated,
            "c_classic_notrailer": classic_notrailer, "d_incremental_broken": incremental_broken,
            "e_info_grown": lambda: info_grown(False), "f_info_grown_startxref": lambda: info_grown(True)}

if __name__ == "__main__":
    for name, fn in VARIANTS.items():
        (D / f"{name}.pdf").write_bytes(fn())
        print(name)
