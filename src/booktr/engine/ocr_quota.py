"""Pace EU Document OCR across BookTr processes in one Windows profile."""
from __future__ import annotations

from contextlib import closing, contextmanager
from email.utils import parsedate_to_datetime
import os
from pathlib import Path
import sqlite3
import time

from ..config import app_dir


INTERVAL = 60 / 110  # leave headroom under the project's 120 requests/min
WINDOW = 65


class QuotaExhausted(Exception):
    """Multiple successive quota windows have failed for this project."""


def retry_seconds(value, now):
    try:
        return max(WINDOW, int(value))
    except (ValueError, TypeError):
        try:
            return max(WINDOW, parsedate_to_datetime(value).timestamp() - now)
        except (ValueError, TypeError, OverflowError, OSError):
            return WINDOW


class Gate:
    def __init__(self, project, directory=None):
        if directory is None:
            local = os.environ.get("LOCALAPPDATA")
            directory = Path(local) / "BookTr" if local else app_dir()
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "eu-ocr.sqlite3"
        self.project = project
        with self._transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS ocr (project TEXT PRIMARY KEY, "
                       "next_at REAL, cooldown REAL, failures INTEGER)")
            db.execute("INSERT OR IGNORE INTO ocr VALUES (?, 0, 0, 0)", (project,))

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def acquire(self, engine):
        # Claim only when ready. A paused or killed worker cannot reserve future slots.
        while True:
            engine.checkpoint_wait()
            with self._transaction() as db:
                slot, cooldown, failures = db.execute(
                    "SELECT next_at, cooldown, failures FROM ocr WHERE project=?",
                    (self.project,)).fetchone()
                now = time.time()
                if failures >= 3 and now < cooldown:
                    raise QuotaExhausted
                delay = max(slot, cooldown) - now
                if delay <= 0:
                    db.execute("UPDATE ocr SET next_at=? WHERE project=?",
                               (now + INTERVAL, self.project))
                    return now
            time.sleep(min(delay, 0.3))

    def throttled(self, started, retry_after):
        with self._transaction() as db:
            now = time.time()
            until = now + retry_seconds(retry_after or "", now)
            # Concurrent responses from the same burst count as one failed window.
            db.execute("UPDATE ocr SET failures=failures+(cooldown<=?), "
                       "cooldown=max(cooldown, ?) WHERE project=?", (started, until, self.project))

    def succeeded(self, started):
        with self._transaction() as db:
            db.execute("UPDATE ocr SET failures=0 WHERE project=? AND cooldown<=? AND failures>0",
                       (self.project, started))
