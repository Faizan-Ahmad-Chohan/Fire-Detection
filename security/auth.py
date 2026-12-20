"""Admin password: salted PBKDF2-SHA256 hash stored locally, with lockout.

The plain password is never stored. ``data/admin.json`` (gitignored via
``data/``) holds only the salt, iteration count and hash, plus a second
salt used to derive the key that signs the integrity manifest
(security/integrity.py), so a manifest edited without the password is
detected.

Limits (documented for the report): this protects actions *inside the
app*. Someone using the same Windows account can still edit files in
Explorer or kill the process; integrity.py makes such edits detectable,
not impossible.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Callable, Optional

ADMIN_FILE_ENV = "FIRE_ADMIN_FILE"
DEFAULT_ADMIN_FILE = Path("data") / "admin.json"
ITERATIONS = 240_000
MIN_PASSWORD_LENGTH = 6
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 60.0


class AuthError(RuntimeError):
    """Bad password, locked out, or admin not configured."""


def _derive(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


class AdminAuth:
    """Admin password store + verifier (thread-safe, in-memory lockout)."""

    def __init__(self, path: Optional[os.PathLike | str] = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.path = Path(path or os.environ.get(ADMIN_FILE_ENV) or DEFAULT_ADMIN_FILE)
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._locked_until = 0.0

    # -- configuration -------------------------------------------------------

    def is_configured(self) -> bool:
        return self._load() is not None

    def _load(self) -> Optional[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        required = {"salt", "hash", "iterations", "key_salt"}
        return data if isinstance(data, dict) and required <= data.keys() else None

    def set_password(self, new_password: str, current_password: Optional[str] = None) -> None:
        """Create or change the admin password (changing needs the current one)."""
        if len(new_password) < MIN_PASSWORD_LENGTH:
            raise AuthError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
        if self.is_configured():
            if current_password is None or not self.verify(current_password):
                raise AuthError("Current admin password is wrong")
        salt, key_salt = secrets.token_bytes(16), secrets.token_bytes(16)
        record = {
            "version": 1,
            "algorithm": "pbkdf2_sha256",
            "iterations": ITERATIONS,
            "salt": salt.hex(),
            "hash": _derive(new_password, salt, ITERATIONS).hex(),
            "key_salt": key_salt.hex(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    # -- verification --------------------------------------------------------

    def seconds_locked(self) -> float:
        with self._lock:
            return max(0.0, self._locked_until - self._clock())

    def verify(self, password: str) -> bool:
        """True if correct. After 5 wrong tries, refuses everything for 60 s."""
        record = self._load()
        if record is None:
            return False
        with self._lock:
            if self._clock() < self._locked_until:
                return False
        candidate = _derive(password or "", bytes.fromhex(record["salt"]), int(record["iterations"]))
        ok = hmac.compare_digest(candidate.hex(), record["hash"])
        with self._lock:
            if ok:
                self._failures = 0
            else:
                self._failures += 1
                if self._failures >= MAX_FAILED_ATTEMPTS:
                    self._failures = 0
                    self._locked_until = self._clock() + LOCKOUT_SECONDS
        return ok

    def require(self, password: str) -> None:
        """Raise AuthError with a user-facing reason unless the password is right."""
        if not self.is_configured():
            raise AuthError("No admin password set. Run: py main.py --set-admin-password")
        wait = self.seconds_locked()
        if wait > 0:
            raise AuthError(f"Too many wrong attempts. Try again in {wait:.0f} s")
        if not self.verify(password):
            wait = self.seconds_locked()
            if wait > 0:
                raise AuthError(f"Wrong password. Locked for {wait:.0f} s")
            raise AuthError("Wrong password")

    def signing_key(self, password: str) -> bytes:
        """Key for signing the integrity manifest; needs the correct password."""
        self.require(password)
        record = self._load()
        return _derive(password, bytes.fromhex(record["key_salt"]), int(record["iterations"]))


def authorize(auth: Optional[AdminAuth], ask_password: Callable[[], Optional[str]]) -> tuple[bool, str]:
    """Gate an admin-only action. Returns (allowed, message).

    With no admin password configured, protection is off and the action
    is allowed (with a reminder) -- the app must never lock its owner out
    of stopping it before a password exists.
    """
    if auth is None or not auth.is_configured():
        return True, "No admin password set -- action allowed (run --set-admin-password)"
    wait = auth.seconds_locked()
    if wait > 0:
        return False, f"Too many wrong attempts. Try again in {wait:.0f} s"
    password = ask_password()
    if password is None:
        return False, "Cancelled"
    try:
        auth.require(password)
    except AuthError as exc:
        return False, str(exc)
    return True, "OK"
