# TW-BUG-0038: Explorer row click leaves the chart blank on weekends and holidays

- Status: fixed on branch, dev verification pending
- Confidence: reproduced
- Priority: P1. Every free Explorer user who clicks a row dated after today (Sunday's and Monday's rows on a Saturday, Monday's rows on a Sunday, the Jan 1 / Dec 25 holiday windows) sees an empty chart. It fails the mandatory level-1 Wave Viewer staging gate on those days.
- First observed / last updated: 2026-11-29
- Executor/session/claim time: Claude, 2026-11-29 (found during staging qualification tw2-20261129-01)
- Authorization: Afshin, 2026-11-29: fix it, test on dev, then redeploy to staging.

## User Impact and Reproduction

1. On Sun 2026-11-29, sign in as an Explorer (level 1, DJ30) user.
2. Click the top opportunity (GOOGL, dated Mon 2026-11-30).
3. Expected: the chart draws. Actual: "Loading statistics for GOOGL..." forever.

Current staging (ff59560) fails the same way; production very likely too (same code).

## Root Cause

OppList4 consolidates Sat + Sun + Mon on weekends and Mondays, and the Jan 1 / Dec 25 window through the next weekday, so the table shows rows dated after today. `getChartData4`'s free-tier date-lock forced `date = todayDate`, so the server answered for Sunday and echoed `entry_date = 2026-11-29`; `SeasonalBarChart` discards any response whose echoed date differs from the request. TW-BUG-0037 fixed only rows dated before today (client side) and deliberately left future-dated rows to the server lock.

## Why It Was Missed

- The TW-BUG-0037 fix covered past-dated rows only; nobody checked what the table shows on a weekend.
- No unit test used a weekend, a holiday or a row dated after today.
- Every earlier browser gate ran on a weekday, when the top row is dated today.

## Fix

`appserver/appserver/opportunity_table_target.py`: `opportunity_window_dates(table_date)` is now the single definition of the table window, used by OppList4; `locked_chart_start_date(requested, market_today)` keeps any date in today's window and forces anything else to today. Used by `getChartData4` and `dr_report_publish` (which also used the host UTC date instead of the New York date). Entitlements are unchanged: a free user still cannot pick a date outside what the table shows today.

## Acceptance and Regression Checks

`tests/test_opportunity_table_target.py`: windows pinned to Sat, Sun, Mon, a weekday, Fri and Thu Dec 25, Mon Jan 1; the lock keeps Monday's row on Sat and Sun and forces outside dates to today; a source check that OppList4, the chart lock and the report lock share the helper. Live: the Explorer-today browser gate on dev on a Sunday.

## History

- 2026-11-29, Claude: reproduced on dev and current staging during staging qualification; fix on branch claude/weekend-chart-lock-20261129.
