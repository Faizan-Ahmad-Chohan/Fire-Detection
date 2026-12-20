# AGENTS.md

This file is the entry point for any AI coding agent working in this repository. Read this first, before touching any code.

## Project overview

A laptop-only, fully local Python application that detects fire and smoke from a live video feed (webcam, IP camera, or test file), filters detections over time to avoid false alarms, and raises a local alert with logged evidence. No cloud services or external servers are required for the core detection loop. Full description: see `README.md`. Architecture and design decisions: see `PLAN.md`.

## Tech stack

- Python 3.10+
- OpenCV (video capture, frame processing)
- YOLO via PyTorch/Ultralytics — YOLOv8-nano or YOLOv11-nano (ONNX export optional)
- Tkinter (or PySide) for the GUI overlay
- SQLite for persistence/logging
- `smtplib`, a Telegram/WhatsApp webhook, or Twilio for notifications

## Development commands

```bash
# install
pip install -r requirements.txt

# run against the default webcam
python main.py --source webcam

# run against a test video file
python main.py --source path/to/video.mp4

# run tests (once a test suite exists)
pytest
```

> Update these once the actual entry point, CLI flags, and test runner are finalized.

## Repository structure

```
.
├── main.py          # entry point: wires ingestion → detection → logic → alerting
├── ingestion/        # video capture, frame buffering/downscaling
├── detection/        # YOLO model loading + inference, pre-processing/ROI
├── logic/             # temporal smoothing, threshold check, state machine
├── alerting/           # audio alarm, GUI overlay, notifications
├── storage/            # SQLite logging, evidence frame saving
├── requirements.txt
└── README.md
```

## Non-negotiable rules

- **Local-only by default.** No frame, snapshot, or log leaves the laptop unless the user has explicitly configured a remote notification channel (email/Telegram/WhatsApp/Twilio). Never add a network call that isn't one of those explicit notification paths.
- **Don't change the detection thresholds silently.** The confidence threshold (0.55) and the consecutive-frame requirement (≥10 frames) are deliberate anti-false-positive tuning from `PLAN.md`. If a change seems needed, flag it and explain why rather than quietly adjusting the numbers.
- **Keep the state machine explicit.** `NORMAL → WARNING → ALARM` transitions should happen in one clearly named place (e.g. `logic/state_machine.py`), not scattered across the codebase.
- **Never block the frame-ingestion loop.** Alerting, logging, and notifications should not stall frame capture — use a queue, thread, or async call rather than inline blocking I/O inside the capture loop.
- **Evidence frames and logs are append-only.** Don't overwrite or delete saved evidence JPEGs or log rows as part of a feature change.
- **No hardcoded secrets.** Email/Telegram/WhatsApp/Twilio credentials go in environment variables or a local `.env` (gitignored), never committed in code.
- **Keep YOLO inference CPU-friendly by default.** This runs on a student's laptop — don't introduce a dependency that assumes a GPU is present; GPU should be an optional speed-up, not a requirement.

## Project documentation

- Architecture & design decisions: `PLAN.md`
- Work breakdown / build order: `PHASES.md` (or `TASKS.md`)
- Decisions, discoveries, and lessons learned during development: `MEMORY.md`
- Current session state / what to pick up next: `HANDOFF.md`

## Workflow

1. Read `AGENTS.md` (this file) and `HANDOFF.md` to see where things stand.
2. Check the relevant section of `PLAN.md` before changing architecture-level behavior.
3. Work one phase/task at a time from `PHASES.md` rather than attempting the whole pipeline in one pass.
4. Log any non-obvious decision or discovery in `MEMORY.md` as you go.
5. Before checking off a `PHASES.md` item: test every touched module on its own (see `.skills/test-every-component`), not just an end-to-end pass.
6. Before marking a phase complete: get it reviewed by a fresh agent session with no memory of this conversation (see `.skills/fresh-eyes-review`) — never self-certify from inside the same chat that wrote the code.
7. Before finishing a session, update `HANDOFF.md` with what's done, what's next, and anything half-finished.
