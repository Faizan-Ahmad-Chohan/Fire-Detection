"""Tamper detection for the model and the training dataset.

An admin "approves" the current model file and dataset: their SHA256
fingerprints are saved in ``data/integrity.json`` together with an
HMAC signature whose key is derived from the admin password. Later:

* at app start, the model is re-hashed and compared (no password
  needed) -> a changed/replaced model is reported loudly;
* ``--verify-integrity`` (admin password) also checks the signature, so
  a manifest that was edited to hide a change is caught, and re-hashes
  every dataset file (added / removed / modified files are listed).

This cannot stop someone on the same Windows account from editing files;
it makes the edit visible. Nothing is ever deleted or rewritten here.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

INTEGRITY_FILE_ENV = "FIRE_INTEGRITY_FILE"
DEFAULT_INTEGRITY_FILE = Path("data") / "integrity.json"
_CHUNK = 1 << 20


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(_CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def dataset_files(root: Path) -> list[Path]:
    """All files under root except Ultralytics' regenerated *.cache files."""
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix != ".cache")


def fingerprint_dataset(root: Path, progress: Optional[Callable[[int, int], None]] = None) -> dict[str, str]:
    files = dataset_files(root)
    result = {}
    for i, path in enumerate(files, 1):
        result[path.relative_to(root).as_posix()] = sha256_file(path)
        if progress and (i % 2000 == 0 or i == len(files)):
            progress(i, len(files))
    return result


def _canonical(manifest: dict) -> bytes:
    body = {k: v for k, v in manifest.items() if k != "signature"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


@dataclass
class DatasetReport:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.added or self.removed or self.modified)


class IntegrityStore:
    """Reads/writes the signed manifest; all changes need the signing key."""

    def __init__(self, path: Optional[os.PathLike | str] = None) -> None:
        self.path = Path(path or os.environ.get(INTEGRITY_FILE_ENV) or DEFAULT_INTEGRITY_FILE)

    def load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, manifest: dict, key: bytes) -> None:
        manifest["signature"] = hmac.new(key, _canonical(manifest), hashlib.sha256).hexdigest()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def signature_ok(self, key: bytes) -> bool:
        manifest = self.load()
        sig = manifest.get("signature")
        if not sig:
            return False
        expected = hmac.new(key, _canonical(manifest), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)

    def resign(self, key: bytes) -> None:
        """Re-sign after an admin password change (content unchanged)."""
        manifest = self.load()
        if manifest:
            self._save(manifest, key)

    # -- approvals (admin) ---------------------------------------------------

    def approve_model(self, model_path: Path, key: bytes) -> str:
        digest = sha256_file(model_path)
        manifest = self.load()
        manifest["model"] = {"path": str(Path(model_path).resolve()), "sha256": digest}
        self._save(manifest, key)
        return digest

    def approve_dataset(self, root: Path, key: bytes, progress=None) -> int:
        files = fingerprint_dataset(root, progress)
        manifest = self.load()
        manifest["dataset"] = {"root": str(Path(root).resolve()), "files": files}
        self._save(manifest, key)
        return len(files)

    # -- checks ----------------------------------------------------------------

    def check_model(self, model_path: Path) -> str:
        """'ok' | 'changed' | 'not_approved' (no password needed)."""
        entry = self.load().get("model")
        if not entry:
            return "not_approved"
        try:
            same_file = Path(model_path).resolve() == Path(entry["path"])
            digest = sha256_file(Path(model_path))
        except OSError:
            return "changed"
        if digest == entry.get("sha256"):
            return "ok"
        return "changed" if same_file else "not_approved"

    def check_dataset(self, progress=None) -> Optional[DatasetReport]:
        entry = self.load().get("dataset")
        if not entry:
            return None
        root = Path(entry["root"])
        expected: dict[str, str] = entry["files"]
        current = fingerprint_dataset(root, progress) if root.is_dir() else {}
        report = DatasetReport()
        report.added = sorted(set(current) - set(expected))
        report.removed = sorted(set(expected) - set(current))
        report.modified = sorted(k for k in set(expected) & set(current) if expected[k] != current[k])
        return report
