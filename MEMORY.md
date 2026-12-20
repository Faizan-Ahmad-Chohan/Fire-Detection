# MEMORY.md

This is a running log — not the plan, not the task list. `PLAN.md` says what the architecture is *supposed* to be; this file records what was actually decided, discovered, or learned while building it, so the same question doesn't get re-litigated or the same bug re-introduced in a later session.

Add to this as you go. Newest entries at the bottom of each section is fine, or group by date — whatever's easiest to scan later.

## Architectural decisions (locked in during planning — don't silently change these)

- Confidence threshold for a candidate detection is **0.55**. Chosen to balance sensitivity against false positives; not a magic number, but don't move it without a reason logged here.
- A signal needs **≥10 consecutive frames** above threshold before it's treated as real. This is the primary false-positive defense (flicker, shadows, one-off misreads) — see `PLAN.md`.
- Fire and smoke are tracked as **independent signals**, not merged into one score.
- The core detection loop must work **fully offline** — notifications are the only sanctioned network calls, and only when configured.

## Known issues / gotchas

*(empty for now — log anything unexpected here as it's hit, e.g. a library quirk, a platform-specific bug, a model that behaves differently than documented)*

- Example of the kind of thing that belongs here: "`cv2.VideoCapture` on \[laptop OS/webcam model] defaults to an unexpected resolution — had to set `CAP_PROP_FRAME_WIDTH` explicitly before downscaling."

## Lessons learned

*(empty for now)*

- Example: "YOLOv8-nano on CPU ran well under target FPS at 640×480 but dropped badly above that — downscaling earlier in the pipeline mattered more than expected."

## Open question resolutions

Track here once an "Open question" from `PLAN.md` gets settled, so the reasoning isn't lost:

- **`ALARM → NORMAL` cool-down:** *(not yet decided)*
- **Shared vs. parallel state machines for fire/smoke:** *(not yet decided)*
- **Which notification channels ship for the demo:** *(not yet decided)*
