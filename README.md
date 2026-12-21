# Laptop-Based AI Fire & Smoke Detection System

A fully local, laptop-only Python application that watches a webcam, IP camera, or video file in real time, detects fire and smoke using a lightweight YOLO model, filters out false positives over time, and raises a local alarm with logged evidence — no cloud, no server required.

Student semester project.

## What it does

The system watches a live video feed and classifies each frame as fire, smoke, or normal using a local object-detection model. A single detection never triggers an alarm on its own — the system waits for a sustained run of high-confidence detections (filtering out camera flicker, shadows, and one-off misreads) before raising a warning, then an alarm. Every alarm is logged with a timestamp, confidence score, and a saved evidence frame, and the user is notified locally (on-screen banner, sound, and/or a message to phone/email).

## Architecture & execution flow

```mermaid
flowchart TB
    subgraph S1["① Input & Ingestion"]
        A1["Webcam / IP Camera / Video File"] --> A2["OpenCV VideoCapture, 15–30 FPS"]
        A2 --> A3["Downscale to 640×480 + Ring Buffer"]
    end

    subgraph S2["② AI & Computer Vision Engine"]
        B1["Pre-processing & ROI"] --> B2["YOLOv8-nano / YOLOv11-nano, local CPU/GPU"]
        B2 --> B3["Fire Detection: bbox + confidence"]
        B2 --> B4["Smoke Detection: haze/patch regions"]
    end

    subgraph S3["③ Temporal Filtering & Decision Logic"]
        C1{"Confidence > 0.55?"}
        C1 -- No --> C0["Discard"]
        C1 -- Yes --> C2["Count Consecutive Frames"]
        C2 --> C3{"≥10 Consecutive Frames?"}
        C3 -- No, streak breaks --> C0
        C3 -- Yes --> C4["State: NORMAL → WARNING → ALARM"]
    end

    subgraph S4["④ Alerting & Local Response"]
        D1["Audio Alarm"]
        D2["GUI Overlay + Red ALERT Banner"]
        D3["Notifications: Desktop / Telegram / WhatsApp / Email"]
        D4[("SQLite Event Log")]
        D5["Saved Evidence JPEG"]
    end

    A3 --> B1
    B3 --> C1
    B4 --> C1
    C4 --> D1
    C4 --> D2
    C4 --> D3
    C4 --> D4
    C4 --> D5
    C0 -.-> A3
```

**1. Input & Ingestion**
- Reads frames from a laptop webcam, IP camera, or test video file via `OpenCV VideoCapture` at 15–30 FPS
- Downscales frames to 640×480 and holds them in a ring buffer queue before handing them to the detector

**2. AI & Computer Vision Engine**
- Pre-processing: frame resizing and normalization, with a region of interest (ROI) applied
- Runs a lightweight YOLO model (YOLOv8-nano / YOLOv11-nano) locally on CPU or GPU via PyTorch/Ultralytics (ONNX export optional)
- Produces two outputs per frame: **fire detection** (bounding box + confidence score) and **smoke detection** (haze/patch regions)

**3. Temporal Filtering & Decision Logic**
- Temporal smoothing validates detections across consecutive frames rather than trusting any single frame
- Threshold check: confidence must exceed **0.55** to count as a candidate detection
- A detection must persist for **≥10 consecutive frames** before it's treated as real — this is what eliminates false positives from flicker, shadows, or passing lights; if the streak breaks, the counter resets and ingestion continues normally
- Overall system state follows a simple state machine: `NORMAL → WARNING → ALARM`

**4. Alerting & Local Response**
- *Local laptop actions:* audio alarm (`winsound` / `pygame`), a Tkinter (or PySide) GUI overlay showing the live feed with a red ALERT banner, and notifications via local desktop alert, Telegram/WhatsApp webhook, or email (`smtplib`)
- *Persistence & logging:* every event is written to a local SQLite database (or CSV) with timestamp, confidence, and action taken, and a snapshot JPEG (datetime-stamped) is saved as evidence

## Tech stack

| Component | Tool |
|---|---|
| Language | Python 3.10+ |
| Computer vision / capture | OpenCV |
| Detection model | YOLO (PyTorch / Ultralytics), YOLOv8-nano or YOLOv11-nano |
| GUI | Tkinter (or PySide) |
| Storage | SQLite |
| Notifications | `smtplib`, Telegram/WhatsApp webhook, or Twilio |

## Getting started

```bash
# 1. Create and activate a virtual environment
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Download the YOLOv8-nano base weights (~6 MB, gitignored)
mkdir models
curl -L -o models/yolov8n.pt https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n.pt
# Windows CMD: curl -L -o models\yolov8n.pt <same URL>

# 4. Run the full pipeline against the default webcam (UI window opens:
#    live feed + detection boxes, state banner, FPS, recent events;
#    Stop button or close the window to quit)
python main.py --source webcam

# or run against a test video file
python main.py --source path/to/video.mp4

# console mode (no window), bounded run, raw detections shown
python main.py --source webcam --no-gui --max-frames 300 --debug

# use a fine-tuned fire/smoke model when available
python main.py --source webcam --weights models/fire-smoke.pt
```

### Modern dashboard UI (recommended)

Dark enterprise-style console (live feed, state banner, stats, streaks,
events, evidence, alarm controls). Local only on `127.0.0.1`, no internet
needed. Windows CMD:

```bat
cd /d "D:\Fire Detection\Fire Detection"
git pull
.venv\Scripts\python.exe models\get_fire_smoke_epoch13_weights.py
.venv\Scripts\python.exe main.py --modern-ui --weights models\fire_smoke_epoch13.pt
```

The browser opens at `http://127.0.0.1:8766/` — press **Start
Monitoring**. Alarm controls: **Silence** (or press `M`), Silence
1/5 min with countdown, **Acknowledge**, **Reset/Clear** (clears
silence/ack only; state stays ALARM while fire is detected), **Test
Sound**, and sound/notification toggles. Silence auto re-arms when the
system returns to NORMAL. Volume follows Windows system volume
(`winsound` has no volume control). Or run `python desktop_app.py`
for a native window (pywebview if installed, else browser). The
Tkinter UI remains the default fallback.

> **Model note:** the stock YOLOv8-nano base weights are trained on COCO
> (everyday objects) and have **no fire/smoke classes** — with them the
> pipeline runs end-to-end and shows raw detections (person, chair, ...),
> but the fire/smoke state stays NORMAL. Real fire/smoke detection needs
> a fine-tuned model supplied via `--weights` / `FIRE_MODEL_WEIGHTS`.
>
> Events are logged to `data/events.db` (SQLite) with evidence JPEGs in
> `evidence/` on WARNING/ALARM transitions. Per-phase checks:
> `--ingest-check`, `--detect-check`, `--logic-check`, `--alert-check`,
> `--storage-check`. Run tests with `pytest`.

## Project structure

```
.
├── main.py                # entry point: full pipeline (default) + per-phase checks
├── pipeline.py            # Phase 7 integration: capture → detection → logic → alert → storage
├── evaluate.py            # Phase 8 evaluation harness (labelled scenarios, metrics)
├── TESTING.md             # Phase 8 validation guide, trap checklist, demo script
├── ingestion/              # video capture, frame buffering/downscaling
├── detection/              # YOLO model loading + inference, pre-processing/ROI
├── logic/                  # temporal smoothing, threshold check, state machine
├── alerting/                # audio alarm, GUI overlay, notifications
├── storage/                # SQLite logging, evidence frame saving
├── requirements.txt
└── README.md
```

(Adjust folder names to match however the code actually ends up organized — this is a starting map, not a constraint.)

## Testing & evaluation (Phase 8)

See `TESTING.md` for the full validation guide, false-positive trap
checklist (sunset, orange lamp, steam, red clothing, ...), real-fire
checklist, and the presentation demo script. Quick start:

```bash
python -m pytest -q                                   # full test suite
python evaluate.py --generate-synthetic eval_synthetic
python evaluate.py --manifest eval_synthetic/manifest.json --detector scripted
python evaluate.py --manifest eval_synthetic/manifest.json --detector model --imgsz 320
```

The harness runs labelled scenario clips through the full pipeline and
reports time-to-WARNING/ALARM, false alarms, missed detections and
event-level precision/recall/F1. With stock COCO base weights the
model run honestly reports the fire/smoke scenarios as **missed**
(no fire/smoke classes) with zero false alarms — real validation
needs fine-tuned weights via `--weights`.

## Status

Phases 1–7 built and verified (foundation, ingestion, detection engine, decision logic, alerting, SQLite evidence logging, full pipeline + UI); Phase 8 harness, synthetic scenarios, trap checklist and demo script done. Running fully on a local laptop — no external server or cloud dependency required for the core detection loop. Remaining: a fine-tuned fire/smoke model (base COCO weights have no fire/smoke classes), then real-fire and extended nothing-happening validation per `TESTING.md`. Deviations from the original plan: remote notifications (Telegram/WhatsApp/email) are scaffolded in `.env.example` but deliberately not implemented (local-only rule, needs user credentials/opt-in); ALARM cool-down is 30 consecutive clear frames and fire/smoke run as parallel state machines (PLAN.md open questions, resolved in `MEMORY.md`).


## Current best model (through epoch 15/30)

Full-dataset training (9,156 images) is at epoch 15 of 30 and
continuing. Best checkpoint so far is **epoch 13**: precision 0.819,
recall 0.626, mAP50 0.718, mAP50-95 0.415 on the 872-image validation
split. Rebuild it after pulling with
`python models/get_fire_smoke_epoch13_weights.py`, then run
`python main.py --modern-ui --weights models/fire_smoke_epoch13.pt`.
Fallbacks: epoch 7 (mAP50 0.663) and v0 `fire_smoke.pt` — see
`models/README.md`.
