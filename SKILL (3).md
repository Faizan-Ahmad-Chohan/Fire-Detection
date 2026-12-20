---
name: fresh-eyes-review
description: Apply after a phase has been implemented and tested (per test-every-component and verify-before-done), before marking it complete in PHASES.md. Hands the work to a separate agent session with no memory of the implementation conversation, so it reviews evidence rather than agreeing with the implementer's own account.
---

# fresh-eyes-review

## Why this exists

An agent that just spent an entire conversation writing and testing a piece of code is a biased judge of that code. It already believes its own reasoning, it remembers the shortcuts it took and has quietly accepted them, and when asked "did you miss anything?" the easiest answer is "no." This is true for Claude as much as any other agent — it isn't a knock on any particular tool, it's a structural fact about reviewing your own work in the same context that produced it.

The fix: the review happens in a **brand-new chat/session with zero history from the implementation conversation**. It sees only the finished artifact and the evidence that it was tested — never the back-and-forth, the implementer's reasoning, or any claim of "it works" taken on faith. Its job is to try to disprove that the work is correct, not to confirm it.

This is a different thing from the same agent re-reading its own chat and saying "let me double check." A new agent name or a "now review your own work" instruction inside the *same* conversation is not a fresh context — the prior reasoning is still sitting right there, biasing the outcome.

## When to run it

After a `PHASES.md` item has been implemented, and after `test-every-component` and (where relevant) `false-positive-check` have actually been run — not instead of them. This is the last gate before checking the box.

## How to run it

1. **Assemble a review package** — the only things the fresh reviewer should see:
   - `AGENTS.md` and `PLAN.md` (project rules and architecture)
   - `ARCHITECTURE.md` if the change touches module interfaces
   - The diff / the actual changed files
   - Which `PHASES.md` item this addresses
   - What was tested and the actual observed results (from `test-every-component` / `verify-before-done`) — not a summary claiming it passed
   - **Do not include** the implementation chat transcript or the implementer's own explanation of why the code is correct

2. **Start a new, empty chat** (new conversation, not a continuation) and paste in the review package above with the prompt below.

3. **Bring the findings back** — log anything non-obvious in `MEMORY.md`, fix what's confirmed broken, and only then check the box in `PHASES.md`.

## Ready-to-use review prompt

Paste this into a fresh chat along with the review package:

```
You are reviewing one piece of work on the Fire & Smoke Detection System
project. You did not write this code and have no other context about it
besides what's provided below — do not assume anything was tested or
works correctly beyond what the evidence actually shows.

Provided:
- AGENTS.md and PLAN.md (project rules and architecture)
- [paste ARCHITECTURE.md if relevant]
- The diff / changed files for this phase
- Which PHASES.md item this addresses
- What was tested and the observed results

Your job is to find problems, not to confirm the work is fine. Check:

1. Does the implementation actually match the architecture in PLAN.md
   (and ARCHITECTURE.md's data contracts, if relevant) for this stage?
2. Is any claim of "tested" or "works" unsupported by an actual
   observed result shown in the evidence?
3. What input would break this — empty frames, a dropped camera, a
   flicker/shadow clip, a notification channel failing?
4. Does it respect AGENTS.md's non-negotiable rules (no blocking I/O
   in the capture loop, no hardcoded secrets, local-only by default,
   thresholds unchanged without explanation)?

Give a verdict — PASS, FAIL, or NEEDS FIXES — with each issue stated
specifically enough that someone could go fix it without needing to
ask you a follow-up question. Do not soften findings to match what
was claimed going in.
```

## A note on scale

This is meant to be lightweight for a student project — it doesn't need a second LLM subscription or an orchestration framework. A second chat window in the same tool, with nothing carried over, is enough to get the independence that matters.
