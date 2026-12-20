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
    train-own step planned); laptop inference speed/webcam detect-check
    (user to run after pull + weights download).
## Current status
Phases 1-3 built and verified. Phase 3 detection engine runs local
YOLOv8-nano base weights (models/yolov8n.pt, gitignored, NOT committed);
base COCO weights have no fire/smoke classes, so fire/smoke output is
empty until a fine-tuned model is supplied via --weights /
FIRE_MODEL_WEIGHTS. Logic/alerting/storage are still stubs. Read `KICKOFF_PROMPT.md` before any phase;
start the next phase only when the user says start; ask before
commit/push each phase.

## Known issues
- Ultralytics depends on `opencv-python` (non-headless), so both it and
  `opencv-python-headless` end up installed at the same version. Harmless
  so far; revisit if GUI conflicts appear in Phase 5.
- Webcam delivers ~1 FPS via DirectShow default format on the user's laptop; try MJPG FOURCC / explicit resolution in Phase 3.

## Files recently modified
- Created: `tests/test_detection.py`, `models/README.md`
  (`models/yolov8n.pt` downloaded locally, gitignored)
- Modified: `detection/engine.py`, `main.py`, `PHASES.md`, `MEMORY.md`,
  `HANDOFF.md`

## Next task
**Phase 4: Temporal Filtering & Decision Logic** from `PHASES.md` (only
when the user says start; read `KICKOFF_PROMPT.md` first):
- Confidence threshold >0.55, >=10 consecutive frames, reset-on-break
- NORMAL -> WARNING -> ALARM state machine in logic/state_machine.py
- Decide ALARM -> NORMAL cool-down; false-positive flicker test
- Parallel decision needed: source of a real fire/smoke model
  (train own on a dataset vs pretrained weights) — engine already
  accepts any weights via --weights / FIRE_MODEL_WEIGHTS

## Important instructions for the next session
- Read `KICKOFF_PROMPT.md` first, then `AGENTS.md` and this file.
- Check `PLAN.md`/`ARCHITECTURE.md` before implementing any stage.
- Work one phase at a time; log decisions in `MEMORY.md` as they come up.
- Test every touched module on its own; never claim a check passed
  unless it was actually run (`.skills/verify-before-done`).
