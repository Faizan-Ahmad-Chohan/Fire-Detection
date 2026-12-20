"""Entry point for the Fire & Smoke Detection System.

Phase 1 (foundation) only: parses --source and reports that the
pipeline is not built yet. The stages are wired together in Phase 7
(see PHASES.md). Run check_env.py to verify the environment.
"""

from __future__ import annotations

import argparse
import sys


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Laptop-based AI fire & smoke detection (local only)."
    )
    parser.add_argument(
        "--source",
        default="webcam",
        help="'webcam', an IP camera URL, or a path to a video file "
        "(default: webcam)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    print(f"Source selected: {args.source}")
    print(
        "Phase 1 foundation only — the detection pipeline is not built yet. "
        "Next: Phase 2 (Input & Ingestion). See PHASES.md."
    )
    print("Verify your environment with: python check_env.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
