"""Desktop launcher: modern dashboard in a native window (or browser).

Double-click friendly (PyInstaller-ready): paths resolve relative to
this file / the executable folder, never the working directory.
Uses pywebview if installed; otherwise opens the default browser.
The dashboard itself is local-only (127.0.0.1).
"""

from __future__ import annotations

import os
import sys
import webbrowser
from pathlib import Path


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def main() -> int:
    base = app_dir()
    os.chdir(base)
    if str(base) not in sys.path:
        sys.path.insert(0, str(base))

    weights = base / "models" / "fire_smoke.pt"
    if not weights.is_file():
        msg = (
            "Fire/smoke model not found:\n"
            f"  {weights}\n\n"
            "Run once from the project folder:\n"
            "  .venv\\Scripts\\python.exe models\\get_fire_smoke_weights.py"
        )
        print(msg)
        try:
            import tkinter
            from tkinter import messagebox

            root = tkinter.Tk()
            root.withdraw()
            messagebox.showerror("FireWatch Console", msg)
        except Exception:
            pass
        return 1

    from web_ui.runner import ModernUI

    ui = ModernUI(weights=str(weights), imgsz=640, port=8766)
    url = ui.start_server()
    print(f"FireWatch Console: {url}")
    try:
        import webview  # pywebview, optional

        webview.create_window(
            "FireWatch Console — Fire & Smoke Detection", url,
            width=1440, height=920, min_size=(1024, 680))
        webview.start()
    except ImportError:
        webbrowser.open(url)
        print("Opened in your browser. Press Ctrl+C to stop.")
        try:
            import time

            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    finally:
        ui.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
