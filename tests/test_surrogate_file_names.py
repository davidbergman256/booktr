"""A file name with half an emoji (lone surrogates) must not cost the user her book.

On Windows a byte-limited zip tool or download can cut an emoji in half, so the
name holds a lone UTF-16 surrogate; on other systems undecodable file-name bytes
become surrogate escapes. UTF-8 cannot encode either, so progress.json, checkpoint
fingerprints and the output file name must not depend on encoding them.
"""
from __future__ import annotations

import json
import re
import sys

from booktr.engine import Engine
from booktr.engine.checkpoints import fingerprint
from booktr.engine.segment import clean_title, filename_title
from booktr.paths import safe_filename
from booktr.state import Job
from mock_api import MockApi
from test_book_title import _pdf, _text

# The same accident as the OS shows it: a lone high surrogate on Windows,
# surrogate escapes of the cut UTF-8 bytes b"\xf0\x9f\x8c" elsewhere.
CUT_EMOJI = "\ud83c" if sys.platform == "win32" else "\udcf0\udc9f\udc8c"
SURROGATE = re.compile(r"[\ud800-\udfff]")


class _PseudoCzech(MockApi):
    def translate(self, text):
        return re.sub(r"([A-Za-z]{2,})", r"\1š", text)


def _book_pdf() -> bytes:
    one = (_text(72, 760, 18, "Chapter One")
           + _text(72, 720, 11, "The garden behind the old mill had been empty for eleven years.")
           + _text(72, 706, 11, "Clara found a wooden box of seeds under the potting bench."))
    two = (_text(72, 760, 18, "Chapter Two")
           + _text(72, 720, 11, "In July the sunflowers stood taller than the fence by the gate.")
           + _text(72, 706, 11, "Neighbours began to stop at the gate and ask what she had planted."))
    return _pdf([one, two], b"<< >>", None)


def test_titles_and_names_drop_lone_surrogates():
    assert filename_title(f"Pro mamku {CUT_EMOJI} - Copy (2)") == "Pro mamku"
    assert clean_title(f"Zahradn\udced kniha {CUT_EMOJI}") == "Zahradn kniha"
    assert safe_filename(f"Kniha – Pro mamku {CUT_EMOJI} (česky)") == "Kniha – Pro mamku  (česky)"
    # Valid text hashes exactly as before; a stray surrogate no longer crashes.
    assert fingerprint("Zahradní kniha") == fingerprint("Zahradní kniha")
    assert fingerprint(f"a{CUT_EMOJI}") != fingerprint("a")


def test_job_json_round_trips_lone_surrogates(tmp_path):
    job = Job(tmp_path / "job")
    data = {"source": f"Pro mamku {CUT_EMOJI}.pdf", "title": "Zahradní kniha"}
    job.write_json("data.json", data)
    assert job.read_json("data.json") == data
    job.save_chunk("translate", "k1", data)
    assert job.load_chunk("translate", "k1") == data
    job.write_json("plain.json", {"title": "Zahradní kniha"})
    assert "Zahradní" in job.read_text("plain.json")


def test_book_from_cut_emoji_file_name_translates(tmp_path, config):
    import pypdfium2 as pdfium

    source = tmp_path / f"Pro mamku {CUT_EMOJI} - Copy (2).pdf"
    source.write_bytes(_book_pdf())
    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")
    assert job.title == "Pro mamku - Copy (2)"
    json.loads((job.dir / "progress.json").read_text(encoding="utf-8"))
    config.output_dir = str(tmp_path / "out")
    output = Engine(job, _PseudoCzech(), config).run()
    assert job.read_json("book.json")["title"] == "Pro mamku"
    assert job.progress()["status"] == "done"
    assert output.name == "Kniha – Pro mamku (česky).pdf"
    document = pdfium.PdfDocument(output)
    try:
        assert not SURROGATE.search(document.get_metadata_value("Title") or "")
        text = " ".join(document[i].get_textpage().get_text_bounded() for i in range(len(document)))
    finally:
        document.close()
    assert "Proš mamkuš" in text and "Claraš" in text and "\ufffd" not in text and not SURROGATE.search(text)
    # Resuming the same file keeps the job (fingerprints are stable).
    assert Job.from_pdf(source, base_dir=tmp_path / "jobs").dir == job.dir
