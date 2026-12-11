# TW-TASK-0043: Named periods (Santa Claus Rally and general start/end anchor rules)

- Status: phases 1-3 live on dev (86dbd622); phase 4 (more periods, lead-in conditions, 100-Year security wording) committed locally on `feat/named-periods-more`, not pushed, not activated
- Confidence: requirement stated by owner
- Priority: P2 - new research capability; Santa Claus Rally is timely in December
- First observed / last updated: 2026-12-10 / 2026-12-11 UTC
- Executor/session/claim time: Claude Code, 2026-12-10
- Authorization: owner 2026-12-10 "yes line up at start, go ahead" - design first, show it, then build on dev

## Goal, Scope and Acceptance

Owner requirements (2026-12-10):

1. Named seasonal periods (first: Hirsch's Santa Claus Rally = last 5 trading days of December + first 2 trading days of January = 7 trading days) are measured with the TRUE window for each year, not one fixed calendar range.
2. A GENERAL rule, not Santa-only code. Example the rule must express: "starts Monday of the 2nd week of June, ends 3rd Friday of July".
3. Tara takes the name and loads the Wave Viewer immediately, like the 100-Year Pattern.
4. Trend chart: years line up at the start (trading day 1); each year runs to its own end; the average line stops where the shortest year ends. No stretching.
5. 100-Year Pattern in 2027: Tara explains it is a midterm-year pattern. Jan 1 - Jul 18 2027 the Sep 27 2026 cycle is still running; after Jul 18 2027 it explains the last cycle ended and the next starts Sep 27 2030, and still shows the past cycles.

Out of scope for v1: Study conditions on named periods ("if December was down..."), January Effect / Summer Rally (no single definition), FOMC / earnings (no calendar data).

## Rule format (one list, `appserver/appserver/named_periods.py`)

Each period: `id`, display `name`, `aliases` (what users type), `source` (e.g. Hirsch), `definition` (one plain sentence), default `market` + `symbol` (S&P 500, market 5, SPX), `start` anchor, `end` anchor.

Anchor = calendar point + adjustments:

| Field | Values |
|---|---|
| `type` | `fixed` (Nov 1), `nth_weekday` (2nd Monday of June), `last_weekday` (last Friday of Dec), `nth_trading_day` / `last_trading_day` (of a month or year), `holiday` (Thanksgiving = 4th Thursday of Nov) |
| `offset` | +/- N trading days from the point (Santa start = last trading day of Dec, -4) |
| `if_closed` | `next` or `prev` trading day when the point is not a trading day |
| `year` | `same` or `next` (Santa end falls in the next calendar year) |

Examples:
- Santa Claus Rally: start = last trading day of Dec, offset -4; end = 2nd trading day of Jan, year next.
- Owner example: start = 2nd Monday of Jun, if_closed next; end = 3rd Friday of Jul, if_closed prev.
- First Five Days: start = 1st trading day of Jan; end = 5th trading day of Jan.
- Thanksgiving (Hirsch): start = holiday Thanksgiving, offset -1; end = holiday Thanksgiving, offset +1.

Trading days come from the symbol's own price CSV dates (no holiday table exists in the code base). Future occurrences ("this year's dates" before they happen) need a projected US exchange calendar: weekends + the standard NYSE holiday rules. v1 projects US markets only; other markets show the rule text and the last completed window.

## Engine (appserver) - all math stays in the engine

New route `GET /NamedPeriod/<market>/<period_id>/<symbol>/<yrs>` (same token, `analytics_year`, and `pe` years syntax as ChartData4). For each year it resolves the true (entry, exit) trading days, then computes the same per-year results ChartData4 produces (return, MFE, MAE, prices, completed) by reusing ChartData4's per-year code refactored to accept an explicit window list. ChartData4 behaviour stays byte-identical.

Response:
- `rows`: ChartData4-shaped rows plus `entry_trade_date`, `exit_trade_date`, `trading_days`.
- `stats`: the same stats block; Sharpe uses each year's actual length.
- `trend`: per-year daily paths by trading-day number (day 1 = entry close), and the average path up to the shortest year's length.
- `period`: id, name, definition, source, this year's (or next) window, status `upcoming` / `active` / `completed`, next start date.
- `request` echo with `period_id` (Tara and the viewer verify the echo, as today).

## Viewer (React)

- New "named period" mode. Link: `/app/?np=santa_claus_rally&m=5&sym=SPX&years=...` (the existing 5-field `?o=` link stays unchanged; old clients ignore `np`).
- Header shows the name, the definition, this year's dates and status, and an "Exit" control back to normal mode.
- Bar chart: unchanged component, fed the named rows. Clicking a bar uses that row's own entry/exit dates for the price chart.
- Trend chart in named mode: x-axis "Day 1 .. Day N" (trading days), average line stops at the shortest year. Date drag/resize/zoom are off in this mode; market, symbol, years and PE filter stay usable.

## Tara

- Recognise period names and aliases ("santa claus rally", "santa rally", "first five days", ...) and send a validated `set_view` with a new `named_period` field (added to both server and client allowlists, the view key and the echo check).
- Reply: name, one-line definition with source, this year's exact dates, status (days until start / running now / done and next start), then the viewer loads.
- "Santa Claus Rally on gold" uses the named market/symbol.
- 100-Year Pattern 2027 wording (requirement 5) uses the existing `hundred_year_occurrence_status`.

## Delivery order

1. Engine: rule module + `/NamedPeriod` + tests (Santa per-year dates 2015-2025 checked against the SPX CSV; owner June/July example; unequal lengths; frozen 2027 cutoff).
2. Viewer named mode (bar chart, trading-day trend chart, link).
3. Tara: names -> view + timing; 100-Year 2027 wording.
4. More periods (Best/Worst Six Months, January Barometer, September, Halloween, First Five Days, Thanksgiving, Turn of the Month) after definitions are checked against the Stock Trader's Almanac.
5. Later: Study conditions on named periods.

## Evidence and Investigation

Code map 2026-12-10 at a7defae5 (verified spot checks by Claude):
- ChartData4 (`appserver.py` ~4083, loop ~4380): every year = same MM-DD + same calendar length; snaps to the next CSV date. Cache key, request echo, Sharpe (`daysout/365`), Buy & Hold detection and Study's echo check all assume one shape.
- Trend chart (`/consolidated_seasonal_chart2`, `appserver.py` ~5301): one 365-row average curve labelled by date; a year counts only if it has exactly 365 rows (`appserver.py:5541`); per-year paths are not returned. `SeasonalChart.js` uses a date category axis and finds the window box by date string.
- Tara view spec allowlists: `tara_gateway.py` `_VS_FIELDS`; client `taraActionContract.js` `normalizeTaraViewSpec`; echo checks `taraEffectiveResponseMatches` / `taraTrendResponseMatches`.
- Link parser `viewerPatternLink.js` accepts exactly 5 `o` fields.
- No market-holiday calendar exists; CSV dates are the trading calendar.
- Study (`study.py` `plan_windows`) uses one MM-DD per leg; not changed in v1.

## Acceptance and Regression Checks

Pending. Must include: ChartData4 and trend responses unchanged for existing requests; Tara existing view actions unchanged; 100-Year Pattern view unchanged except the 2027 wording.

## Implementation and Handoff

Branch `feat/named-periods`, worktree `/home/tradewave-worktrees/named-periods`.

Phase 1 (engine) built 2026-12-10 by Claude, local commit only (not pushed, not activated):
- `appserver/appserver/named_periods.py`: anchor rules, projected NYSE calendar, `resolve_window`, `occurrence_status`, ChartData4-identical `window_metrics` + `period_stats`, trend paths.
- `GET /NamedPeriod/<market>/<period_id>/<symbol>/<yrs>` in `appserver.py` (additive; getChartData4 unchanged). Registered in `_ANALYTICS_EMPTY_PAYLOADS` for analytics_year.
- Offset on a closed calendar point counts from the point itself (-1 = last session before, +1 = first session after); `if_closed` applies only with offset 0.
- Gates: token, market clamp, years cap as ChartData4 (legacy no-count PE is capped too); a date-locked market answers 403 `date_locked` unless the lock keeps the period's own entry date; frozen-release limit on the current-or-next entry.
- Known differences from ChartData4: `yrs` N = N most recent completed windows (ChartData4 = N prior years plus the current year); a frozen release does not count the open window at the cutoff and does not use the engine excursion window for Sharpe2.
- Per-period `entry_price` (owner 2026-12-10): `entry_close` (default, ChartData4) or `prior_close` (Hirsch: base = close of the trading day before entry, the entry day's range counts in MFE/MAE, trend paths start with day 0 at the prior close, Sharpe time factor from base_date to exit, a year without a prior CSV day is skipped). Santa Claus Rally = `prior_close`; SPX 2024 season = 5974.0698 -> 5942.4702 = -0.53%.
- Tests: `tests/test_named_periods.py`.

Phase 2 (React Wave Viewer) built 2026-12-10 by Claude, local commit only (not pushed, not activated):
- `web-react/src/components/namedPeriod.js` (pure): `?np=` link parse/write (`np`, optional `m`, `sym`, `years`; `?o=` wins when both are present and is unchanged), enter/exit plans, season labels (house en-dash range via `patternSummary.phoneDateRange`), bar-click price window from the row's own `base_date`/`entry_trade_date` .. `exit_trade_date`/`period_exit_date`, trading-day trend labels, response echo check (`period_id`, `market`, `symbol`; years may be capped by the server).
- App state: `namedPeriod = { id }` + `namedPeriodData = { period, trend, request }`. Market, symbol, years and PE filter stay the viewer's ordinary state, so the normal controls drive the named request. `enterNamedPeriod({ id, market, symbol, years })` is the one entry point (link, back/forward; Tara `set_view` in phase 3); `exitNamedPeriod()` restores the pattern open before (or stays on the current market/symbol), `exitNamedPeriod({ restore: false })` when another pattern is being loaded.
- Named mode ends on: opportunity-row click, a chart-loading Tara view action, Best Waves pick, back/forward onto a `?o=` entry, and any start-date/days change (portfolio/report loads). An analytics-year switch keeps it; the PE filter in named mode changes only the cycle.
- URL: while named, the write-back effect writes `?np=..&m=..&sym=..&years=..` (history state `twNamed`); leaving writes `?o=` again. `refreshReset` keeps `np` (drops only `analytics_year`). `/NamedPeriod` added to the analytics dataset routes so twFetch appends `analytics_year`.
- SeasonalBarChart: ChartData4, trend and max-trend fetches skip in named mode; one `/NamedPeriod` fetch feeds bars, stats, header and trend. 403 `market_not_in_plan` = plan upsell, 403 `date_locked` = the free-register upsell, 400 `date_not_available_in_release` = its message, 404 `unknown_period` = notice + exit. Start date, days, end date, date-range readout, Save, Reminder and the Analysis/date-preset menu are hidden in named mode.
- `NamedPeriodBanner.js` (between toolbar and bars, both themes, phones), `NamedPeriodTrendChart.js` (one average line, "Day 0..N" when `trend.base` is `prior_close`, else "Day 1..N"; `TrendChartSlot` swaps it for SeasonalChart in all three layouts). Bar tooltip and phone bar readout show each season's dates; StockLineChart uses the row window. Pattern Stats, phone title summary and share/publish titles use this season's entry..exit.
- Tests: `namedPeriod.test.js`, `NamedPeriodTrendChart.test.js`.
- Not covered yet: Tara screen context (`viewerDataState`) is not reported in named mode (phase 3); AI Scores slide still keys on the viewer's own days; benchmark (compare) and Buy & Hold stats are not fetched in named mode.

Phase 3 (Tara) built 2026-12-10 by Claude, local commit only (branch `feat/named-periods-tara`, worktree `/home/tradewave-worktrees/named-periods-tara`; not pushed, not activated):
- `appserver/appserver/tara_named_periods.py`: recognises a period by the names/aliases in `named_periods.PERIODS` (full name or alias only; "santa" alone or "christmas gift ideas" is not a period), resolves a named market/symbol in the rest of the message with `tara_research._find_securities` (default = the period's own market/symbol), calls `/NamedPeriod` on loopback with the user's token and `comparison_direction=long` (so Num Winners = seasons up, Avg Profit - All = the average move), verifies the echo (period_id, market, symbol), and answers in format A: lead = this season's dates + status (starts in N days / running now, ends X), facts = engine up/down, average, median, last completed season's row value (+ "so far" while active), how = definition (source). Years: the user's "N years" or 20; the view action carries the engine's echoed (plan-capped) count. 403 market_not_in_plan = plan upsell, 403 date_locked = paid-dates boundary, 400 release limit = the engine message.
- Dispatch: `chatbot.py` runs it right after the capability boundary, before the security-list and research commands.
- View action: `{named_period, market, symbol[, years]}`. Server `_VS_FIELDS` + `_validate_named_period_spec` (known period id only, no other fields); the model's `update_view` tool keeps its old field list (`_VS_MODEL_FIELDS`). `chatbot._clean_signed_spec` / `_clean_observed_view` accept `named_period`. Client `normalizeTaraViewSpec` mirrors it; `taraViewKey` has a named form `np|id|market|SYMBOL|years|pe` (every other key unchanged).
- App: `beginTaraNamedPeriodAction` calls `enterNamedPeriod` (the one entry point) with required_sources `['primary']`; SeasonalBarChart's `/NamedPeriod` effect now gates on the pending transaction, registers its abort, and reports every outcome as source 'primary' with the named view, so the echo-verified response alone confirms the action. Tara's screen context is therefore not view_ready in named mode (before, a stale ChartData4 key could still read as ready).
- 100-Year Pattern wording (`build_hundred_year_pattern_command`): active = "The 2026 cycle is running now. It started Sep 27, 2026 and ends Jul 18, 2027 ..."; between cycles = "only happens in midterm years. The last cycle ended Jul 18, 2027, and the next one starts Sep 27, 2030", heading "Next cycle"; the view spec is unchanged (past cycles load).
- Capability list + `chatbot_knowledge.txt` mention named periods.
- Tests: `tests/test_tara_named_periods.py`; jest additions in `taraActionContract.test.js`, `namedPeriod.test.js`.

Phase 4 (more periods + lead-in conditions + 100-Year security wording) built 2026-12-11 by Claude, local commit only (branch `feat/named-periods-more` from origin/main 99166554, worktree `/home/tradewave-worktrees/named-periods-more`; not pushed, not activated):
- Periods (all `prior_close`, source = Stock Trader's Almanac): `first_five_days` (Jan trading days 1-5, SPX), `january_barometer` (all of Jan, SPX), `best_six_months` (1st trading day of Nov -> last trading day of Apr next year, DJI), `worst_six_months` (1st of May -> last of Oct, DJI), `september` (all of Sep, SPX), `thanksgiving` (holiday -1 = Wednesday -> holiday +1 = Friday, base Tuesday, DJI). DJI = Dow Jones Industrial Average in market 5 (`INDX_COMMON_symbols.csv` row 2; CSV from 1951).
- Period fields: `match_name` (False for `september` and `thanksgiving`: the bare id/name is an ordinary word, so only aliases trigger Tara; "what happened in september 2024", "thanksgiving recipes", "halloween costume ideas", "may stocks go up" do not), `article` ('' for September: "September starts in ..." not "The September").
- Lead-in condition: `/NamedPeriod/...?lead_in=up|down`. Lead-in month = the month containing the base close (`named_periods.lead_in_month`: Santa/FFD/JB = December, Best Six = October, Worst Six = April, September = August, Thanksgiving = November). Lead-in = last CSV close before that month -> base close. Every row now carries `lead_in_return` (rounded 2), `lead_in_start`, `lead_in_end`; `period.lead_in_month` is added. With lead_in: filter AFTER the years selection (N of the last M), up = > 0, down = < 0, flat (exactly 0) and seasons without a prior-month close match neither; stats, trend average and trend years use the matched seasons only; an in-progress season stays only if its lead-in already matched; the upcoming placeholder stays. Response adds `condition` {lead_in, month, month_name, matched, of_total}; `request.lead_in` echoed only when given. Invalid value = 400 `invalid lead_in`. Cache key bumped `namedperiod_v2_` -> `namedperiod_v3_` (rows gained fields) plus `_leadin_<x>`.
- Tara: `parse_lead_in` ("if/when/after/following <month> was/is/... down|up|negative|positive|lower|higher", "after/following/with a down|up ... <month>", month names + 3-letter abbreviations). Right month -> engine call with lead_in, echo + condition block verified, view spec carries `lead_in`. Wrong month -> "For the Santa Claus Rally, the lead-in month is December." then the unconditioned answer. Zero matches -> plain boundary, no view change. Condition words are removed before the security finder runs.
- set_view `lead_in`: server `_VS_FIELDS` / `_validate_named_period_spec` (named views only; a lead_in on any other spec rejects the spec), `_VS_MODEL_FIELDS` excludes it; `chatbot._clean_observed_view` / `_clean_signed_spec`; client `normalizeTaraViewSpec`; `taraViewKey` named form appends `|up`/`|down` only when set (unconditioned key unchanged).
- Viewer: `?np=..&lead_in=down`; `namedPeriod` state = `{ id[, leadIn] }`; `/NamedPeriod` fetch adds `&lead_in=`; echo check compares `lead_in`; `namedPeriodData.condition`; banner line "Only seasons when December was down: N of M" (`namedConditionText`). No "show all seasons" control yet (Exit or a new link/Tara question clears it).
- 100-Year Pattern on a security (`build_hundred_year_security_command`): uses `hundred_year_occurrence_status`. Active: "The 2026 cycle is running now. It started Sep 27, 2026 and ends Jul 18, 2027." before the loading sentence. Completed (between cycles): "The 100-Year Pattern only happens in midterm years. The last cycle ended Jul 18, 2027, and the next one starts Sep 27, 2030. I am loading the past cycles of NVDA ...". Upcoming text unchanged. The view spec is unchanged at every date. Also: "median: X;" removed (format A rule), and rows the engine marks `completed: False` no longer count as the "worst completed observation".
- Knowledge: `chatbot_knowledge.txt` named-periods section lists the new periods and the lead-in condition.
- Tests: `tests/test_named_periods.py` (real-CSV windows 2023-2025, projected next seasons, lead-in month, hand-computed lead-in filter fixture), `tests/test_tara_named_periods.py` (aliases, non-hijack, lead-in phrases, conditioned reply, wrong month, echo, zero matches, cleaners, NVDA 100-Year at 2026-12-10 / 2027-03-01 / 2027-09-01); jest `namedPeriod.test.js`, `taraActionContract.test.js`.

## Environment Verification

Dev: pending. Staging: not checked. Production: not checked.

## History

- 2026-12-10, Claude: owner chose general start/end anchor rules, real per-year trading-day windows, and line-up-at-start trend chart. Design written; awaiting owner review before code.
- 2026-12-10, Claude: phases 1-2 activated on dev at 08eb52ca (backend .tw2-app-current -> .tw2-releases/08eb52ca, previous bffd8030; frontend build -> releases/build-08eb52ca..., previous build-a7defae5..., bundle main.f09f8a82.js, rebuilt from the clean commit and stamped). origin/main fast-forwarded a7defae5 -> 08eb52ca. Live API smoke: Strategist /NamedPeriod/5/santa_claus_rally/SPX/12 200, 2024 -0.53 base 2024-12-23, 7 up / 5 down, avg -0.04%, unknown period 404, Explorer 403 market_not_in_plan. Browser (fixture, Strategist, dark + light 1440): banner "Next: Dec 24 - Jan 5 (starts in 14 days)" with Hirsch source, bars 2016-2025 drawn, 2024 bar click loads the 2024-12-23 to 2025-01-03 price chart with the window shaded, named trend chart Day 0..Day 7 ending +0.48% (= mean of the 10 bars), Exit returns to the ?o= viewer, no page errors. Evidence /root/tradewave-handoffs/tw2-20261210-04/np-fixture/.
- 2026-12-10, Claude: phase 3 reply edited to format A rules (no "median", past tense: "The average move was X"); full Python suite 4485 passed / 8 skipped. Activated on dev at 86dbd622 (backend .tw2-app-current -> .tw2-releases/86dbd622, previous 08eb52ca; frontend releases/build-86dbd622..., bundle main.a0e01329.js rebuilt from the clean commit, stamped). Browser (fixture, Strategist): Tara "santa claus rally" -> banner + URL ?np=santa_claus_rally&m=5&sym=SPX&years=20; "how did the santa claus rally do on the nasdaq 100" -> NDX 20 seasons, bars 2006-2025, trend Day 0..7, reply "NDX rose in 11 of the last 20 seasons and fell in 9. The average move was +0.41%. Last season (Dec 24, 2025 - Jan 5, 2026): -0.73%." Evidence np-fixture/tara-*.png.
- 2026-12-11, Claude: phase 4 built on `feat/named-periods-more` (local commit, not pushed, not activated): six Almanac periods, lead-in conditions (engine, Tara, viewer), 100-Year-on-a-security timing wording. Out of scope: Turn of the Month, Triple Witching, pre-holiday days (they repeat many times a year; rows are one per year).
