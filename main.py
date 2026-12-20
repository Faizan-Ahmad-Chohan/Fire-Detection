"""Entry point for the Fire & Smoke Detection System.

Phases 2-5 are built: `--ingest-check` captures frames and reports
count/FPS/shape/drops; `--detect-check` additionally runs YOLO inference
per frame; `--logic-check` runs simulated detection sequences through
the Phase 4 state machine; `--alert-check` drives simulated
WARNING -> ALARM -> NORMAL transitions through Phase 5 alerting
(console/sound/notification/banner); `--storage-check` logs simulated
transitions to a demo SQLite DB with evidence JPEGs and reads them
back. Full pipeline wiring comes in Phase 7 (see PHASES.md).
"""

from __future__ import annotations

import argparse
import sys
import time


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Laptop-based AI fire & smoke detection (local only)."
    )
    parser.add_argument(
        "--source",
        default="webcam",
        help="'webcam', a camera index, an IP camera URL, or a path to "
        "a video file (default: webcam)",
    )
    parser.add_argument(
        "--ingest-check",
        action="store_true",
        help="Phase 2 check: capture frames only (no detection yet) and "
        "report count/FPS/shape/drops, then exit",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=300,
        help="Stop the ingest check after this many frames (default: 300)",
    )
    parser.add_argument(
        "--detect-check",
        action="store_true",
        help="Phase 3 check: capture frames and run YOLO inference on "
        "each, reporting detections and inference FPS, then exit",
    )
    parser.add_argument(
        "--weights",
        default=None,
        help="Path to YOLO weights .pt (default: models/yolov8n.pt or "
        "FIRE_MODEL_WEIGHTS env var)",
    )
    parser.add_argument(
        "--imgsz",
        type=int,
        default=640,
        help="Model input size for detection (default: 640)",
    )
    parser.add_argument(
        "--roi",
        default=None,
        help="Optional region of interest as x,y,w,h in frame coordinates",
    )
    parser.add_argument(
        "--logic-check",
        action="store_true",
        help="Phase 4 check: feed simulated detection sequences through "
        "the NORMAL/WARNING/ALARM state machine and print transitions "
        "(no camera or model needed), then exit",
    )
    parser.add_argument(
        "--alert-check",
        action="store_true",
        help="Phase 5 check: simulated WARNING -> ALARM -> NORMAL "
        "transitions through the alerting layer (console, sound, "
        "desktop notification; no camera or model needed), then exit",
    )
    parser.add_argument(
        "--storage-check",
        action="store_true",
        help="Phase 6 check: simulated WARNING -> ALARM -> NORMAL "
        "transitions logged to a demo SQLite DB with evidence JPEGs, "
        "then queried back and printed (no camera or model needed)",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="With --alert-check: also open the Tkinter ALERT banner "
        "window (needs a display)",
    )
    parser.add_argument(
        "--buffer-size",
        type=int,
        default=30,
        help="Ring buffer size for the ingest check (default: 30)",
    )
    return parser.parse_args(argv)


def run_ingest_check(args: argparse.Namespace) -> int:
    from ingestion.capture import CaptureError, ThreadedCapture

    print(f"Ingest check: source={args.source!r} max_frames={args.max_frames}")
    count = 0
    shape = None
    started = time.perf_counter()
    try:
        with ThreadedCapture(
            args.source,
            buffer_size=args.buffer_size,
            max_frames=args.max_frames,
        ) as capture:
            for frame in capture.frames():
                count += 1
                shape = frame.image.shape
            stats = capture.stats()
    except CaptureError as exc:
        print(f"Ingest check FAILED: {exc}")
        return 1
    elapsed = time.perf_counter() - started
    fps = count / elapsed if elapsed > 0 else 0.0
    print(f"Frames received: {count}")
    print(f"Frame shape (H, W, C): {shape}")
    print(f"Elapsed: {elapsed:.2f}s  FPS: {fps:.1f}")
    print(
        f"Buffer: produced={stats['produced']} dropped={stats['dropped']} "
        f"maxsize={stats['maxsize']}"
    )
    if count == 0:
        print("Ingest check FAILED: no frames received")
        return 1
    print("Ingest check PASSED")
    return 0


def parse_roi(text: str | None):
    if not text:
        return None
    parts = [int(v) for v in text.split(",")]
    if len(parts) != 4:
        raise ValueError("--roi must be x,y,w,h")
    return tuple(parts)


def run_detect_check(args: argparse.Namespace) -> int:
    from detection.engine import DetectionEngine, DetectionError
    from ingestion.capture import CaptureError, ThreadedCapture

    try:
        engine = DetectionEngine(
            weights_path=args.weights, imgsz=args.imgsz, roi=parse_roi(args.roi)
        )
        classes = engine.model_classes()
    except (DetectionError, ValueError) as exc:
        print(f"Detect check FAILED: {exc}")
        return 1
    print(f"Detect check: source={args.source!r} max_frames={args.max_frames}")
    print(f"Weights: {engine.weights_path}  classes: {len(classes)}")
    if not engine.has_fire_smoke_classes():
        print(
            "NOTE: this model has no fire/smoke classes (stock COCO base "
            "weights); fire/smoke output will be empty. Raw detections "
            "are shown for pipeline verification."
        )
    count = 0
    fire_total = smoke_total = raw_total = 0
    infer_seconds = 0.0
    started = time.perf_counter()
    try:
        with ThreadedCapture(
            args.source, buffer_size=args.buffer_size, max_frames=args.max_frames
        ) as capture:
            for frame in capture.frames():
                t0 = time.perf_counter()
                raw = engine.run_inference_debug(frame)
                infer_seconds += time.perf_counter() - t0
                count += 1
                fire = sum(1 for d in raw if d.signal_type == "fire")
                smoke = sum(1 for d in raw if d.signal_type == "smoke")
                fire_total += fire
                smoke_total += smoke
                raw_total += len(raw)
                detail = ", ".join(
                    f"{d.class_name} {d.confidence:.2f} {d.bbox}" for d in raw
                )
                print(
                    f"frame {frame.frame_id}: fire={fire} smoke={smoke} "
                    f"raw={len(raw)}" + (f" [{detail}]" if detail else "")
                )
            stats = capture.stats()
    except (CaptureError, DetectionError) as exc:
        print(f"Detect check FAILED: {exc}")
        return 1
    elapsed = time.perf_counter() - started
    print(f"Frames processed: {count}")
    print(f"Detections: fire={fire_total} smoke={smoke_total} raw={raw_total}")
    if count:
        print(
            f"Inference: {infer_seconds / count * 1000:.1f} ms/frame "
            f"({count / infer_seconds:.1f} FPS) at imgsz={args.imgsz}"
        )
    print(f"Elapsed: {elapsed:.2f}s  Buffer dropped: {stats['dropped']}")
    if count == 0:
        print("Detect check FAILED: no frames processed")
        return 1
    print("Detect check PASSED")
    return 0



def run_logic_check(args: argparse.Namespace) -> int:
    """Phase 4 demo: simulated sequences -> state machine transitions.

    Uses simulated detections because stock base weights have no
    fire/smoke classes yet; the same StateMachine consumes real
    DetectionResults once a fine-tuned model is supplied.
    """
    from contracts import Detection, DetectionResult
    from logic.state_machine import StateMachine

    fire = (("fire", 0.9),)
    smoke = (("smoke", 0.9),)
    clear = ()
    scenarios = [
        ("Single-frame false positive", [fire] + [clear] * 5, "NORMAL"),
        ("Flicker: 9 on, 1 off, 9 on", [fire] * 9 + [clear] + [fire] * 9, "WARNING"),
        ("Sustained fire (10 frames)", [fire] * 10, "ALARM"),
        ("Sustained smoke (10 frames)", [smoke] * 10, "ALARM"),
        ("At threshold 0.55 (must not qualify)", [(("fire", 0.55),)] * 12, "NORMAL"),
        (
            "Alarm then 30 clear frames (cool-down)",
            [fire] * 10 + [clear] * 30,
            "NORMAL",
        ),
    ]
    print("Logic check: simulated detections -> state machine")
    print("Rules: confidence > 0.55, >=10 consecutive frames, "
          "30-clear-frame cool-down")
    all_ok = True
    for name, frames, expected in scenarios:
        machine = StateMachine()
        transitions = []
        for i, dets in enumerate(frames):
            result = DetectionResult(
                frame_id=i,
                timestamp=i * 0.1,
                detections=[
                    Detection(signal_type=s, confidence=c, bbox=(0, 0, 10, 10))
                    for s, c in dets
                ],
            )
            event = machine.update_state(result)
            if event is not None:
                transitions.append(
                    f"frame {i}: {event.previous_state} -> {event.new_state} "
                    f"({event.signal_type} conf={event.confidence:.2f} "
                    f"streak={event.streak})"
                )
        ok = machine.state == expected
        all_ok = all_ok and ok
        print(f"\n[{name}] expected final={expected} got={machine.state} "
              f"{'OK' if ok else 'MISMATCH'}")
        for line in transitions:
            print(f"  {line}")
        if not transitions:
            print("  (no transitions)")
    print("\nLogic check " + ("PASSED" if all_ok else "FAILED"))
    return 0 if all_ok else 1


def run_alert_check(args: argparse.Namespace) -> int:
    """Phase 5 demo: state machine -> alerting, simulated detections.

    Feeds 10 fire frames (WARNING then ALARM, alarm sound repeats),
    holds briefly so the alarm is audible, then 30 clear frames
    (cool-down -> NORMAL, sound stops). Uses the real AlertManager and
    the real sound backend for this OS; in a VM/headless session the
    sound may be a silent terminal bell.
    """
    from alerting.alerts import AlertConfig, AlertManager
    from contracts import Detection, DetectionResult
    from logic.state_machine import StateMachine

    config = AlertConfig.from_env()
    banner = None
    if args.gui or config.gui_overlay:
        from alerting.overlay import BannerOverlay

        banner = BannerOverlay()
        if banner.start():
            print("GUI banner: opened")
        else:
            print("GUI banner: could not open (no display/Tkinter)")
            banner = None
    manager = AlertManager(config=config, banner=banner)
    print(f"Alert check: sound backend={manager.sound_backend.name} "
          f"sound_enabled={config.sound_enabled} "
          f"warning_sound={config.warning_sound}")
    print("Simulating: 10 fire frames, hold, 30 clear frames")

    machine = StateMachine()
    transitions = []

    def feed(frame_id: int, dets) -> None:
        result = DetectionResult(
            frame_id=frame_id,
            timestamp=frame_id * 0.1,
            detections=[
                Detection(signal_type=s, confidence=c, bbox=(0, 0, 10, 10))
                for s, c in dets
            ],
        )
        event = machine.update_state(result)
        if event is not None:
            actions = manager.handle_state_event(event)
            transitions.append(event.new_state)
            print(f"  actions: {', '.join(actions)}")

    for i in range(10):
        feed(i, (("fire", 0.9),))
    print(f"Alarm sounding: {manager.alarm_sounding} "
          "(holding ~2.5s so the alarm pattern repeats)")
    time.sleep(2.5)
    for i in range(10, 40):
        feed(i, ())
    manager.wait_idle(timeout=3.0)
    print(f"Alarm sounding after all-clear: {manager.alarm_sounding}")
    if manager.last_error:
        print(f"Note: an alert backend reported: {manager.last_error}")
    ok = transitions == ["WARNING", "ALARM", "NORMAL"] and not manager.alarm_sounding
    print("Alert check " + ("PASSED" if ok else f"FAILED (transitions={transitions})"))
    manager.stop()
    if banner is not None:
        banner.close()
    return 0 if ok else 1


def run_storage_check(args: argparse.Namespace) -> int:
    """Phase 6 demo: state machine -> storage, simulated detections.

    Logs WARNING/ALARM/NORMAL transitions (with evidence JPEGs for
    WARNING/ALARM) to a throwaway demo DB under the system temp dir,
    so real evidence in data/events.db is never polluted, then queries
    the rows back and prints them for spot-checking.
    """
    import tempfile
    from pathlib import Path

    import numpy as np

    from contracts import Detection, DetectionResult
    from logic.state_machine import StateMachine
    from storage.events import EventStore

    demo_dir = Path(tempfile.mkdtemp(prefix="fire-storage-check-"))
    store = EventStore(db_path=demo_dir / "events.db",
                       evidence_dir=demo_dir / "evidence")
    print(f"Storage check: demo DB at {store.db_path}")
    print("Simulating: 10 fire frames, then 30 clear frames")

    machine = StateMachine()
    frame_img = np.zeros((480, 640, 3), dtype=np.uint8)
    frame_img[180:300, 260:380] = (0, 140, 255)  # orange "fire" blob
    det = Detection(signal_type="fire", confidence=0.9,
                    bbox=(260, 180, 120, 120))
    logged = []

    def feed(frame_id: int, dets) -> None:
        result = DetectionResult(frame_id=frame_id,
                                 timestamp=1_700_000_000.0 + frame_id * 0.1,
                                 detections=list(dets))
        event = machine.update_state(result)
        if event is not None:
            actions = {"WARNING": ["console", "warning_silent"],
                       "ALARM": ["console", "sound_start", "notification"],
                       "NORMAL": ["console", "sound_stop", "all_clear"]
                       }[event.new_state]
            row_id = store.log_event(event, frame=frame_img, actions=actions,
                                     detections=dets)
            logged.append((event.new_state, row_id))
            print(f"  logged #{row_id}: {event.previous_state} -> "
                  f"{event.new_state} ({event.signal_type} "
                  f"conf={event.confidence:.2f} streak={event.streak})")

    for i in range(10):
        feed(i, (det,))
    for i in range(10, 40):
        feed(i, ())

    rows = list(reversed(store.recent_events(limit=10)))
    print(f"Queried back {len(rows)} row(s) from SQLite:")
    for row in rows:
        print(f"  id={row['id']} {row['timestamp']} state={row['state']} "
              f"signal={row['signal_type']} conf={row['confidence']:.2f} "
              f"actions={row['action_taken']} "
              f"evidence={row['evidence_path']}")
    evidence_ok = all(
        (Path(r["evidence_path"]).exists() if r["state"] in ("WARNING", "ALARM")
         else r["evidence_path"] is None)
        for r in rows)
    ok = ([s for s, _ in logged] == ["WARNING", "ALARM", "NORMAL"]
          and len(rows) == 3 and evidence_ok
          and store.count_events("ALARM") == 1)
    if store.last_error:
        print(f"Note: storage reported: {store.last_error}")
    print("Storage check " + ("PASSED" if ok else "FAILED"))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.storage_check:
        return run_storage_check(args)
    if args.alert_check:
        return run_alert_check(args)
    if args.logic_check:
        return run_logic_check(args)
    if args.detect_check:
        return run_detect_check(args)
    if args.ingest_check:
        return run_ingest_check(args)
    print(f"Source selected: {args.source}")
    print(
        "Ingestion (Phase 2), detection (Phase 3), logic (Phase 4) "
        "alerting (Phase 5) and storage (Phase 6) are built; full "
        "wiring comes in Phase 7. Try:"
    )
    print(f"  python main.py --source {args.source} --ingest-check")
    print(f"  python main.py --source {args.source} --detect-check")
    print("  python main.py --logic-check")
    print("  python main.py --alert-check")
    print("  python main.py --storage-check")
    print("Verify your environment with: python check_env.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
