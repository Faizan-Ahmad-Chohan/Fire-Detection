# HANDOFF.md

This file tells the next session (or the next AI chat) exactly where things stand, so nobody has to re-explain the whole project from scratch. Update it at the end of every coding session — even a short one.

## Last updated
2026-12-20

## Completed
- Project scaffolding files written: `README.md`, `AGENTS.md`, `PLAN.md`, `PHASES.md`, `MEMORY.md`
- Architecture decided end-to-end (four-stage pipeline, confidence/consecutive-frame thresholds, state machine, SQLite schema) — see `PLAN.md`
- Build order broken into 8 phases — see `PHASES.md`

## Current status
No application code has been written yet. This is the planning stage only — Phase 1 ("Project Foundation") in `PHASES.md` has not been started.

## Known issues
None yet — nothing has been built to have issues.

## Files recently modified
- `README.md`
- `AGENTS.md`
- `PLAN.md`
- `PHASES.md`
- `MEMORY.md`
- `HANDOFF.md` (this file)

## Next task
Start **Phase 1: Project Foundation** from `PHASES.md`:
- Initialize the repo folder structure (`ingestion/`, `detection/`, `logic/`, `alerting/`, `storage/`)
- Set up the virtual environment and `requirements.txt`
- Add `.env.example` and `.gitignore`
- Confirm Python, OpenCV, and the YOLO/Ultralytics install all work with a minimal test script

## Important instructions for the next session
- Read `AGENTS.md` first for the project rules (local-only by default, don't silently change the detection thresholds, no blocking I/O in the capture loop, no hardcoded secrets).
- Check `PLAN.md` before implementing any stage — the architecture is already decided.
- Work through `PHASES.md` one phase at a time; don't start Phase 2 logic before Phase 1 is solid.
- Log any new decision, bug, or lesson in `MEMORY.md` as it comes up, not after the fact.
