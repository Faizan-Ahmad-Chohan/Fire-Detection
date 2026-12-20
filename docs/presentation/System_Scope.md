# System Scope — Laptop-Based AI Fire & Smoke Detection System

| Field | Detail |
|---|---|
| Project | Fire-Detection (semester project) |
| Document | System Scope |
| Version | 1.0 |
| Date | 20 December 2026 |
| Repository | https://github.com/Faizan-Ahmad-Chohan/Fire-Detection |
| Team | [Name] [Roll No] · [Name] [Roll No] · [Name] [Roll No] |
| Supervisor | [Supervisor Name] |

## 1. Purpose
This document defines the boundary of the system: what it does, who it serves, what is included in the current implementation, what is deliberately excluded, and how success is judged.

## 2. Problem statement
Conventional fire alarms depend on smoke/heat sensors at fixed points. They cannot *see* a fire, cannot distinguish flame from smoke visually, and provide no image evidence. Camera-based detection can react to visible flame and smoke earlier and record evidence, but a naive per-frame AI detector produces false alarms from sunsets, orange lamps, steam, red clothing and flickering lights. The problem is therefore twofold: (1) detect fire and smoke in real time on ordinary laptop hardware, and (2) suppress false alarms well enough that an alarm is trustworthy.

## 3. Aim
Build a fully local, laptop-only application that watches a webcam, IP camera or video file, detects fire and smoke with a lightweight YOLO model, validates detections over time, and raises a local alarm with logged photographic evidence — no cloud, no server, no internet required at run time.

## 4. Objectives
1. Capture frames from webcam / IP camera / video file through one interface.
2. Detect fire and smoke separately, with bounding boxes and confidence scores, on CPU.
3. Apply temporal filtering: confidence > 0.55 sustained for at least 10 consecutive processed frames before ALARM.
4. Present a live UI: annotated feed, NORMAL/WARNING/ALARM banner, FPS, recent events.
5. Alert locally: repeating alarm sound, red banner, desktop notification.
6. Persist append-only evidence: SQLite event log + timestamped snapshot JPEGs.
7. Train and validate our own fire/smoke model and report precision, recall and mAP honestly.
8. Provide an evaluation harness and false-positive trap checklist for repeatable testing.

## 5. In scope (implemented and verified)
- **Ingestion:** OpenCV VideoCapture (webcam incl. Windows DirectShow backend, IP camera URL, video file), downscale to 640×480, bounded ring buffer, threaded capture that never blocks on inference.
- **Detection:** YOLOv8-nano via Ultralytics/PyTorch, configurable weights, optional region of interest, separate fire/smoke outputs.
- **Decision logic:** parallel fire and smoke state machines feeding one overall NORMAL → WARNING → ALARM state; 30-clear-frame cool-down; frame-gap streak reset.
- **Alerting:** console alert, Windows alarm sound (winsound, terminal-bell fallback), Tkinter banner window, desktop toast; anti-spam de-duplication and cooldown.
- **Storage:** SQLite `events` table (append-only), evidence JPEGs with annotated boxes, async logger off the capture thread.
- **Integration & UI:** single pipeline command, live annotated feed, state banner, FPS/statistics, recent-events list, clean shutdown.
- **Testing:** 75 automated tests, per-phase check modes, labelled-scenario evaluation harness, synthetic scenarios, trap checklist.
- **Trained model v0:** YOLOv8-nano fine-tuned on fire/smoke data (see §8), distributed to the team through the GitHub repository.

## 6. Out of scope
- Cloud services, remote servers, or internet-dependent detection.
- Remote notifications (Telegram/WhatsApp/email): scaffolded in configuration but deliberately not implemented — they need user credentials and explicit opt-in.
- Fire suppression, sprinkler control, or contacting emergency services.
- Multi-camera fleet management, user accounts, or a web dashboard.
- Certified life-safety use. This is an academic prototype, not a replacement for certified smoke alarms.

## 7. Users and environment
- **Primary user:** a person in a room/home/lab whose laptop webcam monitors the space.
- **Team members:** clone the repository on their own laptops, rebuild the model weights with the included script, and run the same system.
- **Environment:** Windows laptop (verified), Python 3.10+, CPU-only inference (~7.7 FPS at 640px input on the test laptop; faster at 416px). No GPU required.

## 8. Model and data
- Base model: YOLOv8-nano (Ultralytics), fine-tuned by the team.
- Dataset: HuggingFace `betasecond/jimei-fire-smoke-yolo-dataset` — 10,463 labelled images (train 9,156 / valid 872 / test 435), classes Fire and Smoke. **No license is declared for this dataset**; it is used for learning/semester-project purposes only and is not redistributed in the repository.
- Model v0 (current): 50 epochs on a 772-image subset, image size 416. Validation: **precision 0.774, recall 0.661, mAP50 0.742** (Fire mAP50 0.742, Smoke mAP50 0.741). Caveat: the v0 validation split is not a fully clean held-out test.
- Full model (in progress): 30 epochs on all 9,156 training images, starting from v0; will be validated on the untouched test split and will replace v0 in the repository.

## 9. Success criteria
- Live webcam run shows annotated feed and correct state banner. ✔ verified on laptop
- Sustained fire/smoke (>0.55, ≥10 frames) raises ALARM with sound + evidence; single-frame flicker never alarms. ✔ verified by tests and simulated scenarios
- Zero false alarms on trap scenarios (orange lamp, empty room, flicker). ✔ verified in harness
- Model metrics reported with precision/recall/mAP, not accuracy alone. ✔ v0 reported
- Real candle/flame test and extended empty-room run. — pending final validation with the full model

## 10. Assumptions and constraints
- One camera source at a time; adequate lighting; flame/smoke visible to the camera.
- Laptop remains powered and the application running; closing it stops monitoring.
- Detection quality depends on training data; small/distant flames may be missed by v0.
- The 0.55 / 10-frame rule trades a short detection delay (~1–2 s) for far fewer false alarms.

## 11. Risks and limitations
- False positives from orange lighting/sunsets and false negatives for tiny flames remain possible; mitigated by temporal filtering and more training data.
- Dataset bias: images come from varied sources; performance in a specific room must be validated locally (trap checklist in TESTING.md).
- No live-source auto-reconnect yet if an IP camera drops.

## 12. Future work
Full-dataset model validation, real-fire and extended-run testing, remote notifications with opt-in, ONNX export for speed, multi-camera support, and a packaged desktop executable.
