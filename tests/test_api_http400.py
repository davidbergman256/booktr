"""HTTP 400 from the translation service: a clean, diagnosable refusal.

Issue #2 asks to track the separately reported HTTP 400: the user must get a
calm Czech message that blames the service (not "restart the program"), and the
helper needs the stage, HTTP status, provider error code and request id in the
diagnostics, without the API key, prompts or book text.
"""
from __future__ import annotations

import logging
import re

import openai
import pytest
import typst

from booktr import strings_cs
from booktr.api import ApiClient
from booktr.config import Config
from booktr.engine import Engine
from booktr.errors import BookTrError, action_label, categorize, friendly_message
from booktr.state import Job
from mock_api import MockApi

httpx = pytest.importorskip("httpx2")  # the HTTP library the openai SDK uses

KEY = "sk-test-SECRETSECRET123456"
PROSE = "The caravan reached Aleppo before the winter rains closed the mountain passes."
ERROR_BODY = {"error": {"message": f"Invalid value in: '{PROSE}'", "type": "invalid_request_error",
                        "param": "messages[1].content", "code": "invalid_value"}}


def bad_request(status=400, request_id="req_test400", body=ERROR_BODY):
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions",
                            headers={"Authorization": f"Bearer {KEY}"})
    response = httpx.Response(status, request=request, json=body, headers={"x-request-id": request_id})
    cls = {400: openai.BadRequestError, 422: openai.UnprocessableEntityError,
           404: openai.NotFoundError, 500: openai.InternalServerError}[status]
    return cls(f"Error code: {status} - {body}", response=response, body=body)


def assert_clean(text):
    assert PROSE not in text and "Aleppo" not in text
    assert KEY not in text and "Bearer" not in text and "SECRET" not in text


def test_raw_status_errors_are_categorized_with_identifiers_only():
    err = categorize(bad_request(), "ingest")
    assert err.code == "request"
    for token in ("stage=ingest", "http=400", "code=invalid_value", "request_id=req_test400",
                  "param=messages[1].content", "endpoint=/v1/chat/completions"):
        assert token in err.detail
    assert_clean(err.detail)
    assert action_label(err) == strings_cs.RETRY
    message = friendly_message(err, Config(helper_name="Pavel", helper_phone="123"))
    assert "config.json" not in message and "Pavel" in message
    # Other status errors that used to fall through to "unknown".
    assert categorize(bad_request(422)).code == "request"
    assert categorize(bad_request(404)).code == "model"
    assert categorize(bad_request(500)).code == "network"
    # A header value that is not a plain identifier is left out, not logged.
    assert "Aleppo" not in categorize(bad_request(request_id=PROSE)).detail


def test_real_client_reports_ocr_stage_request_id_and_code_once(caplog):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(400, json=ERROR_BODY, headers={"x-request-id": "req_real400"})

    client = ApiClient(Config(openai_api_key=KEY))
    client._client = openai.OpenAI(api_key=KEY, max_retries=0,
                                   http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    caplog.set_level(logging.DEBUG, logger="booktr")
    with pytest.raises(BookTrError) as caught:
        client.complete("gpt-4o-mini", "[OCR] Transcribe source page.", PROSE, images=[b"\x89PNG"])
    assert len(seen) == 1  # a 400 is never retried
    err = caught.value
    assert err.code == "request"
    for token in ("stage=OCR", "http=400", "code=invalid_value", "request_id=req_real400"):
        assert token in err.detail
        assert token in caplog.text
    assert_clean(err.detail + caplog.text)
    assert "Transcribe" not in err.detail + caplog.text


class Http400Api(MockApi):
    def complete(self, model, system, user, images=None, json_mode=False, *, reasoning_effort=None):
        self.calls.append(system.split("]", 1)[0].lstrip("["))
        raise bad_request(request_id="req_engine400")


def test_engine_refuses_cleanly_with_stage_and_request_id(tmp_path, config, caplog):
    source = tmp_path / "Caravans.pdf"
    source.write_bytes(typst.compile(f"= The Road East\n\n{PROSE}\n\n{PROSE} Again.".encode("utf-8")))
    job = Job.from_pdf(source, tmp_path / "jobs")
    config.output_dir = str(tmp_path / "out")
    api = Http400Api()
    caplog.set_level(logging.INFO, logger="booktr")
    with pytest.raises(BookTrError) as caught:
        Engine(job, api, config).run()
    err = caught.value
    assert err.code == "request"
    assert api.calls and len(api.calls) <= 4
    for token in ("http=400", "code=invalid_value", "request_id=req_engine400"):
        assert token in err.detail
    assert re.search(r"stage=(segment|stylesheet|translate)\b", err.detail)  # the stage that called
    assert "request_id=req_engine400" in caplog.text
    assert_clean(err.detail + caplog.text)
    assert not any((tmp_path / "out").rglob("*.pdf"))
    assert not job.exists("final.json")
