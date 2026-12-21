"""Rebuild fire-detection-complete-pack.zip from base64 parts."""
import base64, hashlib, pathlib
HERE=pathlib.Path(__file__).parent
parts=sorted((HERE/"pack_b64").glob("*.part*"))
data=base64.b64decode("".join(p.read_text().strip() for p in parts))
assert hashlib.sha256(data).hexdigest()=="4a522eed48b3dd98a0d0099acaa19e03022a3ca3a3ef1d57c9006eaf1367259d", "checksum mismatch"
out=HERE/"fire-detection-complete-pack.zip"; out.write_bytes(data)
print(f"Wrote {out} ({len(data)} bytes)")
