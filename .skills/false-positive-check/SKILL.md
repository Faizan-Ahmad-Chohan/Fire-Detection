---
name: false-positive-check
description: Apply whenever the temporal filtering/decision logic (confidence threshold, consecutive-frame rule, state machine) is implemented or changed. The whole point of that stage is suppressing false alarms, so it must be tested against conditions designed to trigger them.
---

# false-positive-check

The consecutive-frame rule and confidence threshold in `PLAN.md` exist for one reason: a single frame is not trustworthy. Any change to this logic needs to be checked against the failure modes it's meant to prevent, not just against a clean "fire is clearly present" clip.

Before considering Stage 3 (temporal filtering) done or changed, run it against:

- [ ] A clip with camera flicker or sudden brightness changes and confirm it does **not** reach `ALARM`
- [ ] A clip with a moving shadow or reflection resembling fire/smoke color and confirm it does **not** reach `ALARM`
- [ ] A clip with one or two isolated high-confidence frames (not sustained) and confirm the counter resets rather than triggering
- [ ] A clip with genuinely sustained fire/smoke and confirm it **does** reach `ALARM` within a reasonable number of frames
- [ ] The `ALARM → NORMAL` cool-down, once implemented: confirm it doesn't flap on/off on borderline footage

Log the actual clips/conditions tested and the observed state transitions in `MEMORY.md` — not just "tested, works."

If a change makes the system more reactive (lower threshold, fewer required frames), the false-positive clips above must be re-run, not assumed to still pass.
