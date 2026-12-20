"""Stage 1: Input & Ingestion (Phase 2).

Interface (ARCHITECTURE.md):
    capture_frames(source) -> Iterator[Frame]
"""

from ingestion.buffer import FrameRingBuffer
from ingestion.capture import CaptureError, ThreadedCapture, capture_frames

__all__ = ["FrameRingBuffer", "CaptureError", "ThreadedCapture", "capture_frames"]
