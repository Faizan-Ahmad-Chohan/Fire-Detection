# KICKOFF_PROMPT.md

Paste the block below as the first message in any new agent session, once the project's 8 files (`README.md`, `AGENTS.md`, `PLAN.md`, `PHASES.md`, `MEMORY.md`, `HANDOFF.md`, `ARCHITECTURE.md`, `.skills/`) are in the agent's workspace.

This isn't a special trick — it's just pointing the agent at the right files in the right order, so you never have to re-explain the project from scratch.

---

```
Read AGENTS.md first — it's the entry point and has the project rules.
Then read HANDOFF.md to see exactly where the project stands right now.

Once you have that context:
1. Check the relevant part of PLAN.md (and ARCHITECTURE.md, if the task
   touches module interfaces) before implementing anything.
2. Work on the next unchecked item in PHASES.md — one phase at a time,
   don't jump ahead.
3. Follow every rule in AGENTS.md's "Non-negotiable rules" section.
4. Log any non-obvious decision, bug, or discovery in MEMORY.md as you go.
5. Before marking a phase done: test every touched module on its own
   (.skills/test-every-component), then get it reviewed by a fresh agent
   session with no memory of this conversation (.skills/fresh-eyes-review).
6. Before you finish this session, update HANDOFF.md with what's done,
   what's next, and anything half-finished.

Start now: read AGENTS.md and HANDOFF.md, tell me where we're at, and
begin the next unchecked item in PHASES.md.
```

---

## Shorter version (mid-session nudge)

Once a session is already underway and drifting, this one-liner re-anchors it without a full restart:

```
Pause — re-check AGENTS.md's non-negotiable rules and the current
PHASES.md item before continuing. Are we still on-plan?
```
