"""Stage 4: Alerting & Local Response (Phase 5).

Interface (ARCHITECTURE.md):
    handle_state_event(event) -> list[str]  (must not block the caller)

Behaviour (decisions logged in MEMORY.md, Phase 5):
- Console alert on every state transition (always, even if sound is off).
- WARNING is silent by default (console + banner only) to avoid alarm
  fatigue from streaks that never reach ALARM; a soft single beep can be
  enabled with FIRE_WARNING_SOUND=1.
- ALARM starts a repeating audio alarm on a daemon thread
  (winsound.Beep pattern on Windows, terminal bell elsewhere). Repeated
  ALARM events are de-duplicated: the sound is never restarted and the
  desktop notification is sent at most once per cooldown window.
- Returning to NORMAL (or downgrading ALARM -> WARNING) stops the sound.
- Desktop notification is best-effort with no extra dependencies:
  notify-send (Linux), osascript (macOS), or a PowerShell/WinRT toast
  (Windows). Failure is swallowed and recorded, never raised.
- Nothing here blocks the caller: sound and notification run on daemon
  threads, so the frame-ingestion loop is never stalled (AGENTS.md).
- Remote channels (Telegram/WhatsApp/email) are NOT implemented yet:
  they need user credentials and an explicit opt-in (local-only rule).
  Their env vars remain scaffolded in .env.example.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from contracts import StateEvent

STATES = ("NORMAL", "WARNING", "ALARM")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class AlertConfig:
    """Alerting settings; defaults are the Phase 5 decisions."""

    sound_enabled: bool = True
    warning_sound: bool = False       # WARNING silent unless opted in
    alarm_repeat_seconds: float = 2.0  # pause between alarm patterns
    notification_cooldown_seconds: float = 30.0  # min gap between ALARM toasts
    desktop_notification: bool = True
    gui_overlay: bool = False          # Tkinter banner; wired in Phase 7

    @classmethod
    def from_env(cls) -> "AlertConfig":
        return cls(
            sound_enabled=_env_bool("FIRE_ALERT_SOUND", True),
            warning_sound=_env_bool("FIRE_WARNING_SOUND", False),
            alarm_repeat_seconds=float(
                os.environ.get("FIRE_ALARM_REPEAT_SECONDS", 2.0)
            ),
            notification_cooldown_seconds=float(
                os.environ.get("FIRE_ALERT_COOLDOWN_SECONDS", 30.0)
            ),
            desktop_notification=_env_bool("FIRE_DESKTOP_NOTIFICATION", True),
            gui_overlay=_env_bool("FIRE_GUI_OVERLAY", False),
        )

    def validate(self) -> None:
        if self.alarm_repeat_seconds < 0:
            raise ValueError("alarm_repeat_seconds must be >= 0")
        if self.notification_cooldown_seconds < 0:
            raise ValueError("notification_cooldown_seconds must be >= 0")


# ---------------------------------------------------------------------------
# Sound backends (injectable for tests)
# ---------------------------------------------------------------------------

class WindowsSoundBackend:
    """winsound.Beep patterns (stdlib, Windows only). Beep blocks for its
    duration, which is why the manager always calls this off-thread."""

    name = "winsound"

    def __init__(self) -> None:
        import winsound  # raises ImportError off Windows

        self._winsound = winsound

    def alarm_once(self) -> None:
        for _ in range(3):
            self._winsound.Beep(1000, 250)
            time.sleep(0.1)

    def warning_beep(self) -> None:
        self._winsound.Beep(660, 200)


class TerminalBellBackend:
    """Fallback where winsound is unavailable: ASCII bell characters."""

    name = "terminal-bell"

    def alarm_once(self) -> None:
        sys.stdout.write("\a\a\a")
        sys.stdout.flush()

    def warning_beep(self) -> None:
        sys.stdout.write("\a")
        sys.stdout.flush()


class NullSoundBackend:
    name = "null"

    def alarm_once(self) -> None:
        pass

    def warning_beep(self) -> None:
        pass


def default_sound_backend():
    try:
        return WindowsSoundBackend()
    except Exception:
        return TerminalBellBackend()


# ---------------------------------------------------------------------------
# Desktop notification (best effort, no new dependencies)
# ---------------------------------------------------------------------------

def send_desktop_notification(title: str, message: str) -> bool:
    """Try the OS-native toast route; return True only if it was sent.

    Never raises: a missing tool or a failed toast must not break
    alerting (the console + sound + banner still fire).
    """
    try:
        if sys.platform.startswith("linux") and shutil.which("notify-send"):
            subprocess.run(
                ["notify-send", "--urgency=critical", title, message],
                timeout=5, check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            return True
        if sys.platform == "darwin" and shutil.which("osascript"):
            script = f'display notification "{message}" with title "{title}"'
            subprocess.run(
                ["osascript", "-e", script],
                timeout=5, check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            return True
        if sys.platform.startswith("win") and shutil.which("powershell"):
            # WinRT toast via PowerShell; single-quote-escape the text.
            t = title.replace("'", "''")
            m = message.replace("'", "''")
            script = (
                "[Windows.UI.Notifications.ToastNotificationManager,"
                "Windows.UI.Notifications,ContentType=WindowsRuntime] | Out-Null;"
                "$tpl=[Windows.UI.Notifications.ToastNotificationManager]::"
                "GetTemplateContent([Windows.UI.Notifications."
                "ToastTemplateType]::ToastText02);"
                "$texts=$tpl.GetElementsByTagName('text');"
                f"$texts.Item(0).AppendChild($tpl.CreateTextNode('{t}')) | Out-Null;"
                f"$texts.Item(1).AppendChild($tpl.CreateTextNode('{m}')) | Out-Null;"
                "$toast=[Windows.UI.Notifications.ToastNotification]::new($tpl);"
                "[Windows.UI.Notifications.ToastNotificationManager]::"
                "CreateToastNotifier('Fire Detection').Show($toast)"
            )
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                timeout=10, check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            return result.returncode == 0
    except Exception:
        return False
    return False


def format_alert(event: StateEvent) -> str:
    """One-line human-readable alert for console/banner/notification."""
    signal = event.signal_type.upper()
    if event.new_state == "ALARM":
        return (
            f"ALERT: {signal} DETECTED (confidence {event.confidence:.2f}, "
            f"{event.streak} consecutive frames)"
        )
    if event.new_state == "WARNING":
        return (
            f"WARNING: possible {signal} (confidence "
            f"{event.confidence:.2f}, streak {event.streak})"
        )
    return f"All clear: back to NORMAL ({event.previous_state} cleared)"


# ---------------------------------------------------------------------------
# Alert manager
# ---------------------------------------------------------------------------

class AlertManager:
    """Thread-safe, non-blocking alert dispatcher.

    handle_state_event() returns the list of actions taken (e.g.
    ["console", "sound_start", "notification"]) so Phase 6 storage can
    log action_taken. Sound/notification themselves run on daemon
    threads; the return value describes what was dispatched.
    """

    def __init__(
        self,
        config: Optional[AlertConfig] = None,
        sound_backend=None,
        notifier: Optional[Callable[[str, str], bool]] = None,
        printer: Callable[[str], None] = print,
        banner=None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config or AlertConfig()
        self.config.validate()
        self.sound_backend = (
            sound_backend if sound_backend is not None
            else default_sound_backend()
        )
        self.notifier = notifier or send_desktop_notification
        self.printer = printer
        self.banner = banner  # alerting.overlay.BannerOverlay or None
        self._clock = clock
        self._lock = threading.Lock()
        self._state = "NORMAL"
        self._alarm_stop: Optional[threading.Event] = None
        self._alarm_thread: Optional[threading.Thread] = None
        self._workers: list[threading.Thread] = []
        self._last_notification_at: Optional[float] = None
        self.last_error: Optional[str] = None
        self._silenced_until: Optional[float] = None  # None=not silenced
        self._silence_indefinite = False
        self._acknowledged = False
        self.operator_log: list[str] = []

    @property
    def state(self) -> str:
        return self._state

    @property
    def alarm_sounding(self) -> bool:
        return (
            self._alarm_thread is not None
            and self._alarm_thread.is_alive()
            and self._alarm_stop is not None
            and not self._alarm_stop.is_set()
        )

    @property
    def silenced(self) -> bool:
        if self._silence_indefinite:
            return True
        return (self._silenced_until is not None
                and self._clock() < self._silenced_until)

    @property
    def silence_remaining(self) -> float:
        if self._silence_indefinite:
            return -1.0  # until NORMAL / reset
        if self._silenced_until is None:
            return 0.0
        return max(0.0, self._silenced_until - self._clock())

    @property
    def acknowledged(self) -> bool:
        return self._acknowledged

    def alarm_status(self) -> dict:
        return {
            "silenced": self.silenced,
            "silence_remaining": round(self.silence_remaining, 1),
            "acknowledged": self._acknowledged,
            "sound_enabled": self.config.sound_enabled,
            "notification_enabled": self.config.desktop_notification,
            "alarm_sounding": self.alarm_sounding,
            "operator_log": list(self.operator_log[-10:]),
        }

    def silence(self, seconds: Optional[float] = None) -> dict:
        """Stop alarm sound now. seconds=None: until NORMAL/reset.
        State machine state is untouched; banner stays ALARM."""
        with self._lock:
            if seconds is None:
                self._silence_indefinite = True
                self._silenced_until = None
            else:
                self._silence_indefinite = False
                self._silenced_until = self._clock() + max(0.0, seconds)
            self.operator_log.append(
                f"silenced ({'until clear' if seconds is None else f'{seconds:.0f}s'})")
        self._stop_alarm_sound()
        self.printer("[ALARM] Silenced by operator")
        if seconds:
            def _resume():
                time.sleep(max(0.0, seconds))
                if self._state == "ALARM" and not self.silenced:
                    self._start_alarm_sound()
            threading.Thread(target=_resume, daemon=True).start()
        return self.alarm_status()

    def acknowledge(self) -> dict:
        """Operator aware: stop sound, mark acked, log it."""
        with self._lock:
            self._acknowledged = True
            self._silence_indefinite = True
            self.operator_log.append("acknowledged")
        self._stop_alarm_sound()
        self.printer("[ALARM] Acknowledged by operator")
        return self.alarm_status()

    def reset_operator_state(self) -> dict:
        """Clear silence/ack only. Does NOT change detection state;
        if still ALARM and sound enabled, alarm resumes."""
        with self._lock:
            self._silence_indefinite = False
            self._silenced_until = None
            self._acknowledged = False
            self.operator_log.append("operator state reset")
            state = self._state
        if state == "ALARM":
            self._start_alarm_sound()
        return self.alarm_status()

    def set_sound_enabled(self, enabled: bool) -> dict:
        with self._lock:
            self.config.sound_enabled = bool(enabled)
            state = self._state
        if not enabled:
            self._stop_alarm_sound()
        elif state == "ALARM" and not self.silenced:
            self._start_alarm_sound()
        return self.alarm_status()

    def set_notification_enabled(self, enabled: bool) -> dict:
        with self._lock:
            self.config.desktop_notification = bool(enabled)
        return self.alarm_status()

    def test_sound(self) -> dict:
        """Play one alarm pattern (async). Note: winsound.Beep has no
        volume control; loudness follows Windows system volume."""
        if self.config.sound_enabled:
            self._dispatch(self.sound_backend.alarm_once)
        return self.alarm_status()

    def _rearm(self) -> None:
        with self._lock:
            self._silence_indefinite = False
            self._silenced_until = None
            self._acknowledged = False

    # -- internal helpers ---------------------------------------------------

    def _dispatch(self, fn: Callable[[], None]) -> None:
        thread = threading.Thread(target=self._guarded, args=(fn,), daemon=True)
        with self._lock:
            self._workers = [t for t in self._workers if t.is_alive()]
            self._workers.append(thread)
        thread.start()

    def _guarded(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:  # backend failure must never crash alerting
            self.last_error = f"{type(exc).__name__}: {exc}"

    def _start_alarm_sound(self) -> bool:
        """Start the repeating alarm thread; False if already sounding."""
        if not self.config.sound_enabled or self.alarm_sounding or self.silenced:
            return False
        stop = threading.Event()
        self._alarm_stop = stop

        def loop() -> None:
            while not stop.is_set():
                self._guarded(self.sound_backend.alarm_once)
                stop.wait(self.config.alarm_repeat_seconds)

        self._alarm_thread = threading.Thread(target=loop, daemon=True)
        self._alarm_thread.start()
        return True

    def _stop_alarm_sound(self) -> bool:
        if self._alarm_stop is not None and not self._alarm_stop.is_set():
            self._alarm_stop.set()
            return True
        return False

    def _notify_alarm(self, event: StateEvent) -> bool:
        """Desktop notification, at most once per cooldown window."""
        if not self.config.desktop_notification:
            return False
        now = self._clock()
        if (
            self._last_notification_at is not None
            and now - self._last_notification_at
            < self.config.notification_cooldown_seconds
        ):
            return False
        self._last_notification_at = now
        message = format_alert(event)
        self._dispatch(lambda: self.notifier("Fire Detection", message))
        return True

    def _update_banner(self, event: StateEvent) -> bool:
        if self.banner is None:
            return False
        try:
            self.banner.update(event.new_state, format_alert(event))
            return True
        except Exception as exc:
            self.last_error = f"banner: {type(exc).__name__}: {exc}"
            return False

    # -- public interface -----------------------------------------------------

    def handle_state_event(self, event: StateEvent) -> list[str]:
        """Dispatch alerts for one state transition. Never blocks."""
        if event.new_state not in STATES:
            return ["ignored_unknown_state"]
        actions: list[str] = []
        with self._lock:
            previous = self._state
            self._state = event.new_state

        # Console always (fast, and the record of what happened).
        self.printer(f"[{event.new_state}] {format_alert(event)}")
        actions.append("console")
        if self._update_banner(event):
            actions.append("banner")

        if event.new_state == "ALARM":
            if previous == "ALARM":
                actions.append("deduped")  # sound already running
            if self._start_alarm_sound():
                actions.append("sound_start")
            elif self.silenced:
                actions.append("sound_silenced")
            elif not self.config.sound_enabled:
                actions.append("sound_disabled")
            if self._notify_alarm(event):
                actions.append("notification")
            elif self.config.desktop_notification:
                actions.append("notification_cooldown")
        elif event.new_state == "WARNING":
            if previous == "ALARM" and self._stop_alarm_sound():
                actions.append("sound_stop")
            if self.config.sound_enabled and self.config.warning_sound:
                self._dispatch(self.sound_backend.warning_beep)
                actions.append("warning_beep")
            else:
                actions.append("warning_silent")
        else:  # NORMAL
            if self._stop_alarm_sound():
                actions.append("sound_stop")
            self._rearm()  # next alarm sounds again
            actions.append("all_clear")
        return actions

    def wait_idle(self, timeout: float = 5.0) -> None:
        """Join one-shot worker threads (tests / clean shutdown)."""
        deadline = time.monotonic() + timeout
        while True:
            with self._lock:
                workers = [t for t in self._workers if t.is_alive()]
            if not workers or time.monotonic() >= deadline:
                return
            for t in workers:
                t.join(timeout=max(0.0, deadline - time.monotonic()))

    def stop(self) -> None:
        """Stop the alarm sound (app shutdown)."""
        self._stop_alarm_sound()


# Module-level default manager (ARCHITECTURE.md interface).
_default_manager: Optional[AlertManager] = None
_default_lock = threading.Lock()


def _get_default_manager() -> AlertManager:
    global _default_manager
    with _default_lock:
        if _default_manager is None:
            config = AlertConfig.from_env()
            banner = None
            if config.gui_overlay:
                from alerting.overlay import BannerOverlay

                banner = BannerOverlay()
                banner.start()  # best effort; False if no display
            _default_manager = AlertManager(config=config, banner=banner)
        return _default_manager


def handle_state_event(event: StateEvent) -> list[str]:
    """Fire alerts appropriate to event.new_state. Must not block."""
    return _get_default_manager().handle_state_event(event)


def reset_alerts() -> None:
    """Stop and forget the default manager (tests / shutdown)."""
    global _default_manager
    with _default_lock:
        if _default_manager is not None:
            _default_manager.stop()
        _default_manager = None
