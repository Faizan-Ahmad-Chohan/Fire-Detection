"""Admin-owned run settings (camera source, model, input size, ROI).

Saved in ``data/settings.json`` by the Admin panel. When an admin password
exists, starting monitoring with command-line values that differ from the
saved ones requires the admin password, so nobody can quietly point the
app at another camera or a dummy model. Saved weights are passed to the
engine explicitly, so the FIRE_MODEL_WEIGHTS env var cannot override them.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

SETTINGS_FILE_ENV = "FIRE_SETTINGS_FILE"
DEFAULT_SETTINGS_FILE = Path("data") / "settings.json"
KEYS = ("source", "weights", "imgsz", "roi")
BUILTIN_DEFAULTS = {"source": "webcam", "weights": None, "imgsz": 640, "roi": None}


class SettingsError(ValueError):
    pass


def validate(settings: dict) -> dict:
    """Return a cleaned copy; raise SettingsError on bad values."""
    clean = {}
    source = str(settings.get("source") or "").strip()
    if not source:
        raise SettingsError("Camera source cannot be empty")
    clean["source"] = source
    weights = settings.get("weights")
    clean["weights"] = str(weights).strip() if weights not in (None, "") else None
    try:
        imgsz = int(settings.get("imgsz") or 640)
    except (TypeError, ValueError):
        raise SettingsError("Image size must be a number")
    if imgsz < 160 or imgsz > 1280 or imgsz % 32:
        raise SettingsError("Image size must be 160-1280 and a multiple of 32")
    clean["imgsz"] = imgsz
    roi = settings.get("roi")
    roi = str(roi).strip() if roi not in (None, "") else None
    if roi is not None:
        parts = roi.split(",")
        if len(parts) != 4 or not all(p.strip().isdigit() for p in parts):
            raise SettingsError("ROI must be x,y,w,h (four whole numbers) or empty")
    clean["roi"] = roi
    return clean


class SettingsStore:
    def __init__(self, path: Optional[os.PathLike | str] = None) -> None:
        self.path = Path(path or os.environ.get(SETTINGS_FILE_ENV) or DEFAULT_SETTINGS_FILE)

    def load(self) -> dict:
        """Saved settings merged over built-in defaults (bad file -> defaults)."""
        merged = dict(BUILTIN_DEFAULTS)
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            merged.update({k: data[k] for k in KEYS if k in data})
            return validate(merged)
        except (OSError, ValueError):
            return dict(BUILTIN_DEFAULTS)

    def save(self, settings: dict) -> dict:
        """Caller must have checked the admin password first."""
        clean = validate(settings)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(clean, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
        return clean


def apply_saved(args, saved: dict) -> list[str]:
    """Fill args from saved settings; return names of CLI values that differ.

    Argparse defaults for these keys are None, so a non-None value means
    the user typed it on the command line.
    """
    overrides = []
    for key in KEYS:
        cli = getattr(args, key, None)
        if cli is None:
            setattr(args, key, saved.get(key))
        elif str(cli) != str(saved.get(key)):
            overrides.append(key)
    return overrides
