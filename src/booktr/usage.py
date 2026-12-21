"""Aggregate provider usage locally without storing request bodies or headers."""
from __future__ import annotations

import threading
from collections import Counter, defaultdict

import httpx

# ČNB fixing for 18 December 2026. Keep one consistent rate from the first
# displayed price through confirmation, including when the network is slow.
_CNB_URL = ("https://www.cnb.cz/en/financial-markets/foreign-exchange-market/"
            "central-bank-exchange-rate-fixing/central-bank-exchange-rate-fixing/daily.txt")
_czk_rate = 22.878
_price_shown = False
_rate_lock = threading.Lock()


def refresh_czk_rate():
    global _czk_rate
    try:
        response = httpx.get(_CNB_URL, timeout=3)
        response.raise_for_status()
        for row in response.text.splitlines():
            fields = row.split("|")
            if len(fields) == 5 and fields[2:4] == ["1", "USD"]:
                rate = float(fields[4])
                with _rate_lock:
                    if not _price_shown and 5 < rate < 100:
                        _czk_rate = rate
                return
    except (httpx.HTTPError, OSError, ValueError):
        pass


def crowns(usd):
    global _price_shown
    with _rate_lock:
        _price_shown = True
        amount = usd * _czk_rate
    if 0 < amount < .01:
        return "< 0,01 Kč"
    return f"{amount:,.2f} Kč".replace(",", " ").replace(".", ",")


# USD per million short-context tokens, Standard service, 30-minute writes.
# https://developers.openai.com/api/docs/pricing (2026-12-12)
# Unknown/custom models still report actual token counts, never a guessed cost.
RATES = {
    "gpt-6-luna": (0.10, 0.01, 0.125, 0.50),
    "gpt-6.1-terra": (1.00, 0.05, 1.25, 5.00),
    "gpt-6.1-sol": (2.00, 0.10, 2.50, 10.00),
    "gpt-6.2-sol": (2.00, 0.10, 2.50, 10.00),
}


def estimate_usd(model, totals):
    if model not in RATES or totals.get("unknown_usage"):
        return None
    regular, read, write, output = RATES[model]
    cached, written = totals.get("cached", 0), totals.get("cache_write", 0)
    fresh = totals["input"] - cached - written
    if fresh < 0:
        return None
    return round((regular * fresh + read * cached + write * written + output * totals["output"]) / 1e6, 9)


class Usage:
    def __init__(self):
        self._receipts = []
        self._totals = defaultdict(Counter)
        self._lock = threading.Lock()

    def add(self, model, stage, usage, *, request_id=None, response_id=None):
        with self._lock:
            if request_id or response_id:
                self._receipts.append({"request_id": request_id, "response_id": response_id,
                                       "model": model, "stage": stage})
            totals = self._totals[model, stage]
            totals["calls"] += 1
            if usage is None:
                totals["unknown_usage"] += 1
                return
            details = getattr(usage, "prompt_tokens_details", None)
            totals.update(input=usage.prompt_tokens, output=usage.completion_tokens,
                          cached=getattr(details, "cached_tokens", 0) or 0,
                          cache_write=getattr(details, "cache_write_tokens", 0) or 0)

    def report(self):
        with self._lock:
            receipts = list(self._receipts)
            rows = [{"model": model, "stage": stage, **totals, "estimated_usd": estimate_usd(model, totals)}
                    for (model, stage), totals in sorted(self._totals.items())]
        cost = [row["estimated_usd"] for row in rows]
        return {"estimated_usd": None if None in cost else round(sum(cost), 9),
                "input_tokens": sum(row.get("input", 0) for row in rows),
                "output_tokens": sum(row.get("output", 0) for row in rows),
                "basis": "Reported tokens, Standard short context, USD, 2026-12-12", "by_stage": rows,
                "receipts": receipts}


def completion_summary(job):
    """Reader-facing, per-run estimate. Optional telemetry never blocks opening a PDF."""
    try:
        if job is None or not job.exists("publication.json"):
            return ""
        audit = job.read_json("publication.json")
        report = job.read_json("usage.json") if job.exists("usage.json") else {}
        def label(count, one, few, many):
            return f"{count} {one if count == 1 else few if 2 <= count <= 4 else many}"
        fields = [label(audit["pages"], "strana", "strany", "stran")]
        if audit["images"]:
            fields.append(label(audit["images"], "obrázek", "obrázky", "obrázků"))
        if audit["footnotes"]:
            fields.append(label(audit["footnotes"], "poznámka", "poznámky", "poznámek"))
        if "elapsed_seconds" in report:
            fields.append(f'{report["elapsed_seconds"]:.1f} s'.replace(".", ","))
        if report.get("by_stage") == []:
            fields.append("Bez nových volání API")
        elif (cost := report.get("estimated_usd")) is not None:
            fields.append(f"Odhad za tento běh {crowns(cost)}")
        if job.exists("extraction-report.json"):
            uncertain = job.read_json("extraction-report.json").get("uncertain_pages", [])
            if uncertain:
                pages = ", ".join(map(str, uncertain[:12])) + ("…" if len(uncertain) > 12 else "")
                fields.append(f"Zkontrolujte přepis předlohy na str. {pages}")
        if job.exists("quality.json"):
            quality = job.read_json("quality.json")
            if count := len(quality.get("originals", [])):
                fields.append(f"Počet částí v původním znění – {count}")
            if count := len(quality.get("unchecked", [])):
                fields.append(f"Počet částí bez kontroly – {count}")
        return "  ·  ".join(fields)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""
