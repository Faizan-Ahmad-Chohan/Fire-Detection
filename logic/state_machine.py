"""Stage 3: Temporal Filtering & Decision Logic (Phase 4).

The NORMAL -> WARNING -> ALARM state machine lives here and nowhere else
(see AGENTS.md). Locked anti-false-positive tuning from PLAN.md — do not
change silently:
- candidate detection: confidence > 0.55 (strictly greater)
- real signal: >= 10 consecutive candidate frames

Design decisions (logged in MEMORY.md, Phase 4):
- Fire and smoke run as PARALLEL per-signal streaks/states feeding ONE
  overall state (the most severe of the two). A StateEvent is emitted
  only when the overall state changes.
- WARNING: a signal has 1..9 consecutive qualifying frames. A single
  non-qualifying frame breaks the streak and returns that signal to
  NORMAL immediately (reset-on-break).
- ALARM: a signal reaches >=10 consecutive qualifying frames.
- Cool-down: an ALARM signal returns to NORMAL only after 30 consecutive
  clear (non-qualifying) frames, so borderline footage cannot flap the
  alarm on/off. A qualifying frame during cool-down resets the clear
  counter and the alarm stays on.
- Frame gaps: if frame_id jumps (dropped frames) or the timestamp gap
  exceeds max_frame_gap_seconds, partial WARNING streaks reset before
  the current frame is evaluated — "consecutive" must mean consecutive.
  An ALARM signal is unaffected by gaps; its cool-down counts processed
  clear frames.

Thresholds are configurable (constructor args or FIRE_* env vars) but
the defaults are the locked PLAN.md values; changing a default requires
a MEMORY.md entry, per AGENTS.md.
"""

from __future__ import annotations

import os
from typing import Optional

from contracts import DetectionResult, StateEvent

CONFIDENCE_THRESHOLD = 0.55
CONSECUTIVE_FRAMES_REQUIRED = 10
COOLDOWN_CLEAR_FRAMES = 30
MAX_FRAME_GAP_SECONDS = 5.0

SIGNALS = ("fire", "smoke")
_SEVERITY = {"NORMAL": 0, "WARNING": 1, "ALARM": 2}


class _SignalState:
    __slots__ = ("state", "streak", "clear_streak", "last_confidence")

    def __init__(self) -> None:
        self.state = "NORMAL"
        self.streak = 0          # consecutive qualifying frames
        self.clear_streak = 0    # consecutive clear frames while ALARM
        self.last_confidence = 0.0


class StateMachine:
    """Temporal filter + NORMAL/WARNING/ALARM decision logic."""

    def __init__(
        self,
        confidence_threshold: float = CONFIDENCE_THRESHOLD,
        consecutive_required: int = CONSECUTIVE_FRAMES_REQUIRED,
        cooldown_clear_frames: int = COOLDOWN_CLEAR_FRAMES,
        max_frame_gap_seconds: float = MAX_FRAME_GAP_SECONDS,
    ) -> None:
        if not 0.0 <= confidence_threshold < 1.0:
            raise ValueError("confidence_threshold must be in [0, 1)")
        if consecutive_required < 1:
            raise ValueError("consecutive_required must be >= 1")
        if cooldown_clear_frames < 1:
            raise ValueError("cooldown_clear_frames must be >= 1")
        if max_frame_gap_seconds <= 0:
            raise ValueError("max_frame_gap_seconds must be > 0")
        self.confidence_threshold = confidence_threshold
        self.consecutive_required = consecutive_required
        self.cooldown_clear_frames = cooldown_clear_frames
        self.max_frame_gap_seconds = max_frame_gap_seconds
        self._signals = {name: _SignalState() for name in SIGNALS}
        self._state = "NORMAL"
        self._last_frame_id: Optional[int] = None
        self._last_timestamp: Optional[float] = None

    @classmethod
    def from_env(cls) -> "StateMachine":
        """Build from FIRE_* env vars, falling back to locked defaults."""
        return cls(
            confidence_threshold=float(
                os.environ.get("FIRE_CONFIDENCE_THRESHOLD", CONFIDENCE_THRESHOLD)
            ),
            consecutive_required=int(
                os.environ.get(
                    "FIRE_CONSECUTIVE_FRAMES", CONSECUTIVE_FRAMES_REQUIRED
                )
            ),
            cooldown_clear_frames=int(
                os.environ.get("FIRE_COOLDOWN_FRAMES", COOLDOWN_CLEAR_FRAMES)
            ),
            max_frame_gap_seconds=float(
                os.environ.get("FIRE_MAX_FRAME_GAP_SECONDS", MAX_FRAME_GAP_SECONDS)
            ),
        )

    @property
    def state(self) -> str:
        """Overall state: most severe per-signal state."""
        return self._state

    def signal_state(self, signal: str) -> str:
        return self._signals[signal].state

    def streak(self, signal: str) -> int:
        return self._signals[signal].streak

    def reset(self) -> None:
        self._signals = {name: _SignalState() for name in SIGNALS}
        self._state = "NORMAL"
        self._last_frame_id = None
        self._last_timestamp = None

    def _qualifying_confidence(self, result: DetectionResult, signal: str):
        """Highest confidence for `signal` if it qualifies (> threshold)."""
        best = None
        for det in result.detections:
            if det.signal_type != signal:
                continue
            if det.confidence > self.confidence_threshold:
                if best is None or det.confidence > best:
                    best = det.confidence
        return best

    def _apply_gap_reset(self, result: DetectionResult) -> None:
        gap = False
        if self._last_frame_id is not None and result.frame_id != self._last_frame_id + 1:
            gap = True
        if (
            self._last_timestamp is not None
            and result.timestamp - self._last_timestamp > self.max_frame_gap_seconds
        ):
            gap = True
        if gap:
            for sig in self._signals.values():
                if sig.state == "WARNING":
                    sig.state = "NORMAL"
                    sig.streak = 0

    def update_state(
        self, result: DetectionResult, frame=None
    ) -> Optional[StateEvent]:
        """Apply threshold + consecutive-frame rule for one frame.

        Returns a StateEvent only when the overall state changes.
        `frame` (optional image array) is attached to WARNING/ALARM
        events for evidence saving (Phase 6).
        """
        pre_gap_states = {n: s.state for n, s in self._signals.items()}
        self._apply_gap_reset(result)
        previous_overall = self._state
        changed: list[tuple[str, float]] = []  # (signal, confidence)

        for name in SIGNALS:
            sig = self._signals[name]
            confidence = self._qualifying_confidence(result, name)
            before = pre_gap_states[name]
            if confidence is not None:
                sig.streak += 1
                sig.clear_streak = 0
                sig.last_confidence = confidence
                if sig.streak >= self.consecutive_required:
                    sig.state = "ALARM"
                elif sig.state == "NORMAL":
                    sig.state = "WARNING"
                # WARNING stays WARNING; ALARM stays ALARM.
            else:
                sig.streak = 0
                if sig.state == "WARNING":
                    sig.state = "NORMAL"
                    sig.clear_streak = 0
                elif sig.state == "ALARM":
                    sig.clear_streak += 1
                    if sig.clear_streak >= self.cooldown_clear_frames:
                        sig.state = "NORMAL"
                        sig.clear_streak = 0
            if sig.state != before:
                changed.append((name, confidence if confidence is not None else 0.0))

        self._last_frame_id = result.frame_id
        self._last_timestamp = result.timestamp
        self._state = max(
            (s.state for s in self._signals.values()), key=_SEVERITY.__getitem__
        )

        if self._state == previous_overall:
            return None

        # Attribute the transition to the changed signal with the most
        # severe new state, then highest confidence.
        if changed:
            trigger, confidence = max(
                changed,
                key=lambda item: (
                    _SEVERITY[self._signals[item[0]].state],
                    item[1],
                ),
            )
        else:  # overall changed via gap reset only
            trigger, confidence = SIGNALS[0], 0.0
        return StateEvent(
            timestamp=result.timestamp,
            signal_type=trigger,
            new_state=self._state,
            confidence=confidence,
            frame=frame if self._state in ("WARNING", "ALARM") else None,
            previous_state=previous_overall,
            streak=self._signals[trigger].streak,
        )


_default_machine: Optional[StateMachine] = None


def update_state(result: DetectionResult, frame=None) -> Optional[StateEvent]:
    """Module-level interface from ARCHITECTURE.md (shared default machine)."""
    global _default_machine
    if _default_machine is None:
        _default_machine = StateMachine.from_env()
    return _default_machine.update_state(result, frame=frame)


def reset_state() -> None:
    """Reset the shared default machine (tests / pipeline restart)."""
    global _default_machine
    _default_machine = None
