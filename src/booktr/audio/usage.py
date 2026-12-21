"""Local estimates and provider-reported use, without book text or credentials."""
from __future__ import annotations

from decimal import Decimal, ROUND_CEILING

from ..usage import crowns
from .providers import FLASH_MODEL, GEORGE_VOICE, TURBO_MODEL


def apply_model_rates(usage, identity, todo, rates):
    """Replace the offline preview with the authenticated model's current rates."""
    usage["estimated_credits"] = None
    if identity.get("voice") != GEORGE_VOICE or not isinstance(rates, dict):
        return
    factors = (rates.get("character_cost_multiplier"), rates.get("cost_discount_multiplier"))
    if not all(type(n) in (float, int) and 0 < n <= 1000 for n in factors):
        return
    rate = Decimal(str(factors[0])) * Decimal(str(factors[1]))
    usage["credits_per_character"] = format(rate.normalize(), "f")
    # Round up each individual request. Cached and duplicate chunks are free.
    usage["estimated_credits"] = sum(
        int((len(chunk.text) * rate).to_integral_value(rounding=ROUND_CEILING))
        for chunk, _ in todo.values())


def estimate(identity, chunks, todo):
    """Count only distinct uncached requests. Voice-library fees are not guessed."""
    lengths = [len(chunk.text) for chunk, _ in todo.values()]
    characters = sum(lengths)
    model = identity.get("model", "")
    rate = None
    if identity.get("provider") == "google" and model == "chirp3-hd":
        # Standard list price before monthly allowances and discounts.
        rate = 30
    # Published API prices per million characters, independent of credit rounding.
    # https://elevenlabs.io/pricing/api and https://cloud.google.com/text-to-speech/pricing
    if identity.get("provider") == "elevenlabs":
        rate = {"eleven_v4": 80, FLASH_MODEL: 40, TURBO_MODEL: 40}.get(model)
    usd = round(characters * rate / 1_000_000, 6) if rate else None
    return {"model": model, "chunks": len(chunks), "new_requests": len(lengths),
            "characters": sum(len(c.text) for c in chunks), "new_characters": characters,
            "estimated_credits": None, "list_usd": usd}


def price_label(data):
    usd = 0 if data.get("new_requests") == 0 else data.get("list_usd")
    return crowns(usd) if usd is not None else None


def summary(data, *, finished=False):
    def number(n):
        return f"{n:,}".replace(",", " ")

    if price := price_label(data):
        if data.get("new_requests") == 0:
            return f"{price} · Tato kniha už je tímto hlasem namluvená."
        if finished and data.get("credits") is not None and data.get("model", "").startswith("eleven"):
            return f"ElevenLabs účtovalo {number(data['credits'])} kreditů · ceníkový odhad {price}"
        return f"Odhad za namluvení · {price}"
    # Compatibility with older usage receipts without monetary estimates.
    text = number(data["new_characters"])
    parts = [f"Nově namluveno {text} znaků" if finished else f"{text} znaků k namluvení"]
    if data.get("credits") is not None:
        parts.append(f"{number(data['credits'])} kreditů ElevenLabs")
    elif data.get("estimated_credits") is not None:
        parts.append(f"odhad {number(data['estimated_credits'])} kreditů ElevenLabs")
    return " · ".join(parts)
