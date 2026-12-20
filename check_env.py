"""Phase 1 hello-world environment check.

Confirms Python 3.10+, OpenCV, NumPy and Ultralytics/YOLO are installed
and importable, and that a trivial OpenCV operation works on a synthetic
frame. Import-only for YOLO: no model weights are downloaded here
(that is Phase 3).

Run:  python check_env.py
Exit code 0 = all checks passed.
"""

from __future__ import annotations

import platform
import sys


def main() -> int:
    print(f"Python: {platform.python_version()} ({sys.executable})")
    if sys.version_info < (3, 10):
        print("FAIL: Python 3.10+ is required")
        return 1

    import numpy as np

    print(f"NumPy: {np.__version__}")

    import cv2

    print(f"OpenCV: {cv2.__version__}")

    # Trivial OpenCV operation on a synthetic 640x480 BGR frame:
    # draw a rectangle, convert to grayscale, downscale.
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.rectangle(frame, (100, 100), (300, 300), (0, 0, 255), thickness=-1)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(frame, (320, 240))
    red_pixels = int(np.count_nonzero(gray))
    print(
        f"OpenCV op OK: frame {frame.shape} -> gray {gray.shape} "
        f"({red_pixels} non-zero px), resized {small.shape}"
    )
    assert small.shape == (240, 320, 3)
    assert red_pixels == 201 * 201

    import ultralytics
    from ultralytics import YOLO  # noqa: F401  (import-only check)

    print(f"Ultralytics: {ultralytics.__version__} (YOLO class importable)")
    print("Note: model weights are not downloaded in Phase 1 (Phase 3).")

    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
