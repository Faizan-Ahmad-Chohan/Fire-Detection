# TESTING.md — Phase 8 validation guide

How to prove (or disprove) that this system detects fire/smoke without
false-alarming. **Current status:** the harness, synthetic scenarios and
false-positive logic checks are done and passing. Real fire/smoke
validation is **blocked on a trained fire/smoke model** — the stock
YOLOv8-nano COCO weights have no fire/smoke classes, so with base
weights every real-fire scenario will honestly report as *missed*.
Do not claim fire detection works until the checklist below passes with
fine-tuned weights (`--weights models/<fire-smoke>.pt`).

## 1. Automated evaluation harness (`evaluate.py`)

Scenarios are labelled in a JSON manifest; the harness runs the full
pipeline over each clip and reports time-to-WARNING/ALARM, false
alarms, missed detections and event-level precision/recall/F1.

```bash
# Generate the built-in synthetic scenarios (no downloads)
python evaluate.py --generate-synthetic eval_synthetic

# Validate harness + logic with the scripted fake detector
python evaluate.py --manifest eval_synthetic/manifest.json --detector scripted

# Real model (add --weights once a fire/smoke model exists)
python evaluate.py --manifest eval_synthetic/manifest.json --detector model --imgsz 320

# Save a machine-readable report
python evaluate.py --manifest eval_synthetic/manifest.json --detector scripted --output report.json
```

Exit code is non-zero if any scenario false-alarms or is missed, so it
can gate a demo. Note: with base COCO weights the model run exits
non-zero (2 missed) — that is the honest baseline, not a harness bug.

Synthetic scenarios (90 frames @ 10 fps, onset frame 10):
flickering fire blob, steady orange lamp (trap), drifting smoke blob,
empty room, alternate-frame flicker false positive, 9-frame brief fire
(one short of the 10-frame rule).

### Adding your own footage

Copy the manifest format; paths are relative to the manifest file:

```json
{"scenarios": [
  {"name": "candle_2m", "source": "clips/candle.mp4", "expect": "alarm",
   "signal": "fire", "onset_frame": 45, "fps": 15,
   "notes": "real candle lit at frame 45, 2 m from webcam"},
  {"name": "sunset_window", "source": "clips/sunset.mp4",
   "expect": "no_alarm", "notes": "false-positive trap, 3 min clip"}
]}
```

Record `onset_frame` as the first frame where fire/smoke is visible —
time-to-alarm is measured from there. Keep clips in a local folder;
they are not committed (large binaries, and evidence is append-only
local data per `AGENTS.md`).

## 2. False-positive trap checklist

Each trap must run **without reaching ALARM** (brief WARNINGs are
acceptable but log them — they show the model is tempted). Run each
for at least 2–3 minutes, or as a labelled manifest clip.

- [ ] Sunset / bright orange window light
- [ ] Orange/red lamp or LED strip, steady and flickering modes
- [ ] Red/orange clothing moving in frame
- [ ] Steam from a kettle/shower; dust in sunlight; fog outside window
- [ ] TV/monitor playing a fire video, then switching scenes rapidly
- [ ] Camera flicker: lights switched on/off, auto-exposure hunting
- [ ] Moving shadows / reflections on a glossy surface
- [ ] Empty room, extended run (30+ min): zero ALARMs, count WARNINGs
- [ ] Person walking, waving, holding a phone torch

## 3. Real-fire checklist (only with trained weights)

Safety first: small controlled flame only (candle/lighter), on a
non-flammable surface, away from curtains/paper, never unattended,
extinguisher/water nearby. **Never** test with an uncontrolled fire.
A safer first step: play fire footage full-screen on a monitor/phone
and point the webcam at the screen (note: screen playback is easier
than real fire — reflections/flicker differ — so treat it as a smoke
test, not proof).

- [ ] Candle at 1 m / 2 m / 3 m: record time-to-WARNING and ALARM
- [ ] Lighter flame briefly (2 s) then out: WARNING at most, no ALARM
      unless sustained ≥10 processed frames above 0.55 confidence
- [ ] Incense/controlled smoke source: smoke signal reaches ALARM
- [ ] Flame removed after ALARM: returns to NORMAL after the
      30-clear-frame cool-down, alarm sound stops, event logged
- [ ] Evidence check: SQLite rows + snapshot JPEGs match what happened
      (`data/events.db`, `evidence/`)

## 4. Recording results

For every run, record — in `MEMORY.md` or a dated note — the weights
file, scenario, expected vs observed outcome, frames/seconds to
WARNING/ALARM, and any false WARNINGs. Use the harness JSON report
(`--output`) rather than retyping numbers. A result that isn't
recorded with its conditions doesn't count (see
`.skills/false-positive-check` and `.skills/verify-before-done`).

| Date | Weights | Scenario | Expected | Observed | Frames to ALARM | Notes |
|------|---------|----------|----------|----------|-----------------|-------|
| 2026-12-20 | scripted fake | synthetic ×6 | 2 alarm / 4 no-alarm | TP=2 FP=0 FN=0 TN=4 | 9 (0.9 s @10 fps) | harness/logic validation |
| 2026-12-20 | yolov8n.pt (COCO base) | synthetic ×6 | 2 alarm / 4 no-alarm | TP=0 FP=0 FN=2 TN=4 | — | honest baseline: no fire/smoke classes |

## 5. Demo script (presentation day)

1. **Setup (before audience):** laptop plugged in, webcam uncovered,
   `python main.py --source webcam` tested once, volume up, a candle +
   lighter + non-flammable plate ready (or fire video on phone),
   `data/events.db`/`evidence/` from rehearsal left as-is (append-only).
2. **Open with the problem:** single-frame detectors false-alarm;
   show the state banner green NORMAL on the empty room.
3. **False-positive trap first:** orange lamp / sunset image / red
   clothing — system stays NORMAL (or brief WARNING). Explain the
   >0.55 confidence + 10-consecutive-frame rule.
4. **Real detection:** light the candle (or play fire footage) —
   WARNING (amber) then ALARM (red banner + alarm sound + toast).
   Point out time-to-alarm.
5. **Evidence:** extinguish; after cool-down show the logged events
   and snapshot JPEGs. "Every transition is recorded, append-only."
6. **Honest limitations:** CPU FPS, model training data, what it
   hasn't been tested against. Never claim more than §2–§3 prove.
7. **Fallback:** if live detection fails, run
   `python evaluate.py --manifest eval_synthetic/manifest.json --detector scripted`
   and the `--logic-check` / `--alert-check` demos, and say plainly
   that live detection failed today rather than faking it.

## 6. Regression suite

```bash
python -m pytest -q
python main.py --logic-check
python main.py --alert-check
python main.py --storage-check
python main.py --ingest-check --source <video.mp4> --max-frames 90
python main.py --detect-check --source <video.mp4> --max-frames 30
```
