# Model weights

Weights (`*.pt`) are gitignored and never committed. Download the
YOLOv8-nano base weights (~6 MB) here:

```bash
curl -L -o models/yolov8n.pt https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n.pt
```

On Windows CMD, `curl` is built in; run the same command from the repo root
(use `models\yolov8n.pt` as the output path if needed).

**Important:** stock `yolov8n.pt` is trained on COCO (everyday objects) and
has NO fire/smoke classes — it only verifies the inference pipeline. To
detect actual fire/smoke, point the engine at a fine-tuned fire/smoke model
without code changes:

```bash
python main.py --source webcam --detect-check --weights models/fire_smoke.pt
# or set the environment variable FIRE_MODEL_WEIGHTS
```

## fire_smoke.pt (trained model, included in repo)

YOLOv8-nano fine-tuned for Fire/Smoke detection, included so the whole team
can pull and run it. The weights are stored base64-encoded in
`weights_b64/`; rebuild the .pt file once after pulling:

    python models/get_fire_smoke_weights.py

Then run with:

    python main.py --source webcam --weights models/fire_smoke.pt

v0: 50 epochs, imgsz 416, trained on a 772-image subset of the Jimei
fire/smoke YOLO dataset (HuggingFace: betasecond/jimei-fire-smoke-yolo-dataset,
no declared license - learning/semester-project use). Validation:
precision 0.774, recall 0.661, mAP50 0.742. A full-dataset model
(9,156 images) will replace this file when training completes.

## fire_smoke_epoch7.pt (full-dataset checkpoint, epoch 7/30)

Interim checkpoint of full-dataset training (9,156 train images), best
so far: precision 0.734, recall 0.590, mAP50 0.663, mAP50-95 0.358 on
the 872-image validation split. Stored base64-encoded in
`weights_b64_epoch7/`; rebuild once after pulling:

    python models/get_fire_smoke_epoch7_weights.py

Then run with:

    python main.py --modern-ui --weights models/fire_smoke_epoch7.pt

## fire_smoke_epoch13.pt (best through epoch 15, recommended)

Best checkpoint of full-dataset training so far (9,156 train images):
epoch 13 of 30, precision 0.819, recall 0.626, mAP50 0.718,
mAP50-95 0.415 on the 872-image validation split (epochs 14-15 scored
0.718/0.713 mAP50, so epoch 13 remains best). Training continues
toward 30 epochs. Stored base64-encoded in `weights_b64_epoch13/`;
rebuild once after pulling:

    python models/get_fire_smoke_epoch13_weights.py

Then run with:

    python main.py --modern-ui --weights models/fire_smoke_epoch13.pt

Fallbacks if needed: `fire_smoke_epoch7.pt` (mAP50 0.663) and the v0
`fire_smoke.pt` above.
