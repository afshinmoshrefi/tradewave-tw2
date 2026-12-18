#!/usr/bin/env python3
"""Fail loudly when the appserver cannot get earnings data (release gate, run on the APP box).

The price chart E pill and its earnings markers only show when ChartData4 stats carry
earnings_filings, which appserver.get_earnings_dates() fetches from TW2_EDGAR_SERVICE_URL.
On any non-200 it returns {} silently, so the E pill just disappears with no error.
2026-12-18: staging pointed at the EDGAR box's PUBLIC address; that nginx allows only the
10.0.0.x private addresses, so staging got 403 for months and no gate noticed.

This check uses the same URL the appserver uses (secrets.env sourced into the environment)
and the same request shape. It prints a classification only, never the URL.
Usage (on the APP box): set -a; . /etc/tradewave/secrets.env; set +a; python3 check_earnings_source.py [SYMBOL ...] [--out file.json]
Exit 0 = every symbol has earnings filings; 1 = not.
"""
import json
import os
import sys
import urllib.error
import urllib.request

args = sys.argv[1:]
out = None
if "--out" in args:
    i = args.index("--out")
    out = args[i + 1]
    del args[i:i + 2]
symbols = args or ["MPWR", "AAPL"]
base = os.environ.get("TW2_EDGAR_SERVICE_URL", "")
res = {"configured": bool(base), "private_address": base.startswith(("http://10.", "https://10.")), "symbols": {}}
for sym in symbols:
    r = {}
    if base:
        try:
            with urllib.request.urlopen(f"{base}earnings/{sym}", timeout=8) as resp:
                r["status"] = resp.status
                r["filings"] = len(json.loads(resp.read()).get("filings", []))
        except urllib.error.HTTPError as ex:
            r["status"] = ex.code
        except Exception as ex:
            r["error"] = type(ex).__name__
    r["passed"] = r.get("status") == 200 and r.get("filings", 0) > 0
    res["symbols"][sym] = r
res["passed"] = res["configured"] and all(r["passed"] for r in res["symbols"].values())
if out:
    with open(out, "w") as f:
        json.dump(res, f, indent=2)
print("earnings source passed:", res["passed"], json.dumps(res))
sys.exit(0 if res["passed"] else 1)
