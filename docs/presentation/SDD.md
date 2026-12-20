# Software Design Description — AI Fire & Smoke Detection System

| Field | Detail |
|---|---|
| Project | Fire-Detection (semester project) |
| Document | SDD |
| Version | 1.0 |
| Date | 20 December 2026 |
| Team | [Name] [Roll No] · [Name] [Roll No] · [Name] [Roll No] |
| Supervisor | [Supervisor Name] |

## 1. Introduction
This document describes the design of the implemented system: architecture, module responsibilities, data contracts, state machine, threading model, storage schema, model training, and verification design. It describes the system as built (8 phases, 75 tests), not a proposal.

## 2. Architecture overview
```mermaid
flowchart LR
    A["Webcam / IP camera / Video file"] --> B["Ingestion<br/>OpenCV, 640x480, ring buffer"]
    B --> C["Detection<br/>YOLOv8-nano, fire + smoke"]
    C --> D["Decision logic<br/>>0.55, 10 frames, state machine"]
    D -->|StateEvent on transition| E["Alerting<br/>sound, banner, toast"]
    D -->|StateEvent on transition| F["Storage<br/>SQLite + evidence JPEG"]
    B --> G["UI<br/>annotated feed, banner, FPS, events"]
    C --> G
    D --> G
```
Design principles: local-only; never block ingestion; explicit contracts between stages; append-only evidence; honest failure handling (a stage failure is recorded, never crashes the pipeline); locked safety defaults (0.55 / 10 frames) configurable only explicitly.

## 3. Module design
| Module | Responsibility | Key interface |
|---|---|---|
| `ingestion/capture.py` | Open source (webcam index / IP URL / file), DirectShow-first on Windows, downscale 640×480, monotonic frame_id, strictly increasing timestamps, clean `CaptureError`, always release device | `capture_frames(source) -> Iterator[Frame]` |
| `ingestion/buffer.py` | Bounded thread-safe ring buffer (default 30), drop-oldest with counter, blocking put for file backpressure, `get_latest()` for live sources | `FrameRingBuffer` |
| `detection/engine.py` | Load YOLO weights (arg > env > `models/yolov8n.pt`), preprocessing, optional ROI with coordinate remapping, exact class allowlist mapping to fire/smoke (prevents e.g. "fire hydrant" matching fire), debug raw detections | `run_inference(frame) -> DetectionResult` |
| `logic/state_machine.py` | Parallel per-signal streaks/states, overall = most severe, cool-down, gap reset, transition-only events | `update_state(result) -> StateEvent \| None` |
| `alerting/alerts.py` | Console alert, alarm sound thread (winsound / terminal bell), desktop toast (WinRT/notify-send/osascript, best-effort), de-duplication, 30 s toast cooldown, WARNING silent by default | `handle_state_event(event) -> list[str]` |
| `alerting/overlay.py` | Tkinter window: annotated feed, state banner, stats, recent events, Stop; queue-based updates; headless fallback | `set_frame()`, banner control |
| `storage/events.py` | Append-only SQLite store, evidence JPEG saving with annotation, query helpers, async logger thread | `log_event(event, frame, actions) -> int \| None` |
| `pipeline.py` | Integration: threaded capture → detection → logic → alerting → storage; frame policy; stats; clean start/stop | `FireDetectionPipeline.run()/stop()` |
| `main.py` | CLI: full pipeline by default + per-phase check modes | — |
| `evaluate.py` | Labelled-scenario harness: time-to-alarm, FP/FN, precision/recall/F1 | — |

## 4. Data contracts
```python
@dataclass
class Frame:            # Ingestion -> Detection
    image: np.ndarray   # BGR 640x480
    timestamp: float
    frame_id: int

@dataclass
class Detection:        # one fire/smoke finding
    signal_type: str    # "fire" | "smoke"
    confidence: float
    bbox: tuple         # x, y, w, h in frame coordinates

@dataclass
class DetectionResult:  # Detection -> Logic
    frame_id: int
    timestamp: float
    detections: list[Detection]

@dataclass
class StateEvent:       # Logic -> Alerting/Storage, transitions only
    timestamp: float
    signal_type: str
    new_state: str      # NORMAL | WARNING | ALARM
    previous_state: str
    confidence: float   # 0.0 on downgrade
    streak: int
    frame: np.ndarray | None  # attached on WARNING/ALARM for evidence
```

## 5. Decision logic design
```mermaid
stateDiagram-v2
    [*] --> NORMAL
    NORMAL --> WARNING: first qualifying frame (>0.55)
    WARNING --> ALARM: 10 consecutive qualifying frames
    WARNING --> NORMAL: streak breaks
    ALARM --> NORMAL: 30 consecutive clear frames
    ALARM --> WARNING: one signal clears, other still qualifying
```
- Fire and smoke run as **parallel machines**; overall state is the most severe, so smoke accumulating while fire cools down yields ALARM → WARNING, never a false NORMAL.
- Exactly 0.55 does **not** qualify (strictly greater), tested at the boundary.
- Frame-id jumps or timestamp gaps > 5 s reset partial WARNING streaks; ALARM is unaffected.
- Pipeline renumbers processed frames sequentially for logic, so live frame-skipping cannot make ALARM unreachable; the rule is 10 consecutive *processed* frames.
- Configuration via environment/constructor with locked defaults; a confidence floor can never silently raise the locked threshold.

## 6. Threading and frame policy
- Capture thread → ring buffer → processing loop. Alerting sound, toast, GUI and storage writes run on their own threads/queues; ingestion is never blocked.
- **Live sources:** process latest frame, count skipped (freshness over completeness).
- **File sources:** process every frame in order with capture backpressure (repeatability for evaluation).
- Per-frame exception guard: one detector failure skips that frame, not the pipeline. GUI failure falls back to console mode.
- Shutdown (Stop button, window close, Ctrl+C, file EOF, `--max-frames`) stops capture, silences alarm, flushes log writes.

## 7. Storage design
SQLite database `data/events.db` (WAL, connection-per-call under lock, thread-safe):
```sql
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT,          -- ISO-8601 UTC
    state TEXT,              -- WARNING | ALARM | NORMAL
    previous_state TEXT,
    signal_type TEXT,        -- fire | smoke
    confidence REAL,
    streak INTEGER,
    action_taken TEXT,       -- e.g. console,sound_start,notification
    evidence_path TEXT       -- JPEG path or NULL
);
```
Evidence JPEGs are timestamped, uniquely named (never overwritten), annotated with boxes when detections are available, saved only on WARNING/ALARM. No update/delete API exists — append-only by design. Query helpers: `recent_events()`, `events_by_state()`, `count_events()`.

## 8. Model design and training
- Architecture: YOLOv8-nano (Ultralytics/PyTorch), input 416 (training) / configurable at inference, two classes Fire/Smoke, ~6.2 MB weights, CPU inference 129 ms/frame at 640px on the test laptop (7.7 FPS), ~51 ms at 416px in the workspace.
- Dataset: HuggingFace `betasecond/jimei-fire-smoke-yolo-dataset`, 10,463 images (9,156/872/435), YOLO format. No declared license — learning/semester use; dataset not committed to git.
- v0: fine-tuned from COCO base, 50 epochs, batch 16, seed 42, 772 train / 137 val images. Results: **P 0.774, R 0.661, mAP50 0.742, mAP50-95 0.412** (Fire mAP50 0.742; Smoke mAP50 0.741). Limitation: v0 validation is not a clean held-out test.
- Full model: 30 epochs on 9,156 images from v0 weights, in progress; validated on the untouched 435-image test split, then through the evaluation harness and trap checklist before replacing v0.
- Distribution: weights stored in the repo as base64 parts with `models/get_fire_smoke_weights.py` (SHA-256 verified) so all team laptops run the identical model.

## 9. Error handling and safety
Missing weights/camera/file produce clear errors; audio/notification/GUI failures are swallowed and recorded (`last_error`), never raised into the pipeline; IP-camera credentials redacted from logs; alert de-duplication prevents sound restart spam; WARNING-flapping evidence rate is a documented known issue. The system is an academic prototype, not a certified alarm.

## 10. Verification design
- 75 automated tests across smoke, ingestion, detection (mock + real model), logic boundaries (9 vs 10 frames, 0.55 vs 0.56, flicker, cool-down, independence), alerting (mocked backends, non-blocking proof), storage (concurrent writes, append-only surface), pipeline end-to-end (simulated fire → ALARM → logged evidence), evaluation harness and fresh-eyes regression tests.
- Evaluation harness scenarios: flickering fire, steady orange lamp trap, drifting smoke, empty room, alternate-frame flicker, 9-frame brief fire. Scripted-detector result: precision/recall/F1 = 1.0, ALARM 0.9 s after onset, zero false alarms.
- Fresh-eyes review found and fixed real bugs (GUI queue dropping ALARM banner, class-name token matching, credential logging, detector-crash pipeline death); remaining known issues are documented in MEMORY.md rather than hidden.

## 11. Deployment
Clone repo → create venv → install CPU PyTorch + `requirements.txt` → `python models/get_fire_smoke_weights.py` → `python main.py --source webcam --weights models/fire_smoke.pt`. No server, no internet at run time.
