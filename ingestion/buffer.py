"""Bounded ring buffer between capture and downstream stages.

Policy: fixed maximum size, drop-oldest when full. Capture must never
block waiting for a slow consumer (AGENTS.md: never block the
frame-ingestion loop), and memory must never grow unbounded, so when
the buffer is full the oldest frame is discarded and counted.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Optional

from contracts import Frame


class FrameRingBuffer:
    """Thread-safe bounded FIFO of Frames with drop-oldest overflow."""

    def __init__(self, maxsize: int = 30) -> None:
        if maxsize <= 0:
            raise ValueError("maxsize must be positive")
        self.maxsize = maxsize
        self._items: deque[Frame] = deque()
        self._cond = threading.Condition()
        self._closed = False
        self.dropped = 0
        self.skipped = 0  # frames drained by get_latest() (Phase 7)
        self.put_count = 0
        self.get_count = 0

    def put(self, frame: Frame) -> None:
        """Add a frame, dropping the oldest one if the buffer is full."""
        with self._cond:
            if self._closed:
                raise ValueError("cannot put into a closed FrameRingBuffer")
            while len(self._items) >= self.maxsize:
                self._items.popleft()
                self.dropped += 1
            self._items.append(frame)
            self.put_count += 1
            self._cond.notify()

    def get(self, timeout: Optional[float] = None) -> Optional[Frame]:
        """Return the oldest frame, or None on timeout / closed+empty."""
        with self._cond:
            deadline = None if timeout is None else time.monotonic() + timeout
            while not self._items and not self._closed:
                remaining = (None if deadline is None
                             else deadline - time.monotonic())
                if remaining is not None and remaining <= 0:
                    break
                self._cond.wait(timeout=remaining)
            if self._items:
                self.get_count += 1
                frame = self._items.popleft()
                self._cond.notify_all()
                return frame
            return None

    def put_blocking(self, frame: Frame) -> bool:
        """Add a frame, waiting for space instead of dropping (Phase 7).

        Used for video-file sources, where capture is not real-time and
        dropping frames would lose evidence. Returns False if the buffer
        was closed while waiting (shutdown).
        """
        with self._cond:
            while len(self._items) >= self.maxsize and not self._closed:
                self._cond.wait(timeout=0.5)
            if self._closed:
                return False
            self._items.append(frame)
            self.put_count += 1
            self._cond.notify_all()
            return True

    def get_latest(self, timeout: Optional[float] = None):
        """Return (newest frame, skipped_count), draining older frames.

        Phase 7 live mode: if inference is slower than capture, process
        the freshest frame instead of working through a stale backlog.
        Drained frames are counted in `skipped` (and returned) so the
        loss is accounted, never silent. (None, 0) on timeout/closed.
        """
        with self._cond:
            deadline = None if timeout is None else time.monotonic() + timeout
            while not self._items and not self._closed:
                remaining = (None if deadline is None
                             else deadline - time.monotonic())
                if remaining is not None and remaining <= 0:
                    break
                self._cond.wait(timeout=remaining)
            if not self._items:
                return None, 0
            skipped = len(self._items) - 1
            frame = self._items[-1]
            self._items.clear()
            self.skipped += skipped
            self.get_count += 1
            self._cond.notify_all()  # space for a blocking producer
            return frame, skipped

    def close(self) -> None:
        """Mark closed; consumers drain remaining frames then get None."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    @property
    def closed(self) -> bool:
        with self._cond:
            return self._closed

    def __len__(self) -> int:
        with self._cond:
            return len(self._items)

    def stats(self) -> dict:
        with self._cond:
            return {
                "maxsize": self.maxsize,
                "size": len(self._items),
                "put": self.put_count,
                "get": self.get_count,
                "dropped": self.dropped,
                "skipped": self.skipped,
                "closed": self._closed,
            }
