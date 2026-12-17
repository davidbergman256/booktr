#!/bin/bash
# Rebuild all variants + truth.json. Run from anywhere with the tools venv python.
set -e
PY=${TOOLS_PY:-/home/user/harden/toolsvenv/bin/python}
G="$(cd "$(dirname "$0")" && pwd)"; C="$(dirname "$G")"; W="$(mktemp -d)"
for v in none photo pngphoto; do
  "$PY" "$G/make_book.py" "$W/rl_$v.pdf" "$W/truth_$v.json" $v
  "$PY" "$G/normalize.py" "$W/rl_$v.pdf" "$W/lin_$v.pdf"
  "$PY" "$G/wordorder.py" "$W/lin_$v.pdf" "$W/word_$v.pdf"
  "$PY" "$G/incremental.py" "$W/word_$v.pdf" "$W/inc_$v.pdf"
done
"$PY" "$G/cut.py" "$W/inc_photo.pdf" "$C/a_cut_in_last_jpeg.pdf" 0.55
"$PY" "$G/cut.py" "$W/inc_pngphoto.pdf" "$C/b_cut_in_last_flate_image.pdf" 0.5
"$PY" "$G/cut.py" "$W/inc_none.pdf" "$C/c_cut_in_last_content_stream.pdf" 0.5
"$PY" - "$W" "$C" <<'PYEOF'
import json, sys, pymupdf
W, C = sys.argv[1:3]
truth = {}
for key, v, pdf in [("a", "photo", "a_cut_in_last_jpeg.pdf"), ("b", "pngphoto", "b_cut_in_last_flate_image.pdf"),
                    ("c", "none", "c_cut_in_last_content_stream.pdf")]:
    pages = json.load(open(f"{W}/truth_{v}.json"))["pages"]
    doc = pymupdf.open(f"{C}/{pdf}")
    truth[key] = {"pdf": pdf, "intact_pages": pages,
                  "mupdf_page_text": [p.get_text() for p in doc]}
json.dump(truth, open(f"{C}/truth.json", "w"), indent=1, ensure_ascii=False)
PYEOF
rm -rf "$W"
