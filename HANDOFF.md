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

- **Phase 3: AI & Computer Vision Engine** (built/verified, NOT yet
  committed/pushed — awaiting user approval):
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
- **Phase 4: Temporal Filtering & Decision Logic** (built/verified, NOT
  yet committed/pushed — awaiting user approval):
  - `logic/state_machine.py`: `StateMachine` + module `update_state()`;
    parallel fire/smoke streaks -> one overall NORMAL/WARNING/ALARM;
    >0.55 strictly, >=10 consecutive, reset-on-break, 30-clear-frame
    cool-down, frame-gap streak reset; env-configurable, locked defaults.
  - `contracts.StateEvent` extended: `previous_state`, `streak`.
  - `main.py --logic-check`: 6 simulated scenarios, prints transitions.
  - Verified: pytest **33 passed** (15 new logic tests);
    `--logic-check` PASSED. Real flicker footage awaits fire/smoke model.
## Current status
Phases 1-4 built and verified. Phase 3 detection engine runs local
YOLOv8-nano base weights (models/yolov8n.pt, gitignored, NOT committed);
base COCO weights have no fire/smoke classes, so fire/smoke output is
empty until a fine-tuned model is supplied via --weights /
FIRE_MODEL_WEIGHTS. Alerting/storage are still stubs. Read `KICKOFF_PROMPT.md` before any phase;
start the next phase only when the user says start; ask before
commit/push each phase.

## Known issues
- Ultralytics depends on `opencv-python` (non-headless), so both it and
  `opencv-python-headless` end up installed at the same version. Harmless
  so far; revisit if GUI conflicts appear in Phase 5.
- Webcam delivers ~1 FPS via DirectShow default format on the user's laptop; try MJPG FOURCC / explicit resolution in Phase 3.

## Files recently modified
- Created: `tests/test_logic.py`
- Modified: `logic/state_machine.py`, `contracts.py`, `main.py`,
  `.env.example`, `PHASES.md`, `MEMORY.md`, `HANDOFF.md`,
  `ARCHITECTURE.md`

## Next task
**Phase 5: Alerting & Local Response** from `PHASES.md` (only when the
user says start; read `KICKOFF_PROMPT.md` first):
- Audio alarm on ALARM, GUI overlay, desktop notification
- Decide notification channels for demo (open question in PLAN.md)
- Alerting must run off the capture thread
- Parallel decision needed: source of a real fire/smoke model
  (train own on a dataset vs pretrained weights) — engine already
  accepts any weights via --weights / FIRE_MODEL_WEIGHTS

## Important instructions for the next session
- Read `KICKOFF_PROMPT.md` first, then `AGENTS.md` and this file.
- Check `PLAN.md`/`ARCHITECTURE.md` before implementing any stage.
- Work one phase at a time; log decisions in `MEMORY.md` as they come up.
- Test every touched module on its own; never claim a check passed
  unless it was actually run (`.skills/verify-before-done`).
