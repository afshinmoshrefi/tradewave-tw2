"""Tara: named seasonal periods (TW-TASK-0043 phase 3).

"santa claus rally", "how did the santa claus rally do on the nasdaq 100", "santa rally for
NVDA": Tara recognises a named period by the names and aliases in
``named_periods.PERIODS``, asks the engine (/NamedPeriod, with the user's own token) for the
season, and answers with the engine's own dates and numbers. Then she loads the Wave Viewer in
named-period mode with one validated ``set_view`` action:

    {"named_period": <id>, "market": <id>, "symbol": <ticker>, "years": <n>}

Tara never computes a window or a statistic here. Every date comes from the response's
``period`` block, every number from its ``stats`` block or a row's ``pct`` value.
"""

from __future__ import annotations

import datetime
import html
import re
from urllib.parse import quote

import named_periods
import tara_gateway as tg
from tara_answer_planner import FORMAT_A_PATTERN_DISCLAIMER
from tara_reply_parts import reply_with_parts
from tw_dateformat import format_date_range

# The lookback Tara asks for when the user names none. The engine caps it to the plan's
# years and echoes the count it used; the view action carries that echoed count.
DEFAULT_YEARS = 20

_YEARS_RE = re.compile(
    r"\b(?:last|past|over|for)?\s*(\d{1,2})\s+(?:years?|seasons?)\b", re.IGNORECASE
)
_SIGNED_RE = re.compile(r"([+-]?)(\d+(?:\.\d+)?)%?")


def _name_pattern(text):
    words = [re.escape(word) for word in str(text).lower().replace("_", " ").split()]
    return r"[\s\-]+".join(words)


def _build_alias_re():
    names = set()
    for spec in named_periods.PERIODS.values():
        names.add(spec["id"].replace("_", " "))
        names.add(spec["name"].lower())
        names.update(spec["aliases"])
    # Longest first, so "santa claus rally" wins over its own prefix "santa claus".
    ordered = sorted((name for name in names if name.strip()), key=len, reverse=True)
    return re.compile(
        r"(?<![A-Za-z0-9])(?:the\s+)?(" + "|".join(_name_pattern(n) for n in ordered)
        + r")(?:'s)?(?![A-Za-z0-9])",
        re.IGNORECASE,
    )


_ALIAS_RE = _build_alias_re()


def match_named_period(message):
    """(period spec, regex match) for the first period named in the message, else (None, None).

    Only a full name or alias from the period list counts: "santa" alone, or "christmas
    gift ideas", is not a named period."""

    text = str(message or "")
    match = _ALIAS_RE.search(text)
    if not match:
        return None, None
    spec = named_periods.find_period_by_alias(re.sub(r"[\s\-]+", " ", match.group(1)))
    return (spec, match) if spec else (None, None)


def _requested_years(text):
    match = _YEARS_RE.search(text or "")
    if not match:
        return None
    years = int(match.group(1))
    return years if 1 <= years <= 99 else None


def _signed(value):
    """An engine percentage string as shown, with a plus sign on gains ('0.48%' -> '+0.48%')."""

    match = _SIGNED_RE.fullmatch(str(value or "").strip())
    if not match:
        return None
    sign, digits = match.group(1), match.group(2)
    if not sign and float(digits) > 0:
        sign = "+"
    if sign == "+" and float(digits) == 0:
        sign = ""
    return "%s%s%%" % (sign, digits)


def _row_return(row):
    """A row's own return value as the engine wrote it (first field of 'pct')."""

    if not isinstance(row, dict):
        return None
    return _signed(str(row.get("pct") or "").split(",", 1)[0])


def _date_text(iso):
    day = datetime.date.fromisoformat(str(iso)[:10])
    return "%s %s, %s" % (day.strftime("%b"), day.day, day.year)


def _season_range(entry, exit_):
    return format_date_range(str(entry)[:10], str(exit_)[:10], with_year=True)


def _status_lead(name, period):
    status = period.get("status")
    entry, exit_ = period.get("entry"), period.get("exit")
    if status == "active":
        return "The %s is running now. It started %s and ends %s." % (
            name, _date_text(entry), _date_text(exit_))
    if status == "upcoming":
        days = (datetime.date.fromisoformat(entry[:10])
                - datetime.date.fromisoformat(str(period.get("today"))[:10])).days
        when = "tomorrow" if days == 1 else "in %s days" % days
        return "The %s starts %s: %s." % (name, when, _season_range(entry, exit_))
    return "The %s ended %s." % (name, _date_text(exit_))


def _boundary(reply):
    return {"reply": reply, "spec": None}


def _engine_error(status, payload, spec, market, symbol):
    name = html.escape(spec["name"])
    error = payload.get("error") if isinstance(payload, dict) else None
    if status == 403 and error == "date_locked":
        return _boundary(
            "The %s has its own fixed dates each year, and your plan opens %s only for "
            "today's window. Custom dates are part of the paid plans: tradewave.ai/pricing."
            % (name, html.escape(tg._market_label(market))))
    if status == 403:
        return _boundary(
            "<b>%s is not included in your plan</b>, so I have not loaded the %s on %s. "
            "Plans are at tradewave.ai/pricing."
            % (html.escape(tg._market_label(market)), name, html.escape(symbol)))
    if status == 400 and error == "date_not_available_in_release" and isinstance(
            payload.get("message"), str):
        return _boundary(html.escape(payload["message"]))
    return _boundary(
        "I could not retrieve the verified %s for %s, so I have not changed the chart."
        % (name, html.escape(symbol)))


def build_named_period_command(message, current_view, user_token, *, find_securities=None):
    """Reply + validated view spec for a named-period question, or None when none is named."""

    spec, match = match_named_period(message)
    if spec is None:
        return None
    text = str(message or "")
    rest = (text[:match.start()] + " " + text[match.end():]).strip()
    years = _requested_years(rest) or DEFAULT_YEARS

    market, symbol = spec["market"], spec["symbol"]
    if rest:
        if find_securities is None:
            from tara_research import _find_securities as find_securities
        securities = find_securities(rest, user_token, current_view) or []
        for item in securities:
            if item.get("error"):
                return _boundary(tg._resolution_boundary(item["error"]))
        if securities:
            market, symbol = str(securities[0]["market"]), str(securities[0]["symbol"]).upper()

    status, payload = tg._loopback_json(
        "/NamedPeriod/%s/%s/%s/%s" % (
            quote(str(market)), quote(spec["id"]), quote(symbol), years),
        user_token,
        # Long direction: "Num Winners" = years up, "Avg Profit - All" = the average move.
        params={"comparison_direction": "long"},
        timeout=(5, 30),
    )
    if status != 200 or not isinstance(payload, dict):
        return _engine_error(status, payload or {}, spec, market, symbol)

    echo = payload.get("request") if isinstance(payload.get("request"), dict) else {}
    if (str(echo.get("period_id")) != spec["id"] or str(echo.get("market")) != str(market)
            or str(echo.get("symbol") or "").upper() != symbol):
        return _engine_error(None, {}, spec, market, symbol)

    name = spec["name"]
    period = payload.get("period") if isinstance(payload.get("period"), dict) else {}
    rows = payload.get("NamedPeriod")
    stats = payload.get("stats") if isinstance(payload.get("stats"), dict) else {}
    if not isinstance(rows, list) or not stats or not period.get("entry"):
        return _boundary(
            "%s does not have enough completed %s seasons in TradeWave, so I have not "
            "changed the chart." % (html.escape(symbol), html.escape(name)))

    try:
        echo_years = int(echo.get("years"))
    except (TypeError, ValueError):
        echo_years = years
    view = tg._validate_view_spec({
        "named_period": spec["id"], "market": str(market), "symbol": symbol,
        "years": echo_years,
    })
    if not view:
        return _engine_error(None, {}, spec, market, symbol)

    up, down = stats.get("Num Winners"), stats.get("Num Losers")
    average, median = _signed(stats.get("Avg Profit - All")), _signed(stats.get("Median Profit"))
    facts = []
    try:
        seasons = int(up) + int(down)
        facts.append("%s rose in %s of the last %s seasons and fell in %s." % (
            symbol, int(up), seasons, int(down)))
    except (TypeError, ValueError):
        pass
    if average and median:
        facts.append("Average %s, median %s." % (average, median))

    by_year = {str(row.get("year")): row for row in rows if isinstance(row, dict)}
    last = period.get("last_completed") if isinstance(period.get("last_completed"), dict) else None
    last_row = by_year.get(str(last.get("year"))) if last else None
    if last_row and last_row.get("completed") and _row_return(last_row):
        facts.append("Last season (%s): %s." % (
            _season_range(last["entry"], last["exit"]), _row_return(last_row)))
    current_row = by_year.get(str(period.get("year")))
    if (period.get("status") == "active" and current_row and not current_row.get("completed")
            and current_row.get("exit_trade_date") and _row_return(current_row)):
        facts.append("This season so far: %s through %s." % (
            _row_return(current_row), _date_text(current_row["exit_trade_date"])))
    if not facts:
        return _boundary(
            "%s does not have enough completed %s seasons in TradeWave, so I have not "
            "changed the chart." % (html.escape(symbol), html.escape(name)))

    definition = str(period.get("definition") or spec["definition"]).strip()
    source = str(period.get("source") or spec["source"]).strip()
    how = "%s (%s). Each bar is one season, measured on its own trading days." % (
        definition.rstrip("."), source)
    parts = {
        "format": "A",
        "lead": _status_lead(name, period),
        "facts": " ".join(facts),
        "how": how,
        "disclaimer": FORMAT_A_PATTERN_DISCLAIMER,
    }
    reply = reply_with_parts(parts)
    if reply is None:
        reply = "<b>%s</b><br>%s<br>%s" % tuple(
            html.escape(value) for value in (parts["lead"], parts["facts"], how))
    return {"reply": reply, "spec": view}
