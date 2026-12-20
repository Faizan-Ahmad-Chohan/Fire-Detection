# Software Requirements Specification — AI Fire & Smoke Detection System

| Field | Detail |
|---|---|
| Project | Fire-Detection (semester project) |
| Document | SRS |
| Version | 1.0 |
| Date | 20 December 2026 |
| Team | [Name] [Roll No] · [Name] [Roll No] · [Name] [Roll No] |
| Supervisor | [Supervisor Name] |

## 1. Introduction
### 1.1 Purpose
Specify the functional and non-functional requirements of a laptop-based system that detects fire and smoke from a live camera feed, filters false positives over time, alerts the user locally, and logs evidence.
### 1.2 Scope
See System Scope document. The system is a local Python application; no cloud component.
### 1.3 Definitions
- **Signal:** one detection class — `fire` or `smoke`.
- **Qualifying frame:** a frame containing a detection of a signal with confidence > 0.55.
- **Streak:** consecutive qualifying processed frames for one signal.
- **State:** overall system state — NORMAL, WARNING or ALARM.
- **Evidence:** the SQLite event row plus snapshot JPEG saved on WARNING/ALARM.

## 2. Overall description
### 2.1 Product perspective
A standalone desktop application with five pipeline stages: Ingestion → Detection → Temporal Filtering/Decision → Alerting → Storage, integrated by a pipeline controller with a Tkinter UI.
### 2.2 User classes
- **Operator:** runs the application, watches the feed, responds to alarms.
- **Team member/developer:** installs from the repository, rebuilds weights, runs tests/evaluation.
### 2.3 Operating environment
Windows laptop (primary, verified), Python 3.10+, OpenCV, Ultralytics YOLOv8-nano on CPU, SQLite. Webcam, IP camera or video file as source.
### 2.4 Assumptions and dependencies
Camera visible scene; model weights file present; audio output for the alarm sound (system degrades gracefully without it).

## 3. Functional requirements
| ID | Requirement |
|---|---|
| FR-1 | The system shall capture frames from a webcam, IP camera URL, or video file through a single `--source` option. |
| FR-2 | Frames shall be downscaled once to 640×480 and buffered in a bounded ring buffer; capture shall run on its own thread and never block on inference, alerting or storage. |
| FR-3 | On Windows, webcam capture shall prefer the DirectShow backend with fallback to the default backend. |
| FR-4 | The system shall run YOLO inference per processed frame and output separate fire and smoke detections with bounding box and confidence. |
| FR-5 | Model weights shall be configurable (`--weights` / environment) so a retrained model can be swapped without code changes; missing weights shall produce a clear error with download instructions. |
| FR-6 | An optional region of interest shall be supported, with boxes mapped back to full-frame coordinates. |
| FR-7 | A frame shall qualify for a signal only if its best detection confidence is strictly greater than 0.55. |
| FR-8 | WARNING shall be raised on the first qualifying frame; ALARM only after ≥10 consecutive qualifying processed frames. A broken streak resets the count. |
| FR-9 | Fire and smoke shall be tracked in parallel; the overall state is the most severe of the two. |
| FR-10 | ALARM shall return to NORMAL only after 30 consecutive clear frames (cool-down); a qualifying frame during cool-down resets the clear count. |
| FR-11 | State events shall be emitted only on transitions, carrying previous state, new state, signal, confidence and streak. |
| FR-12 | On ALARM the system shall sound a repeating alarm, show a red banner and dispatch a desktop notification; WARNING shall show an amber banner silently by default; NORMAL shall stop the sound and show all-clear. |
| FR-13 | Repeated ALARM events shall not restart the sound; notifications shall be rate-limited (30 s cooldown). |
| FR-14 | Every transition shall be appended to a SQLite events table with timestamp, state, signal, confidence, streak and actions taken; WARNING/ALARM shall also save a timestamped evidence JPEG. Evidence is append-only (no update/delete). |
| FR-15 | The UI shall show the annotated live feed, state banner, FPS/frame statistics and recent events, with a Stop control and clean shutdown. A console (`--no-gui`) mode shall be available. |
| FR-16 | Live sources shall process the latest frame (skipped frames counted); file sources shall process every frame in order. |
| FR-17 | The system shall provide per-phase check modes (`--ingest-check`, `--detect-check`, `--logic-check`, `--alert-check`, `--storage-check`) and an evaluation harness reporting time-to-alarm, false alarms, misses and event-level precision/recall/F1. |
| FR-18 | Trained weights shall be distributable through the repository (base64 parts + decode script with checksum verification) so every team member runs the identical model. |

## 4. Non-functional requirements
| ID | Requirement |
|---|---|
| NFR-1 Performance | CPU inference ≥5 FPS at 640px on a typical laptop (measured 7.7 FPS, 129 ms/frame); alarm within ~1–2 s of sustained flame at normal frame rates. |
| NFR-2 Reliability | A single detector, alerting, storage or GUI failure shall not crash the pipeline; failures are recorded and the system continues. |
| NFR-3 False-alarm resistance | Single-frame and flickering detections shall never raise ALARM (verified by tests and trap scenarios: zero false alarms). |
| NFR-4 Usability | One command starts the full system; check modes need no camera/weights where simulated. |
| NFR-5 Portability | Runs on Windows laptops without GPU or internet at run time; dependencies pinned in `requirements.txt`. |
| NFR-6 Maintainability | Modular stages with explicit data contracts; 75 automated tests; decisions logged in MEMORY.md. |
| NFR-7 Privacy/Safety | Fully local processing; no video leaves the laptop; IP-camera credentials are redacted from logs. Not a certified life-safety device. |
| NFR-8 Honesty of metrics | Model quality reported as precision/recall/mAP per class, never accuracy alone; limitations documented. |

## 5. Use cases
### UC-1 Monitor a room
Operator starts `python main.py --source webcam --weights models/fire_smoke.pt`. System shows live feed, NORMAL banner, FPS. Operator stops via Stop button/window close; shutdown is clean and the alarm (if sounding) stops.
### UC-2 Fire appears
Flame enters view. First qualifying frame → WARNING (amber). After 10 consecutive qualifying frames → ALARM: sound, red banner, toast, evidence JPEG + DB row. Flame removed → after 30 clear frames → NORMAL, sound stops, all-clear logged.
### UC-3 False-positive trap
Orange lamp/sunset in view, or flickering light. Detections are absent, low-confidence, or non-consecutive; state stays NORMAL or briefly WARNING; no ALARM, no sound.
### UC-4 Review evidence
Operator/team queries recent events (UI list or SQLite) and opens evidence JPEGs to verify what triggered each transition.
### UC-5 Team member setup
Member clones repo, installs requirements, runs `python models/get_fire_smoke_weights.py` (checksum-verified), runs the system and the test suite.
### UC-6 Evaluate a model
Developer runs `evaluate.py` on labelled scenarios; harness reports time-to-WARNING/ALARM, false alarms, misses, precision/recall/F1 and exits non-zero on false alarm/miss.

## 6. External interfaces
- **CLI:** `main.py` options for source, weights, image size, ROI, GUI/console, max frames, DB/evidence paths, debug, and check modes.
- **Configuration:** environment variables for thresholds, cooldown, sound/notification toggles, DB/evidence paths (documented in `.env.example`). Locked defaults: confidence > 0.55, 10 frames.
- **Data:** SQLite `events` table; evidence JPEGs in `evidence/`; weights in `models/`.

## 7. Constraints
CPU-only laptop hardware; single camera; dataset without declared license (learning use, not redistributed); no remote notification credentials in scope; alarm delay inherent to the 10-frame rule.

## 8. Acceptance criteria
All FR/NFR items demonstrated by the test suite (75 tests passing), per-phase checks passing on the laptop, live UI run verified, v0 model metrics reported (P 0.774 / R 0.661 / mAP50 0.742), and the demo script in TESTING.md executable end-to-end. Final real-fire and extended-run validation completes with the full-dataset model.
