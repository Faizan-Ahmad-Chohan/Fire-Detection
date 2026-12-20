"""YOLO inference stub. Implemented in Phase 3 (AI & CV Engine).

Model weights are downloaded/loaded in Phase 3, not Phase 1.
"""

from __future__ import annotations

from contracts import DetectionResult, Frame


def run_inference(frame: Frame) -> DetectionResult:
    """Pre-process the frame, run the local YOLO model, and return
    fire/smoke detections. Not implemented yet (Phase 3)."""
    raise NotImplementedError("run_inference is implemented in Phase 3")
