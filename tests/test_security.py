"""Admin login, protected settings and tamper detection (security/)."""

import json
from types import SimpleNamespace

import pytest

import main
from security.auth import LOCKOUT_SECONDS, MAX_FAILED_ATTEMPTS, AdminAuth, AuthError, authorize
from security.integrity import IntegrityStore
from security.settings import SettingsError, SettingsStore, apply_saved, validate


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def auth(tmp_path):
    a = AdminAuth(tmp_path / "admin.json", clock=Clock())
    a.set_password("secret123")
    return a


# -- auth --------------------------------------------------------------------

def test_password_is_hashed_not_stored(auth):
    text = auth.path.read_text()
    assert "secret123" not in text
    data = json.loads(text)
    assert data["algorithm"] == "pbkdf2_sha256" and len(data["salt"]) == 32


def test_verify_right_and_wrong(auth):
    assert auth.verify("secret123")
    assert not auth.verify("wrong")
    assert not auth.verify("")


def test_short_password_rejected(tmp_path):
    with pytest.raises(AuthError, match="at least"):
        AdminAuth(tmp_path / "a.json").set_password("123")


def test_change_password_needs_current(auth):
    with pytest.raises(AuthError, match="Current"):
        auth.set_password("newpass99", current_password="bad")
    auth.set_password("newpass99", current_password="secret123")
    assert auth.verify("newpass99") and not auth.verify("secret123")


def test_lockout_after_failures(auth):
    clock = auth._clock
    for _ in range(MAX_FAILED_ATTEMPTS):
        assert not auth.verify("wrong")
    assert auth.seconds_locked() > 0
    assert not auth.verify("secret123")  # even the right password is refused
    with pytest.raises(AuthError, match="Too many"):
        auth.require("secret123")
    clock.t += LOCKOUT_SECONDS + 1
    assert auth.verify("secret123")


def test_authorize_gate(auth, tmp_path):
    assert authorize(auth, lambda: "secret123") == (True, "OK")
    allowed, msg = authorize(auth, lambda: "nope")
    assert not allowed and "Wrong" in msg
    assert authorize(auth, lambda: None) == (False, "Cancelled")
    # no password configured -> allowed with a reminder (owner never locked out)
    allowed, msg = authorize(AdminAuth(tmp_path / "none.json"), lambda: None)
    assert allowed and "No admin password" in msg


def test_corrupt_admin_file_means_not_configured(tmp_path):
    p = tmp_path / "admin.json"
    p.write_text("{not json")
    assert not AdminAuth(p).is_configured()


# -- integrity -----------------------------------------------------------------

@pytest.fixture
def files(tmp_path):
    model = tmp_path / "fire_smoke.pt"
    model.write_bytes(b"model-v1")
    ds = tmp_path / "ds"
    (ds / "train" / "labels").mkdir(parents=True)
    (ds / "train" / "labels" / "a.txt").write_text("1 0.5 0.5 0.1 0.1\n")
    (ds / "train" / "labels" / "b.txt").write_text("0 0.5 0.5 0.1 0.1\n")
    (ds / "train" / "labels.cache").write_bytes(b"regenerated")  # ignored
    return model, ds


def test_model_approve_and_detect_change(auth, files, tmp_path):
    model, _ = files
    store = IntegrityStore(tmp_path / "integrity.json")
    assert store.check_model(model) == "not_approved"
    store.approve_model(model, auth.signing_key("secret123"))
    assert store.check_model(model) == "ok"
    model.write_bytes(b"model-TAMPERED")
    assert store.check_model(model) == "changed"


def test_other_model_is_not_approved(auth, files, tmp_path):
    model, _ = files
    store = IntegrityStore(tmp_path / "integrity.json")
    store.approve_model(model, auth.signing_key("secret123"))
    other = tmp_path / "other.pt"
    other.write_bytes(b"different")
    assert store.check_model(other) == "not_approved"


def test_dataset_changes_listed(auth, files, tmp_path):
    _, ds = files
    store = IntegrityStore(tmp_path / "integrity.json")
    assert store.approve_dataset(ds, auth.signing_key("secret123")) == 2  # cache skipped
    assert store.check_dataset().ok
    (ds / "train" / "labels" / "a.txt").write_text("0 0.1 0.1 0.1 0.1\n")  # relabel
    (ds / "train" / "labels" / "b.txt").unlink()
    (ds / "train" / "labels" / "c.txt").write_text("")
    (ds / "train" / "labels.cache").write_bytes(b"changed cache is fine")
    rep = store.check_dataset()
    assert rep.modified == ["train/labels/a.txt"]
    assert rep.removed == ["train/labels/b.txt"]
    assert rep.added == ["train/labels/c.txt"]


def test_edited_manifest_signature_fails(auth, files, tmp_path):
    model, _ = files
    store = IntegrityStore(tmp_path / "integrity.json")
    key = auth.signing_key("secret123")
    store.approve_model(model, key)
    assert store.signature_ok(key)
    data = json.loads(store.path.read_text())
    data["model"]["sha256"] = "0" * 64  # attacker hides a model swap
    store.path.write_text(json.dumps(data))
    assert not store.signature_ok(key)


def test_signing_key_needs_password(auth):
    with pytest.raises(AuthError):
        auth.signing_key("wrong")


# -- settings ------------------------------------------------------------------

def test_settings_validate():
    assert validate({"source": "0", "imgsz": "320", "roi": "1,2,3,4"})["imgsz"] == 320
    for bad in ({"source": ""}, {"source": "w", "imgsz": 333}, {"source": "w", "roi": "1,2"}):
        with pytest.raises(SettingsError):
            validate(bad)


def test_settings_save_load_roundtrip(tmp_path):
    s = SettingsStore(tmp_path / "settings.json")
    assert s.load()["source"] == "webcam"  # built-in default
    s.save({"source": "1", "weights": "models/fire_smoke.pt", "imgsz": 640, "roi": ""})
    loaded = s.load()
    assert loaded["source"] == "1" and loaded["roi"] is None


def test_apply_saved_reports_overrides():
    saved = {"source": "webcam", "weights": "models/fire_smoke.pt", "imgsz": 640, "roi": None}
    args = SimpleNamespace(source=None, weights=None, imgsz=None, roi=None)
    assert apply_saved(args, saved) == []
    assert args.weights == "models/fire_smoke.pt" and args.imgsz == 640
    args = SimpleNamespace(source="video.mp4", weights="dummy.pt", imgsz=640, roi=None)
    assert apply_saved(args, saved) == ["source", "weights"]


# -- main.py admin commands ----------------------------------------------------

def _answers(*values):
    it = iter(values)
    return lambda prompt="": next(it)


def test_cli_set_password_and_approve_model(tmp_path, monkeypatch, files):
    model, _ = files
    monkeypatch.setenv("FIRE_ADMIN_FILE", str(tmp_path / "adm.json"))
    monkeypatch.setenv("FIRE_INTEGRITY_FILE", str(tmp_path / "int.json"))
    args = main.parse_args(["--set-admin-password"])
    assert main.run_admin_command(args, ask=_answers("pass1234", "pass1234")) == 0
    args = main.parse_args(["--approve-model", "--weights", str(model)])
    assert main.run_admin_command(args, ask=_answers("bad")) == 2
    assert main.run_admin_command(args, ask=_answers("pass1234")) == 0
    # changing the password keeps the manifest valid (re-signed)
    args = main.parse_args(["--set-admin-password"])
    assert main.run_admin_command(args, ask=_answers("pass1234", "newpass1", "newpass1")) == 0
    args = main.parse_args(["--verify-integrity", "--weights", str(model)])
    monkeypatch.setattr(IntegrityStore, "check_dataset", lambda self, progress=None: None)
    assert main.run_admin_command(args, ask=_answers("newpass1")) == 0
    model.write_bytes(b"swapped")
    assert main.run_admin_command(args, ask=_answers("newpass1")) == 1


def test_pipeline_override_needs_password(tmp_path, monkeypatch):
    monkeypatch.setenv("FIRE_ADMIN_FILE", str(tmp_path / "adm.json"))
    monkeypatch.setenv("FIRE_SETTINGS_FILE", str(tmp_path / "set.json"))
    AdminAuth().set_password("pass1234")
    started = []
    monkeypatch.setattr(main, "run_pipeline", lambda args: started.append(args) or 0)
    monkeypatch.setattr(main, "_ask_console_password", lambda prompt="": "wrong")
    assert main.main(["--source", "evil.mp4", "--no-gui"]) == 2 and not started
    monkeypatch.setattr(main, "_ask_console_password", lambda prompt="": "pass1234")
    assert main.main(["--source", "evil.mp4", "--no-gui"]) == 0 and started
    started.clear()
    assert main.main(["--no-gui"]) == 0  # saved settings: no password needed
    assert started[0].source == "webcam"
