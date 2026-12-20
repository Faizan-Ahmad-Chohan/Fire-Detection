# ARCHITECTURE.md

`PLAN.md` describes what each stage does conceptually. This file is the concrete layer underneath it: the exact data shapes passed between stages and the function-level interfaces each module should implement — so two stages can be built independently and still fit together correctly.

(This project has no front-end design system — no web/mobile UI or component library — so this file stands in for one, giving the pipeline a precise shared contract instead. If the GUI overlay later needs consistent styling rules, add those as a new section here or split into a separate `DESIGN-SYSTEM.md`.)

## Data contracts between stages

### `Frame` — Stage 1 → Stage 2

```python
@dataclass
class Frame:
    image: np.ndarray    # BGR, 640x480, after downscaling
    timestamp: float     # unix epoch seconds
    frame_id: int        # monotonically increasing counter
```

### `Detection` / `DetectionResult` — Stage 2 → Stage 3

```python
@dataclass
class Detection:
    signal_type: str               # "fire" or "smoke"
    confidence: float
    bbox: tuple[int, int, int, int]  # x, y, w, h in frame coordinates

@dataclass
class DetectionResult:
    frame_id: int
    timestamp: float
    detections: list[Detection]    # may be empty
```

### `StateEvent` — Stage 3 → Stage 4

```python
@dataclass
class StateEvent:
    timestamp: float
    signal_type: str                 # "fire" or "smoke"
    new_state: str                    # "NORMAL" | "WARNING" | "ALARM"
    confidence: float                  # confidence of the triggering detection (0.0 on downgrade)
    frame: np.ndarray | None           # attached only on WARNING/ALARM, for evidence saving
    previous_state: str                # overall state before the transition (added Phase 4)
    streak: int                        # consecutive qualifying frames of triggering signal (Phase 4)
```

A `StateEvent` is only emitted when the state actually *changes* — Stage 3 should not emit one per frame.

## Module interfaces

### `ingestion/`
```python
def capture_frames(source: str) -> Iterator[Frame]:
    """Yields downscaled, timestamped frames from a webcam, IP camera, or video file."""
```

### `detection/`
```python
def run_inference(frame: Frame) -> DetectionResult:
    """Pre-processes the frame (resize/normalize, optional ROI), runs the YOLO model,
    and returns fire/smoke detections for that frame."""
```

### `logic/`
```python
def update_state(result: DetectionResult) -> StateEvent | None:
    """Applies the confidence threshold and consecutive-frame rule, updates the
    NORMAL/WARNING/ALARM state machine. Returns a StateEvent only on an actual
    state change, otherwise None."""
```

### `alerting/`
```python
def handle_state_event(event: StateEvent) -> list[str]:
    """Fires the audio alarm, GUI banner, and/or notifications appropriate to
    event.new_state. Must not block the caller. Returns the action names
    dispatched (e.g. ["console", "sound_start", "notification"]) so storage
    can log action_taken (return value added Phase 5)."""
```

### `storage/`
```python
def log_event(event: StateEvent, frame=None, actions=None) -> int | None:
    """Appends one row to the events table (PLAN.md schema +
    previous_state/streak), saving a timestamped evidence JPEG for
    WARNING/ALARM transitions when a frame is available. `actions` is
    the list returned by alerting.handle_state_event. Returns the row
    id, or None on failure (never raises). Append-only: no
    update/delete. Query via recent_events()/events_by_state()/
    count_events(); AsyncEventLogger writes off the capture thread
    (interface finalized Phase 6)."""
```

### `pipeline.py` (Phase 7 integration)
```python
class FireDetectionPipeline:
    def run(self) -> PipelineStats: ...
    def stop(self) -> None: ...  # GUI Stop/close, clean shutdown
```
Wires ThreadedCapture -> DetectionEngine -> StateMachine ->
AlertManager -> AsyncEventLogger. Live sources process the latest
frame (skipped counted); file sources process every frame with capture
backpressure. Processed frames are renumbered sequentially for the
logic stage so frame skipping cannot reset streaks via frame_id gaps.
UI hooks: `on_frame(annotated, stats, state, raw)`,
`on_event(event, actions)`; hook failures never crash the pipeline.

## Threading / concurrency notes

- `capture_frames` should run on its own thread (or process) so a slow detection or alerting step never stalls the camera read — this is the mechanism behind the "never block the frame-ingestion loop" rule in `AGENTS.md`.
- Calls into `alerting/` and `storage/` triggered by a `StateEvent` should be dispatched off the main loop (a queue, a background thread, or `asyncio.create_task`) rather than run inline inside `update_state`'s caller.

## How this fits with the other files

- Change the *shape* of a contract above → note why in `MEMORY.md`.
- Change *what a stage does* conceptually → that's a `PLAN.md` change, not just this file.
- This file doesn't track build order — that's `PHASES.md`.
