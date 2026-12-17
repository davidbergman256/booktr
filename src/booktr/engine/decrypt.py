"""Decrypt PDFs whose crypt filters PDFium and pdfminer do not handle.

The standard security handler V4/V5 lets a document choose different crypt
filters for streams and strings (/StmF, /StrF, /EFF), and lets a single
stream opt out with its own /Crypt filter (ISO 32000-1, 7.4.10 and 7.6.5).
Acrobat and MuPDF honour both. PDFium refuses StmF != StrF as "password
required" and ignores a stream's own /Crypt filter (it decrypts the clear
data into noise, so a picture comes out blank); pdfminer rejects both.

Books like that open in every viewer without a password, so write one plain
copy with the empty password through pdfminer's parser and key derivation,
which both readers can then share.
"""
from __future__ import annotations

import functools
import io
import logging
import re

log = logging.getLogger(__name__)

# A stream filter named /Crypt (not /CryptFilter...). Names are never
# encrypted, so a byte search of the file finds every such stream.
CRYPT_FILTER = re.compile(rb"/Crypt(?=[\s/\[\]<>()%{}]|$)")
_DELIMITERS = b"#()<>[]{}/%"


@functools.cache
def _document_class():
    from pdfminer.pdfdocument import (PDFDocument, PDFEncryptionError, PDFStandardSecurityHandlerV4,
                                      PDFStandardSecurityHandlerV5)
    from pdfminer.psparser import LIT, PSLiteral, literal_name
    from pdfminer.pdftypes import resolve1

    def is_crypt(value) -> bool:
        value = resolve1(value)
        return isinstance(value, PSLiteral) and literal_name(value) == "Crypt"

    class MixedCryptFilters:
        """Per-object crypt filter choice: StrF for strings, StmF, EFF or the stream's own /Crypt."""

        def init_params(self) -> None:
            param = self.param
            stmf = literal_name(param.get("StmF", LIT("Identity")))
            strf = literal_name(param.get("StrF", LIT("Identity")))
            self.param = {**param, "StmF": LIT(strf), "StrF": LIT(strf)}
            try:
                super().init_params()
            finally:
                self.param = param
            self.stmf = stmf
            self.eff = literal_name(param.get("EFF", LIT(stmf)))
            if self.stmf not in self.cfm or self.eff not in self.cfm:
                raise PDFEncryptionError(f"Undefined crypt filter: param={param!r}")

        def decrypt(self, objid, genno, data, attrs=None, name=None):
            if attrs is not None and name is None:
                name = self.stmf
                filters = resolve1(attrs.get("Filter"))
                filters = list(filters) if isinstance(filters, list) else [filters] if filters else []
                if filters and is_crypt(filters[0]):
                    # The stream names its own crypt filter (default Identity);
                    # drop it so the remaining filters decode the clear data.
                    params = resolve1(attrs.get("DecodeParms"))
                    first = resolve1(params[0] if isinstance(params, list) and params else params)
                    name = literal_name(first.get("Name", LIT("Identity"))) if isinstance(first, dict) else "Identity"
                    attrs["Filter"] = filters[1:]
                    if isinstance(params, list):
                        attrs["DecodeParms"] = params[1:]
                    else:
                        attrs.pop("DecodeParms", None)
                    if not attrs["Filter"]:
                        del attrs["Filter"]
                        attrs.pop("DecodeParms", None)
                elif literal_name(resolve1(attrs.get("Type", ""))) == "EmbeddedFile":
                    name = self.eff
            return super().decrypt(objid, genno, data, attrs, name)

    class HandlerV4(MixedCryptFilters, PDFStandardSecurityHandlerV4):
        pass

    class HandlerV5(MixedCryptFilters, PDFStandardSecurityHandlerV5):
        pass

    class Document(PDFDocument):
        security_handler_registry = {**PDFDocument.security_handler_registry, 4: HandlerV4, 5: HandlerV5}

    return Document


def _name(name) -> bytes:
    raw = name if isinstance(name, bytes) else str(name).encode("utf-8")
    return b"/" + b"".join(bytes((c,)) if 0x21 <= c <= 0x7E and c not in _DELIMITERS else b"#%02X" % c
                           for c in raw)


def _token(obj) -> bytes:
    from pdfminer.pdftypes import PDFObjRef
    from pdfminer.psparser import PSKeyword, PSLiteral

    if obj is None:
        return b"null"
    if isinstance(obj, bool):
        return b"true" if obj else b"false"
    if isinstance(obj, int):
        return b"%d" % obj
    if isinstance(obj, float):
        return (("%.6f" % obj).rstrip("0").rstrip(".") or "0").encode("ascii")
    if isinstance(obj, (bytes, bytearray)):
        return b"<" + bytes(obj).hex().encode("ascii") + b">"
    if isinstance(obj, str):
        return b"<" + obj.encode("utf-8").hex().encode("ascii") + b">"
    if isinstance(obj, PSLiteral):
        return _name(obj.name)
    if isinstance(obj, PDFObjRef):
        return b"%d 0 R" % obj.objid
    if isinstance(obj, dict):
        return b"<<" + b"".join(_name(k) + b" " + _token(v) for k, v in obj.items()) + b">>"
    if isinstance(obj, (list, tuple)):
        return b"[" + b" ".join(_token(v) for v in obj) + b"]"
    if isinstance(obj, PSKeyword):
        return obj.name if isinstance(obj.name, bytes) else str(obj.name).encode("latin-1")
    raise ValueError(f"cannot write {type(obj).__name__}")


def decrypted_copy(data: bytes) -> bytes | None:
    """An unencrypted copy of a standard-security PDF that opens with the empty password, else None."""
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import PDFObjRef, PDFStream, decipher_all
    from pdfminer.psparser import literal_name

    try:
        document = _document_class()(PDFParser(io.BytesIO(data)), "")
        decipher = document.decipher
        if decipher is None:
            return None
        trailer: dict = {}
        objids: set[int] = set()
        for xref in document.xrefs:
            for key, value in (xref.get_trailer() or {}).items():
                trailer.setdefault(key, value)
            objids.update(xref.get_objids())
        if not isinstance(trailer.get("Root"), PDFObjRef):
            return None
        encrypt = trailer.get("Encrypt")
        skip = {0, encrypt.objid if isinstance(encrypt, PDFObjRef) else 0}
        bodies: dict[int, bytes] = {}
        for objid in sorted(objids - skip):
            try:
                obj = document.getobj(objid)
            except Exception:  # noqa: BLE001 - a missing object reads as null
                continue
            if isinstance(obj, PDFStream):
                attrs = dict(obj.attrs)
                if literal_name(attrs.get("Type", "")) in ("XRef", "ObjStm"):
                    continue
                if obj.rawdata is not None:
                    body = decipher(objid, obj.genno or 0, obj.rawdata, attrs)
                else:  # already decoded (an object stream's own data)
                    body = obj.data or b""
                    attrs.pop("Filter", None)
                    attrs.pop("DecodeParms", None)
                # Strings in a stream dictionary are encrypted like any other.
                attrs = decipher_all(decipher, objid, obj.genno or 0, attrs)
                attrs["Length"] = len(body)
                bodies[objid] = _token(attrs) + b"\nstream\n" + body + b"\nendstream"
            elif not (isinstance(obj, dict) and "Linearized" in obj):  # its offsets no longer hold
                bodies[objid] = _token(obj)
    except Exception as exc:  # noqa: BLE001 - not decryptable this way; keep the caller's path
        log.info("Crypt-filter decryption not possible: %s", type(exc).__name__)
        return None
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}
    for objid, body in bodies.items():
        offsets[objid] = len(out)
        out += b"%d 0 obj\n" % objid + body + b"\nendobj\n"
    size = max(offsets, default=0) + 1
    start = len(out)
    out += b"xref\n0 %d\n" % size
    out += b"".join(b"%010d 00000 n \n" % offsets[i] if i in offsets else b"0000000000 65535 f \n"
                    for i in range(size))
    tail = {"Size": size, **{k: trailer[k] for k in ("Root", "Info", "ID") if k in trailer}}
    out += b"trailer\n" + _token(tail) + b"\nstartxref\n%d\n%%%%EOF\n" % start
    return bytes(out)
