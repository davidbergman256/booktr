from email.utils import formatdate
from types import SimpleNamespace

import httpx
import pytest

from booktr.engine import document_ai as da, ocr_quota as quota
from booktr.errors import BookTrError


@pytest.fixture
def clock(monkeypatch, tmp_path):
    tick = SimpleNamespace(now=10000.)

    def sleep(seconds):
        tick.now += seconds

    fake = SimpleNamespace(time=lambda: tick.now, sleep=sleep)
    monkeypatch.setattr(quota, "time", fake)
    monkeypatch.setattr(da, "time", fake)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(da, "authorization", lambda: ("projects/test/locations/eu/processors/ocr", {}))
    return tick


def test_shared_rate_across_independent_connections(clock, fake_engine):
    gates = [quota.Gate("project"), quota.Gate("project")]
    times = [gates[i % 2].acquire(fake_engine) for i in range(120)]
    assert times[-1] - times[0] == pytest.approx(119 * 60 / 110)
    assert quota.Gate("other").acquire(fake_engine) == times[-1]


def test_one_burst_and_late_success(clock, fake_engine):
    a, b = quota.Gate("test"), quota.Gate("test")
    started = [a.acquire(fake_engine) for _ in range(4)]
    for t in started[:3]:
        a.throttled(t, "75")
    b.succeeded(started[-1])
    assert b.acquire(fake_engine) == pytest.approx(started[-1] + 75)


def test_cancel_during_cooldown(clock, fake_engine):
    gate = quota.Gate("test")
    gate.throttled(gate.acquire(fake_engine), None)

    def cancel():
        if clock.now > 10000:
            raise BookTrError("cancelled")
    fake_engine.checkpoint_wait = cancel
    with pytest.raises(BookTrError, match="cancelled"):
        gate.acquire(fake_engine)
    assert clock.now < 10001


def test_quota_retry_http_date(clock, fake_engine, monkeypatch):
    times = []

    def post(url, **kwargs):
        times.append(clock.now)
        if len(times) == 1:
            return httpx.Response(429, headers={"Retry-After": formatdate(clock.now + 90, usegmt=True)})
        return httpx.Response(200, request=httpx.Request("POST", url), json={"document": {"text": "OK"}})
    monkeypatch.setattr(da.httpx, "post", post)
    assert da.recognize(fake_engine, b"png")["text"] == "OK"
    assert times == [10000, 10090]


def test_persistent_limit_then_recovery(clock, fake_engine, monkeypatch):
    times = []

    def post(url, **kwargs):
        times.append(clock.now)
        return httpx.Response(429, request=httpx.Request("POST", url))
    monkeypatch.setattr(da.httpx, "post", post)
    with pytest.raises(httpx.HTTPStatusError):
        da.recognize(fake_engine, b"png")
    with pytest.raises(quota.QuotaExhausted):
        da.recognize(fake_engine, b"png")
    assert times == [10000, 10065, 10130]
    clock.now += 65
    gate = quota.Gate("test")
    gate.succeeded(gate.acquire(fake_engine))
    gate.throttled(gate.acquire(fake_engine), "invalid")
    now = clock.now
    assert gate.acquire(fake_engine) == pytest.approx(now + 65)
