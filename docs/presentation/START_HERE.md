# Fire-Detection — Complete Pack

## What's inside
- Fire_Detection_Presentation.pptx — 12-slide presentation
- Presentation_Slides.pdf
- System_Scope.pdf / SRS.pdf / SDD.pdf — documentation
- DEMO_CHECKLIST.md — demo steps + professor Q&A
- Markdown sources for Scope / SRS / SDD / Slides (editable)

Also on GitHub: docs/presentation/ in Faizan-Ahmad-Chohan/Fire-Detection

## Before presenting — fill these
[Name] / [Roll No] for each team member, and [Supervisor Name].
They appear on the title slide and in Scope / SRS / SDD.

## Run the demo (laptop)
```powershell
cd "D:\Fire Detection\Fire Detection"
git pull
.venv\Scripts\python.exe models\get_fire_smoke_epoch7_weights.py
.venv\Scripts\python.exe main.py --modern-ui --weights models\fire_smoke_epoch7.pt
```
Wait for git pull to finish before running the next lines. Press Ctrl+F5 in the browser if the UI looks old.

Fallback model (v0, presentation metrics P 0.774 / R 0.661 / mAP50 0.742):
```powershell
.venv\Scripts\python.exe models\get_fire_smoke_weights.py
.venv\Scripts\python.exe main.py --modern-ui --weights models\fire_smoke.pt
```

## Current status (21 Dec 2026)
- FireWatch Console modern UI is live; you confirmed it is working well.
- Epoch-7 weights are pushed to GitHub for the team (mAP50 0.663 on the 872-image validation split).
- Full training has since completed epoch 8: P 0.753 / R 0.617 / mAP50 0.678 — new best. Epoch 9 is running; epoch-8 weights are not pushed yet.
- Detection rule: confidence > 0.55 for at least 10 consecutive frames: NORMAL -> WARNING -> ALARM.
