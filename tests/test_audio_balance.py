import queue
import threading
from types import SimpleNamespace

import httpx
import pytest

from booktr.audio.balance import Balance, CreditDeclined, read_balance, review
from booktr.audio.providers import ElevenLabsProvider, GEORGE_VOICE
from booktr.audio.service import AudiobookService
from booktr.config import Config
from booktr.audio.usage import apply_model_rates, summary
from booktr.gui import App


@pytest.mark.parametrize("factor,discount,expected", [
    (1, 1, 10), (0.5, 1, 6), (0.5, 0.8, 5), (None, 1, None),
    (True, 1, None), (float("nan"), 1, None), (1, -1, None)])
def test_rates_for_uncached_requests(factor, discount, expected):
    usage = {"estimated_credits": 999}
    todo = {1: (SimpleNamespace(text="abc"), 2), 2: (SimpleNamespace(text="1234567"), 1)}
    rates = {"character_cost_multiplier": factor, "cost_discount_multiplier": discount}
    apply_model_rates(usage, {"voice": GEORGE_VOICE}, todo, rates)
    assert usage["estimated_credits"] == expected


def test_completed_receipt_shows_reported_credits_with_price():
    usage = dict(model="eleven_v4", list_usd=1.5, credits=1234, estimated_credits=999, new_requests=4)
    assert "1 234" in summary(usage, finished=True)


def test_payg_balance_is_separate_from_auto_top_up():
    data = {"character_limit": 150000, "character_count": 10000, "tier": "payg"}
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=data))) as client:
        balance = read_balance(client, "test")
    assert balance.remaining == 140000
    usage = dict(new_characters=850000, estimated_credits=850000, list_usd=68.0)
    _, details, allowed = review(balance, usage)
    assert allowed and "ElevenAPI" in details and "68,00 USD" in details
    assert "140 000 kreditů" in details and "710 000" not in details and "Chybí" not in details
    assert "850 000 kreditů" not in details


def test_remaining_credit():
    usage = dict(new_characters=850000, estimated_credits=850000)
    title, details, allowed = review(Balance(1000), usage)
    assert not allowed and "849 000" in details and "nestačí" in title
    assert review(Balance(1000, extension=True), usage)[2]
    assert "stačí" in review(Balance(850000), usage)[0]
    assert "nelze" in review(Balance(), usage)[0]
    assert "nelze" in review(Balance(1000), dict(usage, estimated_credits=None))[0]


@pytest.mark.parametrize("status,data", [(401, {}), (503, {}), (200, {}),
    (200, {"character_limit": True, "character_count": 0}), (200, None)])
def test_unreadable_balance(status, data):
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(status, json=data))) as client:
        balance = read_balance(client, "private")
    assert balance.remaining is None and "private" not in balance.description()
    if status == 401:
        assert "user_read" in balance.description()


def test_shortfall_prevents_post(job, tmp_path):
    cfg = Config(voice_mode="advanced", elevenlabs_api_key="test", output_dir=str(tmp_path))
    calls = []

    def reply(request):
        calls.append(request.method)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=[{"model_id": "eleven_v4", "can_do_text_to_speech": True,
                                              "model_rates": {"character_cost_multiplier": 0.75,
                                                              "cost_discount_multiplier": 1.0}}])
        if request.url.path.startswith("/v1/voices/"):
            return httpx.Response(200, json={"voice_id": request.url.path.split("/")[-1]})
        assert request.url.path == "/v1/user/subscription"
        assert request.headers["xi-api-key"] == "test"
        return httpx.Response(200, json={"character_limit": 100, "character_count": 99})

    book = {"title": "Test", "chapters": [{"id": "ch01", "paragraphs": [{"id": "p1"}]}]}
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        service = AudiobookService(job, cfg, provider=ElevenLabsProvider(cfg, client=client),
                                   credit_check=lambda *a: App.check_credits(None, *a))
        with pytest.raises(CreditDeclined, match="0,75"):
            service.run(book, {"p1": "První odstavec."})
    assert calls == ["GET"] * 3


@pytest.mark.parametrize("approved", [True, False])
def test_confirmation_defaults_to_no(monkeypatch, approved):
    app = SimpleNamespace(queue=queue.SimpleQueue(), cancel_event=threading.Event())

    def ask(*args, **kwargs):
        assert kwargs["default"] == "no"
        return approved

    monkeypatch.setattr("booktr.gui.messagebox.askyesno", ask)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(App.check_credits, app, "ElevenLabs", "Test", True)
        App.handle_event(app, app.queue.get(timeout=2))
        if approved:
            assert future.result(timeout=2) is None
        else:
            with pytest.raises(CreditDeclined):
                future.result(timeout=2)
