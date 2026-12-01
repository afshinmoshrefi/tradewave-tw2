# TW-TASK-0038: Study (conditional seasonal question) - Version 1

- Status: in-progress
- Confidence: n/a (feature)
- Priority: P2, owner-requested new product feature
- First observed / last updated: 2026-12-01T03:30Z
- Executor/session/claim time: Claude Code (Opus 5.5), session a8199a49, claimed 2026-12-01T03:30Z, branch `claude/study-feature-20261201`, worktree `/home/tradewave-worktrees/study-feature-20261201`
- Authorization: owner said "build it - I got to see it" for the design doc "TradeWave Study: Feature Design" (https://claude.ai/artifact/WfdjqKv5xpRZWwrCzJV1DK). Fast dev loop authorized. Staging/production NOT authorized.

## Goal, Scope and Acceptance

A Study answers "When SYMBOL was DOWN/UP in WINDOW A, what did it do in WINDOW B?" over historical years.

Version 1 scope (this task):
1. Appserver endpoint: one symbol, condition Up/Down, any WHEN date window, THEN window (default: next window of same kind/length), lookback years and PE filter. Returns matching-years and other-years summary (count, % up, average, median), per-year rows (WHEN %, THEN %), current-year status, and a small-sample flag. Reuses the existing per-year window return code; no new return math.
2. React study panel in the wave viewer: "Ask a Question" button, starter questions, WHEN/THEN rows with the sentence summary, Show Answer, verdict sentence, comparison, year-by-year bars.

Later phases (not this task): Tara fill/Challenge, save/remind, report/share, MCP `run_study`, size limits, two symbols, path chart, scan.

Acceptance: on dev, a signed-in user opens a symbol, taps Ask a Question, runs "down November -> December" and sees the answer and bars computed by the appserver; numbers match the existing per-year evidence for the same windows.

## Evidence and Investigation

pending

## Acceptance and Regression Checks

pending

## Implementation and Handoff

pending

## Environment Verification

Dev: pending. Staging: not checked. Production: not checked.

## History

- 2026-12-01T03:30Z, Claude Code a8199a49: claimed; worktree created from origin/main fa89a854.
