"""Rebuild models/fire_smoke.pt from the base64 parts in models/weights_b64/.

The trained weights are stored base64-encoded (split into parts) so the
whole team can pull them from GitHub. Run once after cloning/pulling:

    python models/get_fire_smoke_weights.py

Then run the system with:

    python main.py --source webcam --weights models/fire_smoke.pt
"""

import base64
import hashlib
import pathlib
import sys

EXPECTED_SHA256 = "9958d28e922c38502e80ce8dbf9fd213d7c1d77369f12539bc9e5e26e33b218e"
MODELS_DIR = pathlib.Path(__file__).resolve().parent
PARTS_DIR = MODELS_DIR / "weights_b64"
OUTPUT = MODELS_DIR / "fire_smoke.pt"


def main() -> int:
    parts = sorted(PARTS_DIR.glob("fire_smoke.b64.part*"))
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
    print("Run: python main.py --source webcam --weights models/fire_smoke.pt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
