"""Audio alarm / GUI banner / notifications stub (Phase 5).

Must run off the frame-ingestion loop (see AGENTS.md). Notification
credentials come from environment variables / .env, never from code.
"""

from __future__ import annotations

from contracts import StateEvent


def handle_state_event(event: StateEvent) -> None:
    """Fire the audio alarm, GUI banner, and/or notifications for
    event.new_state. Not implemented yet (Phase 5)."""
    raise NotImplementedError("handle_state_event is implemented in Phase 5")
