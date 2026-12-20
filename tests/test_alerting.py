"""Phase 5 tests: alerting & local response.

Mocked sound backend / notifier / printer — no real audio, display,
or network. Covers: ALARM triggers, WARNING silent by default,
de-duplication + notification cooldown, stop on NORMAL/downgrade,
disabled sound, backend failure, non-blocking dispatch, env config,
banner helpers.
"""

import os
import sys
import threading
import time

import numpy as np
import pytest

from alerting.alerts import (
    AlertConfig,
    AlertManager,
    format_alert,
    send_desktop_notification,
)
from alerting.overlay import BannerOverlay, banner_style, frame_to_ppm
from contracts import StateEvent


def event(state, previous="NORMAL", signal="fire", conf=0.9, streak=10):
    return StateEvent(
        timestamp=0.0, signal_type=signal, new_state=state,
        confidence=conf, previous_state=previous, streak=streak,
    )


class FakeSound:
    name = "fake"

    def __init__(self, fail=False, delay=0.0):
        self.alarm_calls = 0
        self.warning_calls = 0
        self.fail = fail
        self.delay = delay
        self._lock = threading.Lock()

    def alarm_once(self):
        with self._lock:
            self.alarm_calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise RuntimeError("no audio device")

    def warning_beep(self):
        with self._lock:
            self.warning_calls += 1
        if self.fail:
            raise RuntimeError("no audio device")


def make_manager(config=None, sound=None, notifier=None, clock=None):
    lines, notes = [], []
    manager = AlertManager(
        config=config or AlertConfig(alarm_repeat_seconds=0.05),
        sound_backend=sound or FakeSound(),
        notifier=notifier or (lambda t, m: notes.append((t, m)) or True),
        printer=lines.append,
        clock=clock or time.monotonic,
    )
    return manager, lines, notes


def wait_for(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_alarm_triggers_sound_notification_console():
    sound = FakeSound()
    m, lines, notes = make_manager(sound=sound)
    actions = m.handle_state_event(event("ALARM", previous="WARNING"))
    assert "sound_start" in actions and "notification" in actions
    assert m.alarm_sounding
    assert wait_for(lambda: sound.alarm_calls >= 2)  # repeats
    m.wait_idle()
    assert len(notes) == 1 and "FIRE" in notes[0][1]
    assert any("ALERT: FIRE DETECTED" in line for line in lines)
    m.stop()


def test_warning_silent_by_default():
    sound = FakeSound()
    m, lines, notes = make_manager(sound=sound)
    actions = m.handle_state_event(event("WARNING", streak=3))
    assert "warning_silent" in actions
    m.wait_idle()
    assert sound.warning_calls == 0 and sound.alarm_calls == 0
    assert notes == []  # no desktop toast for WARNING
    assert any("WARNING: possible FIRE" in line for line in lines)


def test_warning_beep_when_enabled():
    sound = FakeSound()
    config = AlertConfig(warning_sound=True, alarm_repeat_seconds=0.05)
    m, _, _ = make_manager(config=config, sound=sound)
    actions = m.handle_state_event(event("WARNING", streak=3))
    assert "warning_beep" in actions
    m.wait_idle()
    assert sound.warning_calls == 1


def test_repeated_alarm_deduped_and_notification_cooldown():
    now = [1000.0]
    m, _, notes = make_manager(clock=lambda: now[0])
    m.handle_state_event(event("ALARM", previous="WARNING"))
    thread = m._alarm_thread
    actions = m.handle_state_event(event("ALARM", previous="ALARM"))
    assert "deduped" in actions
    assert "sound_start" not in actions
    assert "notification_cooldown" in actions
    assert m._alarm_thread is thread  # sound never restarted
    m.wait_idle()
    assert len(notes) == 1
    now[0] += 31.0  # past the 30s cooldown: notify again, still deduped
    actions = m.handle_state_event(event("ALARM", previous="ALARM"))
    assert "notification" in actions and "sound_start" not in actions
    m.wait_idle()
    assert len(notes) == 2
    m.stop()


def test_sound_stops_on_normal_and_on_downgrade():
    sound = FakeSound()
    m, lines, _ = make_manager(sound=sound)
    m.handle_state_event(event("ALARM", previous="WARNING"))
    assert wait_for(lambda: sound.alarm_calls >= 1)
    actions = m.handle_state_event(
        event("NORMAL", previous="ALARM", conf=0.0, streak=0))
    assert "sound_stop" in actions and "all_clear" in actions
    assert not m.alarm_sounding
    calls = sound.alarm_calls
    time.sleep(0.2)
    assert sound.alarm_calls == calls  # loop really stopped
    assert any("All clear" in line for line in lines)

    m.handle_state_event(event("ALARM", previous="WARNING"))
    assert m.alarm_sounding
    actions = m.handle_state_event(event("WARNING", previous="ALARM"))
    assert "sound_stop" in actions and not m.alarm_sounding
    m.stop()


def test_disabled_sound_still_alerts_console_and_notification():
    sound = FakeSound()
    config = AlertConfig(sound_enabled=False, alarm_repeat_seconds=0.05)
    m, lines, notes = make_manager(config=config, sound=sound)
    actions = m.handle_state_event(event("ALARM", previous="WARNING"))
    assert "sound_disabled" in actions and "notification" in actions
    m.wait_idle()
    assert sound.alarm_calls == 0 and len(notes) == 1 and lines


def test_backend_failure_never_crashes():
    sound = FakeSound(fail=True)

    def bad_notifier(title, message):
        raise RuntimeError("toast exploded")

    m, _, _ = make_manager(sound=sound, notifier=bad_notifier)
    actions = m.handle_state_event(event("ALARM", previous="WARNING"))
    assert "sound_start" in actions
    assert wait_for(lambda: m.last_error is not None)
    # Manager still responsive afterwards.
    actions = m.handle_state_event(
        event("NORMAL", previous="ALARM", conf=0.0, streak=0))
    assert "all_clear" in actions
    m.wait_idle()
    m.stop()


def test_handle_state_event_does_not_block():
    # Slow audio backend (1s per pattern) must not stall the caller:
    # this is the "never block ingestion" rule.
    sound = FakeSound(delay=1.0)
    m, _, _ = make_manager(sound=sound)
    started = time.perf_counter()
    m.handle_state_event(event("ALARM", previous="WARNING"))
    assert time.perf_counter() - started < 0.5
    m.stop()


def test_unknown_state_ignored():
    m, lines, _ = make_manager()
    assert m.handle_state_event(event("BOGUS")) == ["ignored_unknown_state"]
    assert lines == []


def test_env_config(monkeypatch):
    monkeypatch.setenv("FIRE_ALERT_SOUND", "0")
    monkeypatch.setenv("FIRE_WARNING_SOUND", "1")
    monkeypatch.setenv("FIRE_ALARM_REPEAT_SECONDS", "0.5")
    monkeypatch.setenv("FIRE_ALERT_COOLDOWN_SECONDS", "60")
    config = AlertConfig.from_env()
    assert config.sound_enabled is False
    assert config.warning_sound is True
    assert config.alarm_repeat_seconds == 0.5
    assert config.notification_cooldown_seconds == 60.0
    with pytest.raises(ValueError):
        AlertConfig(alarm_repeat_seconds=-1).validate()


def test_format_alert():
    assert "SMOKE DETECTED" in format_alert(
        event("ALARM", signal="smoke"))
    assert "possible SMOKE" in format_alert(
        event("WARNING", signal="smoke", streak=2))
    assert "All clear" in format_alert(
        event("NORMAL", previous="ALARM", conf=0.0, streak=0))


def test_desktop_notification_never_raises():
    # In this VM there is no notify-send/display; must return a bool.
    assert send_desktop_notification("t", "m") in (True, False)


def test_banner_style_and_ppm():
    assert banner_style("ALARM")[0] == "#c0392b"  # red banner
    assert banner_style("WARNING")[0] != banner_style("ALARM")[0]
    assert banner_style("NORMAL")[0] != banner_style("ALARM")[0]
    frame = np.zeros((2, 3, 3), dtype=np.uint8)
    frame[0, 0] = (10, 20, 30)  # BGR
    ppm = frame_to_ppm(frame)
    header, _, pixels = ppm.partition(b"255\n")
    assert header.startswith(b"P6\n3 2\n")
    assert pixels[:3] == bytes((30, 20, 10))  # converted to RGB
    assert len(pixels) == 2 * 3 * 3


def test_overlay_update_without_display():
    overlay = BannerOverlay()
    overlay.update("ALARM", "ALERT: FIRE DETECTED")  # no window yet
    assert overlay.state == "ALARM"
    overlay.set_frame(np.zeros((480, 640, 3), dtype=np.uint8))
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        # Headless Linux (CI/VM): start must fail cleanly, not crash.
        assert overlay.start(timeout=2.0) is False
    # (Windows/macOS have a display without DISPLAY: not a headless case.)
