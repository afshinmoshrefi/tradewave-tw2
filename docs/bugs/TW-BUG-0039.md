# TW-BUG-0039: Shared Report Link Says "SPX Is Not Found" for a Reader on a Lower Plan

- Status: verified on dev
- Confidence: reproduced
- Priority: P1 - every shared Date Range Report link into a market above the reader's plan failed with a false "symbol not found" error
- First observed / last updated: 2026-12-03 19:40 UTC / 2026-12-03 20:30 UTC
- Executor/session/claim time: Claude Code, 2026-12-03
- Authorization: owner chose "open the shared pattern for all readers"; owner rule: the reader only needs an account, a free account is fine

## User Impact and Reproduction

1. Afshin (Strategist) published an SPX Date Range Report on dev (market 5 INDICES COMMON, 2026-12-16, 63 days, PE2-24) and sent it to another person.
2. The other person (no Indices market in plan) clicked "Load on Wave Viewer".
3. Expected: the SPX pattern. Actual: "Symbol not Found - SPX is not found". The owner saw the pattern.

## Evidence and Investigation

- Dev access log: reader requests went to `/StockMetaData/90004/SPX` (500), `/ChartData4/90004/...` (400); owner requests went to `/StockMetaData/5/SPX` (200).
- Cause: `App.js` gave locked dropdown markets a placeholder id `90000 + i`. A deep link into a locked market resolved its market id from that list, so every fetch used a non-existent market. The real cause (plan) was hidden behind a false "not found".
- Even with the real id, `getChartData4` returns 403 `market_not_in_plan` for the reader.

## Acceptance and Regression Checks

- Signed report link, Explorer and Navigator reader: exact view returns data (25 rows, date 2026-12-16, 24 years, no clamp). Changed date or symbol returns 403. Buy & Hold baseline (current year only) returns data. `share_smoke.py` 12/12 PASS on dev.
- Browser (Explorer, `tools/ui_capture/repro/shared_report_link.js`): signed link renders the chart, no "not found"; unsigned link shows "Unlock This Market".
- Tests: `tests/test_shared_pattern_link.py`, `viewerPatternLink.test.js` (14), related appserver tests 64 pass.
- Known gap: the optional compare overlay request in a locked market stays 403 (silent).

## Implementation and Handoff

- Branch `claude/shared-report-pattern-access-20261203`, commits `e922040f`, `22587716` (main).
- `shared_pattern_link.py` signs the 5 link fields (HMAC, key derived from `APPSERVER_JWT_SECRET`). `web/report_renderer.py` adds `&s=<sig>` to the link. `getChartData4` bypasses market, date-lock and years cap for the exact signed view or its current-year Buy & Hold baseline. Locked dropdown entries now carry the real market id. A 403 chart shows the plan upsell; the opportunity table names the plan.
- Existing reports keep their old unsigned link until re-rendered (Refresh, or report expiry re-render). The SPX report was re-rendered on dev.
- Rollback: point `.tw2-app-current` to `.tw2-releases/904f0759...` and `web-react/build` to `releases/build-904f0759...`, restart `tradewave-appserver` and `tradewave-web`.

## Environment Verification

Dev: verified 2026-12-03 20:25 UTC, release 22587716, Claude Code, live route smoke + rendered browser check. Staging: not checked. Production: not checked.

## History

- 2026-12-03, Claude Code: diagnosed from dev logs; owner chose to open the shared pattern for any account holder; fixed, security-reviewed (review fixes in 22587716), live on dev.
