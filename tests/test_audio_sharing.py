import pytest

from booktr.audio import sharing


def test_outlook_draft_limit(tmp_path, monkeypatch):
    source = tmp_path / "Kniha – český hlas.m4b"
    monkeypatch.setattr(sharing.sys, "platform", "win32")
    monkeypatch.setattr(sharing, "outlook_path", lambda: "outlook.exe")
    calls = []
    monkeypatch.setattr(sharing.subprocess, "Popen", calls.append)
    with source.open("wb") as stream:
        stream.truncate(25_000_000)
    sharing.compose_audio(source)
    with source.open("ab") as stream:
        stream.write(b"x")
    with pytest.raises(ValueError):
        sharing.compose_audio(source)
    assert calls == [["outlook.exe", "/a", str(source.resolve())]]


def test_download_copy(tmp_path):
    source = tmp_path / "Kniha.m4b"
    target = tmp_path / "Kopie.m4b"
    source.write_bytes(b"recording")
    sharing.save_copy(source, source)
    sharing.save_copy(source, target)
    assert source.read_bytes() == target.read_bytes() == b"recording"


def test_link_draft_keeps_complete_signed_query(monkeypatch, tmp_path):
    from urllib.parse import parse_qs, urlsplit

    calls = []
    monkeypatch.setattr(sharing.sys, "platform", "win32")
    monkeypatch.setattr(sharing.os, "startfile", calls.append, raising=False)
    url = "https://storage.googleapis.com/example/a.m4b?key=x%2Fy&signature=" + "a" * 512
    sharing.compose_link(tmp_path / "Česká & česká.m4b", url)
    address = urlsplit(calls[0])
    assert address.scheme == "mailto" and not address.path
    fields = parse_qs(address.query)
    assert set(fields) == {"subject", "body"}
    assert url in fields["body"][0].splitlines()
    assert "7 dní" in fields["body"][0]


@pytest.mark.parametrize("ext", [".m4b", ".wav"])
def test_upload_requires_verified_private_download(tmp_path, monkeypatch, ext):
    from unittest.mock import Mock
    from booktr.audio import downloads

    path = tmp_path / ("Řeka" + ext)
    path.write_bytes(b"audio")
    client = Mock()
    blob = client.bucket.return_value.blob.return_value
    blob.upload_from_file.side_effect = lambda stream, **kw: stream.read(5)
    monkeypatch.setattr(downloads, "_client", lambda: client)
    monkeypatch.setattr(downloads, "_identity", lambda: None)
    monkeypatch.setattr(downloads, "_sign", lambda *_: "private-link")
    verify = Mock()
    monkeypatch.setattr(downloads, "_verify", verify)
    progress = Mock()
    assert downloads.share_recording(path, progress) == "private-link"
    progress.assert_called_once_with(5, 5)
    verify.assert_called_once_with("private-link", 5)
    assert downloads.LIFETIME.total_seconds() == 604800
    assert blob.upload_from_file.call_args.kwargs["if_generation_match"] == 0
    assert blob.cache_control == "private, no-store"
    assert "attachment" in blob.content_disposition
    verify.side_effect = OSError("private-link")
    with pytest.raises(downloads.DownloadError) as err:
        downloads.share_recording(path, progress)
    assert "private-link" not in str(err.value)
    assert client.close.call_count == 2
