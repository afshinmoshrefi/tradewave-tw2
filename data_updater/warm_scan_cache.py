"""Warm the gateway's shared cross-market scan cache for Tara's common questions.

"What's best today?" makes Tara run one cross-market /v1/scan. A cold scan reads every
market list and checks the top 50 patterns, which takes about 12 seconds. The result is
the same for everyone with the same markets until the nightly data load, so the gateway
keeps it (apiserver/scan_cache.py). This job builds those results before a user asks.

It calls the gateway exactly as Tara does: the chatbot service key, today's window, and
one market list per plan (Tara narrows every scan to the user's plan markets with
config.level_access_hierarchy). Single-market plans are skipped because Tara answers them
from the opportunity table, not from /v1/scan.

Run every 10 minutes. A warm key returns at once (cache HIT), so a repeat run costs almost nothing;
a new day or a new nightly data load makes new keys, and the next run builds them.
Prints only status codes, cache states and timings. Never prints the key.
"""
from __future__ import annotations

import os
import sys
import time

import requests

for search_path in (os.path.dirname(os.path.dirname(os.path.abspath(__file__))),):
    if search_path not in sys.path:
        sys.path.insert(0, search_path)

import config  # noqa: E402

# Tara's plain "best now" screens: no direction, and long-only.
DIRECTIONS = (None, "long")


def plan_market_sets(hierarchy):
    """Distinct multi-market lists, one per plan, in Tara's own order (sorted ids)."""
    seen = []
    for markets in (hierarchy or {}).values():
        ids = sorted({str(m) for m in markets}, key=int)
        if len(ids) > 1 and ids not in seen:
            seen.append(ids)
    return seen


def main():
    base = (getattr(config, "TARA_GATEWAY_URL", "") or "").rstrip("/")
    key = getattr(config, "TARA_GATEWAY_KEY", "") or ""
    if not base or not key:
        print("scan warm skipped: gateway URL or chatbot key is not configured")
        return 2
    headers = {"Authorization": "Bearer " + key}
    failures = 0
    for markets in plan_market_sets(getattr(config, "level_access_hierarchy", {})):
        for direction in DIRECTIONS:
            params = {"markets": ",".join(markets), "window": "now"}
            if direction:
                params["direction"] = direction
            started = time.monotonic()
            try:
                response = requests.get(base + "/scan", params=params, headers=headers,
                                        timeout=(5, 90))
                status = response.status_code
                cache = response.headers.get("X-TW-Scan-Cache", "-")
            except requests.RequestException as exc:
                status, cache = type(exc).__name__, "-"
            seconds = time.monotonic() - started
            if status != 200:
                failures += 1
            print("scan warm markets=%d direction=%s status=%s cache=%s seconds=%.1f"
                  % (len(markets), direction or "any", status, cache, seconds))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
