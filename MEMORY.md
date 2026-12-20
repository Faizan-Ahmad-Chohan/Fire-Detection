# MEMORY.md

This is a running log — not the plan, not the task list. `PLAN.md` says what the architecture is *supposed* to be; this file records what was actually decided, discovered, or learned while building it, so the same question doesn't get re-litigated or the same bug re-introduced in a later session.

Add to this as you go. Newest entries at the bottom of each section is fine, or group by date — whatever's easiest to scan later.

## Architectural decisions (locked in during planning — don't silently change these)

- Confidence threshold for a candidate detection is **0.55**. Chosen to balance sensitivity against false positives; not a magic number, but don't move it without a reason logged here.
- A signal needs **≥10 consecutive frames** above threshold before it's treated as real. This is the primary false-positive defense (flicker, shadows, one-off misreads) — see `PLAN.md`.
- Fire and smoke are tracked as **independent signals**, not merged into one score.
- The core detection loop must work **fully offline** — notifications are the only sanctioned network calls, and only when configured.

## Known issues / gotchas

- **Windows webcam backend (2026-12-20):** OpenCV's default MSMF backend failed to grab frames on the user's laptop (`cap_msmf.cpp` OnReadSample error -1072875772, 0 frames). Switching webcam capture to DirectShow (`cv2.CAP_DSHOW`, with default-backend fallback) fixed it: 90 frames, 640x480, ingest check PASSED. Observed ~1 FPS (90 frames in 90.6s) at the camera's default format — investigate MJPG FOURCC and explicit capture resolution/FPS settings during Phase 3 benchmarking; the 10-consecutive-frame rule assumes a much higher frame rate.

*(empty for now — log anything unexpected here as it's hit, e.g. a library quirk, a platform-specific bug, a model that behaves differently than documented)*

- Example of the kind of thing that belongs here: "`cv2.VideoCapture` on \[laptop OS/webcam model] defaults to an unexpected resolution — had to set `CAP_PROP_FRAME_WIDTH` explicitly before downscaling."

## Lessons learned

*(empty for now)*

- Example: "YOLOv8-nano on CPU ran well under target FPS at 640×480 but dropped badly above that — downscaling earlier in the pipeline mattered more than expected."

## Open question resolutions

Track here once an "Open question" from `PLAN.md` gets settled, so the reasoning isn't lost:

- **`ALARM → NORMAL` cool-down:** decided Phase 4 (2026-12-20): 30 consecutive clear frames, then straight to NORMAL (no WARNING step). Qualifying frame during cool-down resets clear counter. Configurable via `FIRE_COOLDOWN_FRAMES`.
- **Shared vs. parallel state machines for fire/smoke:** decided Phase 4 (2026-12-20): parallel per-signal streaks/states feeding one overall state (most severe wins); StateEvent only on overall transition, attributed to the triggering signal.
- **Which notification channels ship for the demo:** decided Phase 5 (2026-12-20): local only — console + audio alarm + Tkinter banner + best-effort desktop toast. Telegram/WhatsApp/email NOT implemented; they need user credentials and explicit opt-in (local-only rule) and remain scaffolded in `.env.example` until the user asks.

## Phase 1 decisions (2026-12-20)

- **Headless OpenCV** (`opencv-python-headless`) in `requirements.txt`: the
  app GUI is Tkinter/PySide (Phase 5), so OpenCV needs no GUI windows of its
  own; headless also works on CI/servers. Note: ultralytics pulls in
  `opencv-python` (non-headless) as its own dependency, so both end up
  installed at the same version — harmless so far, watch for GUI conflicts
  in Phase 5.
- **CPU-only PyTorch**: installed torch/torchvision from the PyTorch CPU
  index (`download.pytorch.org/whl/cpu`) before ultralytics, per the
  CPU-friendly rule in `AGENTS.md`. The default PyPI torch wheel is much
  larger (547 MB, CUDA-bundled) and its download failed mid-way here; the
  CPU wheel installed cleanly. `requirements.txt` documents this option.
- **Venv outside the repo** for verification (never committed); on the
  user's laptop a normal in-repo `venv/` is fine because `.gitignore`
  excludes it.
- **Model weights deferred to Phase 3**: Phase 1 only verifies the
  Ultralytics/YOLO import (`check_env.py`); no `*.pt` downloaded.
- **Duplicate docs merged, not just deleted**: Mermaid diagram from
  `README (1).md` → `README.md`; two extra workflow rules from
  `AGENTS (1).md` → `AGENTS.md`; the four `SKILL*.md` files are four
  distinct skills, now at `.skills/<name>/SKILL.md`.
- **Verified Phase 1 run** (2026-12-20): Python 3.12.3, OpenCV 5.1.0,
  NumPy 2.5.5, Ultralytics 8.4.250, torch 2.16.0+cpu; `check_env.py`
  ALL CHECKS PASSED; `pytest` 3 passed.

## Phase 2 decisions (2026-12-20)

- **Source parsing** (`ingestion/capture.py:parse_source`): `"webcam"` → index 0,
  digit string → camera index, `rtsp://`/`http(s)://` → IP camera URL,
  anything else → video file path (must exist, else `CaptureError` with a
  clear message). Same `capture_frames(source)` interface for all kinds.
- **Ring buffer policy**: bounded (default 30 frames), drop-oldest on
  overflow with a `dropped` counter. Capture never blocks on a slow
  consumer and memory never grows unbounded (AGENTS.md rule).
- **ThreadedCapture**: producer thread runs `capture_frames` into the
  buffer; producer errors surface to the consumer as `CaptureError`;
  live sources fail cleanly after 30 consecutive read failures instead of
  hanging; video files end normally at EOF.
- **Downscale once in ingestion** to 640×480 (`INTER_AREA` when shrinking).
- **Verified Phase 2 run** (2026-12-20, VM, no camera): pytest 10 passed
  (7 new ingestion tests on a synthetic 1280×720 MP4); ingest-check on
  90-frame synthetic file: 90 received, shape (480, 640, 3), 0 dropped,
  ~150 FPS. Webcam NOT verified here (no camera device; clean
  `CaptureError` observed) — laptop check still pending.

## Phase 3 decisions (2026-12-20)

- **Engine first, base weights**: user chose building the detection engine
  with stock YOLOv8-nano base weights (`models/yolov8n.pt`, 6.3 MB,
  gitignored) to verify inference, then training/finding a real fire/smoke
  model as its own step. Base COCO weights have NO fire/smoke classes —
  fire/smoke output is legitimately empty with them; do not claim fire
  detection works until fine-tuned weights are in place.
- **Weights configurable**: `--weights` arg > `FIRE_MODEL_WEIGHTS` env >
  `models/yolov8n.pt`; missing weights raise a clear error with download
  instructions. Fine-tuned model swaps in with no code changes.
- **Class mapping is token-based**: fire/flame/wildfire -> fire, smoke ->
  smoke. COCO's "fire hydrant" must NOT count as fire (caught by test).
- **Confidence floor 0.25 in engine**; the 0.55 threshold + 10-frame rule
  stay in Stage 3 logic (Phase 4) so candidates are not discarded early.
- **CPU benchmark (VM, 2026-12-20)**: 254 ms/frame (3.9 FPS) at imgsz 640;
  102 ms/frame (9.8 FPS) at imgsz 320. Laptop webcam capture is ~1 FPS
  (DirectShow default format), so capture — not inference — is the current
  bottleneck on the user's laptop; MJPG FOURCC still to investigate.
- **Verified Phase 3 run**: pytest 18 passed; synthetic-video
  `--detect-check` 30 frames PASSED (19 raw COCO detections, fire=0
  smoke=0 as expected with base weights).

## Phase 4 decisions (2026-12-20)

- **Parallel per-signal state machines, one overall state**: fire and
  smoke each track streak/state independently; overall =
  max(NORMAL<WARNING<ALARM). E.g. fire ALARM cooling down while smoke
  accumulates gives overall ALARM -> WARNING, not NORMAL (unit-tested).
- **Cool-down = 30 consecutive clear frames** ALARM -> NORMAL directly.
  At the laptop's observed ~6-8 FPS pipeline rate that is roughly
  4-5 seconds of clear footage; at 1 FPS capture it is 30 s — revisit
  if capture FPS stays low. Borderline alternating clear/qualifying
  frames never flap the alarm (tested).
- **WARNING exits immediately** on the first non-qualifying frame
  (reset-on-break per PLAN.md); only ALARM has a cool-down.
- **Frame gaps break streaks**: frame_id jump or timestamp gap >5 s
  (`FIRE_MAX_FRAME_GAP_SECONDS`) resets partial WARNING streaks before
  evaluating the new frame. ALARM unaffected; cool-down counts
  processed clear frames.
- **Thresholds configurable, defaults locked**: `FIRE_CONFIDENCE_THRESHOLD`
  (0.55), `FIRE_CONSECUTIVE_FRAMES` (10), `FIRE_COOLDOWN_FRAMES` (30)
  via env/constructor; defaults unchanged from PLAN.md. Confidence must
  be strictly > threshold (0.55 exactly does not qualify).
- **StateEvent extended** with `previous_state` and `streak` (defaults
  keep old construction working); downgrade events carry confidence 0.0
  since no detection triggered them. ARCHITECTURE.md updated.
- **Verified Phase 4 run** (2026-12-20): pytest 33 passed (15 new logic
  tests: single-frame false positive, 9-frame WARNING-only, 10-frame
  ALARM, flicker reset, 0.55/0.56 boundary, cool-down + no-flap,
  fire/smoke independence, gap resets); `main.py --logic-check`
  PASSED all 6 simulated scenarios. Real flicker footage NOT tested —
  needs fire/smoke model (Phase 8).

## Phase 5 decisions (2026-12-20)

- **WARNING silent, ALARM loud**: WARNING = console + amber banner only
  (no sound, no desktop toast) to avoid alarm fatigue from streaks that
  never reach ALARM. `FIRE_WARNING_SOUND=1` enables one soft beep.
  ALARM = repeating 3-beep winsound pattern (1000 Hz) every
  `FIRE_ALARM_REPEAT_SECONDS` (default 2s pause) + red banner + desktop
  toast. Sound stops on NORMAL or ALARM -> WARNING downgrade.
- **De-duplication/cooldown**: repeated ALARM events never restart the
  sound thread; desktop toast at most once per
  `FIRE_ALERT_COOLDOWN_SECONDS` (default 30s). `handle_state_event`
  returns dispatched action names for Phase 6 `action_taken` logging.
- **No new dependencies**: winsound (Windows stdlib) with terminal-bell
  fallback; Tkinter banner (stdlib) on its own thread with queue
  updates and a PPM live-feed image slot (no PIL); desktop toast via
  notify-send / osascript / PowerShell WinRT, best-effort, failures
  swallowed and recorded in `last_error`, never raised.
- **Never blocks**: sound/notification/GUI on daemon threads; test with
  a 1s-blocking backend proves the caller returns in <0.5s.
- **Verified Phase 5 run** (2026-12-20, VM): pytest 47 passed (14 new
  alerting tests, mocked backends); `main.py --alert-check` PASSED
  (WARNING silent -> ALARM sound_start+notification -> NORMAL
  sound_stop; terminal-bell backend, so no audible sound in VM);
  `--gui` correctly reported no display and continued. NOT verified:
  real Windows winsound audio, WinRT toast, and the Tkinter banner
  visually — all await the laptop run
  (`python main.py --alert-check --gui`). Live-feed GUI wiring is
  Phase 7 integration.

## Phase 6 decisions (2026-12-20)

- **Append-only enforced in API**: `storage/events.py` EventStore exposes
  insert + query only (no update/delete/clear); snapshot filenames carry
  timestamp+state+signal+sequence so writes never overwrite evidence.
  Retention/cleanup deliberately NOT implemented (append-only rule);
  revisit only with explicit user decision.
- **Schema**: PLAN.md `events` table plus `previous_state` and `streak`
  columns (Phase 4 StateEvent fields) so each row fully describes the
  transition. Timestamp stored as ISO-8601 UTC text. Default DB
  `data/events.db` (`FIRE_DB_PATH`), evidence in `evidence/`
  (`FIRE_EVIDENCE_DIR`); both gitignored (incl. WAL sidecars).
- **Snapshots**: WARNING/ALARM only, when a frame is available; bbox +
  label drawn when detections are passed. NORMAL (all-clear) rows have
  `evidence_path = NULL`.
- **Never blocks/crashes**: connection-per-call under a lock (thread-safe,
  WAL mode); failures set `last_error` and return None/[]/0 instead of
  raising. `AsyncEventLogger` queue thread for Phase 7 wiring so storage
  I/O stays off the capture thread.
- **Demo isolation**: `main.py --storage-check` writes to a throwaway
  temp-dir DB, never the real `data/events.db`, and queries rows back
  for spot-checking.
- **Verified Phase 6 run** (2026-12-20, VM): pytest 55 passed (8 new
  storage tests: roundtrip, schema, append-only surface, snapshot
  validity, no-overwrite, bad-path failure, 5-thread writes, async
  logger); `--storage-check` PASSED (3 rows WARNING/ALARM/NORMAL,
  evidence JPEGs present for WARNING/ALARM only).

## Phase 7 decisions (2026-12-20)

- **Live vs file frame policy**: webcam/IP = process latest frame,
  count skipped (never a stale backlog); video file = process every
  frame in order, capture applies backpressure (`put_blocking`) instead
  of drop-oldest, so slow inference cannot lose file evidence.
- **Processed-frame renumbering (stage-boundary bug)**: Phase 4 resets
  partial streaks on frame_id gaps; live frame skipping would have made
  ALARM unreachable. Pipeline renumbers processed frames sequentially
  for the logic stage (10 consecutive *processed* frames); the >5s
  timestamp-gap reset still applies. Locked 0.55/10 defaults unchanged.
- **UI**: Tkinter window (extended `alerting/overlay.py`) is the default
  pipeline mode — annotated live feed, NORMAL/WARNING/ALARM banner,
  FPS/frame/skipped stats, recent events from SQLite, Stop button and
  window-close both stop the pipeline cleanly. `--no-gui` = console
  mode with periodic stats; GUI failure (no display) falls back to
  console instead of crashing.
- **Shutdown**: Ctrl+C, file EOF, `--max-frames`, Stop/close all stop
  capture, silence the alarm, and flush AsyncEventLogger writes.
- **Honest base-weights banner**: with stock COCO weights the pipeline
  prints that fire/smoke will stay NORMAL and raw detections are shown
  for verification; no fire detection is claimed until fine-tuned
  weights are supplied.
- **Verified Phase 7 run** (2026-12-20, VM): pytest 61 passed (6 new
  pipeline tests: fake-fire end-to-end WARNING/ALARM/NORMAL with logged
  rows + evidence JPEGs, no-fire stays NORMAL, frame-skip accounting +
  ALARM reachable despite frame_id jumps, max-frames/stop shutdown,
  buffer get_latest, real base-model bounded run); bounded console run
  on synthetic video 30 frames PASSED (8.1 FPS pipeline, 123.5 ms/frame
  inference at imgsz 320, NORMAL); GUI mode in VM correctly fell back
  to console (no display). NOT verified: Tkinter window visually, real
  webcam end-to-end, real fire/smoke — laptop + Phase 8.

## Phase 8 decisions (2026-12-20)

- **Evaluation harness** (`evaluate.py`): labelled JSON manifest
  (expect alarm/no_alarm, onset_frame, fps) run through the real
  pipeline with silenced alerting + temp-dir storage; reports
  frames/seconds to WARNING/ALARM, false alarms, missed detections,
  event-level precision/recall/F1; non-zero exit on FP/FN so it can
  gate a demo. Scripted fake detector (per-scenario `fake` spec:
  sustained/flicker/single) validates harness+logic without a model.
- **Synthetic scenarios** generated locally (no downloads): flickering
  fire, steady orange lamp trap, drifting smoke, empty room,
  alternate-frame flicker, 9-frame brief fire; 90 frames @10fps,
  onset frame 10. Scripted run: TP=2 FP=0 FN=0 TN=4, precision/recall/
  F1=1.0, ALARM at onset+9 frames (0.9s) — the 10-consecutive rule.
  Base COCO model run (imgsz 320): TP=0 FP=0 FN=2 TN=4, fire=0
  smoke=0 — honest baseline, both alarm scenarios missed because base
  weights have no fire/smoke classes. NOT a detection claim.
- **WARNING flapping observed**: alternate-frame flicker produces a
  WARNING->NORMAL transition pair every 2 frames (20 transitions),
  each logged + evidence snapshot. ALARM correctly never reached, but
  event/evidence spam under flicker is a known issue to revisit
  (e.g. WARNING entry debounce) — do not change thresholds silently.
- **Blocked on model**: real candle/smoke test and extended
  nothing-happening run remain unchecked in PHASES.md; checklists +
  demo script in `TESTING.md`. Phase 8 cannot complete until
  fine-tuned fire/smoke weights exist.
- **Verified Phase 8 run** (2026-12-20, VM): pytest 68 passed
  (61 previous + 7 evaluate tests); --logic-check/--alert-check/
  --storage-check/--ingest-check/--detect-check all PASSED.
- **Fresh-eyes review** (separate agent, phases 1-7 @4b15f5f):
  verdict NEEDS FIXES. Fixed in Phase 8 with regression tests
  (`tests/test_fresh_eyes_fixes.py`, 75 tests total passing):
  GUI queue could drop ALARM banner/close under frame flood;
  classify_signal token matching ("fire extinguisher"->fire) replaced
  with exact allowlist; bbox/ROI clamp overshoot; conf_floor could
  silently raise locked threshold; IP-camera credentials printed in
  errors/logs (now redacted); AsyncEventLogger submit-after-close
  silently lost records (now counted, bounded queue, guarded thread);
  ring-buffer single wait (spurious wakeup -> false timeout);
  one detector/logic exception killed the pipeline (now per-frame
  guard + frame_errors counter); unbounded transitions/events lists.
  NOT fixed (recorded for later, in priority order): no live-source
  reconnect after transient camera/IP failure; WARNING-flapping
  evidence/DB flood (needs a logging-rate decision, not a threshold
  change); second signal reaching ALARM emits no event and downgrade
  events are misattributed; `.env` file is never loaded (env vars must
  be set in the shell) and invalid env values traceback; notification
  action_taken may claim a toast that failed; Ultralytics sync/offline
  behaviour unverified and .pt pickle trust undocumented; >5s frame
  gap makes ALARM unreachable with no user warning.

## Fire/smoke model training (2026-12-20)

- **Decision: train own YOLOv8n on D-Fire** (not third-party weights):
  known data, own mAP/precision/recall to report, CC0 licence. Source
  used: Kaggle "sayedgamal99/smoke-fire-detection-yolo" (D-Fire re-split,
  downloads without login); official OneDrive links 403 for scripts.
  Cite de Venancio et al. 2022 (Neural Computing and Applications).
- **D-Fire class ids: 0=smoke, 1=fire** (from data.yaml AND label counts;
  totals smoke 11,865 / fire 14,692 / 9,838 background match the README).
  Engine maps by class name, so the order needs no engine change.
- **Dataset lives outside git/OneDrive:** `D:\Fir Project\datasets\D-Fire`
  (`train.py` default = `../datasets/D-Fire`, or `FIRE_DATASET_DIR`).
  Downloaded `data.yaml` points at /kaggle -> train.py writes its own
  `runs/train/dfire.yaml`. Ultralytics writes `labels.cache` next to labels.
- **8 test labels have w/h slightly > 1.0** (WEB107xx/110xx/115xx/116xx);
  Ultralytics ignores those images. Raw dataset left untouched.
- **Ultralytics telemetry:** settings `sync=True` by default on this
  laptop. `train.py` sets `YOLO_OFFLINE=1` before import (ONLINE=False ->
  Events disabled, no auto-downloads) without changing global settings.
  Runtime engine still does NOT set it -- open item from Phase 8 review.
- **Laptop CPU too slow for full training:** i5-7200U smoke run (1 epoch,
  1% data, imgsz 320) took 6.4 min incl. val; extrapolated ~2 h/epoch @320,
  ~8-9 h/epoch @640 on full data. Full training -> Google Colab T4 via
  `colab_train.ipynb` (only public dataset + weights + train.py go up).
- **Smoke-run result (not a usable model):** test mAP50 0.004 -- expected
  after 1 epoch on ~141 images; verified pipeline only (train -> val ->
  test -> copy, engine loads classes ['smoke','fire']).
- **Pre-existing test fails on Windows:** `test_overlay_update_without_display`
  assumes headless when `DISPLAY` is unset (Linux-only idea); on Windows a
  Tk window opens and start() returns True. Not changed yet.
- **Full training result (Colab T4, 2026-12-20/21):** YOLOv8n, D-Fire,
  50 epochs, imgsz 640, batch 32, 3.17 h, no early stop, no disconnect.
  best.pt val mAP50 0.764. **Test split (4,302 imgs, unseen):**
  all P 0.782 R 0.682 mAP50 0.759 mAP50-95 0.438;
  smoke P 0.828 R 0.763 mAP50 0.826; fire P 0.737 R 0.601 mAP50 0.692.
  Val~test -> no overfitting. GPU inference 2.3 ms/img.
  Runs saved in user's Google Drive `FireDetection/runs/train/dfire_yolov8n`.
- **Open question (NOT a threshold change):** fire per-box recall ~0.60 vs
  the >=10-consecutive-frames-above-0.55 ALARM rule with reset-on-break.
  Frames of one real fire are correlated, so real streaks may hold;
  must be measured on webcam/video before any tuning is proposed.
- **Bug found + fixed: `train.py --resume` on a finished run.** User ran
  Colab cell 6b after training ended; Ultralytics did not fail but trained
  a fresh default model on coco8 (auto-downloaded despite YOLO_OFFLINE --
  so YOLO_OFFLINE does NOT block dataset auto-download) into runs/detect/
  train. The real dfire best.pt was untouched (test metrics identical).
  Fix: `checkpoint_finished()` (Ultralytics sets ckpt epoch=-1 when a run
  completes) -> refuse with a clear error. Verified: unit tests + real
  `py train.py --resume --name smoke_test` -> exit 2, no runs/detect.
- **Model on laptop:** `models/fire_smoke.pt` = Colab
  `fire_smoke_20261220-190908.pt` (SHA256 DCF4CEE3...BC4F5, same model as
  the first fire_smoke.pt). Engine classes ['smoke','fire'].
  Laptop CPU engine check on 30 random test images per group (conf>0.55):
  fire-only 25/30 fire (4 also smoke), smoke-only 20/30 smoke (0 fire),
  background 0/30 any; 125 ms/frame (~8 FPS) @640.
- **First real webcam run with fire_smoke.pt (2026-12-21 ~00:15, user's
  laptop, phone screen showing fire/smoke images):** fire NORMAL->WARNING
  (0.79) -> ALARM 1.1 s later (streak 10, ~9 FPS), sound+notification,
  back to NORMAL after removal; smoke reached ALARM at 0.86. Evidence JPEGs
  show correct boxes. 17 events / 10 evidence files in data/events.db.
  Observed: WARNING->NORMAL after a single missed frame (events 4-5,
  9-14) -> confirms the known WARNING-flapping issue; each WARNING saves
  a JPEG. Not changed -- needs a user decision (no threshold change).

## Admin login, tamper detection, UI redesign (2026-12-21)

- **User request:** login/admin page so nobody can change the data.
  User chose to protect settings, records+evidence, stopping, and the
  D-Fire dataset; all users share ONE Windows account -> Windows ACL
  lock is useless, so NOT built. Submission due the same morning.
- **Design decision: detection never depends on login** (fire safety);
  app starts monitoring without one. Without a password set, Stop/Admin
  stay unprotected (owner never locked out) and the UI says so.
- `security/auth.py`: PBKDF2-SHA256 240k iters, random salt, data/admin.json
  (gitignored), hmac.compare_digest, 5 wrong -> 60 s lockout, password
  change needs current password; second salt derives the manifest key.
- `security/integrity.py`: SHA256 of model + every dataset file (skips
  Ultralytics *.cache), HMAC-signed data/integrity.json. Start-up model
  check needs no password (red banner if CHANGED); --verify-integrity
  (password) also checks the signature + lists changed dataset files.
  Same-account attacker can still edit/kill -> detection, not prevention.
- `security/settings.py`: Admin-saved source/weights/imgsz/roi in
  data/settings.json; argparse defaults for these are now None so an
  explicit CLI value that differs from saved needs the admin password.
  Saved weights are passed explicitly -> FIRE_MODEL_WEIGHTS can't override.
- Records in the Admin panel are read-only (append-only rule kept).
- Verified: 17 security unit tests; real app run with temp security files:
  approved model -> OK, 1-byte-modified model -> CHANGED + warning, detection
  kept running. Admin panel opened with real Tk: 3 tabs, auto-logout works.
- **UI redesign (user: "look beautiful"):** dark theme, header + blinking
  LIVE, state card (ALARM red kept #c0392b for tests), feed framed in state
  colour, sidebar with stat cards + colour-coded events, flat buttons.
  User's screen is 1280x720 logical (~672 usable, >100% scaling): window
  now two-column, feed shrinks to 560x420 on screens <800 high, window
  placed top-centre (default cascade pushed buttons under the taskbar).
- Fixed pre-existing Windows-only test failure
  (test_overlay_update_without_display now headless-checks Linux only).
  Full suite: 105 passed.
