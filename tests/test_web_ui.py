"""Modern dashboard UI tests: endpoints, traversal, start/stop."""

import json
import time
import urllib.request

import numpy as np
import pytest

from contracts import Detection
from storage.events import EventStore
from web_ui.runner import ModernUI
from web_ui.server import DashboardServer, DashboardState


def _get(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.status, r.read()


def _post(url, payload):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


@pytest.fixture()
def server(tmp_path):
    store = EventStore(db_path=tmp_path / "events.db",
                       evidence_dir=tmp_path / "evidence")
    state = DashboardState(store=store, evidence_dir=tmp_path / "evidence")
    srv = DashboardServer(state, port=0)
    srv.start()
    yield srv, state, tmp_path
    srv.stop()


def test_index_and_status_shape(server):
    srv, _, _ = server
    code, body = _get(srv.url)
    assert code == 200 and b"FireWatch" in body
    code, body = _get(srv.url + "api/status")
    data = json.loads(body)
    assert code == 200
    for key in ("running", "state", "fps", "processed", "detections",
                "streak_fire", "streak_smoke", "weights"):
        assert key in data
    assert data["state"] == "NORMAL" and data["running"] is False


def test_cache_busting_assets(server):
    srv, _, _ = server
    with urllib.request.urlopen(srv.url, timeout=5) as r:
        body = r.read().decode()
        cache = r.headers.get("Cache-Control", "")
    assert "no-store" in cache and "no-cache" in cache
    assert "__ASSET_VERSION__" not in body
    assert "/style.css?v=" in body and "/app.js?v=" in body
    version = body.split("/style.css?v=")[1].split('"')[0]
    assert version.isdigit() and int(version) > 0
    for asset in (f"style.css?v={version}", f"app.js?v={version}"):
        with urllib.request.urlopen(srv.url + asset, timeout=5) as r:
            assert r.status == 200
            assert "no-cache" in r.headers.get("Cache-Control", "")


def test_events_endpoint_and_evidence_traversal(server):
    srv, state, tmp_path = server
    code, body = _get(srv.url + "api/events")
    assert code == 200 and json.loads(body)["events"] == []
    (tmp_path / "evidence").mkdir(exist_ok=True)
    (tmp_path / "evidence" / "shot.jpg").write_bytes(b"\xff\xd8fake")
    code, _ = _get(srv.url + "evidence/shot.jpg")
    assert code == 200
    for evil in ("evidence/..%2Fevents.db", "evidence/%2E%2E%2Fsecret",
                 "evidence/missing.jpg"):
        with pytest.raises(urllib.error.HTTPError) as exc:
            _get(srv.url + evil)
        assert exc.value.code == 404


class _FakeDetector:
    weights_path = "fake.pt"

    def has_fire_smoke_classes(self):
        return True

    def run_inference_debug(self, frame):
        class Raw:
            signal_type = "fire"
            class_name = "Fire"
            confidence = 0.9
            bbox = (10, 10, 50, 50)
        return [Raw()]


def test_start_stop_with_synthetic_video(tmp_path):
    import cv2

    video = tmp_path / "synth.mp4"
    writer = cv2.VideoWriter(
        str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    for _ in range(45):
        writer.write(np.full((240, 320, 3), 40, dtype=np.uint8))
    writer.release()

    ui = ModernUI(
        db=tmp_path / "events.db", evidence_dir=tmp_path / "evidence",
        port=0, detector_factory=_FakeDetector, max_frames=45)
    ui.start_server()
    try:
        code, data = _post(ui.url + "api/start", {"source": str(video)})
        assert code == 200 and data["ok"]
        deadline = time.time() + 30
        status = {}
        while time.time() < deadline:
            _, body = _get(ui.url + "api/status")
            status = json.loads(body)
            if status["processed"] >= 45 or not status["running"]:
                break
            time.sleep(0.2)
        assert status["processed"] >= 10
        assert status["fire_detections"] >= 10
        _, body = _get(ui.url + "api/events")
        events = json.loads(body)["events"]
        assert any(e["state"] == "ALARM" for e in events)
        code, data = _post(ui.url + "api/stop", {})
        assert code in (200, 409)  # may have already finished (EOF)
    finally:
        ui.shutdown()


def test_evidence_grid_rows_cannot_shrink_to_bars(server):
    """Regression: implicit grid rows shrank to fit the short bottom
    panel, cropping every evidence figure to an ~11px bar even though
    the JPEGs loaded fine. Rows must size to content and scroll."""
    srv, _, _ = server
    code, body = _get(srv.url + "style.css")
    css = body.decode()
    assert code == 200
    grid_rule = css.split(".evidence-grid{")[1].split("}")[0]
    assert "grid-auto-rows:max-content" in grid_rule


def test_sidebar_tabs_and_views_exist(server):
    srv, _, _ = server
    code, body = _get(srv.url)
    html = body.decode()
    assert code == 200
    for view in ("monitor", "events", "evidence"):
        assert f'data-view="{view}"' in html
        assert f'id="view-{view}"' in html
    assert 'id="evidenceGallery"' in html
    assert 'id="eventRowsFull"' in html
    assert 'id="lightbox"' in html


def test_events_limit_parameter(server):
    srv, state, _ = server
    from contracts import StateEvent
    for i in range(5):
        state.store.log_event(StateEvent(
            timestamp=1700000000.0 + i, signal_type="smoke",
            new_state="WARNING", confidence=0.7,
            previous_state="NORMAL", streak=3), actions=[])
    code, body = _get(srv.url + "api/events?limit=2")
    assert code == 200 and len(json.loads(body)["events"]) == 2
    code, body = _get(srv.url + "api/events?limit=9999")
    assert code == 200 and len(json.loads(body)["events"]) == 5
    code, body = _get(srv.url + "api/events?limit=banana")
    assert code == 200 and len(json.loads(body)["events"]) == 5
