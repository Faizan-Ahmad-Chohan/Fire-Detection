"""Tkinter GUI overlay: live-feed image + coloured ALERT banner (Phase 5).

Tkinter is stdlib, so no new dependency. The window runs on its own
daemon thread with its own mainloop; other threads only enqueue updates
(update()/set_frame() never touch Tk objects directly), so alerting and
ingestion are never blocked by the GUI.

Best effort by design: on a machine with no display (CI, this VM) or no
Tkinter, start() returns False and the rest of alerting carries on.
Phase 7 extends it into the pipeline UI: live feed with detection
boxes (drawn by pipeline.annotate_frame), state banner, FPS/frame
stats line, recent-events list, and a Stop button / window-close that
calls back into the pipeline for clean shutdown. All updates are
queue-based; a missing display returns False from start() and the
pipeline falls back to console mode.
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

    def __init__(self, title: str = "Fire & Smoke Detection",
                 on_close=None) -> None:
        self.title = title
        self.on_close = on_close  # called on Stop button / window close
        self._queue: "queue.Queue[tuple]" = queue.Queue(maxsize=8)
        self._thread: Optional[threading.Thread] = None
        self._started = threading.Event()
        self._start_ok = False
        self.state = "NORMAL"
        self.message = "Monitoring..."
        self.stats_text = ""
        self.events: list[str] = []
        self.closed = threading.Event()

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
        # Phase 8 fresh-eyes fix: state/close/event items must NEVER be
        # dropped (a flooded frame queue previously discarded the ALARM
        # banner and the close request). Only frame/stats items are
        # droppable, and they may only evict older frame/stats items.
        try:
            self._queue.put_nowait(item)
            return
        except queue.Full:
            pass
        with self._queue.mutex:
            items = self._queue.queue
            for i, queued in enumerate(items):
                if queued[0] in ("frame", "stats"):
                    del items[i]
                    items.append(item)
                    return
            if not drop_old:
                items.append(item)  # exceed maxsize rather than lose state
            # droppable item + queue full of critical items: drop it.

    def start(self, timeout: float = 3.0) -> bool:
        """Open the window on its own thread; False if no display/Tk."""
        if self._thread is not None:
            return self._start_ok
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._started.wait(timeout=timeout)
        return self._start_ok

    def set_stats(self, text: str) -> None:
        self.stats_text = text
        self._enqueue(("stats", text, None), drop_old=True)

    def add_event(self, text: str) -> None:
        self.events = (self.events + [text])[-50:]
        self._enqueue(("event", text, None))

    def set_events(self, texts) -> None:
        self.events = list(texts)
        self._enqueue(("events", list(texts), None))

    def close(self) -> None:
        self.closed.set()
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
        stats_label = tk.Label(root, text="", font=("Arial", 11))
        stats_label.pack(fill="x")
        events_box = tk.Listbox(root, height=6, font=("Consolas", 10))
        events_box.pack(fill="x")
        photo = [None]  # keep a reference so Tk doesn't GC the image

        def request_close() -> None:
            self.closed.set()
            if self.on_close is not None:
                try:
                    self.on_close()
                except Exception:
                    pass
            try:
                root.destroy()
            except Exception:
                pass

        stop_button = tk.Button(root, text="Stop", command=request_close)
        stop_button.pack(pady=4)
        root.protocol("WM_DELETE_WINDOW", request_close)
        for line in self.events:
            events_box.insert("end", line)

        def apply(state: str, message: str) -> None:
            bg, fg, _prefix = banner_style(state)
            banner.config(text=message, bg=bg, fg=fg)
            root.config(bg=bg)

        apply(self.state, self.message)
        self._started.set()

        def poll() -> None:
            latest_frame = None
            try:
                while True:
                    kind, a, b = self._queue.get_nowait()
                    if kind == "state":
                        apply(a, b)
                    elif kind == "frame":
                        latest_frame = a  # render only the freshest
                    elif kind == "stats":
                        stats_label.config(text=a)
                    elif kind == "event":
                        events_box.insert("end", a)
                        events_box.see("end")
                    elif kind == "events":
                        events_box.delete(0, "end")
                        for line in a:
                            events_box.insert("end", line)
                    elif kind == "close":
                        root.destroy()
                        return
            except queue.Empty:
                pass
            if latest_frame is not None:
                photo[0] = tk.PhotoImage(data=latest_frame)
                image_label.config(image=photo[0])
            root.after(50, poll)

        root.after(50, poll)
        try:
            root.mainloop()
        except Exception:
            pass
