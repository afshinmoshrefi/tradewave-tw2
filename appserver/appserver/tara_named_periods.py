"""Tara: named seasonal periods (TW-TASK-0043 phase 3).

"santa claus rally", "how did the santa claus rally do on the nasdaq 100", "santa rally for
NVDA": Tara recognises a named period by the names and aliases in
``named_periods.PERIODS``, asks the engine (/NamedPeriod, with the user's own token) for the
season, and answers with the engine's own dates and numbers. Then she loads the Wave Viewer in
named-period mode with one validated ``set_view`` action:

    {"named_period": <id>, "market": <id>, "symbol": <ticker>, "years": <n>[, "lead_in": "up"|"down"]}

Phase 4: a lead-in condition ("if December was down, how did the Santa Claus Rally do?",
"santa claus rally after a down december") asks the engine for only the seasons whose
lead-in month (the month that contains the period's base close) fell or rose. A condition
on any other month is answered plainly with the period's own lead-in month, then the
unconditioned answer.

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
        if spec.get("match_name", True):
            # A name that is an ordinary word ("September") is matched by its aliases only.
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
_BARE_SANTA_RE = re.compile(
    r"^\s*(?:the\s+)?(santa)(?:'s)?(?:\s+(?:on|for|in|with)\s+[A-Za-z0-9.&\s-]{1,40}?)?\s*[?.!]*\s*$",
    re.IGNORECASE,
)


_MONTH_WORDS = {name.lower(): number
                for number, name in enumerate(named_periods.MONTH_NAMES, 1)}
_MONTH_WORDS.update({"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
                     "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12})
_DIRECTION_WORDS = {"down": "down", "negative": "down", "lower": "down",
                    "up": "up", "positive": "up", "higher": "up"}
_MONTH_ALT = "|".join(sorted(_MONTH_WORDS, key=len, reverse=True))
_DIRECTION_ALT = "|".join(_DIRECTION_WORDS)
_LEAD_IN_RE = re.compile(
    r"\b(?:if|when|after|following)\s+(?:the\s+)?(?:month\s+of\s+)?"
    r"(?P<m1>" + _MONTH_ALT + r")\s+(?:was|is|were|has\s+been|had\s+been|went|closed|"
    r"ended|finished)\s+(?P<d1>" + _DIRECTION_ALT + r")\b"
    r"|\b(?:after|following|with)\s+(?:a|an)\s+(?P<d2>" + _DIRECTION_ALT + r")\s+"
    r"(?P<m2>" + _MONTH_ALT + r")\b",
    re.IGNORECASE,
)


def parse_lead_in(message):
    """(direction 'up'|'down', month number, regex match) of a lead-in condition such as
    "if December was down" or "after a down December", else None."""

    match = _LEAD_IN_RE.search(str(message or ""))
    if not match:
        return None
    month = (match.group("m1") or match.group("m2")).lower()
    direction = (match.group("d1") or match.group("d2")).lower()
    return _DIRECTION_WORDS[direction], _MONTH_WORDS[month], match


def _called(spec, *, start=False):
    """How a sentence names the period: 'the Santa Claus Rally' / 'September'."""

    article = spec.get("article", "the")
    if not article:
        return spec["name"]
    return "%s %s" % (article.capitalize() if start else article, spec["name"])


def match_named_period(message):
    """(period spec, regex match) for the first period named in the message, else (None, None).

    Only a full name or alias from the period list counts: "santa" alone, or "christmas
    gift ideas", is not a named period."""

    text = str(message or "")
    match = _ALIAS_RE.search(text)
    if not match:
        # A message that is only "santa" (optionally "santa for NVDA", "santa on gold")
        # means the rally (owner 2026-12-11). "santa" inside a sentence still does not.
        match = _BARE_SANTA_RE.match(text)
        if match:
            return named_periods.PERIODS["santa_claus_rally"], match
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


def _status_lead(spec, period):
    name = _called(spec, start=True)
    status = period.get("status")
    entry, exit_ = period.get("entry"), period.get("exit")
    if status == "active":
        return "%s is running now. It started %s and ends %s." % (
            name, _date_text(entry), _date_text(exit_))
    if status == "upcoming":
        days = (datetime.date.fromisoformat(entry[:10])
                - datetime.date.fromisoformat(str(period.get("today"))[:10])).days
        when = "tomorrow" if days == 1 else "in %s days" % days
        return "%s starts %s: %s." % (name, when, _season_range(entry, exit_))
    return "%s ended %s." % (name, _date_text(exit_))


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


def _strip_spans(text, spans):
    """`text` without the given (start, end) spans, each replaced by one space."""

    out, last = [], 0
    for start, end in sorted(spans):
        out.append(text[last:max(start, last)])
        last = max(last, end)
    out.append(text[last:])
    return " ".join(out).strip()


def _condition_facts(spec, symbol, condition, rows, stats):
    """Facts for a lead-in-conditioned answer, every number from the engine."""

    month = condition["month_name"]
    before_month = named_periods.MONTH_NAMES[(condition["month"] - 2) % 12]
    word = "down" if condition["lead_in"] == "down" else "up"
    facts = []
    try:
        up, down = int(stats.get("Num Winners")), int(stats.get("Num Losers"))
    except (TypeError, ValueError):
        return []
    if condition.get("whole_month"):
        measured = "the whole month, from %s's last close to %s's last close" % (
            before_month, month)
    else:
        measured = "measured from %s's last close to the close before it started" % (
            before_month)
    facts.append(
        "In the %s of %s years when %s was %s before %s (%s), %s rose in %s and fell "
        "in %s." % (
            condition["matched"], condition["of_total"], month, word, _called(spec),
            measured, symbol, up, down))
    average = _signed(stats.get("Avg Profit - All"))
    if average:
        facts.append("The average move was %s." % average)
    completed = [row for row in rows if isinstance(row, dict) and row.get("completed")]
    if completed:
        last = completed[-1]
        value = _row_return(last)
        lead = _signed(last.get("lead_in_return"))
        entry = last.get("entry_trade_date")
        exit_ = last.get("period_exit_date") or last.get("exit_trade_date")
        if value and entry and exit_:
            text = "Last matching year (%s): %s" % (_season_range(entry, exit_), value)
            if lead:
                text += ", after %s's %s lead-in" % (month, lead)
            facts.append(text + ".")
    return facts


def calendar_window(spec, today):
    """(start, end) of a calendar period in today's year, the year the viewer's Presets
    use. A window that wraps the year end (Best Six Months) ends the next year."""
    (start_month, start_day), (end_month, end_day) = spec["calendar"]
    start = datetime.date(today.year, start_month, start_day)
    end_year = today.year + (1 if (end_month, end_day) < (start_month, start_day) else 0)
    return start, datetime.date(end_year, end_month, end_day)


def _calendar_command(spec, market, symbol, text, current_view, user_token, security):
    from tara_research import build_window_study_command

    if security is None:
        security = {"symbol": symbol, "market": str(market), "name": ""}
    start, end = calendar_window(spec, tg._market_today())
    result = build_window_study_command(
        text, current_view, user_token, securities=[security],
        period=(start, end, spec["name"]))
    if result is None:
        return _engine_error(None, {}, spec, market, symbol)
    actions = result.get("actions") or []
    view = actions[0].get("spec") if actions and isinstance(actions[0], dict) else None
    return {"reply": result["reply"], "spec": view or None}


def build_named_period_command(message, current_view, user_token, *, find_securities=None):
    """Reply + validated view spec for a named-period question, or None when none is named."""

    spec, match = match_named_period(message)
    if spec is None:
        return None
    text = str(message or "")
    spans = [match.span(1) if match.re is _BARE_SANTA_RE else match.span()]

    # Lead-in condition (phase 4). The period's own lead-in month, or (owner 2026-12-11:
    # "if November was down, how did the Santa Claus Rally do?") any other month: that
    # whole calendar month before the period.
    lead_in, lead_month, month_note = None, None, None
    condition_asked = parse_lead_in(text)
    if condition_asked is not None:
        direction, month, cond_match = condition_asked
        spans.append(cond_match.span())
        expected = named_periods.lead_in_month(spec)
        if expected is not None:
            lead_in = direction
            if month != expected:
                lead_month = month

    rest = _strip_spans(text, spans)
    years = _requested_years(rest) or DEFAULT_YEARS

    market, symbol = spec["market"], spec["symbol"]
    security = None
    if rest:
        if find_securities is None:
            from tara_research import _find_securities as find_securities
        securities = find_securities(rest, user_token, current_view) or []
        for item in securities:
            if item.get("error"):
                return _boundary(tg._resolution_boundary(item["error"]))
        if securities:
            security = securities[0]
            market, symbol = str(securities[0]["market"]), str(securities[0]["symbol"]).upper()

    # A calendar period ("sell in May") is an ordinary date range (owner 2026-12-11): the
    # same study and Wave Viewer view as "SPX May 1 to October 31", not named mode. Only a
    # lead-in condition needs named mode, because it filters the seasons.
    if spec.get("calendar") and not lead_in:
        return _calendar_command(spec, market, symbol, text, current_view, user_token,
                                 security)

    # Long direction: "Num Winners" = years up, "Avg Profit - All" = the average move.
    params = {"comparison_direction": "long"}
    if lead_in:
        params["lead_in"] = lead_in
    if lead_month:
        params["lead_month"] = lead_month
    status, payload = tg._loopback_json(
        "/NamedPeriod/%s/%s/%s/%s" % (
            quote(str(market)), quote(spec["id"]), quote(symbol), years),
        user_token,
        params=params,
        timeout=(5, 30),
    )
    if status != 200 or not isinstance(payload, dict):
        return _engine_error(status, payload or {}, spec, market, symbol)

    echo = payload.get("request") if isinstance(payload.get("request"), dict) else {}
    if (str(echo.get("period_id")) != spec["id"] or str(echo.get("market")) != str(market)
            or str(echo.get("symbol") or "").upper() != symbol
            or echo.get("lead_in") != lead_in
            or echo.get("lead_month") != lead_month):
        return _engine_error(None, {}, spec, market, symbol)

    condition = None
    if lead_in:
        condition = payload.get("condition")
        if not (isinstance(condition, dict) and condition.get("lead_in") == lead_in
                and isinstance(condition.get("matched"), int)
                and isinstance(condition.get("of_total"), int)
                and condition.get("month") == (lead_month or named_periods.lead_in_month(spec))
                and condition.get("month_name")):
            return _engine_error(None, {}, spec, market, symbol)

    name = spec["name"]
    period = payload.get("period") if isinstance(payload.get("period"), dict) else {}
    rows = payload.get("NamedPeriod")
    stats = payload.get("stats") if isinstance(payload.get("stats"), dict) else {}
    if condition is not None and condition["matched"] == 0 and period.get("entry"):
        word = "down" if lead_in == "down" else "up"
        return _boundary(
            "%s was not %s before %s in any of the last %s years for %s, so there is no "
            "result for that condition and I have not changed the chart." % (
                condition["month_name"], word, html.escape(_called(spec)),
                condition["of_total"], html.escape(symbol)))
    if not isinstance(rows, list) or not stats or not period.get("entry"):
        return _boundary(
            "%s does not have enough completed %s years in TradeWave, so I have not "
            "changed the chart." % (html.escape(symbol), html.escape(name)))

    try:
        echo_years = int(echo.get("years"))
    except (TypeError, ValueError):
        echo_years = years
    view_spec = {
        "named_period": spec["id"], "market": str(market), "symbol": symbol,
        "years": echo_years,
    }
    if lead_in:
        view_spec["lead_in"] = lead_in
    if lead_month:
        view_spec["lead_month"] = lead_month
    view = tg._validate_view_spec(view_spec)
    if not view:
        return _engine_error(None, {}, spec, market, symbol)

    facts = []
    if month_note:
        facts.append(month_note)
    if condition is not None:
        facts.extend(_condition_facts(spec, symbol, condition, rows, stats))
    else:
        up, down = stats.get("Num Winners"), stats.get("Num Losers")
        average = _signed(stats.get("Avg Profit - All"))
        try:
            seasons = int(up) + int(down)
            facts.append("%s rose in %s of the last %s years and fell in %s." % (
                symbol, int(up), seasons, int(down)))
        except (TypeError, ValueError):
            pass
        if average:
            # Format A rule (owner): no "median"; past tense.
            facts.append("The average move was %s." % average)

        by_year = {str(row.get("year")): row for row in rows if isinstance(row, dict)}
        last = (period.get("last_completed")
                if isinstance(period.get("last_completed"), dict) else None)
        last_row = by_year.get(str(last.get("year"))) if last else None
        if last_row and last_row.get("completed") and _row_return(last_row):
            facts.append("Last year (%s): %s." % (
                _season_range(last["entry"], last["exit"]), _row_return(last_row)))
    by_year = {str(row.get("year")): row for row in rows if isinstance(row, dict)}
    current_row = by_year.get(str(period.get("year")))
    if (period.get("status") == "active" and current_row and not current_row.get("completed")
            and current_row.get("exit_trade_date") and _row_return(current_row)):
        facts.append("This year so far: %s through %s." % (
            _row_return(current_row), _date_text(current_row["exit_trade_date"])))
    if not [fact for fact in facts if fact != month_note]:
        return _boundary(
            "%s does not have enough completed %s years in TradeWave, so I have not "
            "changed the chart." % (html.escape(symbol), html.escape(name)))

    definition = str(period.get("definition") or spec["definition"]).strip()
    source = str(period.get("source") or spec["source"]).strip()
    how = "%s (%s). Each bar is one year, measured on its own trading days." % (
        definition.rstrip("."), source)
    if condition is not None:
        how += " Only the years when %s was %s are shown." % (
            condition["month_name"], "down" if lead_in == "down" else "up")
    parts = {
        "format": "A",
        "lead": _status_lead(spec, period),
        "facts": " ".join(facts),
        "how": how,
        "disclaimer": FORMAT_A_PATTERN_DISCLAIMER,
    }
    reply = reply_with_parts(parts)
    if reply is None:
        reply = "<b>%s</b><br>%s<br>%s" % tuple(
            html.escape(value) for value in (parts["lead"], parts["facts"], how))
    return {"reply": reply, "spec": view}
