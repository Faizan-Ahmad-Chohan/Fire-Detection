import base64,hashlib,pathlib
parts=sorted(pathlib.Path(__file__).parent.glob("weights_b64_merged/*.part*"))
data=base64.b64decode("".join(p.read_text() for p in parts))
assert hashlib.sha256(data).hexdigest()=="5c147f0b9382a1371c9c8078b471a9154ccc35f9c9a59f8fb4d231fc3f23c6c8", "checksum mismatch"
out=pathlib.Path(__file__).parent/"fire_smoke_merged.pt"; out.write_bytes(data); print("OK",out,len(data))
