"""Video capture stub. Implemented in Phase 2 (Input & Ingestion)."""

from __future__ import annotations

from typing import Iterator

from contracts import Frame


def capture_frames(source: str) -> Iterator[Frame]:
    """Yield downscaled (640x480), timestamped frames from a webcam,
    IP camera, or video file. Not implemented yet (Phase 2)."""
    raise NotImplementedError("capture_frames is implemented in Phase 2")
    yield  # pragma: no cover - makes this a generator function
