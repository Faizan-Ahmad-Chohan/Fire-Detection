"""Entry point for the Fire & Smoke Detection System.

Default (Phase 7): run the full pipeline — ingestion -> detection ->
logic -> alerting -> storage — with a Tkinter UI window (live feed,
state banner, FPS, recent events; Stop button / close to quit).
`--no-gui` runs the same pipeline in console mode. Bounded runs:
`--max-frames N`. Ctrl+C stops cleanly.

Per-phase checks remain available: `--ingest-check` (Phase 2),
`--detect-check` (Phase 3), `--logic-check` (Phase 4),
`--alert-check` (Phase 5), `--storage-check` (Phase 6).
"""

from __future__ import annotations

import argparse
import sys
import time


def _local_hms(iso_ts: str) -> str:
    """DB timestamps are ISO-8601 UTC; show local HH:MM:SS in the UI."""
    from datetime import datetime

    try:
        return datetime.fromisoformat(iso_ts).astimezone().strftime("%H:%M:%S")
    except (TypeError, ValueError):
        return str(iso_ts)[:19]


def _redact(source):
    from ingestion.capture import redact_source

    return redact_source(source)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Laptop-based AI fire & smoke detection (local only)."
    )
    parser.add_argument(
        "--source",
        default=None,
        help="'webcam', a camera index, an IP camera URL, or a path to "
        "a video file (default: Admin-saved setting, else webcam)",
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
        default=None,
        help="Stop after this many processed frames (pipeline default: "
        "unlimited; ingest/detect checks default to 300)",
    )
    parser.add_argument(
        "--no-gui",
        action="store_true",
        help="Run the full pipeline in console mode (no Tkinter window)",
    )
    parser.add_argument(
        "--db",
        default=None,
        help="SQLite events DB path (default: data/events.db or FIRE_DB_PATH)",
    )
    parser.add_argument(
        "--evidence-dir",
        default=None,
        help="Evidence JPEG directory (default: evidence/ or FIRE_EVIDENCE_DIR)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Print raw model detections per frame (incl. non-fire/smoke)",
    )
    parser.add_argument(
        "--stats-interval",
        type=float,
        default=5.0,
        help="Console mode: seconds between stats lines (default: 5)",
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
        default=None,
        help="Model input size for detection (default: Admin-saved setting, else 640)",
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
        help="Open the Tkinter UI window (default for the full pipeline; "
        "with --alert-check: also open the ALERT banner)",
    )
    parser.add_argument(
        "--buffer-size",
        type=int,
        default=30,
        help="Ring buffer size for the ingest check (default: 30)",
    )
    admin = parser.add_argument_group("admin (password protected)")
    admin.add_argument("--set-admin-password", action="store_true",
                       help="Create or change the admin password")
    admin.add_argument("--approve-model", action="store_true",
                       help="Record the current model's fingerprint (tamper detection)")
    admin.add_argument("--approve-dataset", metavar="PATH",
                       help="Record fingerprints of every file in a dataset folder")
    admin.add_argument("--verify-integrity", action="store_true",
                       help="Check model + dataset against the approved fingerprints")
    return parser.parse_args(argv)


def run_ingest_check(args: argparse.Namespace) -> int:
    from ingestion.capture import CaptureError, ThreadedCapture

    if args.max_frames is None:
        args.max_frames = 300
    print(f"Ingest check: source={_redact(args.source)!r} max_frames={args.max_frames}")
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

    if args.max_frames is None:
        args.max_frames = 300
    try:
        engine = DetectionEngine(
            weights_path=args.weights, imgsz=args.imgsz, roi=parse_roi(args.roi)
        )
        classes = engine.model_classes()
    except (DetectionError, ValueError) as exc:
        print(f"Detect check FAILED: {exc}")
        return 1
    print(f"Detect check: source={_redact(args.source)!r} max_frames={args.max_frames}")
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


def run_pipeline(args: argparse.Namespace) -> int:
    """Phase 7: full pipeline with UI (default) or console (--no-gui)."""
    from alerting.alerts import AlertConfig, AlertManager, format_alert
    from detection.engine import DetectionEngine, DetectionError
    from ingestion.capture import CaptureError
    from logic.state_machine import StateMachine
    from pipeline import FireDetectionPipeline
    from storage.events import AsyncEventLogger, EventStore

    if args.max_frames is not None and args.max_frames <= 0:
        print("--max-frames must be positive")
        return 2
    try:
        engine = DetectionEngine(
            weights_path=args.weights, imgsz=args.imgsz, roi=parse_roi(args.roi))
        classes = engine.model_classes()  # loads model; clear error if missing
    except (DetectionError, ValueError) as exc:
        print(f"Pipeline FAILED to start: {exc}")
        return 1

    print("Fire & Smoke Detection — full pipeline (Phase 7)")
    print(f"Source: {_redact(args.source)!r}  Weights: {engine.weights_path}  "
          f"classes: {len(classes)}  imgsz={args.imgsz}")
    if not engine.has_fire_smoke_classes():
        print("NOTE: this model has no fire/smoke classes (stock COCO base "
              "weights). The pipeline runs end-to-end and raw detections "
              "(person, chair, ...) are drawn/shown, but fire/smoke state "
              "will stay NORMAL until a fine-tuned fire/smoke model is "
              "supplied via --weights / FIRE_MODEL_WEIGHTS.")
    store = EventStore(db_path=args.db, evidence_dir=args.evidence_dir)
    print(f"Events DB: {store.db_path}  Evidence: {store.evidence_dir}/")
    print("Rules: confidence > 0.55, >=10 consecutive processed frames "
          "-> ALARM, 30 clear frames -> NORMAL")

    from security.auth import AdminAuth
    from security.integrity import IntegrityStore
    from security.settings import SettingsStore

    auth = AdminAuth()
    integrity = IntegrityStore()
    model_status = integrity.check_model(engine.weights_path)
    integrity_lines = [
        f"Admin password: {'set' if auth.is_configured() else 'NOT set'}",
        f"Model: {engine.weights_path} -> {model_status.upper()}",
        "Dataset: " + ("approved" if integrity.load().get("dataset") else "not approved"),
    ]
    notice = ""
    if model_status == "changed":
        notice = ("WARNING: model file changed since Admin approval -- "
                  "possible tampering! Run --verify-integrity")
    elif model_status == "not_approved" and auth.is_configured():
        notice = "Model not approved by Admin (run --approve-model)"
    for line in integrity_lines:
        print(f"Security: {line}")
    if notice:
        print(f"!!! {notice}")
    if not auth.is_configured():
        print("Security: no admin password -- Stop/Admin are unprotected. "
              "Set one with: py main.py --set-admin-password")

    overlay = None
    pipeline_holder = {}

    def _on_close():
        pipeline = pipeline_holder.get("pipeline")
        if pipeline is not None:
            pipeline.stop()

    if not args.no_gui:
        from alerting.admin_panel import AdminBackend
        from alerting.overlay import BannerOverlay

        settings_store = SettingsStore()
        backend = AdminBackend(
            records=lambda limit: store.recent_events(limit=limit),
            get_settings=settings_store.load,
            save_settings=settings_store.save,
            integrity_lines=lambda: list(integrity_lines),
        )
        overlay = BannerOverlay(on_close=_on_close, auth=auth, admin_backend=backend)
        if notice:
            overlay.set_notice(notice)
        if overlay.start():
            print("UI window opened — Stop button or close the window to quit.")
            recent = store.recent_events(limit=10)
            overlay.set_events([
                f"{_local_hms(r['timestamp'])}  {r['state']:<7} "
                f"{r['signal_type']:<5} {r['confidence']:.2f}"
                for r in reversed(recent)])
            overlay.update("NORMAL", "Monitoring...")
        else:
            print("UI window could not open (no display/Tkinter) — "
                  "falling back to console mode. Ctrl+C to stop.")
            overlay = None
    else:
        print("Console mode (--no-gui). Ctrl+C to stop.")

    config = AlertConfig.from_env()
    manager = AlertManager(config=config, banner=overlay)
    logger = AsyncEventLogger(store)

    def on_frame(image, stats, state, raw):
        if overlay is None:
            return
        overlay.set_frame(image)
        overlay.set_stats(
            f"State: {state}   FPS: {stats.fps:.1f}   "
            f"Frames: {stats.processed}   Skipped: {stats.skipped}   "
            f"Fire: {stats.fire_detections}  Smoke: {stats.smoke_detections}  "
            f"Raw: {stats.raw_detections}")

    def on_event(event, actions):
        if overlay is not None:
            overlay.add_event(
                f"{time.strftime('%H:%M:%S')}  {event.new_state:<7} "
                f"{event.signal_type:<5} {event.confidence:.2f}")

    pipeline = FireDetectionPipeline(
        source=args.source,
        detector=engine,
        state_machine=StateMachine.from_env(),
        alert_manager=manager,
        event_logger=logger,
        max_frames=args.max_frames,
        buffer_size=args.buffer_size,
        on_frame=on_frame if overlay is not None else None,
        on_event=on_event,
        stats_interval=args.stats_interval,
        debug_raw=args.debug,
    )
    pipeline_holder["pipeline"] = pipeline
    try:
        stats = pipeline.run()
    except CaptureError as exc:
        print(f"Pipeline FAILED: {exc}")
        if overlay is not None:
            overlay.close()
        return 1
    print(stats.summary())
    if store.last_error:
        print(f"Note: storage reported: {store.last_error}")
    if overlay is not None:
        overlay.close()
    if stats.processed == 0:
        print("Pipeline FAILED: no frames processed")
        return 1
    print("Pipeline run complete.")
    return 0


def _ask_console_password(prompt: str = "Admin password: ") -> str | None:
    import getpass

    try:
        return getpass.getpass(prompt)
    except (EOFError, KeyboardInterrupt):
        return None


def run_admin_command(args: argparse.Namespace, ask=_ask_console_password) -> int:
    """--set-admin-password / --approve-model / --approve-dataset / --verify-integrity."""
    from pathlib import Path

    from detection.engine import resolve_weights_path
    from security.auth import AdminAuth, AuthError
    from security.integrity import IntegrityStore

    auth, integrity = AdminAuth(), IntegrityStore()
    try:
        if args.set_admin_password:
            current = None
            if auth.is_configured():
                current = ask("Current admin password: ")
            new = ask("New admin password: ")
            if new is None or new != ask("Repeat new password: "):
                print("Passwords do not match -- nothing changed.")
                return 2
            had_manifest = bool(integrity.load())
            old_key = auth.signing_key(current) if (current is not None and had_manifest) else None
            if old_key is not None and not integrity.signature_ok(old_key):
                print("WARNING: integrity file was already tampered with; re-approve model/dataset.")
            auth.set_password(new, current_password=current)
            if had_manifest:
                integrity.resign(auth.signing_key(new))
            print(f"Admin password saved (hashed) in {auth.path}")
            return 0

        key = auth.signing_key(ask() or "")
        if args.approve_model:
            weights = Path(resolve_weights_path(args.weights))
            if not weights.is_file():
                print(f"Model not found: {weights}")
                return 2
            digest = integrity.approve_model(weights, key)
            print(f"Model approved: {weights}\n  SHA256 {digest}")
            return 0
        if args.approve_dataset:
            root = Path(args.approve_dataset)
            if not root.is_dir():
                print(f"Dataset folder not found: {root}")
                return 2
            print(f"Fingerprinting every file in {root} (may take a minute)...")
            n = integrity.approve_dataset(
                root, key, progress=lambda i, t: print(f"  {i}/{t}", flush=True))
            print(f"Dataset approved: {n} files")
            return 0
        # --verify-integrity
        ok = True
        if not integrity.load():
            print("Nothing approved yet. Use --approve-model / --approve-dataset.")
            return 1
        if integrity.signature_ok(key):
            print("Integrity file signature: OK")
        else:
            ok = False
            print("Integrity file signature: INVALID -- data/integrity.json was edited!")
        weights = Path(resolve_weights_path(args.weights))
        status = integrity.check_model(weights)
        ok &= status == "ok"
        print(f"Model {weights}: {status.upper()}")
        print("Checking dataset (may take a minute)...")
        report = integrity.check_dataset(
            progress=lambda i, t: print(f"  {i}/{t}", flush=True))
        if report is None:
            print("Dataset: not approved yet")
        else:
            ok &= report.ok
            print("Dataset: " + ("OK (no changes)" if report.ok else
                  f"CHANGED -- {len(report.modified)} modified, "
                  f"{len(report.added)} added, {len(report.removed)} removed"))
            for label, items in (("modified", report.modified), ("added", report.added),
                                 ("removed", report.removed)):
                for name in items[:20]:
                    print(f"    {label}: {name}")
                if len(items) > 20:
                    print(f"    ... {len(items) - 20} more {label}")
        print("Integrity check " + ("PASSED" if ok else "FAILED"))
        return 0 if ok else 1
    except AuthError as exc:
        print(f"Admin: {exc}")
        return 2


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if (args.set_admin_password or args.approve_model or args.approve_dataset
            or args.verify_integrity):
        return run_admin_command(args)

    from security.settings import SettingsStore, apply_saved

    overrides = apply_saved(args, SettingsStore().load())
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
    if overrides:
        from security.auth import AdminAuth, authorize

        auth = AdminAuth()
        if auth.is_configured():
            print("These settings differ from the Admin-saved ones: "
                  + ", ".join(overrides))
            allowed, message = authorize(
                auth, lambda: _ask_console_password("Admin password to override: "))
            if not allowed:
                print(f"Not started: {message}. Run without those options to "
                      "use the saved settings, or change them in the Admin panel.")
                return 2
    return run_pipeline(args)


if __name__ == "__main__":
    sys.exit(main())
