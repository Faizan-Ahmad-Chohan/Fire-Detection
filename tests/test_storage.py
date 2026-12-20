"""Phase 6 storage tests: roundtrip, schema, append-only, snapshots,
failure handling, thread safety, async logger."""

import sqlite3
import threading
from pathlib import Path

import cv2
import numpy as np
import pytest

from contracts import Detection, StateEvent
from storage.events import AsyncEventLogger, EventStore


def make_event(state="ALARM", ts=1_700_000_000.0, signal="fire", conf=0.9):
    return StateEvent(timestamp=ts, signal_type=signal, new_state=state,
                      confidence=conf, previous_state="WARNING", streak=10)


@pytest.fixture()
def store(tmp_path):
    return EventStore(db_path=tmp_path / "data" / "events.db",
                      evidence_dir=tmp_path / "evidence")


def test_insert_query_roundtrip(store):
    row_id = store.log_event(make_event(), actions=["console", "sound_start"])
    assert row_id == 1
    rows = store.recent_events()
    assert len(rows) == 1
    row = rows[0]
    assert row["state"] == "ALARM"
    assert row["signal_type"] == "fire"
    assert row["confidence"] == pytest.approx(0.9)
    assert row["previous_state"] == "WARNING"
    assert row["streak"] == 10
    assert row["action_taken"] == "console,sound_start"
    assert row["timestamp"].startswith("2023-11-14T22:13:20")
    assert row["evidence_path"] is None  # no frame supplied


def test_schema_matches_plan(store):
    store.log_event(make_event())
    conn = sqlite3.connect(str(store.db_path))
    cols = [r[1] for r in conn.execute("PRAGMA table_info(events)")]
    conn.close()
    for expected in ("id", "timestamp", "signal_type", "confidence",
                     "state", "action_taken", "evidence_path"):
        assert expected in cols


def test_append_only_no_mutation_api(store):
    for name in ("update_event", "delete_event", "delete", "update",
                 "clear", "purge", "remove"):
        assert not hasattr(store, name), name
    store.log_event(make_event(state="WARNING", conf=0.7))
    store.log_event(make_event(state="ALARM"))
    assert store.count_events() == 2
    assert store.count_events("ALARM") == 1
    assert [r["state"] for r in store.events_by_state("WARNING")] == ["WARNING"]


def test_snapshot_saved_and_valid(store):
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    det = Detection(signal_type="fire", confidence=0.9, bbox=(100, 100, 80, 60))
    store.log_event(make_event(), frame=frame, detections=[det],
                    actions="console")
    row = store.recent_events()[0]
    path = Path(row["evidence_path"])
    assert path.exists() and path.suffix == ".jpg"
    img = cv2.imread(str(path))
    assert img is not None and img.shape == (480, 640, 3)


def test_no_snapshot_for_normal_and_no_overwrite(store):
    frame = np.full((100, 100, 3), 50, dtype=np.uint8)
    store.log_event(make_event(state="NORMAL", conf=0.0), frame=frame)
    assert store.recent_events()[0]["evidence_path"] is None
    # Same timestamp twice: two distinct evidence files, none overwritten.
    store.log_event(make_event(), frame=frame)
    store.log_event(make_event(), frame=frame)
    paths = [r["evidence_path"] for r in store.recent_events(2)]
    assert paths[0] != paths[1]
    assert all(Path(p).exists() for p in paths)


def test_bad_db_path_fails_honestly(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    bad = EventStore(db_path=blocker / "events.db",
                     evidence_dir=tmp_path / "evidence")
    assert bad.log_event(make_event()) is None  # no exception
    assert bad.last_error
    assert bad.recent_events() == []
    assert bad.count_events() == 0


def test_thread_safety_smoke(store):
    def worker(n):
        for i in range(10):
            store.log_event(make_event(ts=1_700_000_000.0 + n * 100 + i))

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert store.count_events() == 50
    ids = [r["id"] for r in store.recent_events(50)]
    assert len(set(ids)) == 50


def test_async_logger(store):
    logger = AsyncEventLogger(store)
    for i in range(5):
        logger.submit(make_event(ts=1_700_000_000.0 + i),
                      actions=["console"])
    assert logger.flush(timeout=5.0)
    logger.close()
    assert store.count_events() == 5
