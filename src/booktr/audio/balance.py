"""Read-only ElevenLabs checks. Keep account data out of job files and logs."""
from dataclasses import dataclass

import httpx

from .usage import price_label


class CreditDeclined(Exception):
    """Desktop user declined narration or the available credit was insufficient."""


def number(value):
    return f"{value:,}".replace(",", " ")


@dataclass(frozen=True)
class Balance:
    remaining: int | None = None
    reason: str = "Zůstatek se nepodařilo načíst. Zkontrolujte připojení a zkuste to znovu."
    extension: bool = False
    payg: bool = False

    def description(self):
        if self.remaining is None:
            return self.reason
        return f"Na účtu zbývá {number(self.remaining)} kreditů."


def read_balance(client, key):
    try:
        response = client.get("https://api.elevenlabs.io/v1/user/subscription",
                              headers={"xi-api-key": key}, timeout=10, follow_redirects=False)
        if response.status_code in (401, 403):
            return Balance(reason="Zůstatek nelze zobrazit. V ElevenLabs ověřte, že klíč má "
                                  "oprávnění User → Read (user_read).")
        response.raise_for_status()
        data = response.json()
        limit, used = data["character_limit"], data["character_count"]
        if all(type(n) is int and n >= 0 for n in (limit, used)):
            return Balance(max(0, limit - used), extension=(
                data.get("can_extend_character_limit") is True
                and data.get("allowed_to_extend_character_limit") is True),
                payg=data.get("tier") == "payg")
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        pass
    return Balance()


def review(balance, usage):
    """Return Czech heading, details and whether explicit approval is possible."""
    need = usage["estimated_credits"]
    left = balance.remaining
    price = price_label(usage)
    lines = [f"Zbývá namluvit {number(usage['new_characters'])} znaků včetně mezer."]
    if price and usage.get("list_usd") is not None:
        amount = usage["list_usd"]
        usd = "< 0,01" if 0 < amount < .01 else f"{amount:.2f}".replace(".", ",")
        lines.append(f"Ceníkový odhad {price} ({usd} USD). Platba závisí na tarifu.")
    # PAYG is funded in money. The model's character multiplier is not the
    # account's dollar-to-credit exchange rate. Never compare the two directly.
    if balance.payg:
        lines.append(balance.description())
        lines.append("U předplaceného účtu nelze z kreditů určit, zda peníze vystačí. "
                     "Zkontrolujte zůstatek v USD a automatické dobíjení v ElevenLabs → Subscription → ElevenAPI.")
        lines.append("Při nedostatku peněz nebo dosažení limitu klíče se čtení zastaví. "
                     "Hotové části zůstanou uložené a zaplacené.")
        return "ElevenLabs · Ověřte zůstatek v penězích", "\n\n".join(lines), True
    if rate := usage.get("credits_per_character"):
        lines.append(f"Sazba podle ElevenLabs (kredity za znak) · {rate.replace('.', ',')}")
    lines.append("Počet kreditů pro tento hlas nelze ověřit." if need is None else
                 f"Odhad na dokončení je {number(need)} kreditů.")
    lines.append(balance.description())
    allowed = True
    if left is None or need is None:
        title = "ElevenLabs · Dokončení nelze ověřit"
        lines.append("Kredit může během čtení dojít. Už namluvené části se účtují.")
    elif left < need:
        title = "ElevenLabs · Kredit podle odhadu nestačí"
        lines.append(f"Chybí přibližně {number(need - left)} kreditů.")
        allowed = balance.extension
        if allowed:
            lines.append("Čerpání nad limit může stát další peníze. Ověřte si povolený limit útraty.")
        else:
            lines.append("Namluvení nezačalo. Doplňte kredit a zkuste to znovu nebo vyberte jiný hlas.")
    else:
        title = "ElevenLabs · Kredit podle odhadu stačí"
        lines.append(f"Po dokončení by mělo zbýt {number(left - need)} kreditů.")
    if allowed:
        lines.append("Samostatný limit klíče může čtení zastavit.")
    return title, "\n\n".join(lines), allowed
