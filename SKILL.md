---
name: verify-before-done
description: Apply before reporting any task in this project as complete. Requires actually running the relevant check (script, test, or manual pass) rather than asserting it passed from reading the code.
---

# verify-before-done

A task is not complete because the code was written. It's complete because the relevant check was actually run and its result is known.

Before marking any `PHASES.md` checkbox as done, confirm:

- [ ] The code was actually executed (not just read through) against a real or test input
- [ ] If the phase involves detection logic, it was run against at least one frame/clip where the expected output is known in advance
- [ ] If the phase touches the capture loop, it was confirmed not to drop frames or stall over a short run
- [ ] Any check that was *not* run is explicitly stated as not run, with the reason — never silently assumed to pass

## Reporting format

When reporting a completed phase, include:
- What was implemented
- What was actually run to verify it (command, test file, or manual steps)
- The actual result observed — not an assumption of what it should produce
- Anything skipped, and why

Never state that a detection threshold, state transition, or alert fired correctly unless it was observed happening in an actual run.
