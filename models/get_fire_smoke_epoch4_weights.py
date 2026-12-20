"""Rebuild models/fire_smoke_epoch4.pt from base64 parts in models/weights_b64_epoch4/.

Epoch-4 checkpoint of full-dataset training (9,156 train images):
precision 0.655 / recall 0.560 / mAP50 0.614 on the 872-image val split.
Training continues toward 30 epochs; this is an interim checkpoint for
team testing. Run once after cloning/pulling:

    python models/get_fire_smoke_epoch4_weights.py

Then run the system with:

    python main.py --source webcam --weights models/fire_smoke_epoch4.pt
"""

import base64
import hashlib
import pathlib
import sys

EXPECTED_SHA256 = "8068ef4ace2454ca6efc9958432dd81c9597b54a3d285617dad49ed3311397a7"
MODELS_DIR = pathlib.Path(__file__).resolve().parent
PARTS_DIR = MODELS_DIR / "weights_b64_epoch4"
OUTPUT = MODELS_DIR / "fire_smoke_epoch4.pt"


def main() -> int:
    parts = sorted(PARTS_DIR.glob("fire_smoke_epoch4.b64.part*"))
    if not parts:
        print(f"No weight parts found in {PARTS_DIR}. Did you git pull?")
        return 1
    encoded = b"".join(p.read_bytes() for p in parts)
    data = base64.b64decode(encoded)
    digest = hashlib.sha256(data).hexdigest()
    if digest != EXPECTED_SHA256:
        print("Checksum mismatch - download may be corrupted. Run git pull and retry.")
        print(f"expected {EXPECTED_SHA256}")
        print(f"got      {digest}")
        return 1
    OUTPUT.write_bytes(data)
    print(f"Wrote {OUTPUT} ({len(data) / 1e6:.1f} MB), sha256 verified.")
    print("Run: python main.py --source webcam --weights models/fire_smoke_epoch4.pt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
