"""Persistence & Logging (Phase 6): SQLite events + evidence JPEGs.

Every state transition (not every frame) is appended to the `events`
table from PLAN.md, with a timestamped evidence JPEG saved alongside
WARNING/ALARM transitions. Evidence is append-only (AGENTS.md): insert
+ query only, no update/delete API, unique snapshot filenames.
Logging never crashes/stalls the pipeline: failures set `last_error`
and return None; AsyncEventLogger writes on a background thread.
"""

from __future__ import annotations

import os
import queue
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional, Union

from contracts import Detection, Frame, StateEvent

DEFAULT_DB_PATH = "data/events.db"
DEFAULT_EVIDENCE_DIR = "evidence"

# PLAN.md schema + previous_state/streak (Phase 4 StateEvent fields).
SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    signal_type TEXT NOT NULL,
    confidence REAL NOT NULL,
    state TEXT NOT NULL,
    previous_state TEXT,
    streak INTEGER,
    action_taken TEXT,
    evidence_path TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);
CREATE INDEX IF NOT EXISTS idx_events_state ON events(state);
"""
_COLUMNS = ("id", "timestamp", "signal_type", "confidence", "state",
            "previous_state", "streak", "action_taken", "evidence_path")


def _iso_utc(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


class EventStore:
    """Append-only SQLite event log with evidence snapshot saving."""

    def __init__(self, db_path=None, evidence_dir=None) -> None:
        self.db_path = Path(db_path or os.environ.get("FIRE_DB_PATH")
                            or DEFAULT_DB_PATH)
        self.evidence_dir = Path(evidence_dir
                                 or os.environ.get("FIRE_EVIDENCE_DIR")
                                 or DEFAULT_EVIDENCE_DIR)
        self._lock = threading.Lock()
        self._snapshot_counter = 0
        self.last_error: Optional[str] = None

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        return conn

    def _save_snapshot(self, event, image, detections) -> Optional[str]:
        try:
            import cv2
            import numpy as np

            frame = np.array(image, copy=True)
            for det in detections or []:
                x, y, w, h = (int(v) for v in det.bbox)
                color = (0, 0, 255) if det.signal_type == "fire" else (0, 165, 255)
                cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
                cv2.putText(frame, f"{det.signal_type} {det.confidence:.2f}",
                            (x, max(0, y - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                            0.6, color, 2)
            self.evidence_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.fromtimestamp(
                event.timestamp, tz=timezone.utc).strftime("%Y%m%dT%H%M%S_%f")
            with self._lock:
                self._snapshot_counter += 1
                seq = self._snapshot_counter
            path = self.evidence_dir / (
                f"{stamp}_{event.new_state}_{event.signal_type}_{seq:04d}.jpg")
            if path.exists():  # append-only: never overwrite evidence
                path = self.evidence_dir / f"{path.stem}_{os.getpid()}.jpg"
            if not cv2.imwrite(str(path), frame):
                self.last_error = f"cv2.imwrite failed for {path}"
                return None
            return str(path)
        except Exception as exc:
            self.last_error = f"snapshot failed: {exc}"
            return None

    def log_event(self, event: StateEvent, frame=None, actions=None,
                  detections: Optional[Iterable[Detection]] = None,
                  evidence_path: Optional[str] = None) -> Optional[int]:
        """Append one transition row; return id or None on failure.

        frame: contracts.Frame, raw BGR ndarray, or None (event.frame).
        Snapshot saved only for WARNING/ALARM with an image, unless a
        pre-saved evidence_path is given. actions: list from alerting
        or a plain string.
        """
        if isinstance(frame, Frame):
            image = frame.image
        elif frame is not None:
            image = frame
        else:
            image = event.frame
        if evidence_path is None and image is not None and \
                event.new_state in ("WARNING", "ALARM"):
            evidence_path = self._save_snapshot(event, image, detections)
        if actions is None:
            action_taken = None
        elif isinstance(actions, str):
            action_taken = actions
        else:
            action_taken = ",".join(actions)
        try:
            with self._lock:
                conn = self._connect()
                try:
                    cur = conn.execute(
                        "INSERT INTO events (timestamp, signal_type,"
                        " confidence, state, previous_state, streak,"
                        " action_taken, evidence_path)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (_iso_utc(event.timestamp), event.signal_type,
                         float(event.confidence), event.new_state,
                         event.previous_state, int(event.streak),
                         action_taken, evidence_path))
                    conn.commit()
                    return int(cur.lastrowid)
                finally:
                    conn.close()
        except Exception as exc:  # never crash the pipeline
            self.last_error = f"log_event failed: {exc}"
            return None

    def _query(self, sql: str, params: tuple) -> list[dict]:
        try:
            with self._lock:
                conn = self._connect()
                try:
                    return [dict(r) for r in conn.execute(sql, params)]
                finally:
                    conn.close()
        except Exception as exc:
            self.last_error = f"query failed: {exc}"
            return []

    def recent_events(self, limit: int = 50) -> list[dict]:
        return self._query(
            f"SELECT {', '.join(_COLUMNS)} FROM events"
            " ORDER BY id DESC LIMIT ?", (int(limit),))

    def events_by_state(self, state: str, limit: int = 50) -> list[dict]:
        return self._query(
            f"SELECT {', '.join(_COLUMNS)} FROM events WHERE state = ?"
            " ORDER BY id DESC LIMIT ?", (state, int(limit)))

    def count_events(self, state: Optional[str] = None) -> int:
        if state is None:
            rows = self._query("SELECT COUNT(*) AS n FROM events", ())
        else:
            rows = self._query(
                "SELECT COUNT(*) AS n FROM events WHERE state = ?", (state,))
        return int(rows[0]["n"]) if rows else 0


class AsyncEventLogger:
    """Queue-backed logger: storage I/O off the capture/logic thread."""

    def __init__(self, store: Optional[EventStore] = None,
                 maxsize: int = 1000) -> None:
        self.store = store or EventStore()
        self._queue: "queue.Queue[Optional[tuple]]" = queue.Queue(
            maxsize=maxsize)
        self._closed = False
        self.dropped = 0  # submissions refused (closed/full), never silent
        self._thread = threading.Thread(
            target=self._run, name="event-logger", daemon=True)
        self._thread.start()

    def submit(self, event: StateEvent, **kwargs) -> bool:
        """Queue one event; False (counted in .dropped) if closed/full."""
        if self._closed:
            self.dropped += 1
            return False
        try:
            self._queue.put_nowait((event, kwargs))
            return True
        except queue.Full:
            self.dropped += 1
            return False

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is None:
                    return
                event, kwargs = item
                try:
                    self.store.log_event(event, **kwargs)
                except Exception:
                    pass  # one bad row must not kill the logger thread
            finally:
                self._queue.task_done()

    def flush(self, timeout: float = 5.0) -> bool:
        done = threading.Event()

        def _wait() -> None:
            self._queue.join()
            done.set()

        threading.Thread(target=_wait, daemon=True).start()
        return done.wait(timeout)

    def close(self) -> bool:
        """Flush and stop; returns False if writes were still pending."""
        if self._closed:
            return True
        self._closed = True
        flushed = self.flush()
        self._queue.put(None)
        self._thread.join(timeout=2.0)
        return flushed and not self._thread.is_alive()


_default_store: Optional[EventStore] = None
_default_lock = threading.Lock()


def _default() -> EventStore:
    global _default_store
    with _default_lock:
        if _default_store is None:
            _default_store = EventStore()
        return _default_store


def log_event(event: StateEvent, frame=None, actions=None, **kw) -> Optional[int]:
    """Module interface (ARCHITECTURE.md): append one transition row."""
    return _default().log_event(event, frame=frame, actions=actions, **kw)


def recent_events(limit: int = 50) -> list[dict]:
    return _default().recent_events(limit)
