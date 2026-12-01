# TW-TASK-0038: Study (conditional seasonal question) - Version 1

- Status: verified on dev (Version 1)
- Confidence: n/a (feature)
- Priority: P2, owner-requested new product feature
- First observed / last updated: 2026-12-01T03:30Z / 2026-12-01T05:10Z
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

- ChartData4 owns the per-year loop inline (no reusable function). Decision: do not refactor it; call it in-process and add the opt-in `entry_years` filter so its own statistics block computes group stats. Details in `docs/TRADEWAVE_ECOSYSTEM.md` "Study" section.
- Live dev example (2026-12-01, CL, market 7, 20 years): November down in 13 of 20 years; December rose 6 of 13 (46.15%, avg -1.78%, median -0.85%); other years 5 of 7 (71.43%); all years 11 of 20 (55.00%, avg -0.12%, median +2.16%), which equals the plain ChartData4 December stats. An independent recount of the per-year rows matched the engine group stats exactly.

## Acceptance and Regression Checks

- `tests/test_study.py` (new, 12 cases) and `tests/test_chartdata_evidence.py` (+3 entry_years cases): 44 passed together with `tests/test_buy_hold_across_time.py`.
- Wider unit subset (`-m unit -k "chart or tara_research or portfolio or report or study or evidence"`): 214 passed, 2 skipped.
- React: `StudyDialog.test.js` 8 tests; whole `src/components` 54 suites / 516 tests passed (run by the implementing agent); ESLint clean on new files.
- Live dev browser smoke (Puppeteer through the dev capture shell, CL): Analysis > Ask a Question > "After a down month" starter renders the verdict, live 2026 line, table and bar canvas with no page errors, in dark and light at 1600x1000 and dark at 390x844. Script: kept outside the repo (scratchpad), procedure same as `tools/ui_capture/capture.js` auth layers plus closing the getting-started video.
- Not run: full regression suite, staging gates (not requested), real-user sign-in flow, Safari/iOS.

## Implementation and Handoff

- Commits on main: 700283db (claim), 78ff576a (endpoint + entry_years), 2eb7a03a (React dialog). Branch `claude/study-feature-20261201`, worktree clean.
- Files: `appserver/appserver/study.py` (new), `appserver/appserver/appserver.py` (entry_years + registration), `web-react/src/components/StudyDialog.js`, `studyService.js`, `styles/StudyDialog.css`, `StudyDialog.test.js` (new), `SeasonalBarChart.js`, `Common.js`, `dateRangeMenu.test.js`.
- No migrations, config or dependency changes. React rebuilt once via `ops/build_react_release.sh`.
- Rollback (dev): point `/home/flask/.tw2-app-current` back to `/home/flask/.tw2-releases/fa89a854c31627a74d2a7823ceddefc14b2df433`, `/home/flask/web-react/build` back to `releases/build-fa89a854c31627a74d2a7823ceddefc14b2df433`, restart `tradewave-appserver` and `tradewave-web`.
- Known follow-ups: on a 390px phone the comparison table's Median column is cut off at the right edge; "Open in Wave Viewer" reloads the app (same-tab deep link) rather than loading in place; the "just closed" card on the Wave Viewer was not built in this version.
- Next action: owner review on dev; then phase 2 (save/remind, MCP `run_study`, report/share) per the design doc.

## Environment Verification

Dev: verified 2026-12-01T05:05Z, revision 2eb7a03a0a0cacaa54786826431a86fca22f71ed (backend pointer and React build provenance both match origin/main), executor Claude Code session a8199a49, evidence: live `/Study` contract on :5000 plus browser smoke above. Staging: not checked. Production: not checked.

## History

- 2026-12-01T03:30Z, Claude Code a8199a49: claimed; worktree created from origin/main fa89a854.
- 2026-12-01T05:05Z, Claude Code a8199a49: activated 2eb7a03a on dev under the dev-activation lock, browser smoke passed, main advanced without force, lock released.
