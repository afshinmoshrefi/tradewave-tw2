"""
Signed share links for one exact Wave Viewer pattern.

A published Date Range Report is public, and its "Load on Wave Viewer" button
must open that same pattern for ANY signed-in reader, even when the pattern's
market is above the reader's plan. The report renderer (web tier) signs the five
link fields; the appserver verifies the signature before it lets ChartData4
bypass the market / date-lock / years-cap gates for that one exact view.

Only the exact signed view is opened. A changed market, symbol, start date,
days, or years produces a different message, so the signature fails and the
normal plan gates apply again.

Key: derived from config.APPSERVER_JWT_SECRET, which both tiers already share.
The HMAC key is HMAC(secret, "tw-shared-pattern-v1-key"), so no other HMAC made
directly from the shared secret (for example unsubscribe tokens) can ever equal a
share signature. The message is also prefixed with the version string.
"""
from __future__ import annotations

import hashlib
import hmac
import re

SHARE_VERSION = "tw-shared-pattern-v1"
SHARE_SIG_RE = re.compile(r"^[0-9a-f]{32}$")


def _message(resource_id, symbol, date, days, years) -> bytes:
    return "|".join((
        SHARE_VERSION,
        str(resource_id).strip(),
        str(symbol or "").strip().upper(),
        str(date or "").strip(),
        str(int(str(days).strip())),
        str(years or "").strip().lower(),
    )).encode()


def sign_shared_pattern(secret, resource_id, symbol, date, days, years) -> str:
    """Return the 32-hex share signature for one link (days = the link's UI days)."""
    if not secret:
        raise ValueError("share signing secret is not configured")
    root = secret.encode() if isinstance(secret, str) else secret
    key = hmac.new(root, (SHARE_VERSION + "-key").encode(), hashlib.sha256).digest()
    return hmac.new(key, _message(resource_id, symbol, date, days, years),
                    hashlib.sha256).hexdigest()[:32]


def verify_shared_pattern(secret, signature, resource_id, symbol, date, days, years) -> bool:
    """True only when `signature` was made by sign_shared_pattern for these exact fields."""
    if not secret or not isinstance(signature, str) or not SHARE_SIG_RE.match(signature):
        return False
    try:
        expected = sign_shared_pattern(secret, resource_id, symbol, date, days, years)
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(expected, signature)


def shared_chart_request_allowed(secret, args, resource_id, symbol, date, days_out,
                                 years, cut_off_year=0, today_year=None) -> bool:
    """Whether one ChartData4 request is the signed shared view (or its Buy & Hold baseline).

    `args` holds the query string: share, share_date, share_days, report_completed_years.
    `days_out` is the engine value (UI days - 1). The primary request must match the
    signed date and days exactly. The viewer's Buy & Hold baseline for the same market,
    symbol and years (a Jan 1 full-year window with report_completed_years) is also
    allowed, because the shared view shows it next to the pattern statistics. Its
    year must be the current year (+/- 1 for time zones around New Year), so one
    link cannot walk every calendar year of the symbol's history.

    A trim year (cut_off_year) only removes old years, so any value is accepted.
    The research filters entry_years / excursion_dates are never part of the shared
    view and turn the bypass off.
    """
    share = args.get("share")
    share_date = args.get("share_date")
    share_days = args.get("share_days")
    if not share or not share_date or not share_days:
        return False
    if args.get("entry_years") or args.get("excursion_dates"):
        return False
    try:
        int(str(cut_off_year or 0))
        engine_days = int(str(days_out))
    except (TypeError, ValueError):
        return False
    if not verify_shared_pattern(secret, share, resource_id, symbol, share_date,
                                 share_days, years):
        return False
    if str(date) == str(share_date) and engine_days + 1 == int(str(share_days)):
        return True
    completed = args.get("report_completed_years")
    if completed and str(date).endswith("-01-01") and 365 <= engine_days <= 366:
        try:
            bh_year = int(str(date)[:4])
        except ValueError:
            return False
        if today_year is None or abs(bh_year - int(today_year)) > 1:
            return False
        years_count = str(years).lower().split("-")[-1]
        return str(completed) == years_count
    return False
