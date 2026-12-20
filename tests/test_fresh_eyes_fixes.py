"""Phase 8 fresh-eyes review regression tests for the clear bugs fixed."""

import numpy as np
import pytest

from alerting.overlay import BannerOverlay
from contracts import Frame, StateEvent
from detection.engine import DetectionEngine, classify_signal
from ingestion.capture import redact_source
from logic.state_machine import StateMachine
from pipeline import FireDetectionPipeline
from storage.events import AsyncEventLogger, EventStore
from tests.test_pipeline import FakeFireDetector, _quiet_manager, _write_video


def test_classify_signal_exact_allowlist():
    assert classify_signal("fire") == "fire"
    assert classify_signal("Flames") == "fire"
    assert classify_signal("campfire") == "fire"
    assert classify_signal("smoke") == "smoke"
    # Previously false-positived by token matching:
    assert classify_signal("fire extinguisher") is None
    assert classify_signal("fire truck") is None
    assert classify_signal("fire hydrant") is None
    assert classify_signal("smoke detector") is None
    assert classify_signal("person") is None


class _BoxModel:
    names = {0: "fire"}

    def predict_raw(self, image):
        return [("fire", 0.9, (-50, -20, 50, 60))]


def test_bbox_clamped_corners_not_overshoot():
    engine = DetectionEngine(model=_BoxModel())
    frame = Frame(image=np.zeros((480, 640, 3), dtype=np.uint8),
                  timestamp=0.0, frame_id=0)
    (det,) = engine.run_inference_debug(frame)
    assert det.bbox == (0, 0, 50, 60)  # was (0, 0, 100, 80)


def test_conf_floor_cannot_raise_locked_threshold():
    with pytest.raises(ValueError):
        DetectionEngine(model=_BoxModel(), conf_floor=0.9)


def test_redact_source_hides_credentials():
    assert redact_source("rtsp://user:secret@192.168.1.5:554/stream") == \
        "rtsp://***@192.168.1.5:554/stream"
    assert redact_source("webcam") == "webcam"
    assert redact_source("clips/fire.mp4") == "clips/fire.mp4"


def test_overlay_never_drops_alarm_or_close():
    overlay = BannerOverlay()
    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    for _ in range(20):
        overlay.set_frame(frame)
    overlay.update("ALARM", "ALERT: fire")
    overlay.close()
    queued = list(overlay._queue.queue)
    kinds = [item[0] for item in queued]
    assert "state" in kinds and "close" in kinds
    state_item = next(i for i in queued if i[0] == "state")
    assert state_item[1] == "ALARM"


def test_async_logger_submit_after_close_counted(tmp_path):
    store = EventStore(db_path=tmp_path / "e.db",
                       evidence_dir=tmp_path / "ev")
    logger = AsyncEventLogger(store)
    event = StateEvent(timestamp=0.0, signal_type="fire",
                       new_state="WARNING", confidence=0.9)
    assert logger.submit(event) is True
    assert logger.close() is True
    assert logger.submit(event) is False
    assert logger.dropped == 1
    assert store.count_events() == 1


class _FlakyDetector(FakeFireDetector):
    def run_inference_debug(self, frame):
        if self.calls == 2:
            self.calls += 1
            raise RuntimeError("corrupt frame")
        return super().run_inference_debug(frame)


def test_pipeline_survives_detector_exception(tmp_path):
    video = _write_video(tmp_path / "fire.mp4", frames=45)
    store = EventStore(db_path=tmp_path / "events.db",
                       evidence_dir=tmp_path / "evidence")
    pipeline = FireDetectionPipeline(
        source=video, detector=_FlakyDetector(fire_frames=15),
        state_machine=StateMachine(), alert_manager=_quiet_manager(),
        event_logger=AsyncEventLogger(store), printer=lambda line: None)
    stats = pipeline.run()
    assert stats.frame_errors == 1
    assert stats.processed == 45
    assert "ALARM" in [e.new_state for e in stats.transitions]
