"""Entry point for the Fire & Smoke Detection System.

Phase 2 (Input & Ingestion) and Phase 3 (Detection Engine) are built:
`--ingest-check` captures frames and reports count/FPS/shape/drops;
`--detect-check` additionally runs YOLO inference per frame and reports
detections + inference FPS. The full pipeline (logic/alerting/storage)
is wired together in Phase 7 (see PHASES.md).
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
        "--detect-check",
        action="store_true",
        help="Phase 3 check: capture frames and run YOLO inference on "
        "each, reporting detections and inference FPS, then exit",
    )
    parser.add_argument(
        "--weights",
        default=None,
        help="Path to YOLO weights .pt (default: models/yolov8n.pt or "
        "FIRE_MODEL_WEIGHTS env var)",
    )
    parser.add_argument(
        "--imgsz",
        type=int,
        default=640,
        help="Model input size for detection (default: 640)",
    )
    parser.add_argument(
        "--roi",
        default=None,
        help="Optional region of interest as x,y,w,h in frame coordinates",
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


def parse_roi(text: str | None):
    if not text:
        return None
    parts = [int(v) for v in text.split(",")]
    if len(parts) != 4:
        raise ValueError("--roi must be x,y,w,h")
    return tuple(parts)


def run_detect_check(args: argparse.Namespace) -> int:
    from detection.engine import DetectionEngine, DetectionError
    from ingestion.capture import CaptureError, ThreadedCapture

    try:
        engine = DetectionEngine(
            weights_path=args.weights, imgsz=args.imgsz, roi=parse_roi(args.roi)
        )
        classes = engine.model_classes()
    except (DetectionError, ValueError) as exc:
        print(f"Detect check FAILED: {exc}")
        return 1
    print(f"Detect check: source={args.source!r} max_frames={args.max_frames}")
    print(f"Weights: {engine.weights_path}  classes: {len(classes)}")
    if not engine.has_fire_smoke_classes():
        print(
            "NOTE: this model has no fire/smoke classes (stock COCO base "
            "weights); fire/smoke output will be empty. Raw detections "
            "are shown for pipeline verification."
        )
    count = 0
    fire_total = smoke_total = raw_total = 0
    infer_seconds = 0.0
    started = time.perf_counter()
    try:
        with ThreadedCapture(
            args.source, buffer_size=args.buffer_size, max_frames=args.max_frames
        ) as capture:
            for frame in capture.frames():
                t0 = time.perf_counter()
                raw = engine.run_inference_debug(frame)
                infer_seconds += time.perf_counter() - t0
                count += 1
                fire = sum(1 for d in raw if d.signal_type == "fire")
                smoke = sum(1 for d in raw if d.signal_type == "smoke")
                fire_total += fire
                smoke_total += smoke
                raw_total += len(raw)
                detail = ", ".join(
                    f"{d.class_name} {d.confidence:.2f} {d.bbox}" for d in raw
                )
                print(
                    f"frame {frame.frame_id}: fire={fire} smoke={smoke} "
                    f"raw={len(raw)}" + (f" [{detail}]" if detail else "")
                )
            stats = capture.stats()
    except (CaptureError, DetectionError) as exc:
        print(f"Detect check FAILED: {exc}")
        return 1
    elapsed = time.perf_counter() - started
    print(f"Frames processed: {count}")
    print(f"Detections: fire={fire_total} smoke={smoke_total} raw={raw_total}")
    if count:
        print(
            f"Inference: {infer_seconds / count * 1000:.1f} ms/frame "
            f"({count / infer_seconds:.1f} FPS) at imgsz={args.imgsz}"
        )
    print(f"Elapsed: {elapsed:.2f}s  Buffer dropped: {stats['dropped']}")
    if count == 0:
        print("Detect check FAILED: no frames processed")
        return 1
    print("Detect check PASSED")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.detect_check:
        return run_detect_check(args)
    if args.ingest_check:
        return run_ingest_check(args)
    print(f"Source selected: {args.source}")
    print(
        "Ingestion (Phase 2) and detection (Phase 3) are built; logic/"
        "alerting/storage come in later phases. Try the checks:"
    )
    print(f"  python main.py --source {args.source} --ingest-check")
    print(f"  python main.py --source {args.source} --detect-check")
    print("Verify your environment with: python check_env.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
