"""Phase 7: Integration — the full pipeline wired together.

    ingestion (ThreadedCapture) -> detection (DetectionEngine)
        -> logic (StateMachine) -> alerting (AlertManager)
        -> storage (AsyncEventLogger)

Design decisions (logged in MEMORY.md, Phase 7):

- **Live vs file frame policy.** Webcam/IP sources are real-time: if
  inference is slower than capture, the pipeline processes the *latest*
  frame and counts the skipped ones (never a stale backlog). Video
  files are not real-time, so every frame is processed in order and
  capture applies backpressure instead of dropping evidence.
- **Processed-frame renumbering (stage-boundary fix).** The Phase 4
  state machine resets partial streaks on frame_id gaps ("consecutive"
  must mean consecutive). Frame skipping would therefore make ALARM
  unreachable on a live source. The pipeline renumbers *processed*
  frames sequentially for the logic stage, so the 10-frame rule counts
  10 consecutive processed frames; the >5s timestamp-gap reset still
  applies. Original frame_ids are kept in stats/debug output.
- **Never block capture.** Capture runs on its own thread into the ring
  buffer; alerting dispatches sound/notification on daemon threads;
  storage writes via AsyncEventLogger's queue thread. The pipeline
  loop itself only does inference + logic + dispatch.
- **Clean shutdown** on Ctrl+C, file EOF, max_frames reached, stop()
  (GUI Stop button / window close), or capture failure: capture
  stopped, alarm silenced, pending log writes flushed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from contracts import Detection, DetectionResult, Frame, StateEvent
from ingestion.capture import CaptureError, ThreadedCapture, parse_source


@dataclass
class PipelineStats:
    processed: int = 0
    skipped: int = 0          # drained by latest-frame policy
    dropped: int = 0          # ring-buffer drop-oldest overflow
    produced: int = 0         # frames capture delivered
    fire_detections: int = 0
    smoke_detections: int = 0
    raw_detections: int = 0
    inference_seconds: float = 0.0
    elapsed_seconds: float = 0.0
    final_state: str = "NORMAL"
    transitions: list = field(default_factory=list)  # last 200 StateEvents
    transition_count: int = 0
    frame_errors: int = 0  # per-frame detector/logic failures survived
    stopped_reason: str = ""

    @property
    def fps(self) -> float:
        return self.processed / self.elapsed_seconds if self.elapsed_seconds else 0.0

    @property
    def inference_ms(self) -> float:
        if not self.processed:
            return 0.0
        return self.inference_seconds / self.processed * 1000.0

    def summary(self) -> str:
        return (
            f"Processed: {self.processed} frames "
            f"(skipped {self.skipped}, buffer-dropped {self.dropped}, "
            f"captured {self.produced})\n"
            f"Detections: fire={self.fire_detections} "
            f"smoke={self.smoke_detections} raw={self.raw_detections}\n"
            f"Pipeline FPS: {self.fps:.1f}  "
            f"Inference: {self.inference_ms:.1f} ms/frame\n"
            f"Final state: {self.final_state}  "
            f"Transitions: {self.transition_count}"
            + (f"  Stopped: {self.stopped_reason}" if self.stopped_reason else "")
        )


def annotate_frame(image, raw_detections, state: str):
    """Copy of the frame with detection boxes + labels drawn (UI/evidence)."""
    import cv2

    annotated = image.copy()
    for det in raw_detections or []:
        x, y, w, h = (int(v) for v in det.bbox)
        signal = getattr(det, "signal_type", None)
        if signal == "fire":
            color = (0, 0, 255)
        elif signal == "smoke":
            color = (0, 165, 255)
        else:
            color = (0, 200, 0)
        label = getattr(det, "class_name", signal or "?")
        cv2.rectangle(annotated, (x, y), (x + w, y + h), color, 2)
        cv2.putText(annotated, f"{label} {det.confidence:.2f}",
                    (x, max(0, y - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, color, 2)
    return annotated


class FireDetectionPipeline:
    """Wires all stages; injectable components for tests.

    detector: object with run_inference_debug(frame) -> [RawDetection]
    (DetectionEngine) or run_inference(frame) -> DetectionResult.
    capture_factory: callable(source) -> capture with next_frame()/stop()/
    stats() (ThreadedCapture by default; stubs in tests).
    on_frame(annotated_image, stats, state, raw_detections): UI hook.
    on_event(event, actions): UI/history hook, called after alert+log.
    """

    def __init__(
        self,
        source="webcam",
        detector=None,
        state_machine=None,
        alert_manager=None,
        event_logger=None,       # AsyncEventLogger or EventStore-like
        max_frames: Optional[int] = None,
        buffer_size: int = 30,
        skip_to_latest: Optional[bool] = None,  # None = auto by source kind
        on_frame: Optional[Callable] = None,
        on_event: Optional[Callable] = None,
        printer: Callable[[str], None] = print,
        stats_interval: float = 5.0,
        debug_raw: bool = False,
        capture_factory: Optional[Callable] = None,
        frame_timeout: float = 10.0,
    ) -> None:
        self.source = source
        self.detector = detector
        self.state_machine = state_machine
        self.alert_manager = alert_manager
        self.event_logger = event_logger
        self.max_frames = max_frames
        self.buffer_size = buffer_size
        self.on_frame = on_frame
        self.on_event = on_event
        self.printer = printer
        self.stats_interval = stats_interval
        self.debug_raw = debug_raw
        self.capture_factory = capture_factory
        self.frame_timeout = frame_timeout
        if skip_to_latest is None:
            try:
                _, kind = parse_source(source)
            except CaptureError:
                kind = "file"
            skip_to_latest = kind != "file"
        self.skip_to_latest = skip_to_latest
        self.stats = PipelineStats()
        self._stop_requested = False
        self._capture = None

    # -- lifecycle -----------------------------------------------------------

    def stop(self) -> None:
        """Request clean shutdown (GUI Stop/close, tests)."""
        self._stop_requested = True

    @property
    def state(self) -> str:
        return self.state_machine.state if self.state_machine else "NORMAL"

    def _make_capture(self):
        if self.capture_factory is not None:
            return self.capture_factory(self.source)
        return ThreadedCapture(self.source, buffer_size=self.buffer_size)

    def _detect(self, frame: Frame):
        """Return (raw_detections, DetectionResult with processed seq id)."""
        seq = self.stats.processed  # sequential id for the logic stage
        if hasattr(self.detector, "run_inference_debug"):
            raw = list(self.detector.run_inference_debug(frame))
            detections = [
                Detection(signal_type=d.signal_type, confidence=d.confidence,
                          bbox=d.bbox)
                for d in raw if getattr(d, "signal_type", None) in ("fire", "smoke")
            ]
        else:
            result = self.detector.run_inference(frame)
            detections = list(result.detections)
            raw = detections
        return raw, DetectionResult(frame_id=seq, timestamp=frame.timestamp,
                                    detections=detections)

    def _handle_event(self, event: StateEvent, frame: Frame, result) -> None:
        actions: list[str] = []
        if self.alert_manager is not None:
            actions = self.alert_manager.handle_state_event(event)
        if self.event_logger is not None:
            kwargs = dict(frame=frame.image.copy(), actions=actions,
                          detections=result.detections)
            if hasattr(self.event_logger, "submit"):  # AsyncEventLogger
                self.event_logger.submit(event, **kwargs)
            else:  # synchronous store (tests)
                self.event_logger.log_event(event, **kwargs)
        self.stats.transition_count += 1
        self.stats.transitions = (self.stats.transitions + [event])[-200:]
        if self.on_event is not None:
            try:
                self.on_event(event, actions)
            except Exception:
                pass  # UI hook must never crash the pipeline

    def run(self) -> PipelineStats:
        if self.detector is None:
            from detection.engine import DetectionEngine

            self.detector = DetectionEngine()
        if self.state_machine is None:
            from logic.state_machine import StateMachine

            self.state_machine = StateMachine.from_env()
        if self.alert_manager is None:
            from alerting.alerts import AlertConfig, AlertManager

            self.alert_manager = AlertManager(config=AlertConfig.from_env())
        if self.event_logger is None:
            from storage.events import AsyncEventLogger

            self.event_logger = AsyncEventLogger()

        capture = self._make_capture()
        self._capture = capture
        started = time.perf_counter()
        last_stats_print = started
        reason = "source ended"
        try:
            capture.start()
            while not self._stop_requested:
                if (self.max_frames is not None
                        and self.stats.processed >= self.max_frames):
                    reason = f"max_frames={self.max_frames} reached"
                    break
                frame, skipped = capture.next_frame(
                    timeout=self.frame_timeout, latest=self.skip_to_latest)
                if frame is None:
                    reason = "source ended (EOF)"
                    break
                self.stats.skipped += skipped

                t0 = time.perf_counter()
                try:
                    raw, result = self._detect(frame)
                except Exception as exc:
                    # One corrupt frame / inference failure must not end
                    # fire watch (Phase 8 fresh-eyes). Count and continue;
                    # sustained failure surfaces via stats.frame_errors.
                    self.stats.frame_errors += 1
                    self.stats.processed += 1
                    if self.stats.frame_errors <= 3 or \
                            self.stats.frame_errors % 100 == 0:
                        self.printer(
                            f"WARNING: detection failed on frame "
                            f"{frame.frame_id} ({type(exc).__name__}: {exc}); "
                            f"continuing ({self.stats.frame_errors} errors)")
                    continue
                self.stats.inference_seconds += time.perf_counter() - t0
                self.stats.processed += 1
                self.stats.raw_detections += len(raw)
                self.stats.fire_detections += sum(
                    1 for d in result.detections if d.signal_type == "fire")
                self.stats.smoke_detections += sum(
                    1 for d in result.detections if d.signal_type == "smoke")
                if self.debug_raw and raw:
                    detail = ", ".join(
                        f"{getattr(d, 'class_name', d.signal_type)} "
                        f"{d.confidence:.2f}" for d in raw)
                    self.printer(f"frame {frame.frame_id}: {detail}")

                try:
                    event = self.state_machine.update_state(
                        result, frame=frame.image)
                    if event is not None:
                        self._handle_event(event, frame, result)
                except Exception as exc:
                    self.stats.frame_errors += 1
                    self.printer(
                        f"WARNING: logic/alert/log failed on frame "
                        f"{frame.frame_id} ({type(exc).__name__}: {exc}); "
                        f"continuing")

                if self.on_frame is not None:
                    try:
                        self.stats.elapsed_seconds = time.perf_counter() - started
                        self.on_frame(
                            annotate_frame(frame.image, raw, self.state),
                            self.stats, self.state, raw)
                    except Exception:
                        pass  # UI must never crash the pipeline

                now = time.perf_counter()
                if (self.stats_interval and self.on_frame is None
                        and now - last_stats_print >= self.stats_interval):
                    last_stats_print = now
                    self.stats.elapsed_seconds = now - started
                    self.printer(
                        f"[{self.state}] processed={self.stats.processed} "
                        f"fps={self.stats.fps:.1f} "
                        f"skipped={self.stats.skipped} "
                        f"fire={self.stats.fire_detections} "
                        f"smoke={self.stats.smoke_detections} "
                        f"raw={self.stats.raw_detections}")
            else:
                reason = "stop requested"
            if self._stop_requested:
                reason = "stop requested"
        except KeyboardInterrupt:
            reason = "Ctrl+C"
        finally:
            self.stats.elapsed_seconds = time.perf_counter() - started
            self.stats.final_state = self.state
            self.stats.stopped_reason = reason
            try:
                capture_stats = capture.stats()
                self.stats.dropped = capture_stats.get("dropped", 0)
                self.stats.produced = capture_stats.get("produced", 0)
                # Buffer-level skipped already counted via next_frame;
                # keep the larger accounting if a stub reports its own.
                self.stats.skipped = max(
                    self.stats.skipped, capture_stats.get("skipped", 0))
            except Exception:
                pass
            try:
                capture.stop()
            except Exception:
                pass
            if self.alert_manager is not None:
                try:
                    self.alert_manager.stop()
                except Exception:
                    pass
            if self.event_logger is not None:
                try:
                    if hasattr(self.event_logger, "close"):
                        self.event_logger.close()  # flushes pending writes
                    elif hasattr(self.event_logger, "flush"):
                        self.event_logger.flush()
                except Exception:
                    pass
        return self.stats
