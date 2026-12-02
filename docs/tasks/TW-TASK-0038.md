# TW-TASK-0038: Study (conditional seasonal question) - Version 1

- Status: verified on dev (Version 1.1: typed questions, two symbols, auto market)
- Confidence: n/a (feature)
- Priority: P2, owner-requested new product feature
- First observed / last updated: 2026-12-01T03:30Z / 2026-12-01T07:40Z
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
- Version 1.1 (owner feedback "this whole design is hard to understand"): the WHEN/THEN form with Auto/Change is gone. The dialog is a question box plus 3 ready questions. Commits 1f3ae9a2 (POST `/StudyQuestion` + two symbols + market resolution), 3403a4d3 (unnamed THEN follows WHEN; bare ambiguous tickers ask), 405d9217 (phone layout: question box and Median column fixed), 59d0c0f1 (same company listed twice does not ask). New files `appserver/appserver/study_question.py`, `tests/test_study_question.py`.
- Owner decisions (2026-12-01): ask by typing or by tapping a ready question; THEN may use a different symbol (crude down in November -> XOM in December); securities by ticker or name; the market resolves itself like a person would (open chart wins for its own ticker, words pick the kind, the five US stock markets are one), and only a ticker that is truly two securities (CL, SPX) asks which one; the user can override the market from the answer.
- Rollback (dev) for 1.1: point `/home/flask/.tw2-app-current` to `/home/flask/.tw2-releases/2eb7a03a0a0cacaa54786826431a86fca22f71ed`, `/home/flask/web-react/build` to `releases/build-2eb7a03a0a0cacaa54786826431a86fca22f71ed`, restart `tradewave-appserver` and `tradewave-web`.
- The Median-column phone follow-up is fixed in 405d9217. Still open: "Open in Wave Viewer" reloads the app; no "just closed" card.
- Next action: owner review on dev; then phase 2 (save/remind, MCP `run_study`, report/share) per the design doc.

## Environment Verification

Dev (1.1): verified 2026-12-01T07:35Z, revision 59d0c0f1149241b0cf3164bef16b7d5fb5e90af9, TREE_MATCH with origin/main, React build provenance 59d0c0f1. Evidence: live `/StudyQuestion` (crude -> Exxon on an XOM chart resolves CL future + XOM; bare CL on AAPL asks Crude Oil vs Colgate; SPX asks S&P 500 vs Spirax; AAPL on a CL chart does not ask), live `/Study` CL -> XOM (13 matched; XOM December rose 7 of 13, avg -1.12%, others 5 of 7), Puppeteer typed-question smoke dark/light 1600x1000 and dark 390x844 with no page errors. Tests: 35 study backend + 11 dialog/menu React + full React 516 + backend unit 1811 passed (1 pre-existing unrelated failure `test_affiliate_portal_v2.py::test_sale_end_has_a_time_and_a_zone`, also failing on 2eb7a03a).

Dev (1.0): verified 2026-12-01T05:05Z, revision 2eb7a03a0a0cacaa54786826431a86fca22f71ed (backend pointer and React build provenance both match origin/main), executor Claude Code session a8199a49, evidence: live `/Study` contract on :5000 plus browser smoke above. Staging: not checked. Production: not checked.

## History

- 2026-12-01T03:30Z, Claude Code a8199a49: claimed; worktree created from origin/main fa89a854.
- 2026-12-01T05:05Z, Claude Code a8199a49: activated 2eb7a03a on dev under the dev-activation lock, browser smoke passed, main advanced without force, lock released.
- 2026-12-01T07:35Z, Claude Code a8199a49: Version 1.1 activated on dev at 59d0c0f1 under the lock (three activations in one lock window: 1f3ae9a2, 3403a4d3 + 405d9217 fixes from the live smoke, 59d0c0f1), main advanced without force, TREE_MATCH, lock released.
- 2026-12-01, Claude Code a8199a49: owner said ready questions did not name the symbol or the months. Ready questions are now full sentences ("When CL was down in November, what did CL do in December?"), every answer line names the symbol ("CL November"), and the box example names the symbol. Rule: never show a window without its symbol. Activated e3ab8f9a then 2a06c33e on dev, browser smoke passed, TREE_MATCH, lock released.
- 2026-12-01, Claude Code a8199a49: owner asked for an interpretation and for the chart colors to be explained. Added a rule-based "What this means" line (compares the server's matching vs other % Up; a 10-point gap = weaker/stronger than usual; a group under 8 years = weak signal; no AI, no new math) and a legend above the chart naming the condition. Activated b3f183c9 on dev, browser smoke desktop + phone passed, TREE_MATCH, lock released.
- 2026-12-01, Claude Code a8199a49: owner chose chart layout B with colors. Each year = thin WHEN bar (orange when the condition held, grey when not) + THEN bar (green/red); matching years and other years are two charts side by side (stacked under 700px) with one shared y range (steps of 10, or 5 for a small range, so 0% is labelled). Viewer button now names what it opens (Open CL December in Wave Viewer); it still reloads the app. Activated b1e53dc2 then 9f84bfd3 on dev, smoke dark/light/phone passed, TREE_MATCH, lock released.
- 2026-12-01, Claude Code a8199a49: owner wants follow-ups without retyping. Server follow-ups already worked (9 live probes: election years, and January, what if up, 30 years, what about XOM, gold, Q3, last 10 years, February instead). UI fix: after an answer the question box moves to a footer that never scrolls away (Ask a follow-up, say only what changes) with quick follow-up buttons that run without the AI (flip up/down, one month/quarter later, election years only/all years again, look back 30/20 years). Activated 653ad43d on dev, typed follow-up browser smoke desktop + phone passed, TREE_MATCH, lock released.
- 2026-12-01, Claude Code a8199a49: owner asked why 35 years was refused. The question reader had wrongly limited lookback to the Wave Viewer's preset menu (10/15/20/25/30/all); the Wave Viewer and the Study engine take any whole number. Reader now accepts 2-100, and the answer says the years really used when history is shorter (for example 42 years, all the history there is). Also: the question is now a large sticky header (Your question / Your new question, Looking back N years) that flashes when a follow-up changes it. Activated 5f4cac51 on dev (includes 99521a79), browser smoke with a typed 37-year follow-up desktop + phone passed, TREE_MATCH, lock released.
- 2026-12-01, Claude Code a8199a49: owner: after an SPX question, "how about Exxon in December" must change only December. Two bugs: the model sometimes changed both sides, and the follow-up lost the picked SPX market (asked which SPX again). Fix: prompt side rule (security + window B time = window B only; + window A time or was down/up = window A only; no time = both; always fill both sides in a follow-up) and the route passes remembered_markets(previous) to resolve_symbols. Added a Start over button in the question header. Activated 556edd93 on dev; 9 live follow-up probes all correct; browser smoke incl. Start over passed; TREE_MATCH; lock released.
- 2026-12-01, Claude Code a8199a49: owner: an election-cycle study must use all the history there is, say how many years and since when, and let the user shorten it by count ("only 6 midterm years") or first year ("since 2000"). /Study takes an optional `since` and returns first_year/last_year; a cycle count now means finished cycle years (the engine's pe-N counts the unfinished current year, so the route asks for N+1 and keeps the last N finished pairs). The reader adds `since`; a new cycle defaults to all history (100), back to all years defaults to 20, and a cycle follow-up ignores a count the model copied from the previous study. Header reads e.g. "Looking back 15 midterm years since 1966 (all the history there is)". Activated a55757bf (includes 12fb32d1) on dev; live probes and browser smoke (election chip, "only the last 6", "since 2000") passed; TREE_MATCH; lock released.
- 2026-12-02, Claude Code a8199a49: owner wants to test several ideas without starting over, plus print/PDF and CSV (step A; Tara handoff next, saving after). Every answered study joins a session list (browser sessionStorage `tw_study_session_v1`, max 20, same study moves to the end, survives closing the dialog, Clear list). With 2+ studies a compare table (matched, % up when matched vs other years, average when matched; engine values) shows under the answer and on the first screen; a row shows that study again from its kept answer with no new request. "Print or PDF" prints only a print view of every study (verdict, meaning, year table with bars drawn from server returns); "Save as PDF" in the print window gives the PDF. "Download CSV" gives one row per year of each study (percentages only; formula-like text cells are made plain text). Activated 7b638bb6 (includes 0334d297) on dev; browser smoke desktop + phone: 3 studies listed, re-show made 0 /Study requests, CSV 52 lines, print view 3 studies, PDF 3 pages starting on page 1; TREE_MATCH; lock released.
