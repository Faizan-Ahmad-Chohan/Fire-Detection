"""Admin panel window (Tkinter), opened from the main UI after login.

Tabs:
  * Records   -- alarm/warning history from the events DB (read-only:
                 there is deliberately no edit/delete) + open evidence JPEG
  * Settings  -- camera source / model / input size / ROI; saved to
                 data/settings.json, applied on the next start
  * Integrity -- model/dataset tamper-check status

The panel runs on the overlay's Tk thread and auto-closes (logs out)
after ADMIN_TIMEOUT_SECONDS without interaction. Data access goes
through an ``AdminBackend`` so this file holds only GUI code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ADMIN_TIMEOUT_SECONDS = 300


@dataclass
class AdminBackend:
    records: Callable[[int], list]          # limit -> list of row dicts
    get_settings: Callable[[], dict]
    save_settings: Callable[[dict], dict]   # raises ValueError on bad input
    integrity_lines: Callable[[], list]


def open_admin_panel(root, backend: AdminBackend, timeout_s: int = ADMIN_TIMEOUT_SECONDS) -> None:
    import tkinter as tk
    from tkinter import messagebox, ttk

    from alerting.overlay import THEME, _EVENT_COLOURS, _flat_button

    win = tk.Toplevel(root)
    win.title("Admin panel")
    win.geometry("860x540")
    win.minsize(760, 460)
    win.configure(bg=THEME["bg"])
    ui = THEME["font"]
    _style(ttk, THEME)
    idle = {"job": None}

    head = tk.Frame(win, bg=THEME["bg"])
    head.pack(fill="x", padx=16, pady=(14, 8))
    tk.Label(head, text="\U0001F512  Admin panel", bg=THEME["bg"], fg=THEME["text"],
             font=(ui, 16, "bold")).pack(side="left")
    tk.Label(head, text=f"auto log-out after {timeout_s // 60 or 1} min idle",
             bg=THEME["bg"], fg=THEME["muted"], font=(ui, 9)).pack(side="left", padx=12, pady=(6, 0))

    def logout() -> None:
        try:
            win.destroy()
        except Exception:
            pass

    def touch(_event=None) -> None:
        try:
            if idle["job"] is not None:
                win.after_cancel(idle["job"])
            idle["job"] = win.after(timeout_s * 1000, logout)
        except Exception:  # window already closed
            pass

    win.bind("<KeyPress>", touch, add="+")
    win.bind("<Motion>", touch, add="+")
    touch()

    # pack the Log-out row first so it can never be squeezed off-screen
    footer = tk.Frame(win, bg=THEME["bg"])
    footer.pack(side="bottom", fill="x", padx=16, pady=10)
    tabs = ttk.Notebook(win, style="Admin.TNotebook")
    tabs.pack(fill="both", expand=True, padx=16)

    # -- Records ---------------------------------------------------------
    rec = ttk.Frame(tabs, style="Admin.TFrame")
    tabs.add(rec, text="  Records  ")
    bar = tk.Frame(rec, bg=THEME["bg"])
    bar.pack(side="bottom", fill="x", pady=8)  # before the tree: never squeezed out
    cols = ("id", "time", "state", "signal", "conf", "evidence")
    tree = ttk.Treeview(rec, columns=cols, show="headings", height=10, style="Admin.Treeview")
    widths = (45, 160, 95, 70, 55, 300)
    for c, w in zip(cols, widths):
        tree.heading(c, text=c.upper(), anchor="w")
        tree.column(c, width=w, minwidth=w, anchor="w", stretch=(c == "evidence"))
    for state, colour in _EVENT_COLOURS.items():
        tree.tag_configure(state, foreground=colour)
    tree.pack(fill="both", expand=True, pady=(8, 0))

    def load_records() -> None:
        tree.delete(*tree.get_children())
        for r in backend.records(500):
            evidence = r.get("evidence_path") or ""
            tree.insert("", "end", tags=(r.get("state"),), values=(
                r.get("id"), _local_time(r.get("timestamp")), r.get("state"),
                r.get("signal_type"), f"{r.get('confidence') or 0:.2f}", evidence))

    def open_evidence() -> None:
        sel = tree.selection()
        if not sel:
            messagebox.showinfo("Records", "Select a row first", parent=win)
            return
        path = tree.item(sel[0], "values")[5]
        if not path or not Path(path).is_file():
            messagebox.showinfo("Records", "No evidence image for this row", parent=win)
            return
        try:
            os.startfile(str(Path(path).resolve()))  # Windows: default image viewer
        except Exception as exc:
            messagebox.showerror("Records", f"Cannot open image: {exc}", parent=win)

    _flat_button(tk, bar, "Refresh", load_records, THEME["card"], "#2a313d").pack(side="left")
    _flat_button(tk, bar, "Open evidence image", open_evidence,
                 THEME["accent"], "#5aa9ff").pack(side="left", padx=8)
    tk.Label(bar, text="Records are read-only (append-only log)", bg=THEME["bg"],
             fg=THEME["muted"], font=(ui, 9)).pack(side="right")
    load_records()

    # -- Settings --------------------------------------------------------
    st = ttk.Frame(tabs, style="Admin.TFrame")
    tabs.add(st, text="  Settings  ")
    current = backend.get_settings()
    fields = {}
    labels = {"source": "Camera source", "weights": "Model file (.pt)",
              "imgsz": "Input size", "roi": "Region of interest"}
    hints = {"source": "webcam, camera index, IP-camera URL or video file",
             "weights": "e.g. models/fire_smoke.pt", "imgsz": "640 recommended",
             "roi": "x,y,w,h  -  empty = whole frame"}
    for row, key in enumerate(("source", "weights", "imgsz", "roi")):
        tk.Label(st, text=labels[key], bg=THEME["bg"], fg=THEME["text"],
                 font=(ui, 10, "bold")).grid(row=row, column=0, sticky="w", padx=8, pady=(14, 0))
        var = tk.StringVar(value="" if current.get(key) is None else str(current.get(key)))
        tk.Entry(st, textvariable=var, width=52, bg=THEME["card"], fg=THEME["text"],
                 insertbackground=THEME["text"], relief="flat", font=(ui, 10),
                 highlightthickness=1, highlightbackground="#2a313d",
                 highlightcolor=THEME["accent"]).grid(row=row, column=1, sticky="w",
                                                      padx=8, pady=(14, 0), ipady=4)
        tk.Label(st, text=hints[key], bg=THEME["bg"], fg=THEME["muted"],
                 font=(ui, 9)).grid(row=row, column=2, sticky="w", pady=(14, 0))
        fields[key] = var

    def save() -> None:
        try:
            saved = backend.save_settings({k: v.get() for k, v in fields.items()})
        except ValueError as exc:
            messagebox.showerror("Settings", str(exc), parent=win)
            return
        messagebox.showinfo("Settings", "Saved. They apply the next time the app starts.\n"
                            f"{saved}", parent=win)

    _flat_button(tk, st, "Save settings", save, "#27ae60", "#2ecc71").grid(
        row=5, column=1, sticky="w", padx=8, pady=20)
    tk.Label(st, text="Saved settings apply the next time the app starts.",
             bg=THEME["bg"], fg=THEME["muted"], font=(ui, 9)).grid(
        row=6, column=1, columnspan=2, sticky="w", padx=8)

    # -- Integrity -------------------------------------------------------
    it = ttk.Frame(tabs, style="Admin.TFrame")
    tabs.add(it, text="  Integrity  ")
    text = tk.Text(it, height=14, font=("Consolas", 10), bg=THEME["card"],
                   fg=THEME["text"], relief="flat", padx=12, pady=10, borderwidth=0)
    text.pack(fill="both", expand=True, pady=8)
    for line in backend.integrity_lines():
        text.insert("end", line + "\n")
    text.insert("end", "\nFull check (model + every dataset file):\n"
                "  py main.py --verify-integrity\n")
    text.config(state="disabled")

    _flat_button(tk, footer, "Log out", logout, "#c0392b", "#e74c3c").pack(side="right")


def _local_time(iso_ts) -> str:
    """ISO-8601 UTC from the DB -> local 'YYYY-MM-DD HH:MM:SS'."""
    from datetime import datetime

    try:
        return datetime.fromisoformat(iso_ts).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return str(iso_ts or "")[:19]


def _style(ttk, theme: dict) -> None:
    """Dark ttk styles for the notebook, tree and frames (clam theme)."""
    s = ttk.Style()
    try:
        s.theme_use("clam")
    except Exception:
        return
    s.configure("Admin.TFrame", background=theme["bg"])
    s.configure("Admin.TNotebook", background=theme["bg"], borderwidth=0)
    s.configure("Admin.TNotebook.Tab", background=theme["card"], foreground=theme["muted"],
                padding=(14, 6), borderwidth=0, font=(theme["font"], 10, "bold"))
    s.map("Admin.TNotebook.Tab", background=[("selected", theme["accent"])],
          foreground=[("selected", "white")])
    s.configure("Admin.Treeview", background=theme["card"], fieldbackground=theme["card"],
                foreground=theme["text"], rowheight=26, borderwidth=0,
                font=(theme["font"], 10))
    s.configure("Admin.Treeview.Heading", background="#2a313d", foreground=theme["text"],
                relief="flat", font=(theme["font"], 9, "bold"))
    s.map("Admin.Treeview", background=[("selected", theme["accent"])])
