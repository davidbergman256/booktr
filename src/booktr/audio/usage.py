"""Local estimates and provider-reported use, without book text or credentials."""
from __future__ import annotations

from .providers import FLASH_MODEL, GEORGE_VOICE


def estimate(identity, chunks, todo):
    """Count only distinct uncached requests. Voice-library fees are not guessed."""
    lengths = [len(chunk.text) for chunk, _ in todo.values()]
    characters = sum(lengths)
    model = identity.get("model", "")
    credits = rate = None
    if identity.get("provider") == "google" and model == "chirp3-hd":
        # Standard list price before monthly allowances and discounts.
        rate = 30
    if identity.get("provider") == "elevenlabs" and identity.get("voice") == GEORGE_VOICE:
        if model == "eleven_v4":
            credits = characters
        elif model == FLASH_MODEL:
            credits = sum((n + 1) // 2 for n in lengths)
    # Published API prices per million characters, independent of credit rounding.
    # https://elevenlabs.io/pricing/api and https://cloud.google.com/text-to-speech/pricing
    if identity.get("provider") == "elevenlabs":
        rate = {"eleven_v4": 80, FLASH_MODEL: 40}.get(model)
    usd = round(characters * rate / 1_000_000, 6) if rate else None
    return {"model": model, "chunks": len(chunks), "new_requests": len(lengths),
            "characters": sum(len(c.text) for c in chunks), "new_characters": characters,
            "estimated_credits": credits, "list_usd": usd}


def price_label(data):
    if data.get("new_requests") == 0:
        return "0,00 USD"
    usd = data.get("list_usd")
    if usd is None:
        return None
    price = f"{usd:,.2f}".replace(",", " ").replace(".", ",") if usd >= .01 else "< 0,01"
    return f"{price} USD"


def summary(data, *, finished=False):
    def number(n):
        return f"{n:,}".replace(",", " ")

    if price := price_label(data):
        if data.get("new_requests") == 0:
            return f"{price} · Tato kniha už je tímto hlasem namluvená."
        return f"Odhad za namluvení · {price}"
    # Compatibility with older usage receipts without monetary estimates.
    text = number(data["new_characters"])
    parts = [f"Nově namluveno {text} znaků" if finished else f"{text} znaků k namluvení"]
    if data.get("credits") is not None:
        parts.append(f"{number(data['credits'])} kreditů ElevenLabs")
    elif data.get("estimated_credits") is not None:
        parts.append(f"odhad {number(data['estimated_credits'])} kreditů ElevenLabs")
    return " · ".join(parts)
