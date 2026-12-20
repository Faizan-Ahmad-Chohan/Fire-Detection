"""Shared data contracts between pipeline stages (see ARCHITECTURE.md).

Phase 1: definitions only. No pipeline logic lives here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:  # avoid importing numpy just to define the contracts
    import numpy as np


@dataclass
class Frame:
    """Stage 1 -> Stage 2: one downscaled, timestamped video frame."""

    image: "np.ndarray"  # BGR, 640x480, after downscaling
    timestamp: float  # unix epoch seconds
    frame_id: int  # monotonically increasing counter


@dataclass
class Detection:
    """One fire or smoke detection within a frame."""

    signal_type: str  # "fire" or "smoke"
    confidence: float
    bbox: tuple[int, int, int, int]  # x, y, w, h in frame coordinates


@dataclass
class DetectionResult:
    """Stage 2 -> Stage 3: all detections for one frame (may be empty)."""

    frame_id: int
    timestamp: float
    detections: list[Detection]


@dataclass
class StateEvent:
    """Stage 3 -> Stage 4: emitted only when the state actually changes."""

    timestamp: float
    signal_type: str  # "fire" or "smoke"
    new_state: str  # "NORMAL" | "WARNING" | "ALARM"
    confidence: float  # confidence of the triggering detection
    frame: Optional["np.ndarray"] = None  # attached on WARNING/ALARM for evidence
    previous_state: str = "NORMAL"  # overall state before this transition (Phase 4)
    streak: int = 0  # consecutive qualifying frames of the triggering signal
