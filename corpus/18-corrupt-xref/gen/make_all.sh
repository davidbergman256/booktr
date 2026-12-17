#!/bin/bash
# Regenerate every committed PDF of 18-corrupt-xref (tools venv: reportlab, pikepdf, pillow).
set -e
D="$(cd "$(dirname "$0")/.." && pwd)"
PY="${TOOLS_PY:-/home/user/harden/toolsvenv/bin/python}"
"$PY" "$D/gen/make_base.py" "$D"
"$PY" "$D/gen/corrupt.py" "$D"
# variants b-e were explored and dropped (both PDFium and pdfminer refuse b/c; d/e read consistently)
rm -f "$D"/b_linear_truncated.pdf "$D"/c_classic_notrailer.pdf "$D"/d_incremental_broken.pdf "$D"/e_info_grown.pdf
