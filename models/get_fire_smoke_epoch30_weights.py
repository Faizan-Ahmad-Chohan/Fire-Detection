import base64, hashlib, pathlib
parts=sorted(pathlib.Path(__file__).parent.glob("weights_b64_epoch30/*.part*"))
data=base64.b64decode("".join(p.read_text() for p in parts))
assert hashlib.sha256(data).hexdigest()=="e1a3134c273140e0655ba5a4b2f0f5aef79d2f30916729f1ad3fb762d0af44b2", "checksum mismatch"
out=pathlib.Path(__file__).parent/"fire_smoke_epoch30.pt"; out.write_bytes(data)
print("OK",out,len(data))
