"""Entry point for the Fire & Smoke Detection System.

Phase 2 (Input & Ingestion) is built: `--ingest-check` captures frames
from the selected source through the bounded ring buffer and reports
frame count, FPS, shape, and drops. The full detection pipeline is
wired together in Phase 7 (see PHASES.md).
"""

from __future__ import annotations

import argparse
import sys
import time


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Laptop-based AI fire & smoke detection (local only)."
    )
    parser.add_argument(
        "--source",
        default="webcam",
        help="'webcam', a camera index, an IP camera URL, or a path to "
        "a video file (default: webcam)",
    )
    parser.add_argument(
        "--ingest-check",
        action="store_true",
        help="Phase 2 check: capture frames only (no detection yet) and "
        "report count/FPS/shape/drops, then exit",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=300,
        help="Stop the ingest check after this many frames (default: 300)",
    )
    parser.add_argument(
        "--buffer-size",
        type=int,
        default=30,
        help="Ring buffer size for the ingest check (default: 30)",
    )
    return parser.parse_args(argv)


def run_ingest_check(args: argparse.Namespace) -> int:
    from ingestion.capture import CaptureError, ThreadedCapture

    print(f"Ingest check: source={args.source!r} max_frames={args.max_frames}")
    count = 0
    shape = None
    started = time.perf_counter()
    try:
        with ThreadedCapture(
            args.source,
            buffer_size=args.buffer_size,
            max_frames=args.max_frames,
        ) as capture:
            for frame in capture.frames():
                count += 1
                shape = frame.image.shape
            stats = capture.stats()
    except CaptureError as exc:
        print(f"Ingest check FAILED: {exc}")
        return 1
    elapsed = time.perf_counter() - started
    fps = count / elapsed if elapsed > 0 else 0.0
    print(f"Frames received: {count}")
    print(f"Frame shape (H, W, C): {shape}")
    print(f"Elapsed: {elapsed:.2f}s  FPS: {fps:.1f}")
    print(
        f"Buffer: produced={stats['produced']} dropped={stats['dropped']} "
        f"maxsize={stats['maxsize']}"
    )
    if count == 0:
        print("Ingest check FAILED: no frames received")
        return 1
    print("Ingest check PASSED")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.ingest_check:
        return run_ingest_check(args)
    print(f"Source selected: {args.source}")
    print(
        "Phase 2 ingestion is built; the detection pipeline is not wired "
        "yet (Phase 7). Try the capture check:"
    )
    print(f"  python main.py --source {args.source} --ingest-check")
    print("Verify your environment with: python check_env.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
