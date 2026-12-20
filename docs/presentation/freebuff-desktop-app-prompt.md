# Freebuff Prompt — Fire Detection Desktop App

Paste the block below into Freebuff (mobile → Desktop). It builds a double-click desktop app on the laptop so no commands are needed.

---

```
Build a Windows desktop application for the Fire Detection project at
D:\Fire Detection\Fire Detection so it can be launched by double-clicking,
with no CMD commands needed. Do not change detection logic, thresholds
(0.55 confidence, 10 consecutive frames), or any existing module behavior.
The existing pipeline, UI window, alerting, and SQLite evidence logging
must work exactly as they do now via:
  .venv\Scripts\python.exe main.py --source webcam --weights models\fire_smoke.pt

Requirements:
1. First verify the current app runs: git pull, run
   .venv\Scripts\python.exe models\get_fire_smoke_weights.py
   and confirm models\fire_smoke.pt exists. Report the result before building.
2. Create a small launcher entry point (e.g. desktop_app.py) that starts the
   existing pipeline with source=webcam and weights=models/fire_smoke.pt,
   resolving all paths relative to the executable/project folder (not the
   current working directory), so double-clicking from anywhere works.
   If the weights file is missing, show a clear message box telling the
   user to run models\get_fire_smoke_weights.py once, then exit cleanly.
   If the webcam cannot open, show a clear error message, do not crash
   with a traceback window.
3. Ask me before installing anything new. PyInstaller will likely be
   needed: pip install pyinstaller into the project .venv only.
4. Build with PyInstaller in one-folder mode first (faster startup, easier
   debugging): name the app FireDetection. Include models\fire_smoke.pt
   and any data files Ultralytics/OpenCV need. Use --windowed (no console
   window) only after confirming the console build runs; keep a console
   build available for debugging if the windowed one fails.
5. Place the final app folder at D:\Fire Detection\FireDetectionApp\
   with FireDetection.exe inside, and create a desktop shortcut named
   "Fire Detection" pointing to it. Do not delete or move the existing
   project folder, .venv, dataset, or evidence/database files.
6. Evidence and database: make sure data\events.db and evidence snapshots
   are written to a writable folder next to the exe (or the project
   folder), and tell me exactly where they go.
7. Test by actually launching the exe: window opens, webcam feed shows,
   NORMAL banner visible, FPS counter moving. Then close it cleanly and
   confirm no orphan python process remains. Report exactly what you saw,
   including startup time. Do not claim success without launching it.
8. If the exe fails (missing DLL, ultralytics data files, torch issues),
   fix the PyInstaller spec (hidden imports / collect-all for ultralytics
   and cv2 as needed) and rebuild. Report each failure and fix honestly.
9. Do not commit or push anything to GitHub. Leave a short BUILD_NOTES.md
   in the app folder: how it was built, exact PyInstaller command, where
   weights/db/evidence live, and how to rebuild after pulling new code.

Stop and ask me before: installing software, deleting anything, or
changing project code beyond adding the launcher and build files.
```

---

## After Freebuff finishes

- Double-click **Fire Detection** on your desktop → window opens, no commands.
- Candle test: WARNING → ALARM + sound.
- When a better model arrives (full training), replace `models\fire_smoke.pt` next to the exe (or re-run the decode script and copy the file), no rebuild needed if weights stay external.
