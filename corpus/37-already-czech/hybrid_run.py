"""Evidence helper (not used by the gate): run with the app venv as
   PYTHONPATH=SNAP/src:SNAP/tests python hybrid_run.py var_b.pdf --out runs/b_hybrid
Realistic-model simulation for mixed books: Czech paragraphs come back unchanged
(what a real translator does with text already in Czech), English ones get the
pseudo-translation. LANG answers 'cs' for Czech-dominant samples, 'en' otherwise."""
import re, sys
sys.path.insert(0, "/home/user/harden/harness")
import run_pdf
orig = run_pdf.build_api
CZ = re.compile(r"[ěščřžýůťďňĚŠČŘŽÝŮŤĎŇ]")
def build_api(mode, truth):
    api = orig("pseudo", truth)
    pseudo = api.translate
    def translate(text):
        return text if len(CZ.findall(text)) >= 3 else pseudo(text)
    api.translate = translate
    base = api.complete
    def complete(model, system, user, images=None, json_mode=False, *, reasoning_effort=None):
        if system.startswith("[LANG]"):
            api.calls.append("LANG")
            return "cs" if len(CZ.findall(user)) > 20 else "en"
        return base(model, system, user, images, json_mode, reasoning_effort=reasoning_effort)
    api.complete = complete
    return api
run_pdf.build_api = build_api
sys.exit(run_pdf.main())
