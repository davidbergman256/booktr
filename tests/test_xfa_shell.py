"""Dynamic XFA forms are refused, not translated as their "Please wait" page (corpus FA14).

LiveCycle Designer saves a dynamic XFA form with one static page holding only
Adobe's placeholder ("Please wait... If this message is not eventually replaced
by the proper contents of the document..."); the real text lives in the XFA
template packet. BookTr translated the placeholder and reported success. A
static XFA form, whose pages print the template text, is still read as usual.
The fixtures are hand-written PDF bytes.
"""
import pypdfium2 as pdfium
import pytest

from booktr import strings_cs
from booktr.engine import Engine, ingest
from booktr.errors import BookTrError
from booktr.state import Job, list_unfinished
from mock_api import MockApi

PLACEHOLDER = ["Please wait...",
               "If this message is not eventually replaced by the proper contents of the document, your PDF",
               "viewer may not be able to display this type of document."]
OTHER_SHELL = ["To view the full contents of this document, you need a later version of the PDF viewer.",
               "You can upgrade to the latest version of Adobe Reader from the Adobe website."]
PROSE = ["This booklet explains how the winter heating assistance programme works, who may apply,",
         "and what happens after an application has been received by the regional office. Please read",
         "it carefully before you fill in the application form at the end of the booklet. Payments are",
         "sent directly to the energy supplier and appear as a credit on the next bill."]


def _escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _template() -> bytes:
    body = "".join(f"<p>{line}</p>" for line in PROSE)
    return ('<template xmlns="http://www.xfa.org/schema/xfa-template/2.8/"><subform name="form1" layout="tb">'
            '<draw name="title"><value><text>Winter Heating Assistance Guide</text></value></draw>'
            '<draw name="intro"><value><exData contentType="text/html"><body xmlns="http://www.w3.org/1999/xhtml">'
            + body + '</body></exData></value></draw>'
            '<field name="ApplicantName"><caption><value><text>Full name of applicant</text></value></caption></field>'
            '</subform></template>').encode("utf-8")


def _write(lines: list[str], needs_rendering: bool) -> bytes:
    content = b"BT /F1 10 Tf 14 TL 40 760 Td" + b"".join(b" (" + _escape(line) + b") '" for line in lines) + b" ET"
    packets = [b'<xdp:xdp xmlns:xdp="http://ns.adobe.com/xdp/">', _template(),
               b'<xfa:datasets xmlns:xfa="http://www.xfa.org/schema/xfa-data/1.0/"><xfa:data><form1>'
               b'<ApplicantName>Harold Pemberton</ApplicantName></form1></xfa:data></xfa:datasets>', b"</xdp:xdp>"]
    names = [b"preamble", b"template", b"datasets", b"postamble"]
    xfa = b" ".join(b"(%s) %d 0 R" % (name, 6 + n) for n, name in enumerate(names))
    objects = [b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [] /XFA [" + xfa + b"] >>"
               + (b" /NeedsRendering true" if needs_rendering else b"") + b" >>",
               b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R "
               b"/Resources << /Font << /F1 3 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"]
    objects += [b"<< /Length %d >>\nstream\n" % len(packet) + packet + b"\nendstream" for packet in packets]
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


class _NoTranslation(MockApi):
    def complete(self, model, system, user, *args, **kwargs):
        tag = system.split("]", 1)[0].lstrip("[")
        assert tag in ("LANG", "OCR"), f"paid {tag} call for a dynamic XFA placeholder page"
        return super().complete(model, system, user, *args, **kwargs)


def _shell(data: bytes) -> bool:
    pdf = pdfium.PdfDocument(data)
    try:
        return ingest._xfa_shell(pdf)
    finally:
        pdf.close()


@pytest.mark.parametrize("lines,needs_rendering", [(PLACEHOLDER, True), (PLACEHOLDER, False),
                                                   (OTHER_SHELL, True), (OTHER_SHELL, False)],
                         ids=["please-wait", "please-wait-foreground", "other-shell", "other-shell-foreground"])
def test_dynamic_xfa_placeholder_is_refused_permanently(tmp_path, config, lines, needs_rendering):
    assert _shell(_write(lines, needs_rendering))
    source = tmp_path / "Heating guide.pdf"
    source.write_bytes(_write(lines, needs_rendering))
    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")
    config.output_dir = str(tmp_path / "out")
    with pytest.raises(BookTrError) as caught:
        Engine(job, _NoTranslation(), config).run()
    assert caught.value.code == "xfa_form" and caught.value.permanent
    assert strings_cs.ERROR_ACTIONS["xfa_form"] == strings_cs.PICK_OTHER
    assert "Adobe" in strings_cs.ERRORS["xfa_form"]
    assert job.progress()["status"] == "refused"
    assert list_unfinished(tmp_path / "jobs") == []
    assert not list(tmp_path.rglob("Kniha*.pdf"))


def test_static_xfa_form_printing_its_template_is_read(fake_engine):
    printed = ["Winter Heating Assistance Guide", *PROSE, "Full name of applicant"]
    assert not _shell(_write(printed, needs_rendering=False))
    fake_engine.job.source_pdf.write_bytes(_write(printed, needs_rendering=False))
    pages = ingest.run(fake_engine)
    text = " ".join(" ".join(block["text"].split()) for page in pages for block in page["blocks"])
    assert "winter heating assistance programme" in text
