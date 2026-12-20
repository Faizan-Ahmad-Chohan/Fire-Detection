# PLAN.md

This document captures the intended architecture and design decisions for the project — the "how it's supposed to work," decided up front so it isn't reinvented or guessed at during implementation. For discoveries and decisions made *during* development, see `MEMORY.md` instead.

## High-level architecture

Four stages, each with a single responsibility, connected by a simple pipeline:

```
Input & Ingestion → AI & Computer Vision Engine → Temporal Filtering & Decision Logic → Alerting & Local Response
```

Each stage only talks to its immediate neighbor. The detection engine never calls the alerting code directly, and the alerting code never reaches back into ingestion — everything flows one direction, frame by frame.

## Stage 1: Input & Ingestion

- **Source:** laptop webcam, IP camera, or a test video file (MP4), selected via CLI flag or config, not hardcoded.
- **Capture:** `cv2.VideoCapture`, targeting 15–30 FPS. Actual FPS is whatever the source provides; the pipeline should not assume a fixed rate.
- **Frame handling:** downscale every frame to 640×480 before it enters the ring buffer. Downscaling happens once, here — not repeated downstream.
- **Buffer:** a bounded ring buffer/queue decouples capture speed from inference speed, so a slow detection pass doesn't stall the camera read, and a fast camera doesn't pile up unbounded memory.
- **Output:** a steady stream of downscaled frames, each timestamped, handed to Stage 2.

## Stage 2: AI & Computer Vision Engine

- **Pre-processing:** resize/normalize each frame for the model's expected input; apply a region of interest (ROI) if one is configured (e.g. to ignore a known hot/bright area like a stove or window).
- **Model:** YOLOv8-nano or YOLOv11-nano, run locally via PyTorch/Ultralytics (ONNX export is an optional later optimization, not a requirement for v1). CPU inference must work out of the box; GPU is an optional speed-up.
- **Outputs per frame:**
  - **Fire detection** — bounding box(es) + confidence score
  - **Smoke detection** — bounding region(s) for haze/smoke patches + confidence score
- Fire and smoke are tracked as independent signals; they can both be present, and the decision logic (Stage 3) considers them separately rather than collapsing them into one "danger" score.

## Stage 3: Temporal Filtering & Decision Logic

This stage exists because a single frame is not trustworthy on its own — camera flicker, a moving shadow, reflections, or a single misclassified frame are common sources of false positives.

- **Confidence threshold:** a detection only becomes a *candidate* if confidence > **0.55**. Below that, it's discarded immediately and doesn't affect the counters.
- **Temporal smoothing:** candidate detections are tracked across consecutive frames rather than evaluated in isolation.
- **Consecutive-frame rule:** a signal (fire or smoke) must be detected as a candidate in **≥10 consecutive frames** before it's treated as real. Breaking the streak at any point resets the counter to zero and processing returns to normal ingestion — it does not "almost" trigger.
- **State machine:** overall system state is one of `NORMAL`, `WARNING`, `ALARM`.
  - `NORMAL → WARNING`: a signal has started accumulating consecutive detections but hasn't yet reached the 10-frame threshold.
  - `WARNING → ALARM`: the 10-consecutive-frame threshold is reached.
  - `ALARM → NORMAL`: requires the signal to drop out for a defined cool-down period (to be decided — e.g. N consecutive clean frames), not just a single clean frame, to avoid flapping alarms on/off.
  - State transitions should be implemented in one place (see `AGENTS.md` rules) so the current system state is always unambiguous.

## Stage 4: Alerting & Local Response

**Local laptop actions** (triggered on entering `ALARM`):
- Audio alarm via `winsound` (Windows) or `pygame` (cross-platform)
- GUI overlay (Tkinter or PySide) showing the live feed with a red ALERT banner
- Notifications: local desktop alert, and optionally Telegram/WhatsApp webhook or email (`smtplib`)

**Persistence & logging** (triggered on every state change, not just `ALARM`):
- Every event (state transition, not every frame) is written to SQLite with: timestamp, signal type (fire/smoke), confidence, resulting state, and action taken (e.g. "audio alarm fired", "email sent").
- A snapshot frame is saved as a datetime-stamped JPEG alongside each `WARNING`/`ALARM` transition, for evidence review.
- Logging and notification I/O must not block the frame-ingestion loop (see `AGENTS.md`) — run them off the main capture thread.

### Suggested SQLite schema (starting point)

```sql
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    signal_type TEXT NOT NULL,      -- 'fire' or 'smoke'
    confidence REAL NOT NULL,
    state TEXT NOT NULL,            -- 'WARNING' or 'ALARM'
    action_taken TEXT,              -- e.g. 'audio_alarm,email_sent'
    evidence_path TEXT              -- path to saved JPEG, if any
);
```

## Known constraints

- Must run fully offline for the core detection loop — no server, no cloud inference.
- Must run acceptably on a student laptop's CPU; GPU is a bonus, not an assumption.
- Notification channels (email/Telegram/WhatsApp/Twilio) are the only intended network calls, and only when explicitly configured.

## Open questions (resolve before/while building)

- Exact cool-down logic for `ALARM → NORMAL` (how many clean frames, or a time-based cool-down?)
- Whether fire and smoke share one state machine or run two in parallel (e.g. could one be in `ALARM` while the other is `NORMAL`?)
- Which notification channels are actually implemented for the demo vs. just scaffolded
