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
- **Phase 7: Integration & End-to-End Run** (complete, pushed 4b15f5f;
  laptop UI verified working by user 2026-12-20):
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
- **Phase 8: Testing & Demo Prep** (partial, NOT committed/pushed —
  awaiting user approval; completion BLOCKED on trained model):
  - `evaluate.py`: labelled-manifest harness through the real pipeline
    (silenced alerting, temp storage); time-to-WARNING/ALARM, false
    alarms, missed, event-level precision/recall/F1; scripted fake
    detector + synthetic scenario generator (6 scenarios).
  - `TESTING.md`: trap checklist, real-fire checklist (safety-first),
    results table, demo script, regression commands.
  - Verified: pytest **75 passed** (7 evaluate + 7 fresh-eyes regression tests); synthetic
    scripted TP=2 FP=0 FN=0 TN=4, ALARM onset+9 frames; base COCO
    model TP=0 FP=0 FN=2 TN=4 (honest miss, no fire/smoke classes);
    all --*-check modes PASSED.
  - Fresh-eyes review done (separate agent): clear bugs fixed
    (GUI ALARM-drop, classify_signal allowlist, bbox clamp, credential
    redaction, async-logger loss, buffer wait, per-frame exception
    guard); remaining risks listed in MEMORY.md Phase 8.
  - NOT done: real candle/smoke + extended nothing-happening runs —
    need fine-tuned weights + user footage (TESTING.md §2-§3).
    WARNING flapping under alternate-frame flicker logged in MEMORY.
## Current status
Phases 1-7 built and verified; Phase 8 harness/docs done, real-fire
validation blocked on a trained fire/smoke model. Phase 3 detection engine runs local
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
- 8 D-Fire test labels slightly out of bounds; Ultralytics skips them.
- WARNING flapping (WARNING->NORMAL after one missed frame) seen in the
  real webcam run; each WARNING saves a JPEG. Fix proposed (WARNING
  cool-down, no threshold change) -- awaiting user decision.
- Runtime engine does not set YOLO_OFFLINE (only train.py does).

## Admin login + UI redesign (2026-12-21, NOT committed)
- `security/` (auth, integrity, settings), `alerting/admin_panel.py`,
  admin CLI flags in `main.py`, protected Stop/close/Admin in
  `alerting/overlay.py`, dark two-column UI. `tests/test_security.py`
  (17). Full suite 105 passed. See MEMORY.md for design + limits.
- User still has to run `py main.py --set-admin-password`, then
  `--approve-model --weights models/fire_smoke.pt` and (optional)
  `--approve-dataset "D:\Fir Project\datasets\D-Fire\data"`; and save the
  model in Admin panel -> Settings so `--weights` isn't needed.

## Model training (2026-12-20)
- Project now worked on at `D:\Fir Project\Fire-Detection` (copy of the
  OneDrive repo, pulled to 15de8bb; OneDrive copy left untouched at 4b15f5f).
- Decided: train own YOLOv8n on D-Fire (CC0), classes 0=smoke 1=fire.
  Dataset extracted at `D:\Fir Project\datasets\D-Fire\data` (zip deleted).
- `train.py` (+ `tests/test_train.py`, 11 passed) and `colab_train.ipynb`
  created; `runs/` gitignored; `models/yolov8n.pt` downloaded.
- Laptop smoke run PASSED end-to-end (1 epoch, 1% data, test mAP50
  0.004 -- pipeline check only); throwaway `models/smoke_test_model.pt`.
- Full training DONE on Colab T4: test mAP50 0.759 (smoke 0.826, fire
  0.692); `models/fire_smoke.pt` on laptop (gitignored). First real
  webcam run: fire + smoke both reached ALARM.
- Not committed yet.

## Files recently modified
- Created: `train.py`, `tests/test_train.py`, `colab_train.ipynb`,
  `security/*`, `alerting/admin_panel.py`, `tests/test_security.py`
- Modified: `main.py`, `alerting/overlay.py`, `tests/test_alerting.py`,
  `.gitignore`, `README.md`, `MEMORY.md`, `HANDOFF.md`

## Next task
User submits in the morning. Remaining (ask first): commit/push, WARNING
flapping fix, false-alarm trap tests + `evaluate.py` numbers into
TESTING.md, YOLO_OFFLINE in the runtime engine, fresh-eyes review.

## Important instructions for the next session
- Read `KICKOFF_PROMPT.md` first, then `AGENTS.md` and this file.
- Check `PLAN.md`/`ARCHITECTURE.md` before implementing any stage.
- Work one phase at a time; log decisions in `MEMORY.md` as they come up.
- Test every touched module on its own; never claim a check passed
  unless it was actually run (`.skills/verify-before-done`).
