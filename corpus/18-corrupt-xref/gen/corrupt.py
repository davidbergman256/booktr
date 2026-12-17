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
    rebuild the xref table: every object after Info is now 18 bytes later than the table says."""
    data = base.read_bytes()
    new = data.replace(b"/Title (The Orchard Years)", b"/Title (The Orchard Years: A Country Memoir)", 1)
    if fix_startxref:
        old = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
        new = new[:new.rindex(b"startxref")] + b"startxref\n%d\n%%%%EOF\n" % (old + len(new) - len(data))
    return new

FOREWORD = [
    "Foreword",
    "My mother wrote these pages in the last winter of her life, at the kitchen table in Harwick, "
    "with the radio on and a pot of tea going cold beside her.",
    "I have changed nothing except the spelling of a few Harwick place names, which she always "
    "insisted on writing the way her own grandmother had pronounced them.",
]


def _content(lines):
    ops = [b"BT /F1 16 Tf 50 520 Td (%s) Tj ET" % lines[0].encode()]
    y = 488
    import textwrap
    for para in lines[1:]:
        for n, line in enumerate(textwrap.wrap(para, 62)):
            x = 64 if n == 0 else 50
            ops.append(b"BT /F1 11 Tf %d %d Td (%s) Tj ET" % (x, y, line.encode()))
            y -= 14.5
        y -= 6
    return b"\n".join(ops)


def incremental_insert():
    """Opened in a PDF editor that inserted a Foreword page after the title page and saved
    incrementally (new page + content + rewritten /Pages appended after the first %%EOF); the
    editor wrote a bad startxref (counted its appended lines as CRLF), so every reader must rebuild the xref by scanning the file.
    Viewers (PDFium/Edge, MuPDF, Acrobat) use the LAST definition of each object = 7 pages."""
    data = base.read_bytes()
    kids = re.findall(rb"(\d+) 0 R", re.search(rb"/Kids \[([^\]]*)\]", data).group(1))
    at = data.index(b"/Type /Pages")
    pages_num = int([mm for mm in re.finditer(rb"(\d+) 0 obj", data) if mm.start() < at][-1].group(1))
    size = int(re.search(rb"/Size (\d+)", data).group(1))
    root = re.search(rb"/Root (\d+) 0 R", data).group(1)
    info = re.search(rb"/Info (\d+) 0 R", data).group(1)
    font = re.search(rb"/Font (\d+) 0 R", data).group(1)
    box = re.search(rb"/MediaBox \[[^\]]*\]", data).group(0)
    prev = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    page_num, content_num = size, size + 1
    stream = _content(FOREWORD)
    objs = {
        page_num: b"<< /Type /Page /Parent %d 0 R %s /Contents %d 0 R /Resources << /Font %s 0 R >> >>" % (
            pages_num, box, content_num, font),
        content_num: b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream) + 1, stream),
        pages_num: b"<< /Count %d /Kids [ %s ] /Type /Pages >>" % (
            len(kids) + 1, b" ".join(k + b" 0 R" for k in kids[:1] + [b"%d" % page_num] + kids[1:])),
    }
    out = bytearray(data)
    offsets = {}
    for num, body in objs.items():
        offsets[num] = len(out)
        out += b"%d 0 obj\n%s\nendobj\n" % (num, body)
    xref_off = len(out)
    out += _xref_table(offsets, size + 2)
    out += b"trailer\n<< /Size %d /Root %s 0 R /Info %s 0 R /Prev %d >>\n" % (size + 2, root, info, prev)
    # The editor counted its own appended lines as CRLF when computing startxref.
    out += b"startxref\n%d\n%%%%EOF\n" % (xref_off + bytes(out[len(data):xref_off]).count(b"\n"))
    return bytes(out)


VARIANTS = {"a_objstm_truncated": objstm_truncated, "b_linear_truncated": linear_truncated,
            "c_classic_notrailer": classic_notrailer, "d_incremental_broken": incremental_broken,
            "e_info_grown": lambda: info_grown(False), "f_info_grown_startxref": lambda: info_grown(True),
            "g_incremental_insert": incremental_insert}

if __name__ == "__main__":
    import json
    truth = json.loads((D / "truth.json").read_text("utf-8"))
    truth["g_inserted_page"] = {"after_page": 1, "texts": FOREWORD}
    (D / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
    for name, fn in VARIANTS.items():
        (D / f"{name}.pdf").write_bytes(fn())
        print(name)
