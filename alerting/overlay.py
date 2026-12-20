"""Tkinter GUI overlay: live-feed image + coloured ALERT banner (Phase 5).

Tkinter is stdlib, so no new dependency. The window runs on its own
daemon thread with its own mainloop; other threads only enqueue updates
(update()/set_frame() never touch Tk objects directly), so alerting and
ingestion are never blocked by the GUI.

Best effort by design: on a machine with no display (CI, this VM) or no
Tkinter, start() returns False and the rest of alerting carries on.
Live-feed wiring into main.py is Phase 7 integration; set_frame()
already accepts the 640x480 BGR frames from ingestion.
"""

from __future__ import annotations

import queue
import threading
from typing import Optional

# state -> (background, foreground, banner prefix)
_BANNER_STYLES = {
    "ALARM": ("#c0392b", "white", "ALERT"),
    "WARNING": ("#e67e22", "white", "WARNING"),
    "NORMAL": ("#27ae60", "white", "NORMAL"),
}


def banner_style(state: str) -> tuple[str, str, str]:
    """(bg, fg, prefix) for a state; unknown states render as NORMAL."""
    return _BANNER_STYLES.get(state, _BANNER_STYLES["NORMAL"])


def frame_to_ppm(frame_bgr) -> bytes:
    """Encode a BGR uint8 frame (H, W, 3) as binary PPM (P6) bytes.

    Tkinter's PhotoImage accepts PPM data directly, so no PIL needed.
    """
    height, width = int(frame_bgr.shape[0]), int(frame_bgr.shape[1])
    rgb = frame_bgr[:, :, ::-1]  # BGR -> RGB
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    return header + rgb.tobytes()


class BannerOverlay:
    """Alert banner window; safe to construct/update before start()."""

    def __init__(self, title: str = "Fire & Smoke Detection") -> None:
        self.title = title
        self._queue: "queue.Queue[tuple]" = queue.Queue(maxsize=8)
        self._thread: Optional[threading.Thread] = None
        self._started = threading.Event()
        self._start_ok = False
        self.state = "NORMAL"
        self.message = "Monitoring..."

    # -- thread-safe public API ---------------------------------------------

    def update(self, state: str, message: str) -> None:
        self.state = state
        self.message = message
        self._enqueue(("state", state, message))

    def set_frame(self, frame_bgr) -> None:
        """Queue the latest live-feed frame (older queued frames drop)."""
        try:
            ppm = frame_to_ppm(frame_bgr)
        except Exception:
            return
        self._enqueue(("frame", ppm, None), drop_old=True)

    def _enqueue(self, item: tuple, drop_old: bool = False) -> None:
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            if drop_old:
                try:
                    self._queue.get_nowait()
                    self._queue.put_nowait(item)
                except queue.Empty:
                    pass
            # state updates that don't fit are dropped: the newest
            # state is also kept on self.state/self.message.

    def start(self, timeout: float = 3.0) -> bool:
        """Open the window on its own thread; False if no display/Tk."""
        if self._thread is not None:
            return self._start_ok
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._started.wait(timeout=timeout)
        return self._start_ok

    def close(self) -> None:
        self._enqueue(("close", None, None))

    # -- GUI thread -----------------------------------------------------------

    def _run(self) -> None:
        try:
            import tkinter as tk

            root = tk.Tk()
        except Exception:
            self._start_ok = False
            self._started.set()
            return
        self._start_ok = True
        root.title(self.title)
        banner = tk.Label(
            root, text=self.message, font=("Arial", 16, "bold"),
            padx=16, pady=10,
        )
        banner.pack(fill="x")
        image_label = tk.Label(root)
        image_label.pack()
        photo = [None]  # keep a reference so Tk doesn't GC the image

        def apply(state: str, message: str) -> None:
            bg, fg, _prefix = banner_style(state)
            banner.config(text=message, bg=bg, fg=fg)
            root.config(bg=bg)

        apply(self.state, self.message)
        self._started.set()

        def poll() -> None:
            try:
                while True:
                    kind, a, b = self._queue.get_nowait()
                    if kind == "state":
                        apply(a, b)
                    elif kind == "frame":
                        photo[0] = tk.PhotoImage(data=a)
                        image_label.config(image=photo[0])
                    elif kind == "close":
                        root.destroy()
                        return
            except queue.Empty:
                pass
            root.after(100, poll)

        root.after(100, poll)
        try:
            root.mainloop()
        except Exception:
            pass
