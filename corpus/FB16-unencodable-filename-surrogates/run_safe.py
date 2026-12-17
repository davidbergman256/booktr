"""Workaround runner until harness/run_pdf.py writes surrogate-safe JSON.

Same CLI as harness/run_pdf.py; forces ensure_ascii=True so a report that contains the
source path's surrogate escapes can be written (json.loads restores them).
Usage: PYTHONPATH=SNAP/src:SNAP/tests appvenv/bin/python run_safe.py PDF --out DIR [args]
"""
import json as _json
import sys
import types

sys.path.insert(0, "/home/user/harden/harness")
import run_pdf  # noqa: E402

shim = types.SimpleNamespace(**{k: getattr(_json, k) for k in dir(_json) if not k.startswith("__")})
shim.dumps = lambda obj, **kw: _json.dumps(obj, **{**kw, "ensure_ascii": True})
run_pdf.json = shim
sys.exit(run_pdf.main())
