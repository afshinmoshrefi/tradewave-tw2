"""Signed report links open one exact Wave Viewer pattern on any plan."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared_pattern_link import (  # noqa: E402
    shared_chart_request_allowed,
    sign_shared_pattern,
    verify_shared_pattern,
)

SECRET = "test-secret"
# The report link fields: market 5, SPX, Dec 16, 63 UI days, PE2-24 (renderer uppercases PE).
LINK = ("5", "SPX", "2026-12-16", "63", "PE2-24")


def _sig():
    return sign_shared_pattern(SECRET, *LINK)


def _args(**extra):
    base = {"share": _sig(), "share_date": "2026-12-16", "share_days": "63"}
    base.update(extra)
    return base


def test_signature_is_stable_and_case_normalized():
    sig = _sig()
    assert len(sig) == 32
    assert verify_shared_pattern(SECRET, sig, "5", "spx", "2026-12-16", 63, "pe2-24")


def test_signature_rejects_any_changed_field_or_wrong_secret():
    sig = _sig()
    for fields in (("6", "SPX", "2026-12-16", "63", "pe2-24"),
                   ("5", "NDX", "2026-12-16", "63", "pe2-24"),
                   ("5", "SPX", "2026-12-17", "63", "pe2-24"),
                   ("5", "SPX", "2026-12-16", "64", "pe2-24"),
                   ("5", "SPX", "2026-12-16", "63", "pe2-10")):
        assert not verify_shared_pattern(SECRET, sig, *fields)
    assert not verify_shared_pattern("other-secret", sig, *LINK)
    assert not verify_shared_pattern("", sig, *LINK)
    assert not verify_shared_pattern(SECRET, "not-a-signature", *LINK)


def test_exact_shared_chart_request_is_allowed():
    # The viewer sends engine days = UI days - 1, and years as "pe2-24".
    assert shared_chart_request_allowed(SECRET, _args(), "5", "SPX", "2026-12-16", "62", "pe2-24")
    # A reader's trim-year setting only removes old years; the view still opens.
    assert shared_chart_request_allowed(SECRET, _args(), "5", "SPX", "2026-12-16", "62", "pe2-24", 1931)


def test_near_misses_follow_the_plan_gates():
    allowed = shared_chart_request_allowed
    assert not allowed(SECRET, {}, "5", "SPX", "2026-12-16", "62", "pe2-24")
    assert not allowed(SECRET, _args(), "5", "SPX", "2026-12-17", "62", "pe2-24")
    assert not allowed(SECRET, _args(), "5", "SPX", "2026-12-16", "63", "pe2-24")
    assert not allowed(SECRET, _args(), "5", "SPX", "2026-12-16", "62", "pe2-10")
    assert not allowed(SECRET, _args(), "5", "NDX", "2026-12-16", "62", "pe2-24")
    assert not allowed(SECRET, _args(), "6", "SPX", "2026-12-16", "62", "pe2-24")
    # Research filters are never part of the shared view.
    assert not allowed(SECRET, _args(entry_years="2020"), "5", "SPX", "2026-12-16", "62", "pe2-24")
    assert not allowed(SECRET, _args(excursion_dates="1"), "5", "SPX", "2026-12-16", "62", "pe2-24")
    # A forged share_date/share_days pair does not match the signature.
    forged = _args(share_date="2026-01-01", share_days="300")
    assert not allowed(SECRET, forged, "5", "SPX", "2026-01-01", "299", "pe2-24")


def test_buy_and_hold_baseline_for_the_same_view_is_allowed():
    args = _args(report_completed_years="24")
    allowed = shared_chart_request_allowed
    assert allowed(SECRET, args, "5", "SPX", "2026-01-01", "364", "pe2-24", today_year=2026) is False
    assert allowed(SECRET, args, "5", "SPX", "2026-01-01", "365", "pe2-24", today_year=2026)
    assert allowed(SECRET, args, "5", "SPX", "2025-01-01", "365", "pe2-24", today_year=2026)
    # Only the current Jan 1 full-year window with the matching completed-years count.
    assert not allowed(SECRET, args, "5", "SPX", "1970-01-01", "365", "pe2-24", today_year=2026)
    assert not allowed(SECRET, args, "5", "SPX", "2026-01-01", "365", "pe2-24")
    assert not allowed(SECRET, args, "5", "SPX", "2026-02-01", "365", "pe2-24", today_year=2026)
    assert not allowed(SECRET, args, "5", "SPX", "2026-01-01", "200", "pe2-24", today_year=2026)
    assert not allowed(SECRET, _args(report_completed_years="10"), "5", "SPX", "2026-01-01", "365",
                       "pe2-24", today_year=2026)


def test_share_key_is_derived_not_the_raw_secret():
    import hashlib
    import hmac
    raw = hmac.new(SECRET.encode(), b"tw-shared-pattern-v1|5|SPX|2026-12-16|63|pe2-24",
                   hashlib.sha256).hexdigest()[:32]
    assert _sig() != raw
