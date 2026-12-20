# HANDOFF.md

This file tells the next session (or the next AI chat) exactly where things stand, so nobody has to re-explain the whole project from scratch. Update it at the end of every coding session — even a short one.

## Last updated
2026-12-20

## Completed
- Project scaffolding + architecture decided end-to-end (four-stage pipeline, thresholds, state machine, SQLite schema) — see `PLAN.md`
- **Phase 1: Project Foundation** — structure, contracts, requirements, env check; verified (`check_env.py` passed, pytest 3 passed); committed and pushed (head `29d7b91`).
- **Phase 2: Input & Ingestion** (complete, pushed as c216866 + webcam fix 6fd55cc):
  - `ingestion/capture.py`: `capture_frames(source)` for webcam index / IP camera URL / video file through one `cv2.VideoCapture` interface; downscale once to 640×480; monotonic `frame_id`, strictly increasing timestamps; clean `CaptureError` for missing file/camera; capture always released.
  - `ingestion/buffer.py`: bounded `FrameRingBuffer` (default 30, drop-oldest, dropped counter, thread-safe).
  - `ThreadedCapture`: producer thread → ring buffer; producer errors surface to consumer; live sources fail cleanly after 30 read failures; files end at EOF.
  - `main.py --ingest-check --max-frames N`: reports count/FPS/shape/drops.
  - Verified: pytest **10 passed** (7 new ingestion tests, synthetic 1280×720 MP4); ingest-check 90-frame file: 90 received, shape (480, 640, 3), 0 dropped, ~150 FPS (VM).
  - **Webcam verified on the user's laptop** 2026-12-20: 90 frames at 640x480, ingest check PASSED, after switching Windows webcam capture to the DirectShow backend (MSMF failed with OnReadSample errors). Note: ~1 FPS observed; investigate MJPG format in Phase 3 benchmarking.

- **Phase 3: AI & Computer Vision Engine** (complete, pushed 10c798e):
  - `detection/engine.py`: `DetectionEngine` + `run_inference(frame)`;
    configurable weights/imgsz/ROI/conf-floor; fire/flame/wildfire->fire,
    smoke->smoke mapping ("fire hydrant" excluded); debug raw detections;
    clear missing-weights error with download instructions.
  - `main.py --detect-check [--weights --imgsz --roi]`: ingestion ->
    detection, per-frame counts, inference ms/frame + FPS.
  - `models/README.md` (weights download; *.pt gitignored, never commit).
  - Verified: pytest **18 passed** (8 new detection tests incl. mock
    fire/smoke separation, ROI mapping, missing-weights error, real base
    model shape); synthetic-video detect-check 30 frames PASSED, 19 raw
    COCO detections, fire=0 smoke=0 (expected, base weights);
    benchmark VM CPU 254 ms/frame (3.9 FPS) @640, 102 ms (9.8 FPS) @320.
  - NOT verified: real fire/smoke detection (needs fine-tuned weights —
    train-own step planned). Laptop verified 2026-12-20: person detected
    0.90-0.94 conf, inference 129 ms/frame (7.7 FPS) @640, PASSED.
- **Phase 4: Temporal Filtering & Decision Logic** (complete, pushed e8cd2f7; laptop `--logic-check` PASSED):
  - `logic/state_machine.py`: `StateMachine` + module `update_state()`;
    parallel fire/smoke streaks -> one overall NORMAL/WARNING/ALARM;
    >0.55 strictly, >=10 consecutive, reset-on-break, 30-clear-frame
    cool-down, frame-gap streak reset; env-configurable, locked defaults.
  - `contracts.StateEvent` extended: `previous_state`, `streak`.
  - `main.py --logic-check`: 6 simulated scenarios, prints transitions.
  - Verified: pytest **33 passed** (15 new logic tests);
    `--logic-check` PASSED. Real flicker footage awaits fire/smoke model.
- **Phase 5: Alerting & Local Response** (complete, pushed c88d1e1;
  laptop `--alert-check` PASSED):
  - `alerting/alerts.py`: `AlertManager` + module `handle_state_event()`
    returning dispatched action names; console always; WARNING silent
    by default; ALARM repeating winsound pattern (terminal-bell
    fallback) on daemon thread, de-duplicated, stops on NORMAL/
    downgrade; best-effort desktop toast (notify-send/osascript/
    PowerShell WinRT) with 30s cooldown; backend failures swallowed.
  - `alerting/overlay.py`: Tkinter banner (red/amber/green) + live-feed
    image slot, own thread, queue updates, clean headless failure.
  - `main.py --alert-check [--gui]`: simulated WARNING -> ALARM ->
    NORMAL through real alerting.
  - Verified: pytest **47 passed** (14 new alerting tests, mocked
    backends, incl. non-blocking proof); `--alert-check` PASSED in VM
    (terminal bell — not audible); `--gui` reported no display cleanly.
  - Remote channels (Telegram/WhatsApp/email) deliberately not
    implemented (credentials + opt-in needed; env scaffolded).
- **Phase 6: Persistence & Logging** (complete, pushed b422b7a;
  laptop `--storage-check` PASSED):
  - `storage/events.py`: `EventStore` (append-only SQLite, PLAN schema
    + previous_state/streak, default `data/events.db` via
    `FIRE_DB_PATH`), evidence JPEGs on WARNING/ALARM (unique names,
    bbox annotation, `evidence/` via `FIRE_EVIDENCE_DIR`), query
    helpers `recent_events`/`events_by_state`/`count_events`,
    `AsyncEventLogger` queue thread; failures never raise.
  - `main.py --storage-check`: simulated transitions -> demo temp DB
    -> rows queried back and printed.
  - Verified: pytest **55 passed** (8 new storage tests);
    `--storage-check` PASSED. Retention/cleanup deliberately not
    implemented (append-only rule).
- **Phase 7: Integration & End-to-End Run** (built/verified, NOT yet
  committed/pushed — awaiting user approval):
  - `pipeline.py`: FireDetectionPipeline wires ThreadedCapture ->
    DetectionEngine -> StateMachine -> AlertManager ->
    AsyncEventLogger; live sources process latest frame (skipped
    counted), file sources process every frame with capture
    backpressure; processed frames renumbered for logic (frame-skip
    gap-reset bug fix); clean shutdown Ctrl+C/EOF/max-frames/stop.
  - Default `python main.py --source webcam` = full pipeline + Tkinter
    UI (annotated live feed, state banner, FPS/frames/skipped, recent
    events, Stop/close-to-quit); `--no-gui` console mode; GUI failure
    falls back to console; honest base-COCO-weights banner.
  - `ingestion/buffer.py`: `get_latest()` + `put_blocking()`;
    `ThreadedCapture.next_frame(latest=...)`, file backpressure.
  - Verified: pytest **61 passed** (6 new pipeline tests incl.
    fake-fire end-to-end WARNING/ALARM/NORMAL + logged evidence);
    bounded console run synthetic video 30 frames, 8.1 FPS, NORMAL;
    GUI headless fallback observed. NOT verified: Tkinter window
    visually / real webcam end-to-end / real fire-smoke (laptop +
    Phase 8 + fine-tuned weights).
## Current status
Phases 1-7 built and verified. Phase 3 detection engine runs local
YOLOv8-nano base weights (models/yolov8n.pt, gitignored, NOT committed);
base COCO weights have no fire/smoke classes, so fire/smoke output is
empty until a fine-tuned model is supplied via --weights /
FIRE_MODEL_WEIGHTS. Read `KICKOFF_PROMPT.md` before any phase;
start the next phase only when the user says start; ask before
commit/push each phase.

## Known issues
- Ultralytics depends on `opencv-python` (non-headless), so both it and
  `opencv-python-headless` end up installed at the same version. Harmless
  so far; revisit if GUI conflicts appear in Phase 5.
- Webcam delivers ~1 FPS via DirectShow default format on the user's laptop; try MJPG FOURCC / explicit resolution in Phase 3.

## Files recently modified
- Created: `pipeline.py`, `tests/test_pipeline.py`
- Modified: `main.py`, `ingestion/buffer.py`, `ingestion/capture.py`,
  `alerting/overlay.py`, `tests/test_smoke.py`, `README.md`,
  `PHASES.md`, `MEMORY.md`, `HANDOFF.md`, `ARCHITECTURE.md`

## Next task
**Phase 8: Testing & Demo Prep** from `PHASES.md` (only when the user
says start; read `KICKOFF_PROMPT.md` first), plus the parallel
fire/smoke model decision (train own on a dataset vs pretrained
weights — engine/pipeline already accept any weights via --weights /
FIRE_MODEL_WEIGHTS). Laptop Phase 7 verification pending push + pull:
`python main.py --source webcam` (UI window) and
`python main.py --source webcam --no-gui --max-frames 90`.

## Important instructions for the next session
- Read `KICKOFF_PROMPT.md` first, then `AGENTS.md` and this file.
- Check `PLAN.md`/`ARCHITECTURE.md` before implementing any stage.
- Work one phase at a time; log decisions in `MEMORY.md` as they come up.
- Test every touched module on its own; never claim a check passed
  unless it was actually run (`.skills/verify-before-done`).
