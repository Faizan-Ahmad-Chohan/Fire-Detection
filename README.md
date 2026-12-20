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

# 3. Run against the default webcam
python main.py --source webcam

# or run against a test video file
python main.py --source path/to/video.mp4
```

> Fill in the exact commands and flags once `main.py` and `requirements.txt` exist — this is a placeholder to be updated as the code comes together.

## Project structure

```
.
├── main.py                # entry point: wires ingestion → detection → logic → alerting
├── ingestion/              # video capture, frame buffering/downscaling
├── detection/              # YOLO model loading + inference, pre-processing/ROI
├── logic/                  # temporal smoothing, threshold check, state machine
├── alerting/                # audio alarm, GUI overlay, notifications
├── storage/                # SQLite logging, evidence frame saving
├── requirements.txt
└── README.md
```

(Adjust folder names to match however the code actually ends up organized — this is a starting map, not a constraint.)

## Status

Semester project, in progress. Running fully on a local laptop — no external server or cloud dependency required for the core detection loop.
