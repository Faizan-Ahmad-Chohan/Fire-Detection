"""Modern local dashboard backend (enterprise SOC-style UI).

Stdlib-only HTTP server bound to 127.0.0.1. Serves the single-page
dashboard, an MJPEG stream of annotated frames, JSON status/events,
start/stop controls, and evidence thumbnails (path-traversal safe).
No frame or log leaves the laptop: loopback bind only (AGENTS.md).
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

STATIC_DIR = Path(__file__).resolve().parent


def asset_version() -> str:
    """Cache-busting token from static file mtimes.

    After `git pull` updates style.css/app.js, the version changes, so
    the browser fetches fresh assets — no Ctrl+F5 needed.
    """
    stamp = 0
    for name in ("index.html", "style.css", "app.js"):
        try:
            stamp = max(stamp, int((STATIC_DIR / name).stat().st_mtime))
        except OSError:
            pass
    return str(stamp)


_STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


class DashboardState:
    """Thread-safe store fed by pipeline callbacks."""

    def __init__(self, store=None, evidence_dir=None):
        self._lock = threading.Lock()
        self._jpeg: bytes | None = None
        self._frame_seq = 0
        self.store = store
        self.evidence_dir = Path(evidence_dir) if evidence_dir else None
        self.status = {
            "running": False, "state": "NORMAL", "source": "webcam",
            "weights": "", "fps": 0.0, "inference_ms": 0.0,
            "processed": 0, "skipped": 0, "dropped": 0,
            "fire_detections": 0, "smoke_detections": 0,
            "raw_detections": 0, "streak_fire": 0, "streak_smoke": 0,
            "detections": [], "started_at": None, "error": "",
            "model_has_fire_smoke": True,
        }
        self._controller = None  # callable(action, payload) -> (ok, msg)
        self._alarm_provider = None

    def set_controller(self, controller):
        self._controller = controller

    def control(self, action, payload):
        if self._controller is None:
            return False, "no pipeline controller attached"
        return self._controller(action, payload or {})

    def update_frame(self, image, stats, state, raw, streaks=None):
        jpeg = None
        try:
            import cv2

            ok, buf = cv2.imencode(
                ".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                jpeg = buf.tobytes()
        except Exception:
            jpeg = None
        detections = [{
            "label": getattr(d, "class_name", None)
                     or getattr(d, "signal_type", "?"),
            "signal": getattr(d, "signal_type", None),
            "confidence": round(float(d.confidence), 3),
        } for d in (raw or [])]
        with self._lock:
            if jpeg is not None:
                self._jpeg = jpeg
                self._frame_seq += 1
            self.status.update(
                running=True, state=state, fps=round(stats.fps, 1),
                inference_ms=round(stats.inference_ms, 1),
                processed=stats.processed, skipped=stats.skipped,
                fire_detections=stats.fire_detections,
                smoke_detections=stats.smoke_detections,
                raw_detections=stats.raw_detections,
                detections=detections,
                streak_fire=(streaks or {}).get("fire", 0),
                streak_smoke=(streaks or {}).get("smoke", 0),
            )

    def set_running(self, running, source=None, weights=None, error=""):
        with self._lock:
            self.status["running"] = running
            if source is not None:
                self.status["source"] = source
            if weights is not None:
                self.status["weights"] = weights
            self.status["error"] = error
            self.status["started_at"] = time.time() if running else None
            if not running:
                self.status["state"] = "NORMAL"
                self.status["detections"] = []

    def set_alarm_provider(self, provider):
        self._alarm_provider = provider

    def snapshot(self):
        with self._lock:
            data = dict(self.status)
            data["detections"] = list(self.status["detections"])
        alarm = {"silenced": False, "silence_remaining": 0.0,
                 "acknowledged": False, "sound_enabled": True,
                 "notification_enabled": True, "alarm_sounding": False}
        if self._alarm_provider is not None:
            try:
                alarm.update(self._alarm_provider())
            except Exception:
                pass
        data.update(alarm)
        return data

    def frame(self):
        with self._lock:
            return self._frame_seq, self._jpeg

    def events(self, limit=25):
        if self.store is None:
            return []
        try:
            rows = self.store.recent_events(limit=limit)
        except Exception:
            return []
        out = []
        for r in rows:
            evidence = r.get("evidence_path")
            out.append({
                "id": r.get("id"), "timestamp": r.get("timestamp"),
                "state": r.get("state"),
                "previous_state": r.get("previous_state"),
                "signal": r.get("signal_type"),
                "confidence": r.get("confidence"),
                "streak": r.get("streak"),
                "action": r.get("action_taken"),
                "evidence": Path(evidence).name if evidence else None,
            })
        return out


def make_handler(state: DashboardState):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # quiet
            pass

        def _send(self, code, body, content_type):
            if isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header(
                "Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj), "application/json")

        def do_GET(self):
            path = urlparse(self.path).path
            if path in _STATIC:
                name, ctype = _STATIC[path]
                file = STATIC_DIR / name
                if file.is_file():
                    body = file.read_bytes()
                    if name == "index.html":
                        body = body.replace(
                            b"__ASSET_VERSION__",
                            asset_version().encode())
                    self._send(200, body, ctype)
                else:
                    self._send(404, "not found", "text/plain")
            elif path == "/api/status":
                self._json(200, state.snapshot())
            elif path == "/api/events":
                qs = parse_qs(urlparse(self.path).query)
                try:
                    limit = int(qs.get("limit", ["25"])[0])
                except ValueError:
                    limit = 25
                limit = max(1, min(limit, 200))
                self._json(200, {"events": state.events(limit=limit)})
            elif path == "/stream.mjpg":
                self._stream()
            elif path.startswith("/evidence/"):
                self._evidence(unquote(path[len("/evidence/"):]))
            else:
                self._send(404, "not found", "text/plain")

        def do_POST(self):
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw or b"{}")
            except Exception:
                payload = {}
            if path == "/api/start":
                ok, msg = state.control("start", payload)
                self._json(200 if ok else 409, {"ok": ok, "message": msg})
            elif path == "/api/stop":
                ok, msg = state.control("stop", payload)
                self._json(200 if ok else 409, {"ok": ok, "message": msg})
            elif path in ("/api/alarm/silence", "/api/alarm/ack",
                          "/api/alarm/reset", "/api/alarm/test",
                          "/api/settings"):
                action = path.rsplit("/", 1)[-1]
                if path == "/api/settings":
                    action = "settings"
                ok, msg = state.control(action, payload)
                self._json(200 if ok else 409,
                           {"ok": ok, "message": msg,
                            "status": state.snapshot()})
            else:
                self._send(404, "not found", "text/plain")

        def _evidence(self, name):
            base = state.evidence_dir
            if base is None or not name or "/" in name or "\\" in name \
                    or name in (".", ".."):
                self._send(404, "not found", "text/plain")
                return
            target = (base / name).resolve()
            if base.resolve() not in target.parents or not target.is_file():
                self._send(404, "not found", "text/plain")
                return
            self._send(200, target.read_bytes(), "image/jpeg")

        def _stream(self):
            self.send_response(200)
            self.send_header(
                "Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            last_seq = -1
            try:
                while True:
                    seq, jpeg = state.frame()
                    if jpeg is not None and seq != last_seq:
                        last_seq = seq
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n"
                                         b"Content-Length: "
                                         + str(len(jpeg)).encode()
                                         + b"\r\n\r\n" + jpeg + b"\r\n")
                        self.wfile.flush()
                    else:
                        time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


class DashboardServer:
    def __init__(self, state: DashboardState, port: int = 8766):
        self.state = state
        self.httpd = ThreadingHTTPServer(
            ("127.0.0.1", port), make_handler(state))
        self.port = self.httpd.server_address[1]
        self._thread = None

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/"

    def start(self):
        self._thread = threading.Thread(
            target=self.httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.url

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
