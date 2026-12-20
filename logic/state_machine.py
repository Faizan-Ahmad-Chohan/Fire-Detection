"""NORMAL -> WARNING -> ALARM state machine stub (Phase 4).

Deliberate anti-false-positive tuning from PLAN.md — do not change
silently (see AGENTS.md):
- candidate detection: confidence > 0.55
- real signal: >= 10 consecutive candidate frames
"""

from __future__ import annotations

from typing import Optional

from contracts import DetectionResult, StateEvent

CONFIDENCE_THRESHOLD = 0.55
CONSECUTIVE_FRAMES_REQUIRED = 10


def update_state(result: DetectionResult) -> Optional[StateEvent]:
    """Apply the confidence threshold and consecutive-frame rule and
    update the state machine. Returns a StateEvent only on an actual
    state change. Not implemented yet (Phase 4)."""
    raise NotImplementedError("update_state is implemented in Phase 4")
