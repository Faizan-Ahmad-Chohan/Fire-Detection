# Demo Checklist — Fire & Smoke Detection

## Before the presentation (30 min early)
- [ ] Laptop charged/plugged in, notifications silenced, volume ON (alarm must be heard).
- [ ] In `D:\Fire Detection\Fire Detection` CMD:
```
git pull
.venv\Scripts\python.exe models\get_fire_smoke_weights.py
.venv\Scripts\python.exe check_env.py
```
- [ ] Test run once: `.venv\Scripts\python.exe main.py --source webcam --weights models\fire_smoke.pt` — window opens, feed + green NORMAL. Close it.
- [ ] Candle + lighter/matches ready, on a non-flammable surface, away from paper. Know the room's fire rules — ask permission if unsure; a lighter flame or phone fire video is the fallback.
- [ ] Backup: a fire video file on the laptop + this checklist printed/open on phone.

## Demo script (2–3 minutes)
1. Start: `.venv\Scripts\python.exe main.py --source webcam --weights models\fire_smoke.pt`
   Say: "Live feed, detection boxes, state banner, FPS, event history — all local, no cloud."
2. Show NORMAL for a few seconds (wave an orange/red object if available — no alarm: false-positive guard).
3. Light candle ~1 m from webcam, hold steady. Expect amber WARNING, then red ALARM + triple-beep + toast within a few seconds.
   Say: "First frame only warns. Ten consecutive high-confidence frames raise the alarm — that's the false-alarm filter."
4. Blow out / move candle away. After ~30 clear frames: green all-clear, sound stops.
5. Show evidence: recent-events list in UI; optionally open `evidence\` folder snapshot and mention SQLite log `data\events.db`.
6. Stop with the Stop button.

## If something fails
| Problem | Fix |
|---|---|
| `--weights` unrecognized / old code | `git pull` then retry |
| Weights missing | Run `models\get_fire_smoke_weights.py` again; check `models\fire_smoke.pt` exists |
| Webcam black / MSMF errors | Close other camera apps; check Windows Settings → Privacy → Camera allows desktop apps; retry (DirectShow is automatic) |
| No ALARM on candle | Move candle closer (0.5–1 m), steady hand, darker background, wait 3–5 s; try `--imgsz 416`. If still nothing, switch to fallback below — do not keep struggling live |
| No sound | Check volume/output device; banner + toast still prove alerting |
| Total failure | Fallback demo: `.venv\Scripts\python.exe main.py --source <fire-video.mp4> --weights models\fire_smoke.pt` or check modes: `--logic-check`, `--alert-check --gui`, `--storage-check` (no camera needed) |

## Likely professor questions — short answers
- **Why YOLOv8-nano?** Lightweight, real-time on CPU (7.7 FPS measured), good accuracy/speed trade-off for a laptop.
- **Why 0.55 and 10 frames?** Locked design rule: confidence filters weak detections, 10 consecutive frames filters flicker/one-off errors. Cost is ~1–2 s delay; benefit is zero false alarms in trap tests.
- **Dataset?** HuggingFace Jimei fire/smoke YOLO dataset, 10,463 labelled images. No declared license, so academic use only, cited, not redistributed.
- **Accuracy?** We report precision 0.774, recall 0.661, mAP50 0.742 for v0 — precision/recall/mAP, not accuracy alone, because classes are imbalanced and misses vs false alarms matter differently.
- **Why is recall lower than precision?** The model is conservative; the 10-frame rule further trades recall for trust. Full-dataset training should improve both.
- **Difference between WARNING and ALARM?** WARNING = first qualifying frame (silent, amber); ALARM = sustained detection (sound, red, notification, evidence).
- **What if internet is down?** Nothing changes — fully local, no cloud.
- **False positives?** Tested traps: orange lamp, empty room, flicker, sunset/steam checklist; zero false alarms in harness. Temporal filtering is the main guard.
- **Evidence?** Every transition logged in SQLite with timestamp/confidence/actions; WARNING/ALARM save annotated snapshot JPEGs; append-only.
- **Limitations?** Prototype, not certified alarm; small/distant flames; single camera; remote notifications future work.
- **Team workflow?** 8 phases, each verified + committed; weights shared via GitHub with checksum-verified decode script so all laptops run the identical model.
- **Future work?** Full model validation, real-fire/extended tests, remote alerts, ONNX, multi-camera, packaged exe.
