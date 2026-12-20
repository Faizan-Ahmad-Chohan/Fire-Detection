"""Stage 1: Input & Ingestion (Phase 2).

capture_frames(source) yields downscaled (640x480), timestamped Frames
from a webcam, IP camera, or video file, all through the same
cv2.VideoCapture interface (ARCHITECTURE.md).

Source parsing:
    "webcam"        -> camera index 0
    "0", "1", ...   -> camera index
    "rtsp://..." / "http://..." / "https://..." -> IP camera URL
    anything else   -> path to a video file (must exist)

ThreadedCapture runs capture_frames on a producer thread feeding a
bounded FrameRingBuffer (drop-oldest), so a slow downstream stage can
never stall the camera read and memory stays bounded.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from typing import Iterator, Optional, Union

import cv2

from contracts import Frame
from ingestion.buffer import FrameRingBuffer

FRAME_WIDTH = 640
FRAME_HEIGHT = 480
DEFAULT_BUFFER_SIZE = 30
# Live sources (webcam/IP): tolerate brief read hiccups, then fail cleanly
# instead of hanging forever. Video files simply end at EOF.
MAX_CONSECUTIVE_READ_FAILURES = 30



def redact_source(source) -> str:
    """Source label safe to print: URL userinfo (credentials) removed."""
    text = str(source)
    if "://" in text and "@" in text:
        scheme, rest = text.split("://", 1)
        host = rest.rsplit("@", 1)[-1]
        return f"{scheme}://***@{host}"
    return text


class CaptureError(RuntimeError):
    """Raised when a source cannot be opened or stops delivering frames."""


def parse_source(source: Union[str, int]) -> tuple[Union[int, str], str]:
    """Return (value for cv2.VideoCapture, kind) where kind is one of
    'webcam', 'ip_camera', 'file'. Raises CaptureError for a missing file."""
    if isinstance(source, int):
        return source, "webcam"
    text = str(source).strip()
    if text.lower() == "webcam":
        return 0, "webcam"
    if text.isdigit():
        return int(text), "webcam"
    if text.lower().startswith(("rtsp://", "http://", "https://")):
        return text, "ip_camera"
    if not os.path.isfile(text):
        raise CaptureError(
            f"Video file not found: {text!r}. Pass 'webcam', a camera "
            "index like '0', an rtsp/http IP camera URL, or an existing "
            "video file path."
        )
    return text, "file"


def _downscale(image):
    """Resize once, here in ingestion, to 640x480 BGR."""
    height, width = image.shape[:2]
    if (width, height) == (FRAME_WIDTH, FRAME_HEIGHT):
        return image
    interpolation = (
        cv2.INTER_AREA
        if width > FRAME_WIDTH or height > FRAME_HEIGHT
        else cv2.INTER_LINEAR
    )
    return cv2.resize(
        image, (FRAME_WIDTH, FRAME_HEIGHT), interpolation=interpolation
    )


def _open_capture(value, kind):
    """Open a VideoCapture, preferring DirectShow for Windows webcams.

    OpenCV's default Windows backend (MSMF) fails on some laptops with
    OnReadSample errors (-1072875772) even when the camera works in other
    apps; DirectShow (CAP_DSHOW) is the reliable path for local webcams.
    Falls back to the default backend if DirectShow cannot open it.
    """
    if kind == "webcam" and sys.platform.startswith("win"):
        cap = cv2.VideoCapture(value, cv2.CAP_DSHOW)
        if cap.isOpened():
            return cap
        cap.release()
    return cv2.VideoCapture(value)


def capture_frames(
    source: Union[str, int], max_frames: Optional[int] = None
) -> Iterator[Frame]:
    """Yield downscaled, timestamped frames from webcam/IP camera/file.

    frame_id increases monotonically from 0; timestamps are unix epoch
    seconds and strictly increasing. The VideoCapture is always released,
    including when the consumer stops early (generator close).
    Raises CaptureError if the source cannot be opened, or a live source
    stops delivering frames.
    """
    value, kind = parse_source(source)
    cap = _open_capture(value, kind)
    if not cap.isOpened():
        cap.release()
        raise CaptureError(
            f"Could not open source {redact_source(source)!r} ({kind}). "
            + (
                "Check the camera is connected and not in use by another app."
                if kind == "webcam"
                else "Check the URL/path and that the source is reachable."
            )
        )
    frame_id = 0
    failures = 0
    last_timestamp = 0.0
    try:
        while max_frames is None or frame_id < max_frames:
            ok, image = cap.read()
            if not ok or image is None:
                if kind == "file":
                    break  # EOF: normal end of a video file
                failures += 1
                if failures >= MAX_CONSECUTIVE_READ_FAILURES:
                    raise CaptureError(
                        f"Source {redact_source(source)!r} ({kind}) stopped delivering "
                        f"frames after {frame_id} frames."
                    )
                time.sleep(0.01)
                continue
            failures = 0
            timestamp = time.time()
            if timestamp <= last_timestamp:
                timestamp = last_timestamp + 1e-6
            last_timestamp = timestamp
            yield Frame(
                image=_downscale(image),
                timestamp=timestamp,
                frame_id=frame_id,
            )
            frame_id += 1
    finally:
        cap.release()


class ThreadedCapture:
    """Producer thread: capture_frames -> bounded FrameRingBuffer.

    Usage:
        with ThreadedCapture("webcam") as capture:
            for frame in capture.frames():
                ...
    """

    def __init__(
        self,
        source: Union[str, int],
        buffer_size: int = DEFAULT_BUFFER_SIZE,
        max_frames: Optional[int] = None,
    ) -> None:
        self.source = source
        self.max_frames = max_frames
        # File sources are not real-time: apply backpressure instead of
        # dropping frames when downstream inference is slower (Phase 7).
        # Live sources keep drop-oldest so capture never stalls.
        try:
            _, self.kind = parse_source(source)
        except CaptureError:
            self.kind = "file"  # producer will surface the real error
        self.block_when_full = self.kind == "file"
        self.buffer = FrameRingBuffer(maxsize=buffer_size)
        self.error: Optional[BaseException] = None
        self.produced = 0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> "ThreadedCapture":
        if self._thread is not None:
            raise RuntimeError("ThreadedCapture already started")
        self._thread = threading.Thread(
            target=self._produce, name="frame-capture", daemon=True
        )
        self._thread.start()
        return self

    def _produce(self) -> None:
        try:
            for frame in capture_frames(self.source, max_frames=self.max_frames):
                if self._stop.is_set():
                    break
                if self.block_when_full:
                    if not self.buffer.put_blocking(frame):
                        break  # buffer closed during shutdown
                else:
                    self.buffer.put(frame)
                self.produced += 1
        except BaseException as exc:  # surfaced to the consumer in frames()
            self.error = exc
        finally:
            self.buffer.close()

    def frames(self, timeout: float = 5.0) -> Iterator[Frame]:
        """Yield frames from the buffer until the source ends or stop().

        Raises CaptureError if the producer failed (e.g. camera missing)
        or no frame arrives within `timeout` seconds while running.
        """
        if self._thread is None:
            self.start()
        while True:
            frame = self.buffer.get(timeout=timeout)
            if frame is not None:
                yield frame
                continue
            if self.buffer.closed and len(self.buffer) == 0:
                break
            if self.error is not None:
                break
            raise CaptureError(
                f"No frame from source {redact_source(self.source)!r} within {timeout}s."
            )
        if self.error is not None:
            raise CaptureError(str(self.error)) from self.error

    def next_frame(self, timeout: float = 5.0, latest: bool = False):
        """Return (frame, skipped) or (None, 0) at EOF; raise CaptureError
        on producer failure / no frame within timeout while running.

        latest=True drains to the freshest frame (live sources, Phase 7
        frame skipping); latest=False is strict FIFO (files).
        """
        if self._thread is None:
            self.start()
        if latest:
            frame, skipped = self.buffer.get_latest(timeout=timeout)
        else:
            frame, skipped = self.buffer.get(timeout=timeout), 0
        if frame is not None:
            return frame, skipped
        if self.error is not None:
            raise CaptureError(str(self.error)) from self.error
        if self.buffer.closed and len(self.buffer) == 0:
            return None, 0
        raise CaptureError(
            f"No frame from source {redact_source(self.source)!r} within {timeout}s."
        )

    def stop(self) -> None:
        self._stop.set()
        self.buffer.close()
        if self._thread is not None:
            self._thread.join(timeout=5.0)

    def stats(self) -> dict:
        result = self.buffer.stats()
        result["produced"] = self.produced
        result["error"] = str(self.error) if self.error else None
        return result

    def __enter__(self) -> "ThreadedCapture":
        return self.start()

    def __exit__(self, *exc_info) -> None:
        self.stop()
