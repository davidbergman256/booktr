#!/bin/bash
# run.sh SNAPSHOT_DIR PDF OUT_DIR [harness args...]  -> JSON report on stdout and in OUT_DIR/report.json
# BOOKTR_PY: python of a venv with BookTr's dependencies (default: python3)
SNAP="$1"; PDF="$2"; OUT="$3"; shift 3
H="$(cd "$(dirname "$0")" && pwd)"
# Cap address space so a runaway case dies with MemoryError instead of OOM-killing other agents.
ulimit -v "${HARNESS_VMEM_KB:-12000000}" 2>/dev/null
PYTHONPATH="$SNAP/src:$SNAP/tests" exec "${BOOKTR_PY:-python3}" "$H/run_pdf.py" "$PDF" --out "$OUT" "$@"
