"""Stage 2: AI & Computer Vision Engine (Phase 3).

Loads a local YOLO model (Ultralytics) and turns one Frame into a
DetectionResult with separate fire and smoke signals (ARCHITECTURE.md).

Weights are configurable so a future fire/smoke fine-tuned model swaps in
without code changes, in priority order:
    1. explicit ``weights_path`` argument
    2. ``FIRE_MODEL_WEIGHTS`` environment variable
    3. ``models/yolov8n.pt`` (repo-relative default)

Honest limitation: the stock YOLOv8-nano base weights are trained on COCO
(everyday objects) and contain NO fire/smoke classes, so with base weights
the fire/smoke output is legitimately empty. The engine maps any model
class whose name contains "fire"/"flame" -> fire and "smoke" -> smoke, so
a fine-tuned fire/smoke model works as soon as its weights are pointed to.
Use ``run_inference_debug`` / ``model_classes()`` to see raw model output.

The 0.55 confidence threshold and 10-consecutive-frame rule are Stage 3
(logic) concerns (PLAN.md); this engine uses a low confidence floor
(default 0.25) so candidate detections are not discarded early.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from contracts import Detection, DetectionResult, Frame

DEFAULT_WEIGHTS = Path("models") / "yolov8n.pt"
WEIGHTS_ENV_VAR = "FIRE_MODEL_WEIGHTS"
DEFAULT_IMGSZ = 640
DEFAULT_CONF_FLOOR = 0.25
_REPO_ROOT = Path(__file__).resolve().parent.parent

DOWNLOAD_HINT = (
    "Download the YOLOv8-nano base weights (~6 MB) into models/:\n"
    "  curl -L -o models/yolov8n.pt "
    "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n.pt\n"
    "or point FIRE_MODEL_WEIGHTS / --weights at an existing .pt file "
    "(e.g. a fine-tuned fire/smoke model)."
)


class DetectionError(RuntimeError):
    """Raised when the model cannot be loaded or inference fails."""


@dataclass
class RawDetection:
    """One raw model detection before fire/smoke filtering (debug)."""

    class_name: str
    signal_type: Optional[str]  # "fire" | "smoke" | None (other class)
    confidence: float
    bbox: tuple[int, int, int, int]  # x, y, w, h in full-frame coordinates


_FIRE_CLASS_NAMES = {"fire", "flame", "flames", "wildfire", "campfire"}
_SMOKE_CLASS_NAMES = {"smoke"}


def classify_signal(class_name: str) -> Optional[str]:
    """Map a model class name to a fire/smoke signal, or None.

    Exact-name allowlist (Phase 8 fresh-eyes fix): token matching mapped
    "fire extinguisher"/"fire truck" -> fire and "smoke detector" ->
    smoke, which could raise a real ALARM. Only known fire/smoke class
    names count; a fine-tuned model with other names must extend the
    allowlists above deliberately.
    """
    name = (class_name.strip().lower().replace("_", " ").replace("-", " ")
            .replace("/", " "))
    name = " ".join(name.split())
    if name in _SMOKE_CLASS_NAMES:
        return "smoke"
    if name in _FIRE_CLASS_NAMES:
        return "fire"
    return None


def resolve_weights_path(weights_path: Union[str, Path, None] = None) -> Path:
    """Resolve the weights path: argument > env var > repo default."""
    if weights_path:
        return Path(weights_path)
    env = os.environ.get(WEIGHTS_ENV_VAR)
    if env:
        return Path(env)
    if DEFAULT_WEIGHTS.is_file():
        return DEFAULT_WEIGHTS
    return _REPO_ROOT / DEFAULT_WEIGHTS


class DetectionEngine:
    """Local YOLO inference with optional ROI and fire/smoke separation.

    ``model`` may be injected (tests): an object with a ``names`` dict and
    ``predict_raw(image) -> list[(class_name, confidence, (x1,y1,x2,y2))]``
    in the coordinates of the image it was given. Otherwise an Ultralytics
    YOLO model is loaded from ``weights_path`` on first use.
    """

    def __init__(
        self,
        weights_path: Union[str, Path, None] = None,
        imgsz: int = DEFAULT_IMGSZ,
        roi: Optional[tuple[int, int, int, int]] = None,
        conf_floor: float = DEFAULT_CONF_FLOOR,
        model=None,
    ) -> None:
        self.weights_path = resolve_weights_path(weights_path)
        self.imgsz = int(imgsz)
        self.roi = roi  # (x, y, w, h) in full-frame coordinates, or None
        self.conf_floor = float(conf_floor)
        if not 0.0 <= self.conf_floor <= 0.55:
            raise ValueError(
                "conf_floor must be within [0, 0.55]; a higher floor would "
                "silently raise the locked >0.55 candidate threshold")
        self._model = model

    def _load_model(self):
        if self._model is not None:
            return self._model
        if not self.weights_path.is_file():
            raise DetectionError(
                f"Model weights not found: {self.weights_path}\n{DOWNLOAD_HINT}"
            )
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise DetectionError(
                "ultralytics is not installed; run: pip install -r requirements.txt"
            ) from exc
        self._model = YOLO(str(self.weights_path))
        return self._model

    def model_classes(self) -> list[str]:
        """Class names the loaded model knows (sorted by class id)."""
        model = self._load_model()
        names = getattr(model, "names", {}) or {}
        if isinstance(names, dict):
            return [names[k] for k in sorted(names)]
        return list(names)

    def has_fire_smoke_classes(self) -> bool:
        return any(classify_signal(c) for c in self.model_classes())

    def _predict_raw(self, image) -> list[tuple[str, float, tuple]]:
        model = self._load_model()
        if hasattr(model, "predict_raw"):
            return list(model.predict_raw(image))
        results = model.predict(
            image, imgsz=self.imgsz, conf=self.conf_floor, verbose=False
        )
        out = []
        names = getattr(model, "names", {}) or {}
        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None or len(boxes) == 0:
                continue
            for xyxy, conf, cls in zip(
                boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist()
            ):
                class_name = names.get(int(cls), str(int(cls)))
                out.append((class_name, float(conf), tuple(xyxy)))
        return out

    def run_inference_debug(self, frame: Frame) -> list[RawDetection]:
        """All model detections (any class), mapped to full-frame coords."""
        image = frame.image
        if image is None or getattr(image, "ndim", 0) != 3:
            raise DetectionError("Frame image must be an HxWx3 array")
        frame_h, frame_w = image.shape[:2]
        offset_x = offset_y = 0
        if self.roi is not None:
            rx, ry, rw, rh = (int(v) for v in self.roi)
            if rx < 0:
                rw += rx
                rx = 0
            if ry < 0:
                rh += ry
                ry = 0
            rw, rh = min(rw, frame_w - rx), min(rh, frame_h - ry)
            if rw <= 0 or rh <= 0:
                raise DetectionError(f"ROI {self.roi} is outside the frame")
            image = image[ry : ry + rh, rx : rx + rw]
            offset_x, offset_y = rx, ry
        detections = []
        for class_name, confidence, (x1, y1, x2, y2) in self._predict_raw(image):
            if confidence < self.conf_floor:
                continue
            # Clamp corners first, then derive w/h (Phase 8 fix: clamping
            # x/y after computing w/h made boxes overshoot the frame).
            cx1 = min(max(int(round(x1)) + offset_x, 0), frame_w)
            cy1 = min(max(int(round(y1)) + offset_y, 0), frame_h)
            cx2 = min(max(int(round(x2)) + offset_x, 0), frame_w)
            cy2 = min(max(int(round(y2)) + offset_y, 0), frame_h)
            x, y, w, h = cx1, cy1, cx2 - cx1, cy2 - cy1
            if w <= 0 or h <= 0:
                continue
            detections.append(
                RawDetection(
                    class_name=class_name,
                    signal_type=classify_signal(class_name),
                    confidence=float(confidence),
                    bbox=(x, y, w, h),
                )
            )
        return detections

    def run_inference(self, frame: Frame) -> DetectionResult:
        """Fire/smoke detections only, per the ARCHITECTURE.md contract."""
        detections = [
            Detection(signal_type=d.signal_type, confidence=d.confidence, bbox=d.bbox)
            for d in self.run_inference_debug(frame)
            if d.signal_type in ("fire", "smoke")
        ]
        return DetectionResult(
            frame_id=frame.frame_id, timestamp=frame.timestamp, detections=detections
        )


_default_engine: Optional[DetectionEngine] = None


def run_inference(frame: Frame) -> DetectionResult:
    """Module-level interface from ARCHITECTURE.md (lazy default engine)."""
    global _default_engine
    if _default_engine is None:
        _default_engine = DetectionEngine()
    return _default_engine.run_inference(frame)
