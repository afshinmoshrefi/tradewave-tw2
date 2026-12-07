# TW-BUG-0040: Production daily pick and scorecard frozen since 2026-09-16

- Status: open
- Confidence: reproduced (read-only, production logs and public ledger)
- Priority: P1 - the public scorecard shows no new forward-tested picks for almost three months
- First observed / last updated: 2026-12-07 UTC
- Executor/session/claim time: unassigned (diagnosed by Claude Code, 2026-12-07)
- Authorization: diagnosis only

## Goal, Scope and Acceptance

Production must add one daily pick per completed session again, with the publication gate kept. The scorecard page itself still rebuilds every 10 minutes; only the pick list is frozen.

## Evidence and Investigation

- `https://tradewave.ai/data/daily-pick-ledger.json`: 122 picks, newest `featured_date` 2026-09-16 (checked 2026-12-07).
- Commit `ffb5137c` (2026-09-10) added the gate in `site/lib/daily_pattern_picks.py` (around line 50): it calls `{ml_scorer_url}/health` and refuses unless `data_as_of` equals the last completed US session and `context_data_complete` is true.
- The production scorer (10.0.0.30:7675) is an older build whose `/health` has no `data_as_of`; every run logs "Daily pick deferred: scorer data through None does not cover completed session ...". `site/generate_home_page.py` then reuses the old pick and exits 0, so cron raises nothing.
- Production logs before 2026-11-02 are rotated away; Sept 17 onward is inferred from file dates plus the unchanged error.
- Dev works: its scorer (192.168.1.215) reports `data_as_of`. Dev gap 2026-12-05: all three Saturday CSV syncs from .176 failed ("No route to host"), and the sync cron runs Tue-Sat only, so dev deferred picks until a manual sync on 2026-12-07 (data_as_of 2026-12-04; pick CIEN for 2026-12-07). The sync also reports "NOT READY: ETF 271/432" and a 502 on its report publish (not investigated).
- Staging not checked (tw2-stage.trxstat.com returned HTTP 530).

## Acceptance and Regression Checks

A new production ledger entry for the next completed session; `/health` on the production scorer reports `data_as_of` and `context_data_complete`; the gate unchanged.

## Implementation and Handoff

Proposed: upgrade the production scorer to the release that reports data provenance (via staging), keep the gate, make the "no new pick" path alert or exit non-zero, and do not backfill Sept 17 onward (not forward-tested). Production commands are run by the owner.
