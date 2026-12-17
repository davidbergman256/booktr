"""Corpus regression gate.

  python3 regress.py SNAP_DIR [--gate | --all] [--only ID,ID] [--jobs N]

Each corpus case lives in corpus/<ID>/ with:
  case.json  {"pdf": "<file in that dir>", "harness_args": ["--mock","normal"], "slow": false}
  check.py   run as: toolsvenv/bin/python check.py <report.json>; exit 0 = acceptable behaviour,
             nonzero = failure (print the reason).
Markers: BASELINE_PASS (passed when first hunted), FIXED (a merged fix made it pass).
--gate (default) runs cases with a marker and not slow; --all runs every case.
Prints one JSON object per case, then a summary line {"summary": ...}. Exit 1 if any case fails.
"""
import argparse, json, subprocess, sys, shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import os
S = Path(os.environ.get("HARDEN_DIR") or Path(__file__).resolve().parent.parent)
H = S / "harness"
PY_TOOLS = Path(os.environ.get("TOOLS_PY") or S / "toolsvenv/bin/python")

def run_case(snap: Path, d: Path, tag: str):
    try:
        case = json.loads((d / "case.json").read_text("utf-8"))
    except Exception as e:
        return {"id": d.name, "ok": False, "reason": f"bad case.json: {e}"}
    out = d / f"regress-{tag}"
    shutil.rmtree(out, ignore_errors=True)
    pdf = d / case["pdf"]
    args = [str(H / "run.sh"), str(snap), str(pdf), str(out), "--timeout", str(case.get("timeout", 300)), *case.get("harness_args", [])]
    try:
        subprocess.run(args, capture_output=True, text=True, cwd=d, timeout=case.get("timeout", 300) + 60)
    except subprocess.TimeoutExpired:
        return {"id": d.name, "ok": False, "reason": "harness timeout"}
    rep = out / "report.json"
    if not rep.is_file():
        return {"id": d.name, "ok": False, "reason": "no report.json produced"}
    chk = subprocess.run([str(PY_TOOLS), str(d / "check.py"), str(rep)], capture_output=True, text=True, cwd=d, timeout=300)
    return {"id": d.name, "ok": chk.returncode == 0, "reason": (chk.stdout + chk.stderr)[-800:]}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("snap")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--gate", action="store_true", help="default mode; accepted for clarity")
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--tag", default="gate")
    a = ap.parse_args()
    snap = Path(a.snap).resolve()
    dirs = []
    for d in sorted((S / "corpus").iterdir()):
        if not (d / "case.json").is_file() or not (d / "check.py").is_file():
            continue
        if a.only:
            if d.name not in a.only.split(","):
                continue
        elif not a.all:
            try:
                slow = json.loads((d / "case.json").read_text("utf-8")).get("slow", False)
            except Exception:
                slow = False
            if slow or not ((d / "BASELINE_PASS").exists() or (d / "FIXED").exists()):
                continue
        dirs.append(d)
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(lambda d: run_case(snap, d, a.tag), dirs))
    for r in results:
        print(json.dumps(r, ensure_ascii=False))
    bad = [r["id"] for r in results if not r["ok"]]
    print(json.dumps({"summary": {"ran": len(results), "failed": bad}}))
    sys.exit(1 if bad else 0)

if __name__ == "__main__":
    main()
