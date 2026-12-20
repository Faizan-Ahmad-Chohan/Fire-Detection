"""SQLite event logging stub (Phase 6).

Evidence frames and log rows are append-only (see AGENTS.md).
Schema: see PLAN.md.
"""

from __future__ import annotations

from typing import Optional

from contracts import StateEvent


def log_event(
    event: StateEvent,
    action_taken: str,
    evidence_path: Optional[str] = None,
) -> None:
    """Write one row to the events table. Not implemented yet (Phase 6)."""
    raise NotImplementedError("log_event is implemented in Phase 6")
