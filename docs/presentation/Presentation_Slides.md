# Presentation — AI Fire & Smoke Detection System
Team: [Name] [Roll No] · [Name] [Roll No] · [Name] [Roll No] | Supervisor: [Supervisor Name]

---
## Slide 1 — Title
**Laptop-Based AI Fire & Smoke Detection System**
Real-time fire and smoke detection from a webcam, with false-alarm filtering and logged evidence. Fully local — no cloud.
*Speaker note: One line each — who we are, what we built, live demo at the end.*

## Slide 2 — Problem
- Fixed smoke/heat sensors can't see fire, can't show evidence, cover one point.
- Camera + AI can react to visible flame/smoke — but naive per-frame detection false-alarms on sunsets, orange lamps, steam, flicker.
- Our problem: detect fire/smoke in real time on a normal laptop **and** make the alarm trustworthy.

## Slide 3 — Solution overview
Webcam → YOLO detection (fire + smoke separately) → temporal filtering (>0.55 confidence, 10 consecutive frames) → NORMAL/WARNING/ALARM → alarm sound + banner + toast → SQLite evidence log with snapshot.
*Key idea: a single frame never triggers an alarm.*

## Slide 4 — Architecture
Five stages with explicit data contracts (Frame → DetectionResult → StateEvent): Ingestion, Detection, Decision Logic, Alerting, Storage + Tkinter UI. Threaded capture; alerting/storage off the capture thread; local-only.
*(Show pipeline diagram from SDD.)*

## Slide 5 — How we built it: 8 phases
1 Foundation · 2 Ingestion · 3 Detection engine · 4 Decision logic · 5 Alerting · 6 Evidence logging · 7 Live pipeline + UI · 8 Testing & evaluation.
Each phase verified and committed before the next began. 75 automated tests.

## Slide 6 — Decision logic (false-alarm guard)
- Confidence strictly > 0.55; exactly 0.55 doesn't count.
- WARNING on first qualifying frame; ALARM at 10 consecutive frames; flicker resets.
- Fire and smoke tracked in parallel; 30-clear-frame cool-down prevents flapping.
*(Show state machine diagram.)*

## Slide 7 — Model training
- YOLOv8-nano fine-tuned by us; dataset: 10,463 labelled fire/smoke images (HuggingFace Jimei fire/smoke YOLO dataset; no declared license — academic use, cited, not redistributed).
- v0: 50 epochs on a 772-image subset. Full model: 30 epochs on 9,156 images, training in progress, validated on untouched test split.
- Weights shared to the whole team through GitHub (checksum-verified decode script).

## Slide 8 — Results
- v0 validation: **Precision 0.774 · Recall 0.661 · mAP50 0.742** (Fire 0.742, Smoke 0.741).
- Laptop CPU inference: 129 ms/frame, 7.7 FPS at 640px — real time, no GPU.
- Evaluation harness: ALARM 0.9 s after onset; **zero false alarms** on orange-lamp, empty-room and flicker traps.
- Honest caveat: v0 validation split is not a fully clean held-out test; full model fixes this.

## Slide 9 — False positives: how we tested
Trap checklist: sunset, orange lamp, steam, red clothing, TV fire video, empty room. Synthetic scenarios + scripted detector: precision/recall/F1 = 1.0. Fresh-eyes code review found and fixed real bugs (e.g. "fire hydrant" class matching fire, GUI dropping ALARM banner under load).

## Slide 10 — Live demo plan
1. Start system on webcam → live feed, green NORMAL.
2. Candle/lighter flame in view → amber WARNING → red ALARM + sound + toast.
3. Remove flame → cool-down → all-clear.
4. Show SQLite event row + evidence snapshot.
Fallback: recorded video file source / check modes if camera misbehaves.

## Slide 11 — Limitations
- Academic prototype, not a certified life-safety alarm.
- Small/distant flames may be missed by v0; orange lighting can still challenge the model.
- Single camera; laptop must stay on; no remote notifications yet (needs credentials/opt-in); no IP-camera auto-reconnect yet.
- Dataset license undeclared — learning use only.

## Slide 12 — Future work & conclusion
Full-dataset model validation, real-fire + extended empty-room tests, remote notifications, ONNX speed-up, multi-camera, packaged executable.
**Conclusion:** a complete local system — sees, decides, alerts, and remembers — built and verified phase by phase.
*Thank you — questions welcome.*
