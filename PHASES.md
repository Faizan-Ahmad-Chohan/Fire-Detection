# PHASES.md

Work through these in order. Each phase should be working and checked off before moving to the next — don't jump ahead to Stage 2 logic while Stage 1 is still unreliable. Check the architecture details for each phase against `PLAN.md`.

## Phase 1: Project Foundation
- [x] Initialize repo structure (`ingestion/`, `detection/`, `logic/`, `alerting/`, `storage/`)
- [x] Set up virtual environment and `requirements.txt`
- [x] Add `.env.example` and `.gitignore` (exclude real `.env`, saved evidence frames, local SQLite file)
- [x] Confirm Python 3.10+, OpenCV, and a YOLO/Ultralytics install all work with a "hello world" script

## Phase 2: Input & Ingestion
- [x] Capture frames from a webcam via `cv2.VideoCapture` — verified on the user's laptop 2026-12-20: 90 frames, 640x480, ingest check PASSED (DirectShow backend; see MEMORY.md)
- [x] Capture frames from a test video file (MP4) using the same interface
- [x] Downscale frames to 640×480
- [x] Implement the ring buffer/queue between capture and the rest of the pipeline
- [x] Verify the capture loop doesn't stall or drop frames excessively (synthetic 90-frame file: 90 received, 0 dropped, ~150 FPS in VM; bounded drop-oldest verified by test)

## Phase 3: AI & Computer Vision Engine
- [x] Load a YOLOv8-nano or YOLOv11-nano model locally — base `yolov8n.pt` (6.3 MB) in `models/` (gitignored); weights path configurable (`--weights` / `FIRE_MODEL_WEIGHTS`) for a future fire/smoke fine-tuned model. NOTE: base COCO weights have no fire/smoke classes.
- [x] Implement pre-processing (resize/normalize) and optional ROI cropping — model input size configurable (default 640, Ultralytics resize/normalize); optional ROI with bboxes mapped back to full-frame coordinates (unit-tested)
- [x] Run inference on a single test frame and confirm sane bounding boxes/confidence scores — synthetic video detect-check: 30 frames, 19 raw COCO detections with in-frame bboxes/confidences; fire/smoke correctly empty with base weights
- [x] Separate fire detection output from smoke detection output — class-name mapping (fire/flame/wildfire -> fire, smoke -> smoke; COCO "fire hydrant" excluded), verified with mock-model tests; real fire/smoke output awaits fine-tuned weights
- [x] Benchmark CPU inference speed against the target FPS from Phase 2 — VM CPU: 254 ms/frame (3.9 FPS) at imgsz 640, 102 ms/frame (9.8 FPS) at imgsz 320; laptop webcam capture is ~1 FPS (capture-side, see MEMORY.md), so inference is not the current bottleneck there

## Phase 4: Temporal Filtering & Decision Logic
- [x] Implement the confidence threshold check (> 0.55) — strictly greater; exactly 0.55 does not qualify (unit-tested)
- [x] Implement the consecutive-frame counter (≥10 frames) with reset-on-break — per-signal (fire/smoke) streaks; frame-id/timestamp gaps also reset partial streaks
- [x] Implement the `NORMAL → WARNING → ALARM` state machine in one dedicated module — `logic/state_machine.py`; parallel per-signal states feeding one overall state; StateEvent only on overall transition
- [x] Decide and implement the `ALARM → NORMAL` cool-down rule (open question from `PLAN.md`) — 30 consecutive clear frames (configurable `FIRE_COOLDOWN_FRAMES`); qualifying frame during cool-down resets the clear counter
- [x] Test against a video with intentional flicker/false-positive-prone footage to confirm it doesn't false-trigger — simulated flicker/false-positive sequences (single frame, 9-on/1-off/9-on, at-threshold, borderline cool-down) in `tests/test_logic.py` + `main.py --logic-check`; real footage test awaits a fire/smoke model (Phase 8)

## Phase 5: Alerting & Local Response
- [x] Audio alarm on entering `ALARM` (`winsound`/`pygame`) — `alerting/alerts.py`: repeating winsound.Beep pattern on Windows (terminal-bell fallback elsewhere) on a daemon thread; WARNING silent by default (`FIRE_WARNING_SOUND=1` for a soft beep); stops on NORMAL/downgrade. Verified with mocked backend + `--alert-check` in VM (bell only); real Windows sound awaits laptop run
- [x] GUI overlay (Tkinter/PySide) with live feed + red ALERT banner — `alerting/overlay.py`: Tkinter banner (red ALARM / amber WARNING / green NORMAL) + live-feed image slot (`set_frame`, PPM, no PIL), own thread, queue updates. Built + unit-tested (style/PPM/headless-failure); NOT visually verified (VM has no display) and live-feed wiring is Phase 7 — laptop: `python main.py --alert-check --gui`
- [x] Local desktop notification — best-effort, no new deps: notify-send (Linux) / osascript (macOS) / PowerShell WinRT toast (Windows), ALARM only, 30s cooldown (`FIRE_ALERT_COOLDOWN_SECONDS`); failure swallowed. NOT verified on the Windows laptop yet (VM has no notify-send/display)
- [ ] (Optional) Telegram/WhatsApp webhook or email via `smtplib` — deliberately NOT implemented in Phase 5: needs user credentials + explicit opt-in (local-only rule); env vars scaffolded in `.env.example`; decide demo channels with user
- [x] Confirm alerting runs off the main capture thread and doesn't stall ingestion — sound/notification/GUI all on daemon threads; unit test with a 1s-blocking sound backend proves `handle_state_event` returns in <0.5s; repeated ALARM events de-duplicated

## Phase 6: Persistence & Logging
- [x] Create SQLite database with the `events` table from `PLAN.md` — `storage/events.py` EventStore, default `data/events.db` (`FIRE_DB_PATH`), PLAN schema + `previous_state`/`streak`; append-only (no update/delete API)
- [x] Log every state transition (not every frame) with timestamp, signal type, confidence, state, action taken — ISO-8601 UTC timestamp, alerting action names joined into `action_taken`; failures recorded in `last_error`, never crash the pipeline; `AsyncEventLogger` for off-thread writes
- [x] Save a timestamped evidence JPEG on every `WARNING`/`ALARM` transition — unique filenames in `evidence/` (`FIRE_EVIDENCE_DIR`), bbox annotation when detections supplied, never overwrites; NORMAL transitions get no snapshot
- [x] Spot-check logged data against what actually happened during a test run — `main.py --storage-check` (demo DB in temp dir): WARNING/ALARM/NORMAL rows queried back matching the simulated sequence, evidence files exist; real-run spot-check is Phase 7/8

## Phase 7: Integration & End-to-End Run
- [x] Wire all stages together in `main.py` — `pipeline.py` FireDetectionPipeline: ThreadedCapture → DetectionEngine → StateMachine → AlertManager → AsyncEventLogger; default `python main.py --source webcam` runs full pipeline with Tkinter UI (live feed + boxes, state banner, FPS/frames, recent events, Stop/close-to-quit), `--no-gui` console mode, `--max-frames` bounded runs, Ctrl+C/EOF clean shutdown, headless GUI fallback to console
- [x] Run a full end-to-end pass: webcam → detection → filtering → alert → logged evidence — verified with synthetic video + fake fire detector in tests (WARNING → ALARM → NORMAL, alarm actions logged, evidence JPEGs saved/read back) and bounded real-model console run (30 frames, NORMAL, honest base-weights banner); real webcam + GUI window + real fire/smoke await laptop run and fine-tuned weights (Phase 8)
- [x] Fix any stage-boundary bugs that only show up when everything runs together — (1) frame skipping on live sources created frame_id gaps that reset Phase 4 streaks, making ALARM unreachable: pipeline renumbers processed frames for logic; (2) fast file capture dropped frames in the ring buffer when inference was slower: file sources now apply backpressure (blocking put), live sources keep drop-oldest + latest-frame skipping with skipped accounting

## Phase 8: Testing & Demo Prep
- [ ] Test with a real or simulated fire/smoke source (candle, controlled smoke, or pre-recorded footage) at a safe distance — BLOCKED on trained fire/smoke model: harness + synthetic flickering-fire/drifting-smoke scenarios done (`evaluate.py`, scripted detector TP=2, alarm at onset+9 frames); base COCO weights honestly miss both (fire=0). Real candle/screen footage checklist in `TESTING.md` §3
- [ ] Test with "nothing happening" footage to confirm no false alarms over an extended run — PARTIAL: synthetic empty-room + trap scenarios (steady orange lamp, alternate-frame flicker, 9-frame brief fire) produce zero false alarms with scripted and base-model detectors; extended real-footage run (30+ min) still needed with trained weights, checklist in `TESTING.md` §2
- [x] Prepare a short demo script/sequence for presentation day — `TESTING.md` §5 (setup, trap-first, real detection, evidence, honest limitations, fallback)
- [x] Update `README.md` with final run instructions and any deviations from the original plan — Testing & evaluation section + status/deviations (remote notifications scaffolded not implemented, 30-frame cool-down, parallel state machines); final model-dependent validation still pending
