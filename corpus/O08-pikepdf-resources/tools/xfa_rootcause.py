import sys, re, ctypes
import pypdfium2 as pdfium, pypdfium2.raw as raw
import xml.etree.ElementTree as ET
pdf = pdfium.PdfDocument(sys.argv[1])
shown = " ".join(pdf[i].get_textpage().get_text_bounded() or "" for i in range(len(pdf)))
sw = set(re.findall(r"[^\W\d_]{4,}", shown.casefold()))
allw, textw, imgs = set(), set(), 0
for n in range(raw.FPDF_GetXFAPacketCount(pdf.raw)):
    size = ctypes.c_ulong()
    if not raw.FPDF_GetXFAPacketContent(pdf.raw, n, None, 0, ctypes.byref(size)) or not size.value: continue
    buf = ctypes.create_string_buffer(size.value)
    raw.FPDF_GetXFAPacketContent(pdf.raw, n, buf, size.value, ctypes.byref(size))
    try: root = ET.fromstring(buf.raw[:size.value])
    except Exception: continue
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.rsplit("}", 1)[-1] in ("draw", "caption"):
            for v in el:
                if isinstance(v.tag, str) and v.tag.rsplit("}", 1)[-1] == "value":
                    allw.update(re.findall(r"[^\W\d_]{4,}", " ".join(v.itertext()).casefold()))
                    for c in v:
                        local = c.tag.rsplit("}", 1)[-1]
                        if local == "image": imgs += 1
                        else: textw.update(re.findall(r"[^\W\d_]{4,}", " ".join(c.itertext()).casefold()))
print(f"image values: {imgs}; template words incl. images: {len(allw)} overlap {len(allw & sw)/len(allw):.1%}; "
      f"text-only template words: {len(textw)} overlap {len(textw & sw)/max(1,len(textw)):.1%}; page words {len(sw)}")
