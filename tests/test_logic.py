"""Phase 4 tests: temporal filtering & decision logic.

Simulated detection sequences only — no camera, model, or network.
Covers the false-positive-check skill: flicker / isolated frames must
never reach ALARM; sustained signal must; cool-down must not flap.
"""

from contracts import Detection, DetectionResult
from logic.state_machine import StateMachine, reset_state, update_state


def result(frame_id, *dets, timestamp=None):
    return DetectionResult(
        frame_id=frame_id,
        timestamp=float(frame_id) * 0.1 if timestamp is None else timestamp,
        detections=[
            Detection(signal_type=s, confidence=c, bbox=(0, 0, 10, 10))
            for s, c in dets
        ],
    )


def feed(machine, frames):
    """frames: list of tuples of (signal, confidence); returns events."""
    events = []
    for i, dets in enumerate(frames):
        event = machine.update_state(result(i, *dets))
        if event is not None:
            events.append(event)
    return events


FIRE = (("fire", 0.9),)
SMOKE = (("smoke", 0.9),)
CLEAR = ()


def test_single_frame_false_positive_never_alarms():
    m = StateMachine()
    events = feed(m, [FIRE] + [CLEAR] * 20)
    assert [e.new_state for e in events] == ["WARNING", "NORMAL"]
    assert m.state == "NORMAL"


def test_nine_frames_warning_only():
    m = StateMachine()
    events = feed(m, [FIRE] * 9)
    assert [e.new_state for e in events] == ["WARNING"]
    assert m.state == "WARNING"
    assert m.streak("fire") == 9


def test_ten_frames_alarm():
    m = StateMachine()
    events = feed(m, [FIRE] * 10)
    assert [e.new_state for e in events] == ["WARNING", "ALARM"]
    alarm = events[-1]
    assert alarm.signal_type == "fire"
    assert alarm.previous_state == "WARNING"
    assert alarm.streak == 10
    assert alarm.confidence == 0.9
    assert m.state == "ALARM"


def test_event_only_on_transition_not_per_frame():
    m = StateMachine()
    events = feed(m, [FIRE] * 25)
    assert [e.new_state for e in events] == ["WARNING", "ALARM"]


def test_flicker_resets_streak():
    m = StateMachine()
    # 9 on, 1 off, 9 on: never 10 consecutive -> never ALARM.
    events = feed(m, [FIRE] * 9 + [CLEAR] + [FIRE] * 9)
    assert "ALARM" not in [e.new_state for e in events]
    assert m.state == "WARNING"
    assert m.streak("fire") == 9


def test_confidence_boundary_strictly_greater_than_055():
    m = StateMachine()
    events = feed(m, [(("fire", 0.55),)] * 15)
    assert events == []
    assert m.state == "NORMAL"
    m2 = StateMachine()
    events2 = feed(m2, [(("fire", 0.56),)] * 10)
    assert [e.new_state for e in events2] == ["WARNING", "ALARM"]


def test_cooldown_returns_to_normal_after_30_clear():
    m = StateMachine()
    events = feed(m, [FIRE] * 10 + [CLEAR] * 29)
    assert m.state == "ALARM"  # 29 clear frames: still cooling down
    event = m.update_state(result(39))
    assert event is not None and event.new_state == "NORMAL"
    assert event.previous_state == "ALARM"
    assert m.state == "NORMAL"


def test_cooldown_does_not_flap_on_borderline():
    m = StateMachine()
    feed(m, [FIRE] * 10)
    # Alternating clear/qualifying during cool-down: alarm stays on,
    # no transitions emitted.
    events = []
    frame_id = 10
    for _ in range(20):
        for dets in (CLEAR, FIRE):
            event = m.update_state(result(frame_id, *dets))
            frame_id += 1
            if event is not None:
                events.append(event)
    assert events == []
    assert m.state == "ALARM"


def test_fire_and_smoke_independent():
    m = StateMachine()
    # Smoke alarms while fire only flickers.
    frames = [SMOKE + FIRE] + [SMOKE] * 9
    events = feed(m, frames)
    assert [e.new_state for e in events] == ["WARNING", "ALARM"]
    assert events[-1].signal_type == "smoke"
    assert m.signal_state("smoke") == "ALARM"
    assert m.signal_state("fire") == "NORMAL"
    # Fire streak alone does not clear smoke's alarm.
    assert m.state == "ALARM"


def test_alarm_holds_while_other_signal_warns_then_clears():
    m = StateMachine()
    feed(m, [FIRE] * 10)  # fire ALARM, frame_ids 0..9
    # 30 clear-for-fire frames but smoke present for last 5: overall
    # goes ALARM -> WARNING (smoke), not straight to NORMAL.
    events = []
    for i in range(10, 40):
        dets = SMOKE if i >= 35 else CLEAR
        event = m.update_state(result(i, *dets))
        if event is not None:
            events.append(event)
    assert [e.new_state for e in events] == ["WARNING"]
    assert m.state == "WARNING"
    assert m.signal_state("fire") == "NORMAL"
    assert m.signal_state("smoke") == "WARNING"


def test_frame_id_gap_resets_partial_streak():
    m = StateMachine()
    for i in range(9):
        m.update_state(result(i, *FIRE))
    assert m.streak("fire") == 9
    # Dropped frames: next processed frame_id jumps 8 -> 20.
    m.update_state(result(20, *FIRE))
    assert m.streak("fire") == 1
    assert m.state == "WARNING"


def test_timestamp_gap_resets_partial_streak():
    m = StateMachine()
    for i in range(9):
        m.update_state(result(i, *FIRE, timestamp=i * 0.1))
    m.update_state(result(9, *FIRE, timestamp=100.0))  # long pause
    assert m.streak("fire") == 1


def test_unknown_signal_ignored_and_best_confidence_used():
    m = StateMachine()
    events = feed(m, [(("person", 0.99),)] * 12)
    assert events == [] and m.state == "NORMAL"
    m2 = StateMachine()
    # Two fire boxes, one below threshold: best qualifying one counts.
    event = m2.update_state(result(0, ("fire", 0.4), ("fire", 0.8)))
    assert event is not None and event.confidence == 0.8


def test_module_level_interface():
    reset_state()
    try:
        events = []
        for i in range(10):
            event = update_state(result(i, *FIRE))
            if event is not None:
                events.append(event.new_state)
        assert events == ["WARNING", "ALARM"]
    finally:
        reset_state()


def test_config_validation():
    for kwargs in (
        {"confidence_threshold": 1.0},
        {"consecutive_required": 0},
        {"cooldown_clear_frames": 0},
        {"max_frame_gap_seconds": 0},
    ):
        try:
            StateMachine(**kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected ValueError for {kwargs}")
