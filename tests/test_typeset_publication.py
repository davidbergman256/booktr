import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from booktr.engine import document_ai, typeset
from booktr.errors import BookTrError


def publication_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(document_ai, "ENABLED", False)
    job_dir = tmp_path / 'job'
    job_dir.mkdir()
    output_dir = tmp_path / 'output'
    output_dir.mkdir()
    book = {'title': 'Test', 'chapters': []}
    job = SimpleNamespace(dir=job_dir, read_json=lambda name: book if name == 'book.json' else {})
    config = SimpleNamespace(output_path=output_dir, page_format='a5', font_size=14)
    engine = SimpleNamespace(job=job, config=config, report=lambda *args: None)
    monkeypatch.setattr(typeset, 'compile_typ', lambda source, dest: dest.write_bytes(b'new PDF'))
    destination = output_dir / 'Kniha – Test (česky).pdf'
    destination.write_bytes(b'previous good PDF')
    return engine, destination


def test_failed_partial_copy_preserves_previous_pdf_and_cleans_temporary_file(tmp_path, monkeypatch):
    engine, destination = publication_engine(tmp_path, monkeypatch)

    def partial_copy(source, target):
        Path(target).write_bytes(b'partial')
        raise OSError('disk full')

    monkeypatch.setattr(typeset.shutil, 'copyfile', partial_copy)
    with pytest.raises(OSError, match='disk full'):
        typeset.run(engine)

    assert destination.read_bytes() == b'previous good PDF'
    assert list(destination.parent.iterdir()) == [destination]


def test_locked_replace_preserves_previous_pdf_and_reports_existing_error(tmp_path, monkeypatch):
    engine, destination = publication_engine(tmp_path, monkeypatch)

    def locked_replace(source, target):
        raise PermissionError('PDF open in another application')

    monkeypatch.setattr(os, 'replace', locked_replace)
    with pytest.raises(BookTrError) as exc:
        typeset.run(engine)

    assert exc.value.code == 'output_locked'
    assert destination.read_bytes() == b'previous good PDF'
    assert list(destination.parent.iterdir()) == [destination]


def test_successful_publication_replaces_previous_pdf_and_cleans_temporary_file(tmp_path, monkeypatch):
    engine, destination = publication_engine(tmp_path, monkeypatch)

    assert typeset.run(engine) == destination
    assert destination.read_bytes() == b'new PDF'
    assert list(destination.parent.iterdir()) == [destination]


def test_document_ai_preserves_same_title_and_orphan_report(tmp_path, monkeypatch):
    engine, original = publication_engine(tmp_path, monkeypatch)
    monkeypatch.setattr(document_ai, "ENABLED", True)
    report = original.with_stem(original.stem + " (2)").with_suffix(".kontrola.txt")
    report.write_text("existing")
    result = typeset.run(engine)
    assert result == original.with_stem(original.stem + " (3)")
    assert original.read_bytes() == b"previous good PDF"
    assert result.read_bytes() == b"new PDF"
    assert report.read_text() == "existing"


def test_concurrent_publication_preserves_all_files(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    def publish(i):
        pending = tmp_path / str(i)
        pending.write_text(str(i))
        return typeset._publish_unique(pending, tmp_path / "same.pdf")
    with ThreadPoolExecutor(max_workers=4) as pool:
        paths = list(pool.map(publish, range(8)))
    assert len(set(paths)) == 8
    assert [int(p.read_text()) for p in paths] == list(range(8))


def test_same_job_reuses_only_an_unchanged_export(tmp_path):
    pending, previous = tmp_path / "new", tmp_path / "prior.pdf"
    pending.write_bytes(b"identical")
    previous.write_bytes(b"identical")
    assert typeset._publish_unique(pending, previous, previous) == previous
    previous.write_bytes(b"edited")
    assert typeset._publish_unique(pending, previous, previous) != previous
    assert previous.read_bytes() == b"edited"
