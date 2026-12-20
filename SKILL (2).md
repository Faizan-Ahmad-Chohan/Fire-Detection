---
name: test-every-component
description: Apply before marking any phase in PHASES.md complete. Requires testing each module (ingestion, detection, logic, alerting, storage) on its own, with its own inputs and outputs — not just an end-to-end "it ran" pass.
---

# test-every-component

An end-to-end run that "looked fine" is not proof that every piece works — a bug in one module can be masked by another, or simply never exercised because the happy path didn't touch it. Each module gets tested on its own, against the contract it's supposed to satisfy (see `ARCHITECTURE.md`), before it's considered part of a working pipeline.

## Per-module checklist

**`ingestion/`**
- [ ] Yields frames from a webcam source
- [ ] Yields frames from a video-file source, using the same interface
- [ ] Frames are actually downscaled to 640×480 (check a frame's shape, don't assume)
- [ ] Capture continues (or fails cleanly) if the camera/file is briefly interrupted
- [ ] The ring buffer doesn't grow unbounded if downstream processing lags

**`detection/`**
- [ ] Returns a `DetectionResult` with the exact shape defined in `ARCHITECTURE.md`
- [ ] Returns an empty detection list (not an error) when nothing is present in frame
- [ ] Fire and smoke are reported as separate signals, never merged
- [ ] Runs at an acceptable speed on CPU alone (benchmark it, don't assume)

**`logic/`**
- [ ] Confidence threshold (0.55) is actually enforced — test with a detection just above and just below it
- [ ] Consecutive-frame counter resets correctly when a streak breaks (see `.skills/false-positive-check` for the full false-positive test suite)
- [ ] All three states (`NORMAL`, `WARNING`, `ALARM`) are reachable and observed, not just inferred from code reading
- [ ] A `StateEvent` is emitted only on an actual state change, never once per frame

**`alerting/`**
- [ ] Audio alarm fires independently of the GUI and notifications (test it alone)
- [ ] GUI overlay shows the ALERT banner independently (test it alone)
- [ ] Each configured notification channel (desktop/Telegram/WhatsApp/email) is tested individually — a failure in one shouldn't silently block the others
- [ ] Alerting doesn't block or delay the frame-ingestion loop (per `AGENTS.md`)

**`storage/`**
- [ ] A written event row can actually be read back and matches what was logged
- [ ] An evidence JPEG is saved and is a valid, openable image
- [ ] Evidence paths/log rows are append-only — a later write doesn't silently overwrite or delete an earlier one

## Reporting

For each module tested, state what was run and what was actually observed — not "should work" or "looks correct from the code." If a module wasn't tested, say so explicitly rather than letting it pass silently (see `.skills/verify-before-done`).
