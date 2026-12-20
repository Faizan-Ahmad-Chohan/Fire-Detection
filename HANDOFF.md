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

## Current status
Phase 2 built and fully verified, including real-webcam capture on the user's laptop. Detection/logic/
alerting/storage are still stubs for their phases. Model weights NOT
downloaded yet (Phase 3). Read `KICKOFF_PROMPT.md` before any phase;
start the next phase only when the user says start; ask before
commit/push each phase.

## Known issues
- Ultralytics depends on `opencv-python` (non-headless), so both it and
  `opencv-python-headless` end up installed at the same version. Harmless
  so far; revisit if GUI conflicts appear in Phase 5.
- Webcam delivers ~1 FPS via DirectShow default format on the user's laptop; try MJPG FOURCC / explicit resolution in Phase 3.

## Files recently modified
- Created: `ingestion/buffer.py`, `tests/test_ingestion.py`
- Modified: `ingestion/capture.py`, `ingestion/__init__.py`, `main.py`,
  `PHASES.md`, `MEMORY.md`, `HANDOFF.md`

## Next task
**Phase 3: AI & Computer Vision Engine** from `PHASES.md` (only when the
user says start; read `KICKOFF_PROMPT.md` first):
- Load a YOLOv8-nano or YOLOv11-nano model locally (weights download —
  ask user first)
- Pre-processing (resize/normalize) and optional ROI cropping
- Inference on a single test frame; separate fire/smoke outputs
- Benchmark CPU inference speed

## Important instructions for the next session
- Read `KICKOFF_PROMPT.md` first, then `AGENTS.md` and this file.
- Check `PLAN.md`/`ARCHITECTURE.md` before implementing any stage.
- Work one phase at a time; log decisions in `MEMORY.md` as they come up.
- Test every touched module on its own; never claim a check passed
  unless it was actually run (`.skills/verify-before-done`).
