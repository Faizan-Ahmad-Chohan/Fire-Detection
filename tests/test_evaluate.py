"""Phase 8 tests: evaluation harness metrics, manifest, synthetic run."""

import json

import pytest

from evaluate import (ScenarioResult, ScriptedDetector, aggregate,
                      evaluate, generate_synthetic, load_manifest,
                      score_scenario)


def test_score_alarm_latency_and_outcome():
    scenario = {"expect": "alarm", "onset_frame": 10, "fps": 10}
    transitions = [{"frame": 10, "to": "WARNING"},
                   {"frame": 19, "to": "ALARM"}]
    scored = score_scenario(scenario, transitions)
    assert scored["outcome"] == "true_positive"
    assert scored["frames_to_warning"] == 0
    assert scored["frames_to_alarm"] == 9
    assert scored["seconds_to_alarm"] == 0.9


def test_score_missed_and_false_alarm():
    assert score_scenario({"expect": "alarm"}, [])["outcome"] == "missed"
    alarm = [{"frame": 5, "to": "ALARM"}]
    assert score_scenario({"expect": "no_alarm"},
                          alarm)["outcome"] == "false_alarm"
    assert score_scenario({"expect": "no_alarm"},
                          [])["outcome"] == "true_negative"


def test_aggregate_precision_recall_f1():
    results = [ScenarioResult(name=n, expect="alarm", outcome=o,
                              frames_to_alarm=9 if o == "true_positive" else None)
               for n, o in [("a", "true_positive"), ("b", "true_positive"),
                            ("c", "false_alarm"), ("d", "missed"),
                            ("e", "true_negative")]]
    agg = aggregate(results)
    assert (agg["true_positives"], agg["false_alarms"], agg["missed"],
            agg["true_negatives"]) == (2, 1, 1, 1)
    assert agg["precision"] == pytest.approx(2 / 3, abs=1e-4)
    assert agg["recall"] == pytest.approx(2 / 3, abs=1e-4)
    assert agg["f1"] == pytest.approx(2 / 3, abs=1e-4)
    assert agg["mean_frames_to_alarm"] == 9.0


def test_scripted_detector_patterns():
    sustained = ScriptedDetector({"signal": "fire", "from_frame": 2,
                                  "to_frame": 4, "confidence": 0.9})
    assert [bool(sustained.run_inference_debug(None)) for _ in range(6)] == \
        [False, False, True, True, True, False]
    flicker = ScriptedDetector({"signal": "smoke", "from_frame": 0,
                                "to_frame": 5, "pattern": "flicker"})
    assert [bool(flicker.run_inference_debug(None)) for _ in range(6)] == \
        [True, False, True, False, True, False]
    assert ScriptedDetector(None).run_inference_debug(None) == []


def test_manifest_validation(tmp_path):
    bad = tmp_path / "manifest.json"
    bad.write_text(json.dumps({"scenarios": [
        {"name": "x", "source": "x.mp4", "expect": "maybe"}]}))
    with pytest.raises(ValueError):
        load_manifest(bad)


def test_synthetic_scripted_end_to_end(tmp_path):
    manifest = generate_synthetic(tmp_path / "synth")
    report = evaluate(manifest, detector_kind="scripted")
    agg = report["aggregate"]
    assert agg["true_positives"] == 2
    assert agg["false_alarms"] == 0
    assert agg["missed"] == 0
    assert agg["true_negatives"] == 4
    assert agg["precision"] == 1.0 and agg["recall"] == 1.0
    by_name = {r["name"]: r for r in report["results"]}
    assert by_name["flickering_fire"]["frames_to_alarm"] == 9
    assert by_name["drifting_smoke"]["alarm_frame"] == 19
    assert by_name["steady_orange_lamp"]["alarm_frame"] is None
    assert by_name["flicker_false_positive"]["alarm_frame"] is None
    assert by_name["empty_room"]["transitions"] == []
    assert all(r["processed"] == 90 for r in report["results"])


def test_missing_source_reported_not_hidden(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"scenarios": [
        {"name": "gone", "source": "nope.mp4", "expect": "alarm"}]}))
    report = evaluate(manifest, detector_kind="scripted")
    result = report["results"][0]
    assert result["error"] and "not found" in result["error"]
    assert result["outcome"] == "missed"
