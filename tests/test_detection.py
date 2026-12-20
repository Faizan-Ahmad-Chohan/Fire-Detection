"""Phase 3 detection tests: mapping, ROI, errors, contract, real model."""

import os

import numpy as np
import pytest

from contracts import DetectionResult, Frame
from detection.engine import (
    DetectionEngine,
    DetectionError,
    classify_signal,
    resolve_weights_path,
)


class FakeModel:
    names = {0: "fire", 1: "smoke", 2: "person", 3: "flame"}

    def predict_raw(self, image):
        return [
            ("fire", 0.91, (10, 20, 110, 120)),
            ("smoke", 0.72, (200, 50, 320, 180)),
            ("person", 0.88, (400, 100, 480, 300)),
            ("flame", 0.10, (0, 0, 50, 50)),  # below conf floor
        ]


def make_frame():
    return Frame(image=np.zeros((480, 640, 3), dtype=np.uint8),
                 timestamp=123.0, frame_id=7)


def test_classify_signal():
    assert classify_signal("fire") == "fire"
    assert classify_signal("Flame") == "fire"
    assert classify_signal("smoke") == "smoke"
    assert classify_signal("person") is None
    assert classify_signal("fire hydrant") is None  # COCO class, not fire


def test_fire_smoke_separated_and_others_ignored():
    engine = DetectionEngine(model=FakeModel())
    result = engine.run_inference(make_frame())
    assert isinstance(result, DetectionResult)
    assert result.frame_id == 7 and result.timestamp == 123.0
    signals = [(d.signal_type, d.confidence, d.bbox) for d in result.detections]
    assert signals == [
        ("fire", 0.91, (10, 20, 100, 100)),
        ("smoke", 0.72, (200, 50, 120, 130)),
    ]


def test_debug_mode_returns_all_classes_above_floor():
    engine = DetectionEngine(model=FakeModel())
    raw = engine.run_inference_debug(make_frame())
    assert [d.class_name for d in raw] == ["fire", "smoke", "person"]
    assert raw[2].signal_type is None


def test_roi_offsets_bboxes_to_full_frame():
    engine = DetectionEngine(model=FakeModel(), roi=(100, 50, 400, 300))
    result = engine.run_inference(make_frame())
    assert result.detections[0].bbox == (110, 70, 100, 100)
    assert result.detections[1].bbox == (300, 100, 120, 130)


def test_roi_outside_frame_raises():
    engine = DetectionEngine(model=FakeModel(), roi=(700, 0, 100, 100))
    with pytest.raises(DetectionError):
        engine.run_inference(make_frame())


def test_missing_weights_clear_error(tmp_path):
    engine = DetectionEngine(weights_path=tmp_path / "nope.pt")
    with pytest.raises(DetectionError, match="Model weights not found"):
        engine.run_inference(make_frame())


def test_weights_resolution_env_var(monkeypatch):
    monkeypatch.setenv("FIRE_MODEL_WEIGHTS", "some/where/model.pt")
    assert str(resolve_weights_path()) == os.path.join("some", "where", "model.pt")
    assert str(resolve_weights_path("explicit.pt")) == "explicit.pt"


@pytest.mark.skipif(
    not resolve_weights_path().is_file(),
    reason="base weights not downloaded (models/yolov8n.pt)",
)
def test_real_base_model_inference_shape():
    engine = DetectionEngine()
    classes = engine.model_classes()
    assert len(classes) == 80  # COCO
    assert not engine.has_fire_smoke_classes()  # honest base-model limit
    frame = make_frame()
    frame.image[:] = (30, 30, 30)
    result = engine.run_inference(frame)
    assert isinstance(result, DetectionResult)
    assert result.detections == []  # no fire/smoke classes in base model
    for d in engine.run_inference_debug(frame):
        x, y, w, h = d.bbox
        assert 0 <= x < 640 and 0 <= y < 480 and w > 0 and h > 0
        assert 0.0 <= d.confidence <= 1.0
