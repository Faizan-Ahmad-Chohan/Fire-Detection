"""Phase 2 ingestion tests: synthetic video file through the real interface.

Webcam capture cannot run in CI/VM (no camera); it uses the identical
cv2.VideoCapture path as the file source and is verified on the user's
laptop with: python main.py --source webcam --ingest-check --max-frames 90
"""

import cv2
import numpy as np
import pytest

from contracts import Frame
from ingestion.buffer import FrameRingBuffer
from ingestion.capture import (
    CaptureError,
    ThreadedCapture,
    capture_frames,
    parse_source,
)


@pytest.fixture(scope="module")
def synthetic_video(tmp_path_factory):
    """1280x720 MP4, 60 frames, moving bright rectangle (known content)."""
    path = tmp_path_factory.mktemp("video") / "synthetic.mp4"
    writer = cv2.VideoWriter(
        str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (1280, 720)
    )
    assert writer.isOpened()
    for i in range(60):
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        x = 10 + i * 15
        cv2.rectangle(image, (x, 300), (x + 120, 420), (0, 165, 255), -1)
        writer.write(image)
    writer.release()
    return str(path)


def test_parse_source_kinds():
    assert parse_source("webcam") == (0, "webcam")
    assert parse_source("1") == (1, "webcam")
    assert parse_source("rtsp://192.168.1.10/stream")[1] == "ip_camera"
    with pytest.raises(CaptureError, match="not found"):
        parse_source("does/not/exist.mp4")


def test_file_capture_downscales_and_orders(synthetic_video):
    frames = list(capture_frames(synthetic_video))
    assert len(frames) == 60
    for frame in frames:
        assert frame.image.shape == (480, 640, 3)
    assert [f.frame_id for f in frames] == list(range(60))
    timestamps = [f.timestamp for f in frames]
    assert all(b > a for a, b in zip(timestamps, timestamps[1:]))
    # Known content: bright rectangle survives downscaling.
    assert frames[30].image.max() > 100


def test_max_frames_and_early_close(synthetic_video):
    frames = list(capture_frames(synthetic_video, max_frames=5))
    assert len(frames) == 5
    gen = capture_frames(synthetic_video)
    next(gen)
    gen.close()  # must release the capture without error


def test_bad_source_raises_clear_error():
    with pytest.raises(CaptureError):
        list(capture_frames("missing_video.mp4"))


def test_ring_buffer_bounded_drop_oldest():
    buffer = FrameRingBuffer(maxsize=3)
    for i in range(10):
        buffer.put(Frame(image=None, timestamp=float(i), frame_id=i))
    assert len(buffer) == 3
    assert buffer.dropped == 7
    assert [buffer.get(timeout=0.1).frame_id for _ in range(3)] == [7, 8, 9]
    buffer.close()
    assert buffer.get(timeout=0.1) is None


def test_threaded_capture_file_no_stall(synthetic_video):
    with ThreadedCapture(synthetic_video, buffer_size=10) as capture:
        frames = list(capture.frames(timeout=5.0))
        stats = capture.stats()
    # Producer may outrun consumer on a file: drops allowed, never stall,
    # ids strictly increasing, last frame eventually delivered or dropped
    # only by the bounded policy (produced accounts for every frame).
    assert stats["produced"] == 60
    assert stats["produced"] == len(frames) + stats["dropped"] + stats["size"]
    ids = [f.frame_id for f in frames]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    assert all(f.image.shape == (480, 640, 3) for f in frames)


def test_threaded_capture_bad_source_surfaces_error():
    capture = ThreadedCapture("missing_video.mp4")
    with pytest.raises(CaptureError):
        list(capture.frames(timeout=5.0))
    capture.stop()
