"""Read access to a user's saved-pattern library (the Portfolio Manager).

Shared by Tara today and meant for the API/MCP portfolio tools later (MCP-01), so the
identity rules live in one place.

Storage is the app's own and is NOT changed here (redis db2):

  user_portfolios_<userid>   JSON list of {"id": int, "name": str}.
                             Absent means the one default list: id 0, "main".
  user_reports_<userid>      JSON list of the records /dr_report_publish writes
                             (symbol, date, days_hold, years, portfolioID, ...).

This module only READS those two keys. Every write goes through the app's own route
(/dr_report_publish), so a save made for Tara or an API client is the same record a
click on the + icon makes.

A saved pattern's identity is the one the app uses for its duplicate check
(appserver.check_for_duplicates / dr_report_exists): symbol + date + days_hold + years,
inside one portfolio. ``years`` stays the app's string: "10", or "pe2-10" for a PE
cycle. Days are inclusive calendar days: end = start + (days - 1).
"""

import datetime
import json
import re
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_PORTFOLIO = {"id": 0, "name": "main"}
PE_CYCLES = ("pe0", "pe1", "pe2", "pe3")
_USERID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_YEARS_RE = re.compile(r"(?:(pe[0-3])(?:-(\d{1,2}))?|(\d{1,2}))")


def safe_userid(userid: Any) -> Optional[str]:
    """The user id as a storage-key part, or None when it is not a real account id.

    "0" is the app's not-signed-in pseudo-user (every anonymous visitor shares it), so
    it never has a portfolio.
    """

    text = str(userid) if userid is not None else ""
    return text if _USERID_RE.fullmatch(text) and text != "0" else None


def has_access(userid: Any, user_level: Any, is_admin: bool = False) -> bool:
    """Whether this caller has a portfolio at all: a real account on a registered level.

    Level "0" is the not-registered level (0 portfolios, 0 saved patterns in config).
    """

    if safe_userid(userid) is None:
        return False
    return bool(is_admin) or str(user_level if user_level is not None else "").replace(",", "") != "0"


def _read_json_list(redis_db: Any, key: str) -> Optional[list]:
    raw = redis_db.get(key)
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, list) else None


def load_portfolios(redis_db: Any, userid: Any) -> List[Dict[str, Any]]:
    """The user's lists as [{"id", "name"}], the default "main" when none is stored.

    Read only: unlike /get_user_portfolio_names it never writes the default back.
    """

    uid = safe_userid(userid)
    if uid is None:
        return []
    stored = _read_json_list(redis_db, "user_portfolios_%s" % uid)
    out: List[Dict[str, Any]] = []
    for item in stored or []:
        if not isinstance(item, dict):
            continue
        pid, name = item.get("id"), item.get("name")
        if isinstance(pid, int) and not isinstance(pid, bool) and isinstance(name, str) and name:
            out.append({"id": pid, "name": name})
    return out or [dict(DEFAULT_PORTFOLIO)]


def load_records(redis_db: Any, userid: Any) -> List[Dict[str, Any]]:
    """Every stored record of the user, as written (saved patterns and imported holdings)."""

    uid = safe_userid(userid)
    if uid is None:
        return []
    stored = _read_json_list(redis_db, "user_reports_%s" % uid)
    return [item for item in stored or [] if isinstance(item, dict)]


def split_years(years_text: Any) -> Tuple[str, Optional[int]]:
    """The app's years string as (pe_cycle, lookback): "10" -> ("cons", 10),
    "pe2-10" -> ("pe2", 10), "pe2" -> ("pe2", None). Unknown text -> ("", None)."""

    match = _YEARS_RE.fullmatch(str(years_text).strip().lower()) if years_text is not None else None
    if not match:
        return "", None
    if match.group(3):
        return "cons", int(match.group(3))
    return match.group(1), int(match.group(2)) if match.group(2) else None


def years_text(pe_cycle: Any, years: Any) -> Optional[str]:
    """The years string the + icon sends: "10", or "pe2-10" for a PE cycle."""

    if not isinstance(years, int) or isinstance(years, bool) or not 1 <= years <= 99:
        return None
    cycle = str(pe_cycle or "cons").lower()
    if cycle in ("cons", "consecutive"):
        return str(years)
    return "%s-%d" % (cycle, years) if cycle in PE_CYCLES else None


def end_date(entry_date: str, days_out: int) -> str:
    """Last calendar day of the window (the entry date is day 1)."""

    start = datetime.date.fromisoformat(entry_date)
    return (start + datetime.timedelta(days=int(days_out) - 1)).isoformat()


def saved_pattern(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One stored record as a saved pattern, or None for a holding or an unreadable record."""

    if not isinstance(record, dict) or record.get("record_type") == "holding":
        return None
    symbol = str(record.get("symbol") or "").strip().upper()
    entry = str(record.get("date") or "")
    try:
        days = int(str(record.get("days_hold")))
        datetime.date.fromisoformat(entry)
    except (TypeError, ValueError):
        return None
    portfolio_id = record.get("portfolioID")
    if (not symbol or not _DATE_RE.fullmatch(entry) or not 1 <= days <= 367
            or not isinstance(portfolio_id, int) or isinstance(portfolio_id, bool)):
        return None
    cycle, lookback = split_years(record.get("years"))
    direction = str(record.get("direction") or "").strip().lower()
    return {
        "dr_id": record.get("dr_id"),
        "portfolio_id": portfolio_id,
        "symbol": symbol,
        "market": str(record.get("resourceID") if record.get("resourceID") is not None else ""),
        "entry_date": entry,
        "days_out": days,
        "end_date": end_date(entry, days),
        "years_text": str(record.get("years") if record.get("years") is not None else ""),
        "years": lookback,
        "pe_cycle": cycle,
        "direction": direction if direction in ("long", "short") else "",
        "saved_at": str(record.get("publishDate") or ""),
    }


def saved_patterns(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The saved patterns among stored records, in stored order."""

    return [pattern for pattern in (saved_pattern(record) for record in records) if pattern]


def find_saved(patterns: List[Dict[str, Any]], symbol: Any, entry_date: Any, days_out: Any,
               years: Any, portfolio_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """Saved copies of one exact pattern, optionally inside one list.

    Same identity as the app's duplicate check: symbol + date + days + the years string.
    """

    wanted = (str(symbol or "").upper(), str(entry_date or ""), str(days_out), str(years))
    return [
        pattern for pattern in patterns
        if (pattern["symbol"], pattern["entry_date"], str(pattern["days_out"]),
            pattern["years_text"]) == wanted
        and (portfolio_id is None or pattern["portfolio_id"] == portfolio_id)
    ]


def plan_limits(config: Any, user_level: Any, is_admin: bool = False) -> Dict[str, Optional[int]]:
    """The plan's caps from config, the same tables the app enforces. None = no cap (admin)."""

    if is_admin:
        return {"patterns": None, "per_day": None, "portfolios": None}
    level = str(user_level or "").replace(",", "")
    return {
        "patterns": int(getattr(config, "num_opp_reports_allowed_by_level", {}).get(level, 0)),
        "per_day": int(getattr(config, "num_daily_opp_reports_allowed_by_level", {}).get(level, 0)),
        "portfolios": int(getattr(config, "num_portfolios_allowed_by_level", {}).get(level, 0)),
    }


__all__ = [
    "DEFAULT_PORTFOLIO", "PE_CYCLES", "end_date", "find_saved", "has_access", "load_portfolios",
    "load_records", "plan_limits", "safe_userid", "saved_pattern", "saved_patterns",
    "split_years", "years_text",
]
