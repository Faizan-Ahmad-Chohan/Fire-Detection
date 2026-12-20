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


# Dark UI theme (main window + admin panel)
THEME = {
    "bg": "#12151a",       # window background
    "card": "#1d222b",     # panels, chips, list
    "text": "#e6e9ef",
    "muted": "#8a93a3",
    "accent": "#2f80ed",   # Admin / selection blue
    "font": "Segoe UI",
}
_EVENT_COLOURS = {"ALARM": "#ff6b5e", "WARNING": "#f5a65b", "NORMAL": "#5fd38d"}


def _flat_button(tk, parent, text, command, colour, hover):
    """Flat coloured button with a hover colour (plain Tk, no extra deps)."""
    btn = tk.Button(parent, text=text, command=command, bg=colour, fg="white",
                    activebackground=hover, activeforeground="white", relief="flat",
                    borderwidth=0, padx=16, pady=7, cursor="hand2",
                    font=(THEME["font"], 10, "bold"))
    btn.bind("<Enter>", lambda _e: btn.config(bg=hover))
    btn.bind("<Leave>", lambda _e: btn.config(bg=colour))
    return btn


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
                 on_close=None, auth=None, admin_backend=None) -> None:
        self.title = title
        self.on_close = on_close  # called on Stop button / window close
        # security.auth.AdminAuth: when a password is set, Stop / window
        # close / Admin panel ask for it (detection never needs a login).
        self.auth = auth
        self.admin_backend = admin_backend  # alerting.admin_panel.AdminBackend
        self.notice = ""
        self._display = (640, 480)  # live-feed size; smaller on short screens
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
            w, h = self._display
            if (frame_bgr.shape[1], frame_bgr.shape[0]) != (w, h):
                import cv2

                frame_bgr = cv2.resize(frame_bgr, (w, h), interpolation=cv2.INTER_AREA)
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

    def set_notice(self, text: str) -> None:
        """Persistent red line under the banner (e.g. tamper warning)."""
        self.notice = text
        self._enqueue(("notice", text, None))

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
        root.configure(bg=THEME["bg"])
        ui = THEME["font"]
        # Small laptop screens (e.g. 1280x720): shrink the feed so the whole
        # window fits; frames are resized in set_frame (pipeline thread).
        if root.winfo_screenheight() < 800:
            self._display = (560, 420)
        disp_w, disp_h = self._display

        # -- header: title + live indicator --------------------------------
        header = tk.Frame(root, bg=THEME["bg"])
        header.pack(fill="x", padx=16, pady=(10, 4))
        tk.Label(header, text=self.title, bg=THEME["bg"], fg=THEME["text"],
                 font=(ui, 15, "bold")).pack(side="left")
        tk.Label(header, text="  local AI monitoring", bg=THEME["bg"],
                 fg=THEME["muted"], font=(ui, 10)).pack(side="left", pady=(6, 0))
        live = tk.Label(header, text="\u25cf LIVE", bg=THEME["bg"], fg="#ff4d4f",
                        font=(ui, 10, "bold"))
        live.pack(side="right")
        blink = {"on": True}

        def pulse() -> None:
            blink["on"] = not blink["on"]
            try:
                live.config(fg="#ff4d4f" if blink["on"] else THEME["bg"])
                root.after(700, pulse)
            except Exception:
                pass

        root.after(700, pulse)

        # -- state card ----------------------------------------------------
        banner = tk.Label(root, text=self.message, font=(ui, 18, "bold"),
                          padx=16, pady=9, anchor="w")
        banner.pack(fill="x", padx=16, pady=(2, 0))
        notice_label = tk.Label(root, text=self.notice, fg="white", bg="#8e0000",
                                font=(ui, 9, "bold"), padx=12, pady=4, anchor="w")
        if self.notice:
            notice_label.pack(fill="x", padx=16)

        body = tk.Frame(root, bg=THEME["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=(10, 12))

        # -- live feed (left), framed in the state colour --------------------
        feed_border = tk.Frame(body, bg=THEME["card"], padx=3, pady=3)
        feed_border.pack(side="left", anchor="n")
        placeholder = tk.PhotoImage(width=disp_w, height=disp_h)  # pixels
        image_label = tk.Label(feed_border, bg="#000000", image=placeholder,
                               text="Waiting for camera...", fg=THEME["muted"],
                               font=(ui, 12), compound="center", borderwidth=0)
        image_label.pack()

        # -- sidebar (right): stats, events, buttons -------------------------
        sidebar = tk.Frame(body, bg=THEME["bg"], width=330)
        sidebar.pack(side="left", fill="both", expand=True, padx=(14, 0))

        tk.Label(sidebar, text="LIVE STATS", bg=THEME["bg"], fg=THEME["muted"],
                 font=(ui, 9, "bold"), anchor="w").pack(fill="x")
        stats_grid = tk.Frame(sidebar, bg=THEME["bg"])
        stats_grid.pack(fill="x", pady=(4, 0))
        chips: list = []

        def show_stats(text: str) -> None:
            parts = [p.strip() for p in text.split("  ")
                     if ":" in p and not p.strip().startswith("Raw")]
            while len(chips) < len(parts):
                i = len(chips)
                card = tk.Frame(stats_grid, bg=THEME["card"], padx=10, pady=5)
                card.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 6), pady=(0, 6))
                stats_grid.grid_columnconfigure(i % 2, weight=1)
                name = tk.Label(card, bg=THEME["card"], fg=THEME["muted"],
                                font=(ui, 8, "bold"), anchor="w")
                name.pack(fill="x")
                value = tk.Label(card, bg=THEME["card"], fg=THEME["text"],
                                 font=(ui, 13, "bold"), anchor="w")
                value.pack(fill="x")
                chips.append((name, value))
            for (name, value), part in zip(chips, parts):
                key, _, val = part.partition(":")
                name.config(text=key.strip().upper())
                val = val.strip()
                colour = _EVENT_COLOURS.get(val, THEME["text"])
                value.config(text=val, fg=colour)

        tk.Label(sidebar, text="RECENT EVENTS", bg=THEME["bg"], fg=THEME["muted"],
                 font=(ui, 9, "bold"), anchor="w").pack(fill="x", pady=(8, 2))
        events_box = tk.Listbox(
            sidebar, height=7, font=("Consolas", 9), bg=THEME["card"], fg=THEME["text"],
            selectbackground=THEME["accent"], highlightthickness=0, borderwidth=0,
            activestyle="none")
        events_box.pack(fill="both", expand=True)

        def add_event_line(line: str) -> None:
            events_box.insert("end", "  " + line)
            for state in ("ALARM", "WARNING", "NORMAL"):
                if f"-> {state}" in line or f" {state} " in line:
                    events_box.itemconfig("end", fg=_EVENT_COLOURS[state])
                    break

        photo = [placeholder]  # keep a reference so Tk doesn't GC the image

        def admin_ok(action: str) -> bool:
            """Ask for the admin password on the Tk thread (if one is set)."""
            from tkinter import messagebox, simpledialog

            from security.auth import authorize

            allowed, message = authorize(self.auth, lambda: simpledialog.askstring(
                "Admin login", f"Admin password to {action}:", show="*", parent=root))
            if not allowed and message != "Cancelled":
                messagebox.showerror("Admin login", message, parent=root)
            return allowed

        def request_close() -> None:
            if not admin_ok("stop monitoring"):
                return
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

        def open_admin() -> None:
            from tkinter import messagebox

            if self.auth is None or not self.auth.is_configured():
                messagebox.showinfo(
                    "Admin", "No admin password set yet.\nRun:  py main.py "
                    "--set-admin-password", parent=root)
                return
            if self.admin_backend is None or not admin_ok("open the Admin panel"):
                return
            from alerting.admin_panel import open_admin_panel

            open_admin_panel(root, self.admin_backend)

        buttons = tk.Frame(sidebar, bg=THEME["bg"])
        buttons.pack(fill="x", side="bottom", pady=(10, 0))
        _flat_button(tk, buttons, "Admin panel", open_admin,
                     THEME["accent"], "#5aa9ff").pack(side="left", fill="x", expand=True)
        _flat_button(tk, buttons, "Stop monitoring", request_close,
                     "#c0392b", "#e74c3c").pack(side="left", fill="x", expand=True, padx=(8, 0))
        lock = "\U0001F512 Admin protected" if (self.auth and self.auth.is_configured()) \
            else "\u26a0 Admin password not set"
        tk.Label(sidebar, text=lock, bg=THEME["bg"], fg=THEME["muted"],
                 font=(ui, 9), anchor="w").pack(fill="x", side="bottom", pady=(8, 0))
        root.protocol("WM_DELETE_WINDOW", request_close)
        for line in self.events:
            add_event_line(line)

        def apply(state: str, message: str) -> None:
            bg, fg, _prefix = banner_style(state)
            icon = {"ALARM": "\u26a0  ", "WARNING": "\u25b2  "}.get(state, "\u2714  ")
            banner.config(text=icon + message, bg=bg, fg=fg)
            feed_border.config(bg=bg)

        apply(self.state, self.message)
        # Open at the top, centred: Windows' default cascade position can
        # push the bottom (buttons) behind the taskbar on 720p screens.
        root.update_idletasks()
        x = max(0, (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2)
        root.geometry(f"+{x}+0")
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
                        show_stats(a)
                    elif kind == "event":
                        add_event_line(a)
                        events_box.see("end")
                    elif kind == "events":
                        events_box.delete(0, "end")
                        for line in a:
                            add_event_line(line)
                    elif kind == "notice":
                        notice_label.config(text=a)
                        if a:
                            notice_label.pack(fill="x", padx=18, after=banner)
                        else:
                            notice_label.pack_forget()
                    elif kind == "close":
                        root.destroy()
                        return
            except queue.Empty:
                pass
            if latest_frame is not None:
                photo[0] = tk.PhotoImage(data=latest_frame)
                image_label.config(image=photo[0], text="")
            root.after(50, poll)

        root.after(50, poll)
        try:
            root.mainloop()
        except Exception:
            pass
