"""Rebuild models/fire_smoke_epoch11.pt from base64 parts in models/weights_b64_epoch11/.

Epoch-11 checkpoint of full-dataset training (9,156 train images):
precision 0.766 / recall 0.645 / mAP50 0.703 on the 872-image val split.
Training continues toward 30 epochs; this is an interim checkpoint for
team testing. Run once after cloning/pulling:

    python models/get_fire_smoke_epoch11_weights.py

Then run the system with:

    python main.py --source webcam --weights models/fire_smoke_epoch11.pt
"""

import base64
import hashlib
import pathlib
import sys

EXPECTED_SHA256 = "69c7dff7bbc4aba9f8e14ecbb088e0b9593c04c9901ce3229a86035e73027616"
MODELS_DIR = pathlib.Path(__file__).resolve().parent
PARTS_DIR = MODELS_DIR / "weights_b64_epoch11"
OUTPUT = MODELS_DIR / "fire_smoke_epoch11.pt"


def main() -> int:
    parts = sorted(PARTS_DIR.glob("fire_smoke_epoch11.b64.part*"))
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
    print("Run: python main.py --source webcam --weights models/fire_smoke_epoch11.pt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
