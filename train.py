"""Train a fire/smoke YOLO model on the D-Fire dataset (Phase 8 model step).

Fine-tunes the YOLOv8-nano base weights (``models/yolov8n.pt``) on D-Fire
(CC0, ~21.5k images, classes 0=smoke 1=fire) and saves the result as
``models/fire_smoke.pt`` -- the file the detection engine loads through
``--weights`` / ``FIRE_MODEL_WEIGHTS``. The engine maps class names, so
D-Fire's smoke=0 / fire=1 order needs no code change elsewhere.

Dataset layout expected (Kaggle "smoke-fire-detection-yolo" version)::

    <dataset>/data/{train,val,test}/{images,labels}/

Default dataset location: ``FIRE_DATASET_DIR`` env var, else
``../datasets/D-Fire`` next to this repo (kept outside git and OneDrive).

Local-only: ``YOLO_OFFLINE=1`` is set for this process before Ultralytics
is imported, so it sends no usage analytics and downloads nothing (the
user's global Ultralytics settings are not modified). Base weights must
already be on disk (see models/README.md).

Usage::

    python train.py --check                      # dataset sanity check only
    python train.py --epochs 1 --fraction 0.01 --imgsz 320   # quick smoke run
    python train.py                              # full run (GPU strongly advised)
    python train.py --resume                     # continue an interrupted run

CPU works but is slow on the full dataset; a GPU is used automatically
when present (never required).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

os.environ.setdefault("YOLO_OFFLINE", "1")  # before any ultralytics import

REPO_ROOT = Path(__file__).resolve().parent
DATASET_ENV_VAR = "FIRE_DATASET_DIR"
DEFAULT_DATASET = REPO_ROOT.parent / "datasets" / "D-Fire"
DEFAULT_BASE_WEIGHTS = REPO_ROOT / "models" / "yolov8n.pt"
DEFAULT_OUTPUT = REPO_ROOT / "models" / "fire_smoke.pt"
RUNS_DIR = REPO_ROOT / "runs" / "train"
CLASS_NAMES = {0: "smoke", 1: "fire"}  # D-Fire label ids (verified 2026-12-20)
SPLITS = ("train", "val", "test")


class TrainError(RuntimeError):
    """Raised for a missing/invalid dataset or weights; message says how to fix."""


@dataclass
class SplitStats:
    images: int = 0
    labels: int = 0
    empty_labels: int = 0  # background images (no fire/smoke)
    boxes: dict[int, int] = field(default_factory=dict)
    bad_lines: int = 0
    missing_labels: int = 0


def resolve_dataset(path: str | None) -> Path:
    raw = path or os.environ.get(DATASET_ENV_VAR) or str(DEFAULT_DATASET)
    root = Path(raw).expanduser().resolve()
    if (root / "data" / "train").is_dir():
        return root / "data"
    if (root / "train").is_dir():
        return root
    raise TrainError(
        f"D-Fire dataset not found at {root}\n"
        f"Expected {root}\\data\\train\\images. Pass --data or set "
        f"{DATASET_ENV_VAR}."
    )


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}


def scan_split(split_dir: Path) -> SplitStats:
    """Count images, labels, boxes per class id; flag malformed label lines."""
    stats = SplitStats()
    img_dir, lbl_dir = split_dir / "images", split_dir / "labels"
    stems = set()
    for img in img_dir.iterdir():
        if img.suffix.lower() in IMAGE_EXTS:
            stats.images += 1
            stems.add(img.stem)
    for lbl in lbl_dir.glob("*.txt"):
        stats.labels += 1
        stems.discard(lbl.stem)
        lines = [ln for ln in lbl.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            stats.empty_labels += 1
        for ln in lines:
            parts = ln.split()
            try:
                cls = int(parts[0])
                coords = [float(v) for v in parts[1:5]]
            except (ValueError, IndexError):
                stats.bad_lines += 1
                continue
            if len(parts) != 5 or cls not in CLASS_NAMES or not all(0.0 <= v <= 1.0 for v in coords):
                stats.bad_lines += 1
                continue
            stats.boxes[cls] = stats.boxes.get(cls, 0) + 1
    stats.missing_labels = len(stems)
    return stats


def check_dataset(data_dir: Path, printer=print) -> dict[str, SplitStats]:
    """Scan every split; raise TrainError if the dataset is unusable."""
    results = {}
    for split in SPLITS:
        split_dir = data_dir / split
        if not (split_dir / "images").is_dir() or not (split_dir / "labels").is_dir():
            raise TrainError(f"Missing {split_dir}\\images or \\labels")
        s = scan_split(split_dir)
        results[split] = s
        boxes = ", ".join(f"{CLASS_NAMES[c]}={n}" for c, n in sorted(s.boxes.items()))
        printer(
            f"  {split:5s}: {s.images} images, {s.labels} labels "
            f"({s.empty_labels} background), boxes: {boxes or 'none'}, "
            f"bad lines: {s.bad_lines}, images without label: {s.missing_labels}"
        )
    for split in ("train", "val"):
        if results[split].images == 0:
            raise TrainError(f"{split} split has no images")
    return results


def write_data_yaml(data_dir: Path, out_dir: Path) -> Path:
    """Write our own data yaml (the downloaded one points at /kaggle/...)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    yaml_path = out_dir / "dfire.yaml"
    names = "\n".join(f"  {i}: {n}" for i, n in CLASS_NAMES.items())
    yaml_path.write_text(
        "# Generated by train.py -- do not edit; re-run train.py instead.\n"
        f"path: {data_dir.as_posix()}\n"
        "train: train/images\nval: val/images\ntest: test/images\n"
        f"names:\n{names}\n",
        encoding="utf-8",
    )
    return yaml_path


def unique_output_path(path: Path) -> Path:
    """Never overwrite an existing trained model: add a timestamp instead."""
    if not path.exists():
        return path
    stamp = time.strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.stem}_{stamp}{path.suffix}")
    n = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}_{stamp}_{n}{path.suffix}")
        n += 1
    return candidate


def checkpoint_finished(path: Path) -> bool:
    """True if a checkpoint belongs to a run that already completed.

    Ultralytics sets ``epoch = -1`` when it finalises a run. Resuming such
    a checkpoint makes it start a fresh default (coco8) training instead of
    failing, so train.py must refuse it first.
    """
    import torch

    ckpt = torch.load(str(path), map_location="cpu", weights_only=False)
    return ckpt.get("epoch", -1) == -1


def pick_device(requested: str | None) -> str:
    if requested:
        return requested
    try:
        import torch

        return "0" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"


def print_metrics(title: str, metrics, printer=print) -> None:
    box = metrics.box
    printer(f"\n{title}")
    printer(f"  all  : P={box.mp:.3f} R={box.mr:.3f} mAP50={box.map50:.3f} mAP50-95={box.map:.3f}")
    names = getattr(metrics, "names", CLASS_NAMES)
    for i, cls in enumerate(getattr(box, "ap_class_index", [])):
        p, r, ap50, ap = box.class_result(i)
        printer(f"  {names[int(cls)]:5s}: P={p:.3f} R={r:.3f} mAP50={ap50:.3f} mAP50-95={ap:.3f}")


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Train YOLO fire/smoke model on D-Fire.")
    ap.add_argument("--data", help=f"D-Fire folder (default: ${DATASET_ENV_VAR} or {DEFAULT_DATASET})")
    ap.add_argument("--check", action="store_true", help="only check the dataset, no training")
    ap.add_argument("--weights", default=str(DEFAULT_BASE_WEIGHTS), help="base weights to fine-tune")
    ap.add_argument("--epochs", type=int, default=50)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--fraction", type=float, default=1.0, help="share of train images to use (0-1]")
    ap.add_argument("--patience", type=int, default=20, help="early-stop after N epochs w/o gain")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--device", help="'cpu', '0' (first GPU)... default: GPU if available")
    ap.add_argument("--name", default="dfire_yolov8n", help="run folder name under runs/train/")
    ap.add_argument("--resume", action="store_true", help="resume runs/train/<name>/weights/last.pt")
    ap.add_argument("--output", default=str(DEFAULT_OUTPUT), help="where to copy best.pt")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)
    if not 0.0 < args.fraction <= 1.0:
        ap.error("--fraction must be in (0, 1]")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        data_dir = resolve_dataset(args.data)
        print(f"Dataset: {data_dir}")
        check_dataset(data_dir)
        if args.check:
            print("Dataset check PASSED.")
            return 0

        weights = Path(args.weights)
        run_dir = RUNS_DIR / args.name
        if args.resume:
            weights = run_dir / "weights" / "last.pt"
        if not weights.is_file():
            raise TrainError(
                f"Weights not found: {weights}\nSee models/README.md to download "
                "yolov8n.pt (training runs offline and will not download it)."
            )
        if args.resume and checkpoint_finished(weights):
            raise TrainError(
                f"Run '{args.name}' already finished -- nothing to resume.\n"
                f"Its best model is {run_dir / 'weights' / 'best.pt'}"
            )
        yaml_path = write_data_yaml(data_dir, RUNS_DIR)
        device = pick_device(args.device)
        if device == "cpu":
            print("NOTE: training on CPU -- the full dataset will take many hours. "
                  "Use --fraction/--epochs for a quick run, or a GPU machine.")

        from ultralytics import YOLO

        model = YOLO(str(weights))
        t0 = time.time()
        if args.resume:
            model.train(resume=True)
        else:
            model.train(
                data=str(yaml_path), epochs=args.epochs, imgsz=args.imgsz,
                batch=args.batch, fraction=args.fraction, patience=args.patience,
                workers=args.workers, device=device, seed=args.seed,
                project=str(RUNS_DIR), name=args.name, exist_ok=True, plots=True,
            )
        print(f"\nTraining finished in {(time.time() - t0) / 60:.1f} min")

        best = run_dir / "weights" / "best.pt"
        if not best.is_file():
            raise TrainError(f"Training produced no {best}")
        trained = YOLO(str(best))
        names = {int(k): v for k, v in trained.names.items()}
        if sorted(names.values()) != ["fire", "smoke"]:
            raise TrainError(f"Unexpected class names in trained model: {names}")

        test_metrics = trained.val(
            data=str(yaml_path), split="test", imgsz=args.imgsz, batch=args.batch,
            device=device, project=str(RUNS_DIR), name=f"{args.name}_test",
            exist_ok=True, plots=True,
        )
        print_metrics("Test split (never seen during training):", test_metrics)

        out = unique_output_path(Path(args.output))
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(best, out)
        print(f"\nSaved trained model: {out}")
        print(f"Use it:  python main.py --source webcam --weights {out}")
        return 0
    except TrainError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
