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
    lines = [f"Zbývá namluvit {number(usage['new_characters'])} znaků včetně mezer.",
             f"Ceníková cena · {price} (skutečná platba závisí na tarifu)." if price else "Cena není dostupná.",
             "Počet kreditů pro tento hlas nelze předem určit." if need is None else
             f"Odhad na dokončení je {number(need)} kreditů.", balance.description()]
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
            if balance.payg:
                lines.append("Automatické dobíjení nelze ověřit. Před nákupem zkontrolujte "
                             "zůstatek v penězích v ElevenLabs → Subscription → ElevenAPI.")
            else:
                lines.append("Namluvení nezačalo. Doplňte kredit a zkuste to znovu nebo vyberte jiný hlas.")
    else:
        title = "ElevenLabs · Kredit podle odhadu stačí"
        lines.append(f"Po dokončení by mělo zbýt {number(left - need)} kreditů.")
    if allowed:
        lines.append("Samostatný limit klíče může čtení zastavit.")
    return title, "\n\n".join(lines), allowed
