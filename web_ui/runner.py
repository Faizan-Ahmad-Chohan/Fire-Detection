"""Wire the pipeline to the modern dashboard (start/stop controller)."""

from __future__ import annotations

import threading

from web_ui.server import DashboardServer, DashboardState


class ModernUI:
    """Dashboard + pipeline lifecycle. Pipeline runs on its own thread."""

    def __init__(self, weights=None, imgsz=640, roi=None, db=None,
                 evidence_dir=None, buffer_size=30, port=8766,
                 detector_factory=None, max_frames=None):
        from storage.events import EventStore

        self.weights = weights
        self.imgsz = imgsz
        self.roi = roi
        self.buffer_size = buffer_size
        self.max_frames = max_frames
        self.detector_factory = detector_factory
        self.store = EventStore(db_path=db, evidence_dir=evidence_dir)
        self.state = DashboardState(
            store=self.store, evidence_dir=self.store.evidence_dir)
        self.server = DashboardServer(self.state, port=port)
        self.state.set_controller(self._control)
        self._pipeline = None
        self._thread = None
        self.alert_manager = None
        self.state.set_alarm_provider(
            lambda: self.alert_manager.alarm_status()
            if self.alert_manager else {})
        self._lock = threading.Lock()

    @property
    def url(self):
        return self.server.url

    def start_server(self):
        return self.server.start()

    def shutdown(self):
        self._stop_pipeline()
        self.server.stop()

    # -- controller ------------------------------------------------------
    def _control(self, action, payload):
        if action in ("silence", "ack", "reset", "test", "settings"):
            return self._alarm_control(action, payload)
        if action == "start":
            return self._start_pipeline(payload.get("source") or "webcam")
        if action == "stop":
            if self._pipeline is None:
                return False, "pipeline is not running"
            self._stop_pipeline()
            return True, "stopping"
        return False, f"unknown action {action}"

    def _alarm_control(self, action, payload):
        manager = self.alert_manager
        if manager is None:
            # Allow settings/test before start by creating manager lazily.
            from alerting.alerts import AlertConfig, AlertManager
            manager = self.alert_manager = AlertManager(
                config=AlertConfig.from_env())
        if action == "silence":
            seconds = payload.get("seconds")
            manager.silence(float(seconds) if seconds else None)
            return True, "alarm silenced"
        if action == "ack":
            manager.acknowledge()
            try:
                import time as _t
                from contracts import StateEvent
                self.store.log_event(StateEvent(
                    previous_state="ALARM", new_state="ALARM",
                    signal_type="operator", confidence=0.0, streak=0,
                    timestamp=_t.time()), actions=["acknowledged"])
            except Exception:
                pass
            return True, "alarm acknowledged"
        if action == "reset":
            manager.reset_operator_state()
            return True, "operator state cleared (detection state unchanged)"
        if action == "test":
            manager.test_sound()
            return True, "test sound dispatched"
        if action == "settings":
            if "sound_enabled" in payload:
                manager.set_sound_enabled(bool(payload["sound_enabled"]))
            if "notification_enabled" in payload:
                manager.set_notification_enabled(
                    bool(payload["notification_enabled"]))
            return True, "settings updated"
        return False, "unknown alarm action"

    def _start_pipeline(self, source):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False, "pipeline already running"
            self.state.set_running(True, source=str(source),
                                   weights=str(self.weights or ""))
            try:
                detector = self._make_detector()
            except Exception as exc:
                self.state.set_running(False, error=str(exc))
                return False, str(exc)

            from alerting.alerts import AlertConfig, AlertManager
            from logic.state_machine import StateMachine
            from pipeline import FireDetectionPipeline
            from storage.events import AsyncEventLogger

            machine = StateMachine.from_env()
            if self.alert_manager is None:
                self.alert_manager = AlertManager(
                    config=AlertConfig.from_env())
            weights_label = getattr(detector, "weights_path", self.weights or "")
            self.state.status["model_has_fire_smoke"] = bool(
                detector.has_fire_smoke_classes()
                if hasattr(detector, "has_fire_smoke_classes") else True)

            def on_frame(image, stats, state, raw):
                self.state.update_frame(
                    image, stats, state, raw,
                    streaks={"fire": machine.streak("fire"),
                             "smoke": machine.streak("smoke")})

            self._pipeline = FireDetectionPipeline(
                source=source, detector=detector, state_machine=machine,
                alert_manager=self.alert_manager or AlertManager(
                    config=AlertConfig.from_env()),
                event_logger=AsyncEventLogger(self.store),
                max_frames=self.max_frames, buffer_size=self.buffer_size,
                on_frame=on_frame, printer=lambda *_: None)
            self.state.set_running(
                True, source=str(source), weights=str(weights_label))

            def target():
                try:
                    self._pipeline.run()
                except Exception as exc:
                    self.state.set_running(False, error=str(exc))
                else:
                    self.state.set_running(False)

            self._thread = threading.Thread(target=target, daemon=True)
            self._thread.start()
            return True, "started"

    def _make_detector(self):
        if self.detector_factory is not None:
            return self.detector_factory()
        from detection.engine import DetectionEngine

        engine = DetectionEngine(
            weights_path=self.weights, imgsz=self.imgsz, roi=self.roi)
        engine.model_classes()  # fail fast with a clear weights error
        return engine

    def _stop_pipeline(self):
        if self._pipeline is not None:
            self._pipeline.stop()
        if self._thread is not None:
            self._thread.join(timeout=10)
        self._pipeline = None
        self._thread = None
        self.alert_manager = None
        self.state.set_alarm_provider(
            lambda: self.alert_manager.alarm_status()
            if self.alert_manager else {})
        self.state.set_running(False)
