"""Use synthetic keys and mocked providers. Never access the developer's credentials."""
from __future__ import annotations

import json

import httpx
import pytest

from booktr import credentials as keys
from booktr.audio.providers import FLASH_MODEL, GEORGE_VOICE, CHARON_VOICE
from booktr.config import Config


class MemoryVault:
    def __init__(self):
        self.entries = {}

    def get_password(self, service, user):
        return self.entries.get((service, user))

    def set_password(self, service, user, key):
        self.entries[service, user] = key

    def delete_password(self, service, user):
        del self.entries[service, user]


@pytest.fixture
def vault(monkeypatch):
    fake = MemoryVault()
    monkeypatch.setattr(keys, 'native_vault', lambda: fake)
    return fake


def test_only_explicit_save_persists_and_each_provider_is_independent(vault):
    config = Config(openai_api_key='external-value', font_size=18)
    k = keys.ReaderKeys()
    assert 'konfigurace' in k.status(keys.OPENAI, config)
    assert 'není' in k.status(keys.GOOGLE, config)
    k.put(keys.OPENAI, 'session-translation', remember=False)
    assert not vault.entries and k.apply(config).openai_api_key == 'session-translation'
    assert keys.ReaderKeys().apply(config).openai_api_key == 'external-value'
    for index, field in enumerate(keys.NAMES):
        k.put(field, f'account-{index}', remember=True)
    assert not k.session and len(vault.entries) == 3
    reopened = keys.ReaderKeys()
    assert reopened.apply(config).font_size == 18
    assert reopened.apply(config).openai_api_key == 'account-0'
    assert reopened.apply(config).google_api_key == 'account-1'
    assert reopened.apply(config).elevenlabs_api_key == 'account-2'
    assert config.openai_api_key == 'external-value'
    assert "account-" not in repr(reopened) + repr(reopened.apply(config))
    reopened.put(keys.OPENAI, 'replaced', remember=True)
    assert keys.ReaderKeys().apply(config).openai_api_key == 'replaced'
    reopened.forget(keys.OPENAI)
    assert len(vault.entries) == 2 and keys.ReaderKeys().apply(config).openai_api_key == 'external-value'
    assert 'account-2' not in reopened.status(keys.ELEVEN, config)


def test_denied_storage_is_explicit_and_never_degrades_to_file_or_session(vault, monkeypatch, tmp_path):
    def deny(*args):
        raise PermissionError('private-backend-information')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(vault, "get_password", deny)
    monkeypatch.setattr(vault, "set_password", deny)
    k = keys.ReaderKeys()
    assert k.locked == set(keys.NAMES)
    with pytest.raises(keys.VaultError) as exc:
        k.put(keys.ELEVEN, "never-print", remember=True)
    assert 'never-print' not in str(exc.value) and 'private-backend' not in str(exc.value)
    assert not list(tmp_path.iterdir()) and not k.session and not k.saved
    k.put(keys.ELEVEN, "session-only", remember=False)
    assert k.apply(Config()).elevenlabs_api_key == "session-only"
    assert not list(tmp_path.iterdir())


def test_failed_deletion_does_not_claim_success(vault, monkeypatch):
    k = keys.ReaderKeys()
    k.put(keys.GOOGLE, "example-google", remember=True)
    def fail(*args):
        raise OSError()
    monkeypatch.setattr(vault, "delete_password", fail)
    with pytest.raises(keys.VaultError):
        k.forget(keys.GOOGLE)
    assert k.apply(Config()).google_api_key == "example-google"


@pytest.mark.parametrize('field, value', [
    (keys.OPENAI, 'sk_' + 'incorrect-service'), (keys.ELEVEN, 'sk-' + 'wrong-provider'),
    (keys.GOOGLE, 'sk-' + 'incorrect-service'), (keys.ELEVEN, 'AIza' + 'wrong-provider'),
    (keys.OPENAI, 'OPENAI_API_KEY=example'), (keys.ELEVEN, 'my key'),
    (keys.GOOGLE, 'a\nb'), (keys.OPENAI, 'VLOZTE'), (keys.GOOGLE, ''),
])
def test_invalid_or_mismatched_key_cannot_be_saved_or_sent(vault, field, value):
    def forbidden(request):
        pytest.fail("Malformed input sent")
    with pytest.raises(ValueError):
        keys.ReaderKeys().put(field, value, remember=True)
    assert not keys.check_connection(field, value, Config(), transport=httpx.MockTransport(forbidden))[0]
    assert not vault.entries


@pytest.mark.parametrize('field, host, header, expected', [
    (keys.OPENAI, 'api.openai.com', 'authorization', ['/v1/models']),
    (keys.GOOGLE, 'texttospeech.googleapis.com', 'x-goog-api-key', ['/v1/voices']),
    (keys.ELEVEN, 'api.elevenlabs.io', 'xi-api-key', ['/v1/models', '/v1/voices/' + GEORGE_VOICE, '/v1/user/subscription']),
])
def test_check_uses_only_selected_provider_read_only_metadata(field, host, header, expected):
    requests = []
    cfg = Config(voice_mode='charon')
    def reply(request):
        requests.append(request.url.path)
        assert request.method == 'GET' and not request.content and request.url.scheme == 'https'
        assert request.url.host == host and 'temporary-input' not in str(request.url)
        assert request.headers[header] == ('Bearer ' if field == keys.OPENAI else '') + 'temporary-input'
        if field == keys.OPENAI:
            data = {'data': [{'id': cfg.model_draft}, {'id': cfg.model_vision}]}
        elif field == keys.GOOGLE:
            data = {'voices': [{'name': CHARON_VOICE}]}
        elif request.url.path == '/v1/models':
            data = [{'model_id': FLASH_MODEL, 'can_do_text_to_speech': True}]
        else:
            data = {'voice_id': GEORGE_VOICE}
        return httpx.Response(200, json=data)
    ok, message = keys.check_connection(field, 'temporary-input', cfg, transport=httpx.MockTransport(reply))
    assert ok and 'temporary-input' not in message and requests == expected


@pytest.mark.parametrize('status', [302, 400, 401, 403, 429, 500])
def test_failure_does_not_forward_or_echo_the_key(status, caplog, capsys):
    requests = []
    def reply(request):
        requests.append(request)
        return httpx.Response(status, text="test-private-value", headers={"location": "https://example.invalid/"})
    verdict = keys.check_connection(keys.OPENAI, "test-private-value", Config(), transport=httpx.MockTransport(reply))
    assert not verdict[0] and len(requests) == 1
    assert 'test-private-value' not in json.dumps(verdict) + caplog.text + str(capsys.readouterr())
