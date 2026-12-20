"""Alarm controls: silence/ack/reset/re-arm/test/settings."""

import time

from alerting.alerts import AlertConfig, AlertManager
from contracts import StateEvent


class CountingBackend:
    name = "counting"

    def __init__(self):
        self.alarms = 0
        self.beeps = 0

    def alarm_once(self):
        self.alarms += 1

    def warning_beep(self):
        self.beeps += 1


def _event(state, prev="NORMAL"):
    return StateEvent(timestamp=time.time(), signal_type="fire",
                      new_state=state, previous_state=prev,
                      confidence=0.9, streak=10)


def _manager():
    backend = CountingBackend()
    mgr = AlertManager(
        config=AlertConfig(alarm_repeat_seconds=0.05,
                           desktop_notification=False),
        sound_backend=backend, printer=lambda *_: None)
    return mgr, backend


def test_silence_stops_sound_and_rearms_on_normal():
    mgr, backend = _manager()
    mgr.handle_state_event(_event("ALARM", "WARNING"))
    time.sleep(0.15)
    assert mgr.alarm_sounding and backend.alarms >= 1
    status = mgr.silence()
    assert status["silenced"] and not mgr.alarm_sounding
    count = backend.alarms
    time.sleep(0.15)
    assert backend.alarms == count  # stays silent while ALARM
    assert mgr.state == "ALARM"  # state machine untouched
    mgr.handle_state_event(_event("NORMAL", "ALARM"))
    assert not mgr.silenced and not mgr.acknowledged  # re-armed
    mgr.handle_state_event(_event("ALARM", "WARNING"))
    time.sleep(0.1)
    assert mgr.alarm_sounding  # next alarm sounds again
    mgr.stop()


def test_timed_silence_and_ack_and_reset():
    mgr, backend = _manager()
    mgr.handle_state_event(_event("ALARM", "WARNING"))
    mgr.silence(seconds=60)
    assert mgr.silenced and 0 < mgr.silence_remaining <= 60
    mgr.reset_operator_state()
    assert not mgr.silenced
    time.sleep(0.1)
    assert mgr.alarm_sounding  # reset while ALARM resumes sound
    mgr.acknowledge()
    assert mgr.acknowledged and not mgr.alarm_sounding
    assert "acknowledged" in mgr.operator_log
    mgr.stop()


def test_settings_and_test_sound():
    mgr, backend = _manager()
    mgr.test_sound()
    mgr.wait_idle()
    assert backend.alarms == 1
    mgr.set_sound_enabled(False)
    mgr.handle_state_event(_event("ALARM", "WARNING"))
    time.sleep(0.1)
    assert not mgr.alarm_sounding
    mgr.set_notification_enabled(False)
    assert mgr.alarm_status()["notification_enabled"] is False
    mgr.stop()
