"""Run run_pdf.main with an OCR_ANCHORS handler that behaves like an honest model:
returns the supplied blocks unchanged (no printed markers found) and logs the request."""
import json, sys, os
sys.path.insert(0, "/home/user/harden/harness")
import run_pdf
orig = run_pdf.build_api
LOG = os.environ.get("ANCHOR_LOG", "/tmp/claude-0/s/926889442711/scratchpad/anchors.jsonl")
def build_api(mode, truth):
    api = orig(mode, truth)
    base = api.complete
    def complete(model, system, user, images=None, json_mode=False, *, reasoning_effort=None):
        tag = system.split("]", 1)[0].lstrip("[")
        if tag == "OCR_ANCHORS":
            api.calls.append(tag)
            data = json.loads(user)
            with open(LOG, "a") as f:
                f.write(json.dumps(data, ensure_ascii=False) + "\n")
            return json.dumps({"blocks": data["blocks"]}, ensure_ascii=False)
        return base(model, system, user, images, json_mode, reasoning_effort=reasoning_effort)
    api.complete = complete
    return api
run_pdf.build_api = build_api
sys.exit(run_pdf.main())
