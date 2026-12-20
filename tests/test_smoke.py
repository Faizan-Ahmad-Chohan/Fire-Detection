"""Phase 1 smoke tests: packages import and contracts behave.

No camera, model weights, or network needed.
"""

import contracts
import ingestion.capture
import detection.engine
import logic.state_machine
import alerting.alerts
import storage.events
import pipeline
import main


def test_contracts_construct():
    frame = contracts.Frame(image=None, timestamp=0.0, frame_id=1)
    det = contracts.Detection(signal_type="fire", confidence=0.9, bbox=(0, 0, 10, 10))
    result = contracts.DetectionResult(frame_id=1, timestamp=0.0, detections=[det])
    event = contracts.StateEvent(
        timestamp=0.0, signal_type="fire", new_state="WARNING", confidence=0.9
    )
    assert frame.frame_id == 1
    assert result.detections[0].signal_type == "fire"
    assert event.frame is None


def test_thresholds_unchanged_from_plan():
    # Deliberate anti-false-positive tuning (PLAN.md / AGENTS.md).
    assert logic.state_machine.CONFIDENCE_THRESHOLD == 0.55
    assert logic.state_machine.CONSECUTIVE_FRAMES_REQUIRED == 10


def test_main_parses_source():
    args = main.parse_args(["--source", "video.mp4"])
    assert args.source == "video.mp4"
    # Phase 7: default run is the full pipeline (GUI unless --no-gui);
    # --max-frames defaults to unlimited for the pipeline.
    assert args.no_gui is False
    assert args.max_frames is None
    args = main.parse_args(["--source", "webcam", "--no-gui",
                            "--max-frames", "30"])
    assert args.no_gui is True
    assert args.max_frames == 30
