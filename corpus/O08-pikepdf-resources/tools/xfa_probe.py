import sys, re, ctypes
sys.path.insert(0, "/home/user/harden/snaps/O08-pikepdf-resources-h/src")
import pypdfium2 as pdfium, pypdfium2.raw as raw
from booktr.engine import ingest
pdf = pdfium.PdfDocument(sys.argv[1])
print("formtype", pdf.get_formtype(), "packets", raw.FPDF_GetXFAPacketCount(pdf.raw), "shell", ingest._xfa_shell(pdf))
shown = " ".join(pdf[i].get_textpage().get_text_bounded() or "" for i in range(len(pdf)))
print("shown chars", len(shown), repr(shown[:400]))
import xml.etree.ElementTree as ET
tw=set(); vals=[]
for n in range(raw.FPDF_GetXFAPacketCount(pdf.raw)):
    size = ctypes.c_ulong()
    if not raw.FPDF_GetXFAPacketContent(pdf.raw, n, None, 0, ctypes.byref(size)) or not size.value: continue
    buf = ctypes.create_string_buffer(size.value)
    raw.FPDF_GetXFAPacketContent(pdf.raw, n, buf, size.value, ctypes.byref(size))
    try: root = ET.fromstring(buf.raw[:size.value])
    except Exception as e: print("packet", n, "parse fail", e); continue
    print("packet", n, root.tag)
    for el in root.iter():
        if isinstance(el.tag,str) and el.tag.rsplit("}",1)[-1] in ("draw","caption"):
            for v in el:
                if isinstance(v.tag,str) and v.tag.rsplit("}",1)[-1]=="value":
                    t=" ".join(v.itertext()); vals.append(t); tw.update(re.findall(r"[^\W\d_]{4,}", t.casefold()))
sw=set(re.findall(r"[^\W\d_]{4,}", shown.casefold()))
print(len(tw), len(sw), len(tw&sw)); print(sorted(tw-sw)[:80]); print(vals[:15])
