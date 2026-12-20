"""Stage 4: Alerting & Local Response (Phase 5).

Interface (ARCHITECTURE.md):
    handle_state_event(event) -> list[str]  (must not block the caller)

Implemented in alerts.py (console/sound/notification/banner dispatch)
and overlay.py (Tkinter live-feed + ALERT banner).
"""
