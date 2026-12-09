# TW-BUG-0041: App-Server Price Files Drift From the Central Price Server (Lost Years, Unapplied Splits)

- Status: fixed on dev (weekly full sync built); staging and production not deployed
- Confidence: reproduced (read-only file comparison on production and the central price server)
- Priority: P1 - charts, stats and trade prices use wrong history for thousands of symbols; the opportunity table (built centrally) disagrees with the chart
- First observed / last updated: 2026-12-03 (customer report) / 2026-12-09
- Executor/session/claim time: Claude Code, 2026-12-09
- Authorization: owner asked to find the cause and fix it ("go", 2026-12-09); production write is a separate request

## User Impact and Reproduction

Customer report (2026-12-03, Wilshire 5000): PE+2, 9 years analyzed, 8 of 9. The table lists IPAR
(8 of 9 PE+2 years). Clicking it loads only 6 PE+2 years (2002-2022), "All Available Years, 24 years".

## Evidence and Investigation

Read-only checks on 2026-12-09:
- Central price server (prodkeyprovider, intranet 10.0.0.30): `/home/flask/data/csv/US/IPAR.csv` starts 1989-01-03.
- Production app server (tw2-prod-app): the same file starts 2002-01-02. Production `StockMetaData` therefore
  gives 24 years, and the viewer limits PE+2 to 6 (`SeasonalBarChart.js` PE year count from StockMetaData).
- `data_updater/update_client2.py` only appends rows newer than the local last date
  (`update_server.py` returns `date > last_date`). Nothing in TW2 ever takes the full re-adjusted file.
  The central server still zips the full set nightly (`/home/afshin/csv.zip`, root cron 05:00) but no TW2
  box uses it. TW1 app servers took full files regularly; that step was lost in the TW2 move.
- Production vs central, all exchanges: 829 production files start later than dev/central (IPAR, PW from 2019
  instead of 1973, ...). 2,119 files have a 2025-06-02 close off by more than 5% (unapplied splits/reverse
  splits, e.g. CMCT prod 8.23 vs central 823 after a 1:100 reverse split); about 6,500 more drift 0.2-5%
  (dividend re-adjustment). Dev drifts too.
- The likely origin of the lost years is a past full re-download through `get_symbol_csv.trim_df`, which drops
  every year before the newest year with fewer than 223 rows. Append-only updates never restore them.

## Acceptance and Regression Checks

- `tests/test_full_price_sync.py` (validation, change detection, cache keys, write path, dry run) and
  `tests/test_update_client2_symbols.py`: 32 passed.
- Dev, real central server: `--only US:IPAR,US:CMCT,US:PW,US:AAPL,US:WMT,LSE:FERG` replaced 5, 1 unchanged,
  spbd cache keys cleared. 200-symbol dry run: 86 s, 176 would change, safety rules kept 8 local files.
- Not run: a full-population run (about 3 hours from dev over the public link).

## Implementation and Handoff

- `data_updater/full_price_sync.py`: weekly full copy per resource symbol from `TW2_UPDATE_SERVER`
  (`last_date=1800-01-01`), atomic replace, refuses invalid / behind / much-shorter copies, never touches
  custom spliced symbols (LBR), clears `spbd_<rid>_<symbol>_*` (11.5-day cache), status marker
  `/var/lib/tradewave/eod/full_price_sync_status.json`. Options `--dry-run`, `--only EX:SYM,...`.
- `ops/install_eod_cron.sh`: adds `15 8 * * 6` (Saturday 08:15 UTC) under the same
  `/var/lib/tradewave/eod/update.lock` (`flock -w 7200`), log `/var/log/tradewave/full_price_sync.log`.
- Staging holds a data SUBSET on a 30 GB disk: its cron runs `--existing-only` (refresh only files already there,
  never add). Every box has a free-disk floor (`TW2_FULL_SYNC_MIN_FREE_GB`, default 2): writes stop and the run
  exits non-zero before the disk fills. The 2027 frozen snapshot (`data/2027/csv`) is never touched.
- Production must use the intranet address of the price server; production `TW2_UPDATE_SERVER` is already private.
- Rollback: rerun the previous release's `install_eod_cron.sh` (removes the weekly line). The data change is a
  move toward the central truth; the central server keeps the full set.

## Environment Verification

Dev: weekly cron installed and scoped real run verified 2026-12-09. Staging: not checked. Production: not deployed.

## History

- 2026-12-03 customer email (IPAR PE+2 9 years shows 6).
- 2026-12-09 Claude Code: root cause found read-only on production and the price server; weekly full sync built on dev.
