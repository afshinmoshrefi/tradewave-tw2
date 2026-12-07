# TW-TASK-0042: Analytics year selector (2026 live vs 2027 frozen datasets)

- Status: verified on dev
- Confidence: reproduced (browser + API on dev TW2 192.168.1.176)
- Priority: P1 - users must research 2027 tables before the year turns; 2027 is the next calendar year's product
- First observed / last updated: 2026-12-07 UTC
- Executor/session/claim time: Claude Code (Opus 5.5), 2026-12-07
- Authorization: owner request 2026-12-07: build and test on dev TW2; production out of scope

## Goal, Scope and Acceptance

An "Analytics year" control beside the viewer's market/date controls switches every dataset-backed view (table, active rows, by-symbol, PE mode, lookbacks, symbol membership, charts, historical prices, Sharpe rate, reports, share links) between installed releases. Fresh visit = current America/New_York year. Explicit choice lives in `?analytics_year=YYYY`. Releases are registered in `config.ANALYTICS_DATASETS` (2026 = live tree `/home/flask/data`, PE2, 4.00; 2027 = `/home/flask/data/2027`, manifest-driven, PE3, 4.32, prices frozen 2026-12-03). Contract and invariants: `docs/TRADEWAVE_ECOSYSTEM.md` section 6.A and invariant 24.

## Evidence and Investigation

- KO Dow 30 2027-07-15 22d 5y: table 0.79 / chart 0.79 (frozen prices, 4.32). Sharpe2 table 1.51 vs chart 1.53: the engine's excursion-high window differs; the engine source is not on the box (owner PC). Tracked as strict xfail `test_real_ko_2027_sharpe2_matches_table`.
- KO 2027-07-15 300d 5y: table 1.44 / 1.49. The engine counted the 2026 window still open at the 2026-12-03 cutoff at the cutoff close (avg 11.16, median 12.06 reproduce exactly). The chart now does the same for frozen releases only and marks the row `truncated_at_cutoff`. Live 2026 unchanged (table 1.48 = chart 1.48).
- No frozen 2026 price snapshot exists. The 2026 release reads the live, daily re-adjusted price files, so exact replay of the 2026 tables is not possible; a 2026 chart for a window that has since completed includes that year (e.g. KO 2026-07-15 22d: table 0.53, chart 0.71 with 2026 added) - pre-existing behaviour.
- The 2027 N_N tables end 2027-12-02, but the N_(N-1) and `_PE3` December folders hold 2027-12-04..12-31 rows built without the 2026 sample, and the viewer showed them (e.g. 2027-12-07 on 10/9). Owner rule 2026-12-07: a frozen release offers no entry date after price_cutoff + 1 year (2027-12-03; analytics engine review 2026-12-07: the cutoff day has a real close), in consecutive and PE mode alike; the live release is unchanged.

## Acceptance and Regression Checks

- Python full suite: 4270 passed, 1 xfailed, 1 failed (pre-existing, unrelated: `test_affiliate_portal_v2.py::TestJoinPage::test_sale_end_has_a_time_and_a_zone`, also fails on the previous release). New `tests/test_analytics_year.py` incl. real-data checks.
- React: 75 suites, 817 tests pass.
- API on dev: OppList4 KO rows equal the gz files for both years (consecutive and `_PE2`/`_PE3`); OppBySymbol, YearsMetaData2, GetListSymbols per release; unknown year -> 400 `analytics_year_unavailable` with `available_years`; omitted year -> 2026, body shape unchanged; level-1 token gets 403 on S&P 500 in both years and the date-lock pins its own year's today; Feb 29 -> 400 `invalid_table_date`; Dec 31 2027 -> valid empty. Table timings cold/warm: 76-189 ms / 64-148 ms.
- Browser (headless Chromium, real dev viewer, normal /appserver requests): fresh visit 2026; Dow 30 July 15 5y; 2026 -> 2027 -> 2026 -> 2027 with table and KO chart per year; refresh, back, forward, copied link, a second tab on the other year, rapid switching (every OppList4 response matched its request year); controlled browser clock: 23:59 ET Dec 31 2026 -> 2026 on Dec 31, 00:01 ET Jan 1 2027 -> 2027, explicit 2026 link -> 2026.
- Not run: phone layouts in a browser, Tara/Study answers per year (they use the default year by design), staging.

## Frozen-year valid dates (follow-up, 2026-12-07)

- Branch `claude/frozen-year-valid-dates-20261207` (from origin/main 5fde9b29). Not activated on dev (owner reviews and activates).
- Server: `AnalyticsDataset.last_entry_date()` + `/AnalyticsYears` `releases[].last_entry_date`; OppList4/ChartData4/consolidated_seasonal_chart2/dr_report_publish -> 400 `date_not_available_in_release` with `last_valid_date`; OppBySymbol and OppList4 rows filtered; YearsMetaData2 empty. Contract: ecosystem section 6.A, invariant 24.
- Viewer: clamped start/trend setters, open/switch landing on 2027-12-03 with a one-line note, filtered day/month lists, + button and start-date arrow stop at the limit.
- Tests: `tests/test_analytics_year.py` limit tests (tmp trees + real 2027 dj30 data); React `analyticsYear.test.js`, `startDateNudge.test.js`.

## Implementation and Handoff

- Branch `claude/analytics-year-selector-20261207`; main = `71a85f2dc49c76efc09ab04df0492c71afb5bbd2` (commits 8f7422b1, 1572ac0e, 46dc04e8, 71a85f2d on top of 64a8eff6). Live on dev: backend `/home/flask/.tw2-releases/71a85f2d...`, frontend `web-react/releases/build-71a85f2d...` (main.eb95ec67.js).
- Rollback (dev): point `/home/flask/.tw2-app-current` -> `/home/flask/.tw2-releases/64a8eff6ee3d99514898c38e6f5494606aec2262` and `/home/flask/web-react/build` -> `releases/build-3da0bf96e024749e78ca1fd2f48023608a3824e7`, restart tradewave-appserver/apiserver/web, then revert the four commits on main. Old cache keys age out; saved report records may keep an optional `analytics_year` that older code ignores.
- Open decision (owner): on 2027-01-01 callers that omit the year (gateway/MCP, daily pick, scorecard, homepage, AutoTrade) resolve to the frozen 2027 release, which has no prices after 2026-12-03. Decide before Jan 1 whether they stay on the live tree.
- Raw-fetch React calls in PopulatePortfolio, PortfolioTradeReport, AutoTrade, AddGC and Tara/Study stay on the default year.
