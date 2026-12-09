# full_price_sync.py - weekly FULL price-file refresh from the central price server.
#
# Why this exists (TW-BUG, owner report 2026-12-09, Ernst / IPAR):
#   update_client2.py only appends NEW rows to each local CSV. The central price
#   server re-downloads and re-adjusts each symbol's whole history (splits,
#   dividends), so an append-only copy drifts: old rows keep pre-split prices
#   (fake crashes on charts), and a file that once lost its old years never gets
#   them back (the opp table, built centrally, promises years the chart cannot
#   show). TW1 app servers took the full set regularly; TW2 never wired that
#   step. Measured on production 2026-12-09: 829 files shorter than central,
#   2,119 files with a 2025-06-02 close off by more than 5%.
#
# What it does:
#   For every resource symbol (same scope as update_client2.py), ask the update
#   server for the WHOLE file (last_date=1800-01-01, the same call a brand-new
#   file uses) and atomically replace the local CSV when the server copy is
#   valid. Clears the long-lived per-date price cache (spbd_*) for every symbol
#   that changed. Other price caches expire within a minute (config *_expire_time).
#
# Safety rules (a server copy is NOT written when):
#   - the payload is not a non-empty list of 7-field rows with strictly
#     increasing ISO dates and finite closes
#   - its last date is older than the local last date (server behind)
#   - it has fewer than MIN_ROW_RATIO of the local rows (looks truncated)
#   Custom spliced symbols (CUSTOM_SYMBOLS) are never replaced.
#
# Run it under the SAME lock as update_client2.py so the two never overlap:
#   flock -w 7200 /var/lib/tradewave/eod/update.lock python full_price_sync.py
# Options: --dry-run (report only), --only US:IPAR,US:AAPL (limit scope),
#   --existing-only (refresh files already on this box, never add new ones; staging
#   holds a data SUBSET on a small disk). A free-disk floor (TW2_FULL_SYNC_MIN_FREE_GB,
#   default 2) stops all writes before the disk fills; the run then exits non-zero.

import argparse
import datetime
import json
import math
import os
import re
import sys

import pandas as pd

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
import config  # noqa: E402
from data_updater.update_client2 import (  # noqa: E402
    canonical_resource_symbol,
    csv_columns,
    request_symbol_update,
    symbol_csv_path,
    write_symbol_csv,
)

FULL_HISTORY_FROM = '1800-01-01'
MIN_ROW_RATIO = 0.5
CUSTOM_SYMBOLS = frozenset({'LBR'})  # maintained by separate splice logic (see get_symbol_csv.py)
MAX_FAILED_RATIO = 0.05
MIN_FREE_BYTES = int(float(os.environ.get('TW2_FULL_SYNC_MIN_FREE_GB', '2')) * 1024 ** 3)
STATUS_FILE = os.environ.get(
    'TW2_FULL_PRICE_SYNC_STATUS_FILE',
    '/var/lib/tradewave/eod/full_price_sync_status.json',
)
_ISO_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def validate_full_rows(rows, local_frame):
    """Return (frame, None) when the server copy may replace the local file,
    else (None, reason). local_frame is the current local CSV (csv_columns) or None."""
    if not isinstance(rows, list) or not rows:
        return None, 'empty_payload'
    previous = ''
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != len(csv_columns):
            return None, 'bad_row_shape'
        day = row[0]
        if not isinstance(day, str) or not _ISO_DATE.match(day):
            return None, 'bad_date'
        if day <= previous:
            return None, 'dates_not_increasing'
        previous = day
        try:
            close = float(row[4])
        except (TypeError, ValueError):
            return None, 'bad_close'
        if not math.isfinite(close):
            return None, 'bad_close'
    frame = pd.DataFrame(rows, columns=csv_columns)
    if local_frame is not None and len(local_frame):
        local_last = str(local_frame['date'].iloc[-1])
        if previous < local_last:
            return None, 'server_behind'
        if len(frame) < MIN_ROW_RATIO * len(local_frame):
            return None, 'server_much_shorter'
    return frame, None


def frames_equal(local_frame, server_frame):
    """True when the server copy carries the same rows as the local file."""
    if local_frame is None or len(local_frame) != len(server_frame):
        return False
    a = local_frame.reset_index(drop=True)
    b = server_frame.reset_index(drop=True)
    if not (a['date'].astype(str).values == b['date'].astype(str).values).all():
        return False
    for column in csv_columns[1:]:
        left = pd.to_numeric(a[column], errors='coerce').to_numpy(dtype=float)
        right = pd.to_numeric(b[column], errors='coerce').to_numpy(dtype=float)
        same = (abs(left - right) <= 1e-9 * (1 + abs(right))) | (pd.isna(left) & pd.isna(right))
        if not same.all():
            return False
    return True


def has_room(folder, needed_bytes, min_free_bytes=None):
    """True when writing needed_bytes still leaves the free-disk floor."""
    floor = MIN_FREE_BYTES if min_free_bytes is None else min_free_bytes
    stats = os.statvfs(folder)
    return stats.f_bavail * stats.f_frsize - needed_bytes >= floor


def spbd_patterns(resource_ids, symbol):
    """Redis patterns for the long-lived per-date price cache of one symbol."""
    return [f'spbd_{rid}_{symbol}_*' for rid in resource_ids]


def clear_price_cache(redis_client, resource_ids, symbol):
    removed = 0
    for pattern in spbd_patterns(resource_ids, symbol):
        keys = list(redis_client.scan_iter(match=pattern, count=500))
        if keys:
            removed += redis_client.delete(*keys)
    return removed


def _redis_client():
    try:
        import redis
        client = redis.Redis(host='localhost', port=6379, db=0)
        client.ping()
        return client
    except Exception as exc:  # cache clearing is best effort; the data write is not
        print(f'WARNING: redis unavailable, spbd cache not cleared ({type(exc).__name__})')
        return None


def resource_symbols_by_exchange(only=None):
    exchange_resources = {}
    for resource_id, exchange in config.exchange_mapping.items():
        exchange_resources.setdefault(exchange, []).append(str(resource_id))
    plan = {}
    for exchange in sorted(exchange_resources):
        symbols = []
        for resource_id in exchange_resources[exchange]:
            try:
                frame = pd.read_csv(config.available_resources_path[resource_id])
            except Exception as exc:
                print(f'  Error reading resource file for {resource_id}: {exc}')
                continue
            symbols.extend(
                canonical_resource_symbol(item)
                for item in frame['symbols'].tolist()
                if str(item).strip()
            )
        symbols = [s for s in dict.fromkeys(symbols) if '.' not in s]
        if only is not None:
            symbols = [s for s in symbols if f'{exchange}:{s}' in only]
        if symbols:
            plan[exchange] = (exchange_resources[exchange], symbols)
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true', help='report only, write nothing')
    parser.add_argument('--existing-only', action='store_true',
                        help='refresh only files already on this box (staging subset)')
    parser.add_argument('--only', default='', help='comma list of EXCHANGE:SYMBOL to limit scope')
    args = parser.parse_args(argv)
    only = {item.strip().upper() for item in args.only.split(',') if item.strip()} or None

    if not str(config.update_server).startswith(('http://', 'https://')):
        print('FAIL: TW2_UPDATE_SERVER is not set (source /etc/tradewave/secrets.env first)')
        return 2
    started = datetime.datetime.now(datetime.timezone.utc)
    print('full price sync v1.0' + (' (DRY RUN)' if args.dry_run else ''))
    print(f'Started at {started.isoformat()}')
    redis_client = None if args.dry_run else _redis_client()

    counts = {'total': 0, 'replaced': 0, 'unchanged': 0, 'new_file': 0,
              'history_extended': 0, 'skipped': 0, 'failed': 0, 'cache_keys_cleared': 0}
    low_disk = False
    reasons = {}

    def note(reason, key):
        reasons.setdefault(reason, []).append(key)

    for exchange, (resource_ids, symbols) in resource_symbols_by_exchange(only).items():
        folder = config.csv_folder + exchange + '/'
        os.makedirs(folder, exist_ok=True)
        print(f'Processing exchange: {exchange} ({len(symbols)} symbols)')
        for symbol in symbols:
            counts['total'] += 1
            key = f'{exchange}:{symbol}'
            if symbol in CUSTOM_SYMBOLS:
                counts['skipped'] += 1
                note('custom_symbol', key)
                continue
            path = symbol_csv_path(folder, symbol)
            if args.existing_only and not os.path.isfile(path):
                counts['skipped'] += 1
                note('not_on_this_box', key)
                continue
            if low_disk:
                counts['skipped'] += 1
                note('low_disk', key)
                continue
            local = None
            if os.path.isfile(path):
                try:
                    local = pd.read_csv(path)[csv_columns]
                except Exception:
                    counts['failed'] += 1
                    note('local_read_failed', key)
                    continue
            result = request_symbol_update(resource_ids[0], symbol, FULL_HISTORY_FROM)
            if not isinstance(result, dict) or 'update' not in result:
                counts['failed'] += 1
                note('request_failed', key)
                continue
            rows = result['update']
            if isinstance(rows, str):
                counts['skipped'] += 1
                note('missing_on_server' if rows.lower().startswith('file missing') else 'server_message', key)
                continue
            frame, reason = validate_full_rows(rows, local)
            if frame is None:
                counts['skipped'] += 1
                note(reason, key)
                continue
            if frames_equal(local, frame):
                counts['unchanged'] += 1
                continue
            if local is None:
                counts['new_file'] += 1
            elif str(frame['date'].iloc[0]) < str(local['date'].iloc[0]):
                counts['history_extended'] += 1
                note('history_extended', key)
            if not args.dry_run:
                growth = max(0, 100 * len(frame) - (os.path.getsize(path) if os.path.isfile(path) else 0))
                if not has_room(folder, growth):
                    low_disk = True
                    counts['skipped'] += 1
                    note('low_disk', key)
                    print(f'STOP WRITING: free disk below the {MIN_FREE_BYTES // 1024 ** 3} GB floor')
                    continue
                try:
                    write_symbol_csv(frame, folder, symbol)
                except Exception:
                    counts['failed'] += 1
                    note('local_write_failed', key)
                    continue
                if redis_client is not None:
                    try:
                        counts['cache_keys_cleared'] += clear_price_cache(redis_client, resource_ids, symbol)
                    except Exception:
                        note('cache_clear_failed', key)
            counts['replaced'] += 1
        print(f'  {exchange}: done')

    print('=' * 50)
    print('SUMMARY' + (' (DRY RUN - nothing written)' if args.dry_run else ''))
    for name, value in counts.items():
        print(f'{name}: {value}')
    for reason, keys in sorted(reasons.items()):
        print(f'{reason}: {len(keys)} e.g. {", ".join(keys[:15])}')
    print('=' * 50)

    ok = (counts['total'] > 0 and not low_disk
          and counts['failed'] <= MAX_FAILED_RATIO * counts['total'])
    status = {
        'started_at': started.isoformat(),
        'completed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'dry_run': args.dry_run,
        'existing_only': args.existing_only,
        'low_disk': low_disk,
        'source': str(config.update_server),
        'ok': ok,
        **counts,
        'reasons': {reason: len(keys) for reason, keys in reasons.items()},
    }
    if not args.dry_run and only is None:
        tmp = f'{STATUS_FILE}.tmp.{os.getpid()}'
        try:
            os.makedirs(os.path.dirname(STATUS_FILE), exist_ok=True)
            with open(tmp, 'w') as handle:
                json.dump(status, handle, indent=2)
            os.replace(tmp, STATUS_FILE)
            print(f'Status marker: {STATUS_FILE} (ok={ok})')
        except OSError as exc:
            print(f'WARNING: status marker not written ({type(exc).__name__})')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
