"""Bounded ring buffer between capture and downstream stages.

Policy: fixed maximum size, drop-oldest when full. Capture must never
block waiting for a slow consumer (AGENTS.md: never block the
frame-ingestion loop), and memory must never grow unbounded, so when
the buffer is full the oldest frame is discarded and counted.
"""

from __future__ import annotations

import threading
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
            if not self._items and not self._closed:
                self._cond.wait(timeout=timeout)
            if self._items:
                self.get_count += 1
                return self._items.popleft()
            return None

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
                "closed": self._closed,
            }
