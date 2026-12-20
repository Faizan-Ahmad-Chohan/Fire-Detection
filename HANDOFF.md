# HANDOFF.md

This file tells the next session (or the next AI chat) exactly where things stand, so nobody has to re-explain the whole project from scratch. Update it at the end of every coding session — even a short one.

## Last updated
2026-12-20

## Completed
- Project scaffolding files written: `README.md`, `AGENTS.md`, `PLAN.md`, `PHASES.md`, `MEMORY.md`
- Architecture decided end-to-end (four-stage pipeline, confidence/consecutive-frame thresholds, state machine, SQLite schema) — see `PLAN.md`
- Build order broken into 8 phases — see `PHASES.md`
- **Phase 1: Project Foundation** (all four `PHASES.md` items checked, verified by running):
  - Repo structure: `ingestion/`, `detection/`, `logic/`, `alerting/`, `storage/` with interface stubs matching `ARCHITECTURE.md`, plus `contracts.py` (Frame/Detection/DetectionResult/StateEvent), `main.py` entry-point stub, `check_env.py` hello-world script, `tests/test_smoke.py`
  - `requirements.txt`, `.env.example`, `.gitignore`
  - Duplicate docs merged: Mermaid diagram into `README.md`, extra workflow rules into `AGENTS.md`, skills moved to `.skills/<name>/SKILL.md`
  - Verified: `check_env.py` ALL CHECKS PASSED (Python 3.12.3, OpenCV 5.1.0, Ultralytics 8.4.250, CPU torch 2.16.0); `pytest` 3 passed. Model weights NOT downloaded yet (Phase 3).

## Current status
Phase 1 complete, not yet committed/pushed (awaiting user approval).
No pipeline logic yet — module stubs raise `NotImplementedError` naming
their phase. The venv used for verification lives outside the repo.

## Known issues
- Ultralytics depends on `opencv-python` (non-headless), so both it and
  `opencv-python-headless` end up installed at the same version. Harmless
  so far; revisit if GUI conflicts appear in Phase 5.

## Files recently modified
- Created: `contracts.py`, `main.py`, `check_env.py`, `requirements.txt`,
  `.env.example`, `.gitignore`, `ingestion/`, `detection/`, `logic/`,
  `alerting/`, `storage/`, `tests/test_smoke.py`
- Modified: `README.md`, `AGENTS.md`, `PHASES.md`, `MEMORY.md`, `HANDOFF.md`
- Moved: `SKILL*.md` → `.skills/*/SKILL.md`; deleted merged duplicates
  `README (1).md`, `AGENTS (1).md`

## Next task
**Phase 2: Input & Ingestion** from `PHASES.md` (only when the user says start):
- Capture frames from a webcam via `cv2.VideoCapture`
- Capture frames from a test video file (MP4) using the same interface
- Downscale frames to 640×480
- Implement the ring buffer/queue between capture and the rest of the pipeline
- Verify the capture loop doesn't stall or drop frames excessively

## Important instructions for the next session
- Read `AGENTS.md` first for the project rules (local-only by default, don't silently change the detection thresholds, no blocking I/O in the capture loop, no hardcoded secrets).
- Check `PLAN.md` before implementing any stage — the architecture is already decided.
- Work through `PHASES.md` one phase at a time; don't start Phase 2 logic before Phase 1 is solid.
- Log any new decision, bug, or lesson in `MEMORY.md` as it comes up, not after the fact.
