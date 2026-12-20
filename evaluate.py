"""Phase 8: evaluation harness for labelled fire/smoke scenarios.

Runs the full pipeline (ingestion -> detection -> logic -> alerting ->
storage, with alerting silenced and storage in a temp dir) over each
scenario in a JSON manifest and reports event-level metrics:

- frames/seconds from labelled onset to WARNING and to ALARM
- false alarms (ALARM on a ``no_alarm`` scenario)
- missed detections (no ALARM on an ``alarm`` scenario)
- event-level precision / recall / F1 across the manifest

Manifest format (paths are relative to the manifest file)::

    {"scenarios": [
      {"name": "candle_on_desk", "source": "clips/candle.mp4",
       "expect": "alarm", "signal": "fire", "onset_frame": 30,
       "fps": 15, "notes": "real candle, 2 m from webcam"},
      {"name": "sunset_window", "source": "clips/sunset.mp4",
       "expect": "no_alarm", "notes": "false-positive trap"}
    ]}

``expect`` is ``"alarm"`` or ``"no_alarm"``. ``onset_frame`` (0-based
processed-frame index where the fire/smoke first appears) and ``fps``
are optional but needed for time-to-alarm numbers.

Detectors:
- ``--detector model``  real DetectionEngine (weights via --weights /
  FIRE_MODEL_WEIGHTS). With stock COCO base weights fire/smoke output
  is empty, so alarm scenarios will honestly report as missed.
- ``--detector scripted``  fake detector driven by each scenario's
  optional ``"fake"`` spec, to validate the harness/metrics and the
  logic stage without a trained model::

      "fake": {"signal": "fire", "from_frame": 10, "to_frame": 49,
               "confidence": 0.9, "pattern": "sustained"}

  ``pattern`` is ``sustained`` (every frame in range), ``flicker``
  (every other frame), or ``single`` (only ``from_frame``).

Synthetic scenarios (no downloads) for a first run::

    python evaluate.py --generate-synthetic eval_synthetic
    python evaluate.py --manifest eval_synthetic/manifest.json --detector scripted
    python evaluate.py --manifest eval_synthetic/manifest.json --detector model
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from detection.engine import RawDetection


# --------------------------------------------------------------------------
# Scripted fake detector (harness/logic validation without a model)
# --------------------------------------------------------------------------

class ScriptedDetector:
    """Emits detections exactly as a scenario's ``fake`` spec describes."""

    def __init__(self, spec: Optional[dict]) -> None:
        self.spec = spec or {}
        self.calls = 0  # processed-frame index of the next call

    def run_inference_debug(self, frame):
        index = self.calls
        self.calls += 1
        spec = self.spec
        if not spec:
            return []
        start = int(spec.get("from_frame", 0))
        end = int(spec.get("to_frame", start))
        if not (start <= index <= end):
            return []
        pattern = spec.get("pattern", "sustained")
        if pattern == "flicker" and (index - start) % 2 == 1:
            return []
        if pattern == "single" and index != start:
            return []
        signal = spec.get("signal", "fire")
        return [RawDetection(
            class_name=signal, signal_type=signal,
            confidence=float(spec.get("confidence", 0.9)),
            bbox=tuple(spec.get("bbox", (260, 180, 120, 120))),
        )]


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

@dataclass
class ScenarioResult:
    name: str
    expect: str
    signal: Optional[str] = None
    processed: int = 0
    fire_detections: int = 0
    smoke_detections: int = 0
    raw_detections: int = 0
    transitions: list = field(default_factory=list)  # [{frame, from, to, signal}]
    warning_frame: Optional[int] = None
    alarm_frame: Optional[int] = None
    frames_to_warning: Optional[int] = None   # relative to onset_frame
    frames_to_alarm: Optional[int] = None
    seconds_to_warning: Optional[float] = None
    seconds_to_alarm: Optional[float] = None
    outcome: str = ""  # true_positive | false_alarm | missed | true_negative
    final_state: str = "NORMAL"
    error: Optional[str] = None


def score_scenario(scenario: dict, transitions: list) -> dict:
    """Pure metric computation from observed transitions.

    ``transitions``: list of dicts with at least ``frame`` and ``to``.
    Returns warning/alarm frames, onset-relative latencies and outcome.
    """
    warning_frame = next((t["frame"] for t in transitions
                          if t["to"] == "WARNING"), None)
    alarm_frame = next((t["frame"] for t in transitions
                        if t["to"] == "ALARM"), None)
    onset = scenario.get("onset_frame")
    fps = scenario.get("fps")

    def latency(frame):
        if frame is None or onset is None:
            return None, None
        frames = frame - int(onset)
        seconds = frames / float(fps) if fps else None
        return frames, (round(seconds, 3) if seconds is not None else None)

    fw, sw = latency(warning_frame)
    fa, sa = latency(alarm_frame)
    expect = scenario.get("expect", "no_alarm")
    if expect == "alarm":
        outcome = "true_positive" if alarm_frame is not None else "missed"
    else:
        outcome = "false_alarm" if alarm_frame is not None else "true_negative"
    return {
        "warning_frame": warning_frame, "alarm_frame": alarm_frame,
        "frames_to_warning": fw, "frames_to_alarm": fa,
        "seconds_to_warning": sw, "seconds_to_alarm": sa,
        "outcome": outcome,
    }


def aggregate(results: list[ScenarioResult]) -> dict:
    tp = sum(r.outcome == "true_positive" for r in results)
    fp = sum(r.outcome == "false_alarm" for r in results)
    fn = sum(r.outcome == "missed" for r in results)
    tn = sum(r.outcome == "true_negative" for r in results)
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    f1 = (2 * precision * recall / (precision + recall)
          if precision and recall else None)
    alarm_lat = [r.frames_to_alarm for r in results
                 if r.frames_to_alarm is not None]
    return {
        "scenarios": len(results),
        "true_positives": tp, "false_alarms": fp,
        "missed": fn, "true_negatives": tn,
        "precision": round(precision, 4) if precision is not None else None,
        "recall": round(recall, 4) if recall is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
        "mean_frames_to_alarm": (round(sum(alarm_lat) / len(alarm_lat), 2)
                                 if alarm_lat else None),
    }


# --------------------------------------------------------------------------
# Running scenarios through the real pipeline
# --------------------------------------------------------------------------

def run_scenario(scenario: dict, base_dir: Path, detector) -> ScenarioResult:
    from alerting.alerts import AlertConfig, AlertManager, NullSoundBackend
    from logic.state_machine import StateMachine
    from pipeline import FireDetectionPipeline
    from storage.events import AsyncEventLogger, EventStore

    result = ScenarioResult(name=scenario.get("name", "?"),
                            expect=scenario.get("expect", "no_alarm"),
                            signal=scenario.get("signal"))
    source = scenario.get("source", "")
    source_path = Path(source)
    if not source_path.is_absolute():
        source_path = base_dir / source_path
    if not source_path.exists():
        result.error = f"source not found: {source_path}"
        result.outcome = score_scenario(scenario, [])["outcome"]
        return result

    transitions: list[dict] = []
    holder: dict = {}

    def on_event(event, actions):
        # stats.processed was already incremented for this frame.
        frame_index = holder["pipeline"].stats.processed - 1
        transitions.append({
            "frame": frame_index, "from": event.previous_state,
            "to": event.new_state, "signal": event.signal_type,
            "confidence": event.confidence, "streak": event.streak,
        })

    with tempfile.TemporaryDirectory(prefix="fire-eval-") as tmp:
        store = EventStore(db_path=Path(tmp) / "events.db",
                           evidence_dir=Path(tmp) / "evidence")
        pipeline = FireDetectionPipeline(
            source=str(source_path),
            detector=detector,
            state_machine=StateMachine(),
            alert_manager=AlertManager(
                config=AlertConfig(sound_enabled=False,
                                   desktop_notification=False),
                sound_backend=NullSoundBackend(),
                notifier=lambda title, msg: True,
                printer=lambda line: None,
            ),
            event_logger=AsyncEventLogger(store),
            max_frames=scenario.get("max_frames"),
            on_event=on_event,
            printer=lambda line: None,
            stats_interval=0,
        )
        holder["pipeline"] = pipeline
        try:
            stats = pipeline.run()
        except Exception as exc:  # capture failure etc. — report, don't hide
            result.error = f"{type(exc).__name__}: {exc}"
            result.outcome = score_scenario(scenario, transitions)["outcome"]
            result.transitions = transitions
            return result

    result.processed = stats.processed
    result.fire_detections = stats.fire_detections
    result.smoke_detections = stats.smoke_detections
    result.raw_detections = stats.raw_detections
    result.final_state = stats.final_state
    result.transitions = transitions
    for key, value in score_scenario(scenario, transitions).items():
        setattr(result, key, value)
    return result


def load_manifest(path: Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    scenarios = data["scenarios"] if isinstance(data, dict) else data
    for scenario in scenarios:
        if scenario.get("expect") not in ("alarm", "no_alarm"):
            raise ValueError(
                f"scenario {scenario.get('name')!r}: expect must be "
                f"'alarm' or 'no_alarm', got {scenario.get('expect')!r}")
    return scenarios


def evaluate(manifest_path, detector_kind: str = "scripted",
             weights: Optional[str] = None, imgsz: int = 640) -> dict:
    manifest_path = Path(manifest_path)
    scenarios = load_manifest(manifest_path)
    model_detector = None
    if detector_kind == "model":
        from detection.engine import DetectionEngine
        model_detector = DetectionEngine(weights_path=weights, imgsz=imgsz)
    results = []
    for scenario in scenarios:
        detector = (model_detector if detector_kind == "model"
                    else ScriptedDetector(scenario.get("fake")))
        results.append(run_scenario(scenario, manifest_path.parent, detector))
    return {
        "manifest": str(manifest_path),
        "detector": detector_kind,
        "weights": weights if detector_kind == "model" else None,
        "results": [asdict(r) for r in results],
        "aggregate": aggregate(results),
    }


def print_report(report: dict) -> None:
    print(f"Evaluation: {report['manifest']}  detector={report['detector']}"
          + (f"  weights={report['weights']}" if report.get("weights") else ""))
    for r in report["results"]:
        line = (f"  {r['name']}: expect={r['expect']} outcome={r['outcome']} "
                f"processed={r['processed']} fire={r['fire_detections']} "
                f"smoke={r['smoke_detections']} raw={r['raw_detections']} "
                f"final={r['final_state']}")
        if r["frames_to_warning"] is not None:
            line += f" frames_to_warning={r['frames_to_warning']}"
        if r["frames_to_alarm"] is not None:
            line += f" frames_to_alarm={r['frames_to_alarm']}"
            if r["seconds_to_alarm"] is not None:
                line += f" ({r['seconds_to_alarm']}s)"
        if r["error"]:
            line += f" ERROR: {r['error']}"
        print(line)
        for t in r["transitions"]:
            print(f"      frame {t['frame']}: {t['from']} -> {t['to']} "
                  f"({t['signal']} conf={t['confidence']:.2f} "
                  f"streak={t['streak']})")
    agg = report["aggregate"]
    print(f"Aggregate: TP={agg['true_positives']} FP(false alarms)="
          f"{agg['false_alarms']} FN(missed)={agg['missed']} "
          f"TN={agg['true_negatives']} precision={agg['precision']} "
          f"recall={agg['recall']} F1={agg['f1']} "
          f"mean_frames_to_alarm={agg['mean_frames_to_alarm']}")


# --------------------------------------------------------------------------
# Synthetic scenarios (generated locally, no downloads)
# --------------------------------------------------------------------------

def _write_video(path: Path, frames: int, fps: float, draw) -> None:
    import cv2
    import numpy as np

    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"),
                             fps, (640, 480))
    if not writer.isOpened():
        raise RuntimeError(f"could not open VideoWriter for {path}")
    for i in range(frames):
        img = np.full((480, 640, 3), 40, dtype=np.uint8)  # dim room
        draw(img, i)
        writer.write(img)
    writer.release()


def generate_synthetic(out_dir, frames: int = 90, fps: float = 10.0) -> Path:
    """Write synthetic scenario videos + manifest.json; return manifest path.

    Onset at frame 10, signal present frames 10-49, clear afterwards
    (long enough for the 30-frame ALARM cool-down to complete).
    """
    import cv2
    import numpy as np

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    onset, end = 10, 49

    def flickering_fire(img, i):
        if onset <= i <= end:
            # Flicker: radius/intensity vary frame to frame like a flame.
            r = 45 + (i * 37) % 30
            colour = (0, 120 + (i * 53) % 100, 255)
            cv2.circle(img, (320, 260), r, colour, -1)
            cv2.circle(img, (320, 275), r // 2, (0, 220, 255), -1)

    def steady_lamp(img, i):
        # Sunset / orange lamp trap: constant orange, never flickers.
        cv2.rectangle(img, (240, 150), (420, 340), (0, 140, 255), -1)

    def drifting_smoke(img, i):
        if onset <= i <= end:
            x = 200 + (i - onset) * 6
            overlay = img.copy()
            cv2.circle(overlay, (x, 200 - (i - onset)), 70,
                       (170, 170, 170), -1)
            cv2.addWeighted(overlay, 0.55, img, 0.45, 0, img)

    def empty(img, i):
        pass

    def brief_fire(img, i):
        if onset <= i <= onset + 8:  # 9 frames only: below the 10 rule
            cv2.circle(img, (320, 260), 55, (0, 140, 255), -1)

    specs = [
        ("flickering_fire.mp4", flickering_fire, {
            "name": "flickering_fire", "expect": "alarm", "signal": "fire",
            "onset_frame": onset,
            "fake": {"signal": "fire", "from_frame": onset, "to_frame": end,
                     "confidence": 0.9, "pattern": "sustained"},
            "notes": "synthetic flickering orange blob, frames 10-49"}),
        ("steady_orange_lamp.mp4", steady_lamp, {
            "name": "steady_orange_lamp", "expect": "no_alarm",
            "fake": {"signal": "fire", "from_frame": 0,
                     "to_frame": frames - 1, "confidence": 0.4,
                     "pattern": "sustained"},
            "notes": "sunset/lamp trap; scripted detector sees it only at "
                     "0.40 confidence, below the >0.55 threshold"}),
        ("drifting_smoke.mp4", drifting_smoke, {
            "name": "drifting_smoke", "expect": "alarm", "signal": "smoke",
            "onset_frame": onset,
            "fake": {"signal": "smoke", "from_frame": onset, "to_frame": end,
                     "confidence": 0.85, "pattern": "sustained"},
            "notes": "synthetic grey blob drifting up, frames 10-49"}),
        ("empty_room.mp4", empty, {
            "name": "empty_room", "expect": "no_alarm",
            "notes": "nothing happening; must never warn or alarm"}),
        ("flicker_false_positive.mp4", flickering_fire, {
            "name": "flicker_false_positive", "expect": "no_alarm",
            "onset_frame": onset,
            "fake": {"signal": "fire", "from_frame": onset, "to_frame": end,
                     "confidence": 0.9, "pattern": "flicker"},
            "notes": "high-confidence detections on alternate frames only; "
                     "streak must reset, never ALARM"}),
        ("brief_fire_9_frames.mp4", brief_fire, {
            "name": "brief_fire_9_frames", "expect": "no_alarm",
            "onset_frame": onset,
            "fake": {"signal": "fire", "from_frame": onset,
                     "to_frame": onset + 8, "confidence": 0.9,
                     "pattern": "sustained"},
            "notes": "9 consecutive frames: WARNING only, one short of ALARM"}),
    ]
    scenarios = []
    for filename, draw, scenario in specs:
        _write_video(out / filename, frames, fps, draw)
        scenario = {"source": filename, "fps": fps, **scenario}
        scenarios.append(scenario)
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps({"scenarios": scenarios}, indent=2),
                        encoding="utf-8")
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate labelled fire/smoke scenarios (Phase 8).")
    parser.add_argument("--manifest", help="scenario manifest JSON")
    parser.add_argument("--detector", choices=["scripted", "model"],
                        default="scripted")
    parser.add_argument("--weights", help="model weights (detector=model)")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--generate-synthetic", metavar="DIR",
                        help="generate synthetic scenarios into DIR and exit")
    parser.add_argument("--output", help="also write the report as JSON here")
    args = parser.parse_args(argv)

    if args.generate_synthetic:
        manifest = generate_synthetic(args.generate_synthetic)
        print(f"Synthetic scenarios written: {manifest}")
        return 0
    if not args.manifest:
        parser.error("--manifest is required (or use --generate-synthetic)")
    report = evaluate(args.manifest, detector_kind=args.detector,
                      weights=args.weights, imgsz=args.imgsz)
    print_report(report)
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=2),
                                      encoding="utf-8")
        print(f"Report written: {args.output}")
    agg = report["aggregate"]
    # Non-zero exit if anything false-alarmed or was missed, so this can
    # gate a demo/CI run. (With base COCO weights, misses are expected.)
    return 1 if (agg["false_alarms"] or agg["missed"]) else 0


if __name__ == "__main__":
    sys.exit(main())
