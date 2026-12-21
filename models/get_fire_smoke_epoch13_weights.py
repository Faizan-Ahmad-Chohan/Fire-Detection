"""Rebuild models/fire_smoke_epoch13.pt from base64 parts in models/weights_b64_epoch13/.

Best checkpoint through epoch 15 of full-dataset training (9,156 train
images): epoch 13, precision 0.819 / recall 0.626 / mAP50 0.718 /
mAP50-95 0.415 on the 872-image val split. Training continues toward
30 epochs; this is an interim checkpoint for team testing/demo.
Run once after cloning/pulling:

    python models/get_fire_smoke_epoch13_weights.py

Then run the system with:

    python main.py --modern-ui --weights models/fire_smoke_epoch13.pt
"""

import base64
import hashlib
import pathlib
import sys

EXPECTED_SHA256 = "1003ed44ad7134214f969a46a1214a5b03e4c483a11dfabe243e19e35508fd4d"
MODELS_DIR = pathlib.Path(__file__).resolve().parent
PARTS_DIR = MODELS_DIR / "weights_b64_epoch13"
OUTPUT = MODELS_DIR / "fire_smoke_epoch13.pt"


def main() -> int:
    parts = sorted(PARTS_DIR.glob("fire_smoke_epoch13.b64.part*"))
    if len(parts) != 10:
        print(f"Expected 10 weight parts in {PARTS_DIR}, found {len(parts)}. Did you git pull?")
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
    print("Run: python main.py --modern-ui --weights models/fire_smoke_epoch13.pt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
