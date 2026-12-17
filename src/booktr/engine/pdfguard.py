"""Keep pdfminer from hanging on cyclic cross-reference chains and object references.

Damaged incremental updates (a metadata edit saved by a buggy tool) can loop
back on themselves. Viewers (PDFium, MuPDF, qpdf) open such books and show all
pages, but pdfminer, which every BookTr reader of the source uses (pdfplumber
layout, metadata titles, portfolio detection, decryption), does not notice:

* a trailer /Prev or /XRefStm offset that points at a cross-reference section
  already read (its own one) recurses until RecursionError, so the book was
  refused as unreadable;
* an indirect object whose value is a reference to itself, or a ring of such
  objects (a broken trailer /Info), makes ``resolve1`` loop forever inside
  ``PDFDocument.__init__``: the app hung with no progress at all.

``install`` patches ``PDFDocument`` once so an offset seen before ends the
chain, and a reference cycle resolves like a missing object (``None``; an
empty dictionary for ``dict_value``), as the PDF specification treats a
reference to a nonexistent object.
"""
from __future__ import annotations

import logging

log = logging.getLogger("booktr.engine.pdfguard")


def install() -> None:
    """Make every pdfminer ``PDFDocument`` cycle-safe; idempotent."""
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdftypes import PDFObjectNotFound, PDFObjRef

    if getattr(PDFDocument, "_booktr_cycle_safe", False):
        return
    read_xref_from = PDFDocument.read_xref_from
    getobj = PDFDocument.getobj

    def safe_read_xref_from(self, parser, start, xrefs):
        seen = self.__dict__.setdefault("_booktr_xref_offsets", set())
        if start in seen:
            log.warning("PDF cross-reference chain loops back to offset %s; ignoring the repeated link", start)
            return
        seen.add(start)
        read_xref_from(self, parser, start, xrefs)

    def safe_getobj(self, objid):
        obj = getobj(self, objid)
        if isinstance(obj, PDFObjRef):
            # An object that is only a reference to another: follow the chain
            # once (rare) so a cycle cannot spin resolve1 forever.
            seen = {objid}
            target = obj
            while isinstance(target, PDFObjRef):
                if target.objid in seen:
                    log.warning("PDF object %s is a reference cycle; treating it as missing", objid)
                    raise PDFObjectNotFound(objid)
                seen.add(target.objid)
                try:
                    target = getobj(self, target.objid)
                except PDFObjectNotFound:
                    break
        return obj

    PDFDocument.read_xref_from = safe_read_xref_from
    PDFDocument.getobj = safe_getobj
    PDFDocument._booktr_cycle_safe = True
