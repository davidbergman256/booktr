"""Regenerate the FB15 PDFs from gen.md (needs pandoc + LibreOffice).

Usage: toolsvenv/bin/python make_pdf.py [OUT_DIR]
  sounds_without_letters.pdf               - Writer/HTML import, DejaVu Serif throughout
  sounds_without_letters_word_fallback.pdf - pandoc .docx (Cambria->Caladea) saved as PDF;
                                             the mark clusters fall back to DejaVu Serif runs
"""
import pathlib, shutil, subprocess, sys, tempfile

here = pathlib.Path(__file__).resolve().parent
out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else here).resolve()
with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    html = tmp / "sounds_without_letters.html"
    subprocess.run(["pandoc", str(here / "gen.md"), "-s", "-o", str(html), "--metadata", "pagetitle=x"], check=True)
    style = '<style>body,p,h1,h2{font-family:"DejaVu Serif";} p{font-size:11pt;text-align:justify}</style></head>'
    html.write_text(html.read_text(encoding="utf-8").replace("</head>", style), encoding="utf-8")
    subprocess.run(["soffice", "--headless", "--infilter=HTML (StarWriter)", "--convert-to",
                    "pdf:writer_pdf_Export", "--outdir", str(tmp), str(html)], check=True, capture_output=True)
    docx = tmp / "sounds_without_letters_word_fallback.docx"
    subprocess.run(["pandoc", str(here / "gen.md"), "-o", str(docx)], check=True)
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(docx)],
                   check=True, capture_output=True)
    for name in ("sounds_without_letters.pdf", "sounds_without_letters_word_fallback.pdf"):
        shutil.copyfile(tmp / name, out / name)
