"""Double-click launcher for the Fire & Smoke Detection System.

Starts the existing pipeline unchanged (``main.py``) with source=webcam
and models/fire_smoke.pt. All paths resolve relative to this file in a
source checkout, or relative to FireDetection.exe in the frozen build,
so double-clicking works from any working directory.

Nothing in the detection/logic/alerting/storage code is modified here:
this module only supplies paths, friendly error dialogs, and a log file.
"""

from __future__ import annotations

import multiprocessing
import os
import sys
import traceback
from pathlib import Path

APP_NAME = "Fire Detection"
WEIGHTS_REL = Path("models") / "fire_smoke.pt"
LOG_NAME = "fire_detection.log"


# -- path helpers ------------------------------------------------------------


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """Folder that holds the exe (frozen) or this script (source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def bundle_dir() -> Path:
    """Read-only data folder bundled by PyInstaller (_internal)."""
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass).resolve() if meipass else app_dir()


def find_weights() -> Path | None:
    """models/fire_smoke.pt next to the exe, else in the bundled data."""
    for base in (app_dir(), bundle_dir()):
        candidate = base / WEIGHTS_REL
        if candidate.is_file():
            return candidate
    return None


# -- user-facing messages ----------------------------------------------------


def show_message(title: str, text: str, error: bool = False) -> None:
    """Message box with no traceback window; falls back to native Win32."""
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        if error:
            messagebox.showerror(title, text, parent=root)
        else:
            messagebox.showinfo(title, text, parent=root)
        root.destroy()
        return
    except Exception:
        pass
    try:
        import ctypes

        flags = 0x10 if error else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
        ctypes.windll.user32.MessageBoxW(None, text, title, flags)
        return
    except Exception:
        pass
    print(f"{title}: {text}")


def _redirect_output() -> None:
    """Windowed builds have no console; send print()/stderr to a log file."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        stream = open(app_dir() / LOG_NAME, "a", encoding="utf-8", buffering=1)
    except Exception:
        return
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


# -- pre-flight checks -------------------------------------------------------


def webcam_problem(index: int = 0) -> str | None:
    """Return an error text if the camera cannot open/read, else None."""
    try:
        import cv2
    except Exception as exc:  # pragma: no cover - broken install
        return f"OpenCV could not be loaded: {exc}"
    cap = None
    ok = False
    try:
        if sys.platform.startswith("win"):
            cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
            ok = cap is not None and cap.isOpened()
            if not ok:  # same fallback order as ingestion.capture
                if cap is not None:
                    cap.release()
                cap = cv2.VideoCapture(index)
                ok = cap is not None and cap.isOpened()
        else:
            cap = cv2.VideoCapture(index)
            ok = cap.isOpened()
        if ok:
            read_ok, _image = cap.read()
            ok = bool(read_ok)
    except Exception as exc:
        return f"OpenCV reported: {exc}"
    finally:
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass
    if ok:
        return None
    return (
        "The camera did not open.\n\n"
        "Check that a webcam is connected and not in use by another app "
        "(for example Zoom, Teams, or Camera), then start the app again."
    )


# -- main --------------------------------------------------------------------


def run() -> int:
    _redirect_output()
    base = app_dir()

    weights = find_weights()
    if weights is None:
        show_message(
            APP_NAME,
            "The model weights file was not found.\n\n"
            f"Expected file:\n  {base / WEIGHTS_REL}\n\n"
            "Run this command once in the project folder to create it:\n"
            "  .venv\\Scripts\\python.exe models\\get_fire_smoke_weights.py\n\n"
            "Then start the app again.",
            error=True,
        )
        return 1

    db_path = base / "data" / "events.db"
    evidence_dir = base / "evidence"
    # Keep the defaults (used elsewhere in the project) pointing at the
    # writable folder next to the exe rather than the working directory.
    os.environ.setdefault("FIRE_DB_PATH", str(db_path))
    os.environ.setdefault("FIRE_EVIDENCE_DIR", str(evidence_dir))
    os.environ.setdefault("YOLO_CONFIG_DIR", str(base / ".ultralytics"))

    problem = webcam_problem()
    if problem is not None:
        show_message(APP_NAME, problem, error=True)
        return 1

    argv = [
        "--source", "webcam",
        "--weights", str(weights),
        "--db", str(db_path),
        "--evidence-dir", str(evidence_dir),
    ]
    try:
        import main as app

        code = app.main(argv)
    except BaseException:
        details = traceback.format_exc()
        print(f"{APP_NAME} crashed:\n{details}")
        show_message(
            APP_NAME,
            "The app stopped with an error.\n\n"
            f"Details were written to:\n  {base / LOG_NAME}\n\n"
            f"{details[-1200:]}",
            error=True,
        )
        return 1

    if code != 0:
        show_message(
            APP_NAME,
            "The app stopped with an error.\n\n"
            f"See the log file:\n  {base / LOG_NAME}",
            error=True,
        )
    return code


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(run())
