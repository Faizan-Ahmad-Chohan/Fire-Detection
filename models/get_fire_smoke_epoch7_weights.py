"""Rebuild models/fire_smoke_epoch7.pt from base64 parts in models/weights_b64_epoch7/.

Epoch-7 checkpoint of full-dataset training (9,156 train images):
precision 0.734 / recall 0.590 / mAP50 0.663 / mAP50-95 0.358 on the 872-image val split.
Training continues toward 30 epochs; this is an interim checkpoint for
team testing. Run once after cloning/pulling:

    python models/get_fire_smoke_epoch7_weights.py

Then run the system with:

    python main.py --source webcam --weights models/fire_smoke_epoch7.pt
"""

import base64
import hashlib
import pathlib
import sys

EXPECTED_SHA256 = "5f74ecb7bccfabe8bec7e008b644d92dd89651a8c1557d1771c6ac50bea4deef"
MODELS_DIR = pathlib.Path(__file__).resolve().parent
PARTS_DIR = MODELS_DIR / "weights_b64_epoch7"
OUTPUT = MODELS_DIR / "fire_smoke_epoch7.pt"


def main() -> int:
    parts = sorted(PARTS_DIR.glob("fire_smoke_epoch7.b64.part*"))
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
    print("Run: python main.py --source webcam --weights models/fire_smoke_epoch7.pt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
