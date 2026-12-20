"""Phase 7 tests: full pipeline wiring (ingestion -> detection -> logic
-> alerting -> storage), frame-skip accounting, clean shutdown."""

import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from alerting.alerts import AlertConfig, AlertManager, NullSoundBackend
from contracts import Frame
from detection.engine import RawDetection
from ingestion.buffer import FrameRingBuffer
from logic.state_machine import StateMachine
from pipeline import FireDetectionPipeline
from storage.events import AsyncEventLogger, EventStore


def _write_video(path, frames=45):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"),
                             10.0, (640, 480))
    assert writer.isOpened()
    for i in range(frames):
        img = np.zeros((480, 640, 3), dtype=np.uint8)
        img[180:300, 260:380] = (0, 140, 255)  # orange "fire" blob
        writer.write(img)
    writer.release()
    return str(path)


class FakeFireDetector:
    """Fire on the first `fire_frames` processed frames, then clear."""

    def __init__(self, fire_frames=15):
        self.fire_frames = fire_frames
        self.calls = 0

    def run_inference_debug(self, frame):
        self.calls += 1
        if self.calls <= self.fire_frames:
            return [RawDetection(class_name="fire", signal_type="fire",
                                 confidence=0.9, bbox=(260, 180, 120, 120))]
        return []


class EmptyDetector:
    def run_inference_debug(self, frame):
        return [RawDetection(class_name="person", signal_type=None,
                             confidence=0.9, bbox=(10, 10, 50, 100))]


def _quiet_manager():
    return AlertManager(
        config=AlertConfig(sound_enabled=True, desktop_notification=False),
        sound_backend=NullSoundBackend(),
        notifier=lambda title, msg: True,
        printer=lambda line: None,
    )


def test_end_to_end_fire_alarm_logged_with_evidence(tmp_path):
    video = _write_video(tmp_path / "fire.mp4", frames=45)
    store = EventStore(db_path=tmp_path / "events.db",
                       evidence_dir=tmp_path / "evidence")
    pipeline = FireDetectionPipeline(
        source=video,
        detector=FakeFireDetector(fire_frames=15),
        state_machine=StateMachine(),
        alert_manager=_quiet_manager(),
        event_logger=AsyncEventLogger(store),
        printer=lambda line: None,
    )
    stats = pipeline.run()
    # File source: every frame processed in order, none skipped/dropped.
    assert stats.processed == 45
    assert stats.skipped == 0
    assert stats.dropped == 0
    assert [e.new_state for e in stats.transitions] == [
        "WARNING", "ALARM", "NORMAL"]
    assert stats.final_state == "NORMAL"
    rows = list(reversed(store.recent_events(limit=10)))
    assert [r["state"] for r in rows] == ["WARNING", "ALARM", "NORMAL"]
    assert rows[1]["signal_type"] == "fire"
    assert "sound_start" in rows[1]["action_taken"]
    for row in rows[:2]:
        assert row["evidence_path"] and Path(row["evidence_path"]).exists()
        assert cv2.imread(row["evidence_path"]) is not None
    assert rows[2]["evidence_path"] is None


def test_no_fire_stays_normal_and_logs_nothing(tmp_path):
    video = _write_video(tmp_path / "calm.mp4", frames=20)
    store = EventStore(db_path=tmp_path / "events.db",
                       evidence_dir=tmp_path / "evidence")
    pipeline = FireDetectionPipeline(
        source=video,
        detector=EmptyDetector(),  # raw person only, like base COCO weights
        state_machine=StateMachine(),
        alert_manager=_quiet_manager(),
        event_logger=AsyncEventLogger(store),
        printer=lambda line: None,
    )
    stats = pipeline.run()
    assert stats.processed == 20
    assert stats.raw_detections == 20
    assert stats.fire_detections == 0
    assert stats.transitions == []
    assert stats.final_state == "NORMAL"
    assert store.count_events() == 0


class StubCapture:
    """Live-like capture: frame_ids jump (skipped), like a fast webcam
    feeding a slow inference loop."""

    def __init__(self, source, total=40, jump=3):
        self.total = total
        self.jump = jump
        self.index = 0
        self.stopped = False

    def start(self):
        return self

    def next_frame(self, timeout=5.0, latest=False):
        if self.index >= self.total:
            return None, 0
        frame_id = self.index * self.jump
        self.index += 1
        img = np.zeros((480, 640, 3), dtype=np.uint8)
        frame = Frame(image=img, timestamp=time.time(), frame_id=frame_id)
        return frame, (self.jump - 1 if latest else 0)

    def stats(self):
        return {"produced": self.index * self.jump, "dropped": 0,
                "skipped": 0}

    def stop(self):
        self.stopped = True


def test_frame_skipping_counts_and_alarm_still_reachable(tmp_path):
    """Skipped frames are counted, and processed-frame renumbering means
    the 10-consecutive rule still reaches ALARM despite frame_id gaps."""
    store = EventStore(db_path=tmp_path / "events.db",
                       evidence_dir=tmp_path / "evidence")
    stub = StubCapture("webcam", total=45, jump=3)
    pipeline = FireDetectionPipeline(
        source="webcam",
        detector=FakeFireDetector(fire_frames=12),
        state_machine=StateMachine(),
        alert_manager=_quiet_manager(),
        event_logger=AsyncEventLogger(store),
        printer=lambda line: None,
        capture_factory=lambda source: stub,
    )
    assert pipeline.skip_to_latest is True  # live source policy
    stats = pipeline.run()
    assert stats.processed == 45
    assert stats.skipped == 45 * 2
    assert [e.new_state for e in stats.transitions] == [
        "WARNING", "ALARM", "NORMAL"]
    assert stub.stopped is True


def test_clean_shutdown_via_stop_and_max_frames(tmp_path):
    video = _write_video(tmp_path / "fire.mp4", frames=45)
    store = EventStore(db_path=tmp_path / "events.db",
                       evidence_dir=tmp_path / "evidence")

    pipeline = FireDetectionPipeline(
        source=video, detector=FakeFireDetector(),
        state_machine=StateMachine(), alert_manager=_quiet_manager(),
        event_logger=AsyncEventLogger(store), printer=lambda line: None,
        max_frames=5)
    stats = pipeline.run()
    assert stats.processed == 5
    assert "max_frames" in stats.stopped_reason

    holder = {}

    def on_frame(image, stats, state, raw):
        if stats.processed >= 3:
            holder["pipeline"].stop()

    pipeline2 = FireDetectionPipeline(
        source=video, detector=FakeFireDetector(),
        state_machine=StateMachine(), alert_manager=_quiet_manager(),
        event_logger=AsyncEventLogger(store), printer=lambda line: None,
        on_frame=on_frame)
    holder["pipeline"] = pipeline2
    stats2 = pipeline2.run()
    assert stats2.processed == 3
    assert stats2.stopped_reason == "stop requested"
    # Alarm sound silenced + logger flushed on shutdown: no hang, rows in DB.
    assert store.count_events() >= 1


def test_buffer_get_latest_drains_and_counts():
    buffer = FrameRingBuffer(maxsize=10)
    for i in range(5):
        buffer.put(Frame(image=np.zeros((4, 4, 3), dtype=np.uint8),
                         timestamp=float(i), frame_id=i))
    frame, skipped = buffer.get_latest(timeout=0.1)
    assert frame.frame_id == 4
    assert skipped == 4
    assert buffer.stats()["skipped"] == 4
    assert len(buffer) == 0


def test_base_model_bounded_run_stays_normal(tmp_path):
    weights = Path("models/yolov8n.pt")
    if not weights.is_file():
        pytest.skip("base weights not downloaded")
    from detection.engine import DetectionEngine

    video = _write_video(tmp_path / "calm.mp4", frames=10)
    store = EventStore(db_path=tmp_path / "events.db",
                       evidence_dir=tmp_path / "evidence")
    pipeline = FireDetectionPipeline(
        source=video,
        detector=DetectionEngine(weights_path=weights, imgsz=320),
        state_machine=StateMachine(),
        alert_manager=_quiet_manager(),
        event_logger=AsyncEventLogger(store),
        printer=lambda line: None,
    )
    stats = pipeline.run()
    assert stats.processed == 10
    assert stats.fire_detections == 0  # base COCO: no fire/smoke classes
    assert stats.final_state == "NORMAL"
