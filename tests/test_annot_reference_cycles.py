"""Comment threads whose annotation references form a DAG ending in a cycle.

A reviewer's sticky-note thread: every reply points at the previous one
(/IRT) and reuses its popup, whose /Parent names the previous reply too;
only the newest reply's popup points back at it. None of these
annotations carries /Type /Annot. pdfplumber's recursive resolver expands each reply through
both routes, so time and memory double with every reply before the cycle
is ever met. Ingest must read such a page in moments.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from booktr.engine import ingest

REPLIES = 40
PARAGRAPHS = [
    "Every morning the retreating tide writes a sentence along the beach.",
    "The gulls arrive before the walkers and read it first.",
    "By noon the wind has rubbed most of the words away again.",
]


def _pdf() -> bytes:
    """Hand-written Letter PDF: two text pages; page 1 carries the thread,
    a URI link and a link to page 2."""
    def line(y, text, size=11):
        return b"BT /F1 %g Tf 1 0 0 1 72 %g Tm (%s) Tj ET\n" % (size, y, text.encode("ascii"))

    streams = [line(700, "Reading the Tide Line", 18) + b"".join(
                   line(660 - 20 * n, text) for n, text in enumerate(PARAGRAPHS)),
               line(700, "The evening shore is quiet and the sentence is gone.")]
    # 1 catalog, 2 pages, 3 font, 4/5 page 1, 6/7 page 2, 8 URI link,
    # 9 GoTo link, then reply k at 10 + 2k and its popup at 11 + 2k.
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [5 0 R 7 0 R] /Count 2 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    reply = [10 + 2 * k for k in range(REPLIES)]
    annots = b" ".join(b"%d 0 R" % n for n in [8, 9] + [r + d for r in reply for d in (0, 1)])
    for n, content in enumerate(streams):
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        extra = b" /Annots [%s]" % annots if n == 0 else b""
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >>%s >>" % (len(objects), extra))
    objects.append(b"<< /Subtype /Link /Rect [72 655 300 670] /A << /S /URI /URI (https://example.org/tide) "
                   b"/Next 8 0 R >> /P 5 0 R >>")
    objects.append(b"<< /Subtype /Link /Rect [72 635 300 650] /Dest [7 0 R /XYZ 72 720 null] /P 5 0 R >>")
    for k in range(REPLIES):
        # Reply k answers reply k-1 and reuses its popup, whose /Parent is
        # reply k-1 again; the oldest reply has neither. Only the newest
        # reply's popup is its own, closing the cycle at the far end.
        links = b""
        if k:
            popup = reply[k] + 1 if k == REPLIES - 1 else reply[k - 1] + 1
            links = b" /IRT %d 0 R /Popup %d 0 R" % (reply[k - 1], popup)
        objects.append(b"<< /Subtype /Text /Rect [560 %d 580 %d] /Contents (Reply %d) /T (Reviewer) "
                       b"/NM (r%d)%s /P 5 0 R >>" % (300 + 10 * k, 310 + 10 * k, k, k, links))
        objects.append(b"<< /Subtype /Popup /Rect [400 500 600 600] /Parent %d 0 R /Open false >>" % reply[k])
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


_PROBE = """
import json, sys
import pdfplumber
from booktr.engine import ingest
with pdfplumber.open(sys.argv[1]) as pdf:
    annotations = ingest._note_annotations(pdf)
    page2 = pdf.pages[1].page_obj.pageid
print(json.dumps({"page2": page2, "pages": {str(i): [
    {"subtype": a["data"]["Subtype"].name, "contents": a["contents"], "uri": a["uri"], "x0": a["x0"],
     "top": a["top"], "dest": [getattr(v, "objid", None) if hasattr(v, "objid") else getattr(v, "name", v)
                              for v in a["data"].get("Dest") or []],
     "keys": sorted(a["data"])} for a in annots] for i, annots in annotations.items()}}))
"""


@pytest.fixture(scope="module")
def thread_pdf(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("thread") / "thread.pdf"
    path.write_bytes(_pdf())
    return path


@pytest.fixture(scope="module")
def probe(thread_pdf) -> dict:
    """Read the annotations in a child process, so a regression fails in
    seconds instead of hanging the suite while memory runs out."""
    source = str(Path(ingest.__file__).resolve().parents[2])
    try:
        done = subprocess.run([sys.executable, "-c", _PROBE, str(thread_pdf)], capture_output=True,
                              text=True, encoding="utf-8", timeout=20,
                              env={**os.environ, "PYTHONPATH": source})
    except subprocess.TimeoutExpired:
        pytest.fail("reading a comment thread's annotations did not finish in 20 s")
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def test_reply_thread_annotations_are_read_without_following_references(probe):
    page1, page2 = probe["pages"]["0"], probe["pages"]["1"]
    assert page2 == []
    assert len(page1) == 2 + 2 * REPLIES
    uri, goto = page1[:2]
    assert uri["subtype"] == "Link" and uri["uri"] == "https://example.org/tide"
    assert goto["subtype"] == "Link" and goto["dest"] == [probe["page2"], "XYZ", 72, 720, None]
    assert goto["x0"] == pytest.approx(72) and goto["top"] == pytest.approx(792 - 650)
    replies = [a for a in page1 if a["subtype"] == "Text"]
    assert [a["contents"] for a in replies] == [f"Reply {k}" for k in range(REPLIES)]
    for annotation in page1:
        # Thread and ownership links are never carried along.
        assert not {"IRT", "Popup", "Parent", "P", "Kids"} & set(annotation["keys"])


def test_essay_with_reply_thread_is_ingested(probe, fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf())

    pages = ingest.run(fake_engine)

    assert fake_engine.api.calls == []
    text = " ".join(" ".join(block["text"].split()) for block in pages[0]["blocks"])
    assert all(paragraph in text for paragraph in PARAGRAPHS)
    assert pages[0]["footnotes"] == []
    assert "sentence is gone" in " ".join(block["text"] for block in pages[1]["blocks"])
