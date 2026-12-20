# PHASES.md

Work through these in order. Each phase should be working and checked off before moving to the next — don't jump ahead to Stage 2 logic while Stage 1 is still unreliable. Check the architecture details for each phase against `PLAN.md`.

## Phase 1: Project Foundation
- [x] Initialize repo structure (`ingestion/`, `detection/`, `logic/`, `alerting/`, `storage/`)
- [x] Set up virtual environment and `requirements.txt`
- [x] Add `.env.example` and `.gitignore` (exclude real `.env`, saved evidence frames, local SQLite file)
- [x] Confirm Python 3.10+, OpenCV, and a YOLO/Ultralytics install all work with a "hello world" script

## Phase 2: Input & Ingestion
- [ ] Capture frames from a webcam via `cv2.VideoCapture` — code path implemented and fails cleanly with no camera; NOT yet verified on a real webcam (run on laptop: `python main.py --source webcam --ingest-check --max-frames 90`)
- [x] Capture frames from a test video file (MP4) using the same interface
- [x] Downscale frames to 640×480
- [x] Implement the ring buffer/queue between capture and the rest of the pipeline
- [x] Verify the capture loop doesn't stall or drop frames excessively (synthetic 90-frame file: 90 received, 0 dropped, ~150 FPS in VM; bounded drop-oldest verified by test)

## Phase 3: AI & Computer Vision Engine
- [ ] Load a YOLOv8-nano or YOLOv11-nano model locally
- [ ] Implement pre-processing (resize/normalize) and optional ROI cropping
- [ ] Run inference on a single test frame and confirm sane bounding boxes/confidence scores
- [ ] Separate fire detection output from smoke detection output
- [ ] Benchmark CPU inference speed against the target FPS from Phase 2

## Phase 4: Temporal Filtering & Decision Logic
- [ ] Implement the confidence threshold check (> 0.55)
- [ ] Implement the consecutive-frame counter (≥10 frames) with reset-on-break
- [ ] Implement the `NORMAL → WARNING → ALARM` state machine in one dedicated module
- [ ] Decide and implement the `ALARM → NORMAL` cool-down rule (open question from `PLAN.md`)
- [ ] Test against a video with intentional flicker/false-positive-prone footage to confirm it doesn't false-trigger

## Phase 5: Alerting & Local Response
- [ ] Audio alarm on entering `ALARM` (`winsound`/`pygame`)
- [ ] GUI overlay (Tkinter/PySide) with live feed + red ALERT banner
- [ ] Local desktop notification
- [ ] (Optional) Telegram/WhatsApp webhook or email via `smtplib`
- [ ] Confirm alerting runs off the main capture thread and doesn't stall ingestion

## Phase 6: Persistence & Logging
- [ ] Create SQLite database with the `events` table from `PLAN.md`
- [ ] Log every state transition (not every frame) with timestamp, signal type, confidence, state, action taken
- [ ] Save a timestamped evidence JPEG on every `WARNING`/`ALARM` transition
- [ ] Spot-check logged data against what actually happened during a test run

## Phase 7: Integration & End-to-End Run
- [ ] Wire all stages together in `main.py`
- [ ] Run a full end-to-end pass: webcam → detection → filtering → alert → logged evidence
- [ ] Fix any stage-boundary bugs that only show up when everything runs together

## Phase 8: Testing & Demo Prep
- [ ] Test with a real or simulated fire/smoke source (candle, controlled smoke, or pre-recorded footage) at a safe distance
- [ ] Test with "nothing happening" footage to confirm no false alarms over an extended run
- [ ] Prepare a short demo script/sequence for presentation day
- [ ] Update `README.md` with final run instructions and any deviations from the original plan
