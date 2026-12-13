"""Mock API: celá pipeline běží nasucho bez sítě.

Routuje podle značky na začátku system promptu ([TRANSLATE], [REVIEW], …),
takže testuje skutečné prompty a skutečné parsování enginu.
"""
from __future__ import annotations

import json


class MockApi:
    ocr_text = "Naskenovaný text.\n\nDruhý odstavec."

    def __init__(self, review_changes: dict[str, str] | None = None,
                 heading_changes: dict[str, str] | None = None):
        self.calls: list[str] = []
        self.review_changes = review_changes or {}
        self.heading_changes = heading_changes or {}

    def translate(self, text):
        return f"CZ: {text}"

    def complete(self, model, system, user, images=None, json_mode=False, *, reasoning_effort=None) -> str:
        tag = system.split("]", 1)[0].lstrip("[")
        self.calls.append(tag)

        if tag == "TRANSLATE":
            paragraphs = _paragraphs_from(user, "PARAGRAPHS_JSON:")
            return json.dumps({k: self.translate(v) for k, v in paragraphs.items()}, ensure_ascii=False)
        if tag == "REVIEW":
            source = _paragraphs_from(user, "SOURCE PARAGRAPHS_JSON:")
            patches = {k: v for k, v in self.review_changes.items() if k in source}
            return json.dumps(patches, ensure_ascii=False)
        if tag == "HEADINGS":
            current = _paragraphs_from(user, "CURRENT CZECH_JSON:")
            return json.dumps({**current, **self.heading_changes}, ensure_ascii=False)
        if tag == "STYLE_GUIDE":
            return json.dumps({"style": "Test narrative style.", "character_context": "Alice is a character."})
        if tag == "STYLE_REDUCE" and "CANONICAL_EVIDENCE_JSON:" in user:
            evidence = _paragraphs_from(user, "CANONICAL_EVIDENCE_JSON:")
            return json.dumps({
                "glossary": [{"term": group["term"], "czech": group["candidates"][0]["czech"],
                              "note": "Synthetic canonical guidance."} for group in evidence["glossary"]],
                "register": [{"pair": group["pair"], "form": group["candidates"][0]["form"],
                              "note": "Synthetic canonical guidance."} for group in evidence["register"]],
                "style": "Test narrative style.",
            })
        if tag in ("STYLESHEET", "STYLE_REDUCE"):
            if isinstance(json_mode, dict):
                fields = {"synopsis": "Shrnutí kapitoly.", "style": "Alice is the main character."}
                return json.dumps({key: fields[key] for key in json_mode["required"]})
            return json.dumps({
                "synopsis": "Shrnutí kapitoly.",
                "style": "Alice is the main character.",
                "glossary": [{"term": "Alice", "czech": "Alice (2. p. Alice)"}],
                "register": [],
            })
        if tag == "LANG":
            return "en"
        if tag == "OCR":
            return self.ocr_text
        return "OK"

    def call_count(self, tag: str) -> int:
        return sum(1 for c in self.calls if c == tag)


def _paragraphs_from(user: str, marker: str) -> dict[str, str]:
    blob = user.split(marker, 1)[1]
    # JSON objekt končí před případným dalším blokem (markery jsou na vlastních řádcích)
    decoder = json.JSONDecoder()
    obj, _ = decoder.raw_decode(blob.strip())
    return obj
