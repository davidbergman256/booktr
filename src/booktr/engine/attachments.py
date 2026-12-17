"""The book inside a PDF wrapper: portfolios and "open the attachment" cover sheets.

Libraries, publishers and Acrobat deliver a book as an embedded file: a PDF
Portfolio (catalog /Collection) shows only a stock "open this PDF portfolio in
Acrobat" page, and an interlibrary-loan delivery is a one-page cover letter
with the book attached (/EmbeddedFiles, FileAttachment annotation). The pages
a reader without an attachments panel sees are not the book, so translating
them would print a Czech cover letter pointing to an attachment the output no
longer has. The job keeps the embedded book itself instead.
"""
from __future__ import annotations

import ctypes
import logging
from pathlib import Path

log = logging.getLogger(__name__)

# A cover sheet is a page or two; a longer document is the book itself and its
# attachments are supplements.
MAX_WRAPPER_PAGES = 2
# Portfolios inside portfolios are opened this deep at most.
MAX_DEPTH = 3
PDF_HEADER_WINDOW = 1024


def _pdf_data(data: bytes) -> bytes | None:
    offset = data.find(b"%PDF-", 0, PDF_HEADER_WINDOW + 5)
    return data[offset:] if offset >= 0 else None


def _wide_string(function, handle) -> str:
    """A UTF-16LE string from a PDFium getter that reports its byte length."""
    length = function(handle, None, 0)
    if length <= 2:
        return ""
    buffer = ctypes.create_string_buffer(length)
    function(handle, ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ushort)), length)
    return buffer.raw[:length - 2].decode("utf-16-le", "replace")


def _attachment(raw, handle) -> tuple[str, bytes] | None:
    """Name and bytes of a PDF attachment, None for other files or unreadable data."""
    size = ctypes.c_ulong()
    name = _wide_string(raw.FPDFAttachment_GetName, handle)
    mime = _wide_string(raw.FPDFAttachment_GetSubtype, handle).lower()
    if not (name.lower().endswith(".pdf") or "pdf" in mime):
        return None
    raw.FPDFAttachment_GetFile(handle, None, 0, ctypes.byref(size))
    if not size.value:
        return None
    data = (ctypes.c_char * size.value)()
    written = ctypes.c_ulong()
    if not raw.FPDFAttachment_GetFile(handle, data, size.value, ctypes.byref(written)):
        return None
    pdf = _pdf_data(bytes(data)[:written.value])
    return (name, pdf) if pdf else None


def _attachments(pdf, raw, pages: int) -> list[tuple[str, bytes]]:
    found = []
    for index in range(raw.FPDFDoc_GetAttachmentCount(pdf.raw)):
        handle = raw.FPDFDoc_GetAttachment(pdf.raw, index)
        if handle:
            found.append(_attachment(raw, handle))
    # Files attached as page annotations ("attach file as comment") need not
    # be listed in the document's /EmbeddedFiles name tree.
    for index in range(min(pages, MAX_WRAPPER_PAGES)):
        page = pdf[index]
        try:
            for number in range(raw.FPDFPage_GetAnnotCount(page.raw)):
                annot = raw.FPDFPage_GetAnnot(page.raw, number)
                if not annot:
                    continue
                try:
                    if raw.FPDFAnnot_GetSubtype(annot) == raw.FPDF_ANNOT_FILEATTACHMENT:
                        handle = raw.FPDFAnnot_GetFileAttachment(annot)
                        if handle:
                            found.append(_attachment(raw, handle))
                finally:
                    raw.FPDFPage_CloseAnnot(annot)
        finally:
            page.close()
    unique, seen = [], set()
    for item in found:
        if item and item[1] not in seen:
            seen.add(item[1])
            unique.append(item)
    return unique


def _collection(data: bytes | Path) -> tuple[bool, str]:
    """Whether the catalog is a PDF Portfolio, and the name of its initial document."""
    import io

    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import resolve1
    from pdfminer.utils import decode_text

    try:
        stream = io.BytesIO(data) if isinstance(data, bytes) else open(data, "rb")
        with stream:
            collection = resolve1(PDFDocument(PDFParser(stream)).catalog.get("Collection"))
            if not isinstance(collection, dict):
                return False, ""
            initial = resolve1(collection.get("D"))
            return True, decode_text(initial) if isinstance(initial, bytes) else ""
    except Exception:  # noqa: BLE001 - an unreadable catalog is not a portfolio
        return False, ""


def _page_count(data: bytes) -> int:
    import pypdfium2 as pdfium

    try:
        with pdfium.PdfDocument(data) as pdf:
            return len(pdf)
    except Exception:  # noqa: BLE001 - damaged or password-locked attachment
        return 0


def attached_book(source: bytes | Path, depth: int = 0) -> tuple[bytes, str] | None:
    """The embedded book PDF and its file name when ``source`` only wraps it, else None.

    A portfolio always wraps its documents: take its initial document when
    that is a PDF, otherwise the longest PDF. A plain PDF of at most two pages
    wraps a longer embedded PDF (a delivery cover sheet). Unreadable files and
    attachments leave the source as it is; ingest explains those.
    """
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    try:
        pdf = pdfium.PdfDocument(source)
    except Exception:  # noqa: BLE001 - ingest reports why the source cannot be opened
        return None
    try:
        if not raw.FPDFDoc_GetAttachmentCount(pdf.raw) and len(pdf) > MAX_WRAPPER_PAGES:
            return None
        pages = len(pdf)
        attachments = _attachments(pdf, raw, pages)
    except Exception:  # noqa: BLE001 - a broken attachment tree is not a wrapper
        log.warning("Could not read the source PDF's attachments")
        return None
    finally:
        pdf.close()
    if not attachments:
        return None
    portfolio, initial = _collection(source)
    counted = [(name, data, _page_count(data)) for name, data in attachments]
    readable = [item for item in counted if item[2]]
    if not readable:
        return None
    chosen = next((item for item in readable if portfolio and initial and item[0] == initial), None)
    if chosen is None:
        chosen = max(readable, key=lambda item: (item[2], len(item[1])))
    if not portfolio and not (pages <= MAX_WRAPPER_PAGES and chosen[2] > pages):
        return None
    log.info("Source PDF wraps an embedded PDF (%d pages); reading the embedded book", chosen[2])
    name, data = chosen[0], chosen[1]
    if depth + 1 < MAX_DEPTH:
        inner = attached_book(data, depth + 1)
        if inner is not None:
            return inner
    return data, Path(name.replace("\\", "/")).stem if name else ""
