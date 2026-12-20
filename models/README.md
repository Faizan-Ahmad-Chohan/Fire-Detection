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
