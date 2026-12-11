"""Tara -> v1 API gateway client (Phase 1: read-client).

The in-product assistant ("Tara", chatbot.py) calls the SAME public v1 gateway the API +
MCP server use, so the numbers it narrates are the gateway's server-composed PatternCards -
one source of truth, derived-data only, same disclaimer. See docs/TARA_GATEWAY_INTEGRATION.md.

Auth (metering option A): Tara authenticates with the internal 'chatbot' service key
(config.TARA_GATEWAY_KEY) and passes the END USER's web id as X-TW-On-Behalf-Of, so the
gateway meters ML / rate / usage PER WEB USER against the chatbot tier's own quota (the
delegated principal is 'cb:'-namespaced server-side, separate from the API ML bucket).

Fail-soft: a gateway hiccup returns an {'error': ...} dict the model can narrate around -
it must never raise into the chat handler. When the gateway is not configured (no URL/key),
TARA_TOOLS_ENABLED is False and chatbot.py falls back to the plain no-tools chat.
"""
import concurrent.futures
import datetime
import html
import json
import logging
import re
import sys
import uuid
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from pooled_http import http as requests

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
import config
from opportunity_table_target import locked_chart_start_date

from featured_patterns import (
    HUNDRED_YEAR_DISPLAY_DAYS,
    hundred_year_end_date,
    hundred_year_occurrence_start,
    hundred_year_occurrence_status,
)
import named_periods

from AI_tools_appserver import AnthropicConfigurationError, send_claude_messages
from tara_runtime_policy import CLAUDE_EFFORT
from tara_draft_lead import compose as compose_lead, validate_lead
from tara_reply_parts import reply_with_parts
from openai_tools_appserver import (
    OpenAIAPIError,
    OpenAIConfigurationError,
    build_responses_input,
    decode_function_arguments,
    function_calls,
    prompt_cache_key,
    response_text,
    send_openai_response,
)

log = logging.getLogger("tara_gateway")

GATEWAY_URL = (config.TARA_GATEWAY_URL or "").rstrip("/")
SERVICE_KEY = config.TARA_GATEWAY_KEY or ""
TARA_TOOLS_ENABLED = bool(GATEWAY_URL and SERVICE_KEY)

_MAX_TOOL_ROUNDS = 4          # cap the agentic loop (each round = one gateway fan-out)
_TOOL_RESULT_CAP = 6000       # chars per tool result fed back to the model


# ---------------------------------------------------------------------------
# Tool schemas (Anthropic tool-use). A lean, opinionated set of the flagships so
# Haiku routes cleanly; descriptions tell it to ground every claim in a tool result.
# ---------------------------------------------------------------------------
TOOLS = [
    {
        "name": "find_best_opportunities",
        "description": (
            "Screen the markets for seasonal RESEARCH CANDIDATES right now, ranked by "
            "Sharpe unless rank_by says otherwise. Use this for 'anything good in <market>', "
            "'best setups this month', and explicit stock/ETF opportunity screens. It returns "
            "historical evidence for comparison; it does not determine what a person should "
            "buy or trade. AI SCORES: when the user asks to rank or filter by AIS, AI Win% "
            "(AI probability), PredR (predicted return/profit) or 'AI ranked', pass rank_by "
            "and/or min_ai_win_prob/min_pred_return. Each returned row then carries an 'ai' "
            "block when TradeWave scored it (eligible plan, US stocks/ETFs, 10-90 day windows "
            "entering within five days). The result's 'ai_scores' field says whether AI values "
            "were delivered; when it says they were not, tell the user so and NEVER present the "
            "historical average return as a predicted return."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "markets": {"type": "string", "description": "for a 'which <group> stocks' screen pass the SINGLE market id of that group (NASDAQ 100=1, Dow 30=0; NASDAQ 100 is not a technology-sector universe); comma list of names/ids '0'..'16' for a multi-market scan; omit for all in scope"},
                "window": {"type": "string", "description": "ENTRY-date window: 'now' | 'next_2_weeks' | 'next_month' | 'YYYY-MM-DD..YYYY-MM-DD'. For 'which stocks rise in <month/period>' pass that period's dates here AND max_days = the period's length, so the results are windows inside the period rather than long holds that only start in it"},
                "direction": {"type": "string", "enum": ["long", "short"]},
                "min_win_rate": {"type": "number", "description": "0..1"},
                "min_days": {"type": "integer"}, "max_days": {"type": "integer"},
                "min_avg_return": {"type": "number", "description": "percent, e.g. 5 = 5%"},
                "min_sharpe": {"type": "number"},
                "pe_cycle": {"type": "string", "enum": ["consecutive", "pe"]},
                "years": {"type": "integer", "description": "lookback 1-99 (default 10)"},
                "min_winning_years": {"type": "integer"},
                "limit": {"type": "integer"},
                "rank_by": {
                    "type": "string",
                    "enum": ["sharpe", "win_rate", "avg_return", "ai_win_prob", "ais", "pred_return"],
                    "description": "ranking key; ai_win_prob = AI Win%, ais = AI Score, pred_return = PredR",
                },
                "min_ai_win_prob": {"type": "number", "description": "0..1 minimum AI Win%"},
                "min_pred_return": {"type": "number", "description": "percent, minimum PredR (AI predicted return)"},
            },
        },
    },
    {
        "name": "analyze_symbol",
        "description": (
            "Deep-dive ONE user-selected symbol into a PatternCard with its historical "
            "receipts plus other setups. Pin a specific setup with entry_date (+days_out) "
            "or a period preset; pe_cycle/years are the lookback knobs. Use for 'analyze GLD', "
            "'is AAPL seasonal now', 'explain this pattern over 20 years'. For recurring "
            "weakness, set direction=short and describe the result as a weak-period study, "
            "never as a sell or short recommendation. For 'the next N days/weeks' or 'from today' "
            "pass entry_date=TODAY (see TODAY in the live context) and days_out=N calendar days; "
            "for a named month/quarter/season pass period=. Always pass years= when the user "
            "names a lookback. A bare US ticker reads as its US listing; pass market only when "
            "the user names an exchange or country. Gold: XAUUSD is spot gold (Forex), GC is "
            "COMEX gold futures, GLD is the gold ETF; a bare XAU means spot gold. When the "
            "result carries 'detector_note' or 'symbol_note', say that note first."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "market": {"type": "string", "description": "market id '0'..'16'; optional if the symbol is unique"},
                "direction": {"type": "string", "enum": ["long", "short"]},
                "days_out": {"type": "integer"},
                "entry_date": {"type": "string", "description": "YYYY-MM-DD - pin THIS exact setup"},
                "pe_cycle": {"type": "string", "enum": ["consecutive", "pe", "pe0", "pe1", "pe2", "pe3"],
                             "description": "consecutive = all years; pe = this year's cycle position; "
                                            "pe0 election, pe1 post-election, pe2 midterm, pe3 "
                                            "pre-election years. pe0-pe3 need entry_date or period."},
                "years": {"type": "integer"},
                "period": {"type": "string", "description": "jan..dec | q1..q4 | spring|summer|fall|winter | ytd|year_end|buy_hold"},
                "reverse": {"type": "boolean"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "get_symbol_patterns",
        "description": (
            "A security's TOP seasonal patterns across the whole year, ranked by Sharpe (the "
            "wave-viewer pattern dropdown). Use for 'what are GLD's best windows', 'show me all "
            "of AAPL's seasonal patterns'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "market": {"type": "string"},
                "pe_cycle": {"type": "string", "enum": ["consecutive", "pe"]},
                "years": {"type": "integer"},
                "min_days": {"type": "integer"}, "max_days": {"type": "integer"},
                "min_sharpe": {"type": "number"},
            },
            "required": ["symbol", "market"],
        },
    },
    {
        "name": "explain_pick",
        "description": (
            "Today's AI daily pick as a full PatternCard WITH its live forward-tested track "
            "record (made in advance, scored later - real out-of-sample proof, not a backtest). "
            "Use for 'today's pick', 'what is the AI recommending', 'does this actually work'."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "update_view",
        "description": (
            "DRIVE THE WAVE-VIEWER: load a symbol/setup or change a knob so the user actually "
            "SEES it on screen, instead of telling them where to click. Call this when the user "
            "says show me / load / pull up / open / change the years / switch to the PE cycle, "
            "asks to show/hide the MFE or MAE overlays, or asks to show the Trend Chart, "
            "Pattern Stats, AI Scores, or Price Chart in the lower carousel. It can also show or hide the global "
            "guidance tooltips. "
            "Pass concrete fields. To show a date-range PRESET (a month/quarter/season), FIRST "
            "call analyze_symbol with period= to get the resolved entry_date + days_out, THEN "
            "pass those here. Usually pair this with a read tool so you can also narrate the setup."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "description": "resource id '0'..'16' of the security's market"},
                "symbol": {"type": "string"},
                "entry_date": {"type": "string", "description": "YYYY-MM-DD"},
                "days_out": {"type": "integer", "description": "1-367"},
                "years": {"type": "integer", "description": "lookback 1-99"},
                "pe_cycle": {"type": "string", "enum": ["consecutive", "pe0", "pe1", "pe2", "pe3"],
                             "description": "wave-viewer cycle selector; consecutive = normal years"},
                "show_mfe": {"type": "boolean", "description": "show/hide the best-move MFE overlay"},
                "show_mae": {"type": "boolean", "description": "show/hide the worst-move MAE overlay"},
                "show_tooltips": {
                    "type": "boolean",
                    "description": "show/hide TradeWave guidance tooltips across the UI",
                },
                "bottom_slide": {
                    "type": "string",
                    "enum": ["trend_chart", "wave_stats", "ai_scores", "price_chart"],
                    "description": "lower carousel panel to display",
                },
            },
        },
    },
]

# tool name -> (gateway path template, allowed query params). {symbol} is URL-encoded.
_ALLOWED = {
    "find_best_opportunities": ("/scan", [
        "markets", "window", "direction", "min_win_rate", "min_days", "max_days",
        "min_avg_return", "min_sharpe", "pe_cycle", "years", "min_winning_years", "limit",
        "rank_by"]),
    "analyze_symbol": ("/analyze/{symbol}", [
        "market", "direction", "days_out", "entry_date", "pe_cycle", "years", "period", "reverse"]),
    "get_symbol_patterns": ("/securities/{symbol}/patterns", [
        "market", "pe_cycle", "years", "min_days", "max_days", "min_sharpe"]),
    "explain_pick": ("/daily-pick", []),
}


def _get(path, params, user_id):
    """GET the gateway as the chatbot principal, acting for `user_id`. Returns parsed JSON
    or a narration-safe {'error': ...} dict - never raises."""
    if not TARA_TOOLS_ENABLED:
        return {"error": "gateway not configured"}
    headers = {"Authorization": "Bearer " + SERVICE_KEY}
    if user_id:
        headers["X-TW-On-Behalf-Of"] = str(user_id)
    clean = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    try:
        # Short read timeout: a slow gateway must fail fast so the tool loop narrates around
        # it rather than stacking latency behind the Anthropic call (each round can repeat).
        r = requests.get(GATEWAY_URL + path, params=clean, headers=headers, timeout=(5, 20))
    except requests.RequestException as e:
        log.warning("tara gateway GET %s failed: %s", path, e)
        return {"error": "gateway unreachable"}
    if r.status_code != 200:
        failure = {"error": "gateway %s" % r.status_code}
        try:
            detail = r.json().get("error")
        except (AttributeError, ValueError):
            detail = None
        if isinstance(detail, dict):
            # The gateway's code/message distinguish "no detected setup enters today"
            # from an outage; without them every failure read as "could not retrieve".
            if detail.get("code"):
                failure["code"] = str(detail["code"])[:40]
            if detail.get("message"):
                failure["message"] = str(detail["message"])[:300]
        return failure
    try:
        return r.json()
    except ValueError:
        return {"error": "gateway returned non-JSON"}


def run_tool(name, tool_input, user_id):
    """Dispatch one tool_use to the gateway. Allowlisted path + params only."""
    spec = _ALLOWED.get(name)
    if not spec:
        return {"error": "unknown tool: %s" % name}
    path_tpl, allowed = spec
    tool_input = tool_input or {}
    path = path_tpl
    if "{symbol}" in path_tpl:
        sym = tool_input.get("symbol")
        if not sym:
            return {"error": "symbol is required"}
        path = path_tpl.replace("{symbol}", quote(str(sym), safe=""))
    params = {k: tool_input.get(k) for k in allowed if k in tool_input}
    return _get(path, params, user_id)


# Trimming a too-large tool result. We must NEVER raw-slice json.dumps(...) - that emits
# malformed JSON to the model. Instead cap list fields + drop the heaviest nested card fields,
# always re-serializing to VALID JSON (last resort = a valid 'too large' stub).
_LIST_KEYS = ("cards", "opportunities", "patterns", "other_setups", "results")
_HEAVY_CARD_KEYS = ("receipts", "next_step", "edge_basis", "disclaimer")
_LIST_CAP = 8


def _slim(item):
    if not isinstance(item, dict):
        return item
    return {k: v for k, v in item.items() if k not in _HEAVY_CARD_KEYS}


def _mini(item):
    """Tiniest usable shape of a card/row - enough to NAME and rank a result. Used as the
    last-resort trim so the model ALWAYS gets real named entries to answer with, never a
    content-free 'too large' (which makes it bail to manual click-instructions). Handles both
    a flat table-row and a nested card (stats/setup may be top-level or nested)."""
    if not isinstance(item, dict):
        return item
    st = item.get("stats") if isinstance(item.get("stats"), dict) else item
    setup = item.get("setup") if isinstance(item.get("setup"), dict) else item
    out = {}
    for k in ("rank", "symbol", "direction", "bias", "headline"):
        if item.get(k) is not None:
            out[k] = item[k]
    for k in (
        "historical_win_rate",
        "sharpe_ratio",
        "sharpe_ratio_mfe",
        "avg_return_pct",
        "years",
    ):
        if st.get(k) is not None:
            out[k] = st[k]
    for k in ("entry_date", "hold_days"):
        if setup.get(k) is not None:
            out[k] = setup[k]
    if isinstance(item.get("ai"), dict):
        out["ai"] = item["ai"]                  # TradeWave's own AI values for this row
    return out


# Result-level notices that change how the rows must be described. They survive every
# trimming step: dropping them is how a substitution becomes silent.
_RESULT_NOTICE_KEYS = ("ai_scores", "threshold_adjusted", "detector_note", "symbol_note", "read_note",
                       "pattern_list_note", "date_lock_note", "lookback_note")


# Tara (the in-app BRIEF assistant) receives the SAME gateway PatternCards as the public
# API/MCP research consumers, but she must narrate a one-line headline, not the research
# scaffolding (extend_research / suggested_checks / receipts / ml / alignment / median+stddev).
# Strip those heavy fields from every read-tool result she gets so the model surfaces the
# pre-composed `headline` + symbol instead of reciting checklists. (Tara-peak loop 2026-06-21)
_BRIEF_DROP = ("extend_research", "receipts", "next_step", "edge_basis", "edge_score",
               "alignment", "verdict", "ml", "tier_notes", "rank", "disclaimer", "bias",
               "blind_to", "suggested_checks", "synthesis_rule", "loop_back")
_BRIEF_STATS = (
    "historical_win_rate",
    "sharpe_ratio",
    "sharpe_ratio_mfe",
    "avg_return_pct",
    "years",
)
_BRIEF_SETUP = ("entry_date", "exit_date", "hold_days", "entry_window")


def _brief_card(c):
    if not isinstance(c, dict):
        return c
    # Keep a compact, direction-aware gain/loss record before dropping the
    # heavyweight receipts block. Discovery users need to see that a positive
    # average still contained losing years; hiding this would turn a research
    # screen into an overly promotional ranking.
    receipts = c.get("receipts") if isinstance(c.get("receipts"), dict) else {}
    history = {
        k: receipts[k]
        for k in ("years_tested", "wins", "losses", "best_year", "worst_year")
        if receipts.get(k) is not None
    }
    out = {k: v for k, v in c.items() if k not in _BRIEF_DROP}
    if history:
        out["history"] = history
    if isinstance(out.get("stats"), dict):
        out["stats"] = {k: v for k, v in out["stats"].items() if k in _BRIEF_STATS}
    if isinstance(out.get("setup"), dict):
        out["setup"] = {k: v for k, v in out["setup"].items() if k in _BRIEF_SETUP}
    return out


_TRACK_RECORD_KEYS = ("count", "judged_count", "pending_count", "win_count", "win_rate",
                      "avg_return_pct", "note")


def _briefify(out):
    """Reduce a gateway read-tool result to the BRIEF shape Tara should narrate: keep
    symbol + headline + slim setup + key stats; drop the research-agent scaffolding and the
    bulky forward-record/view blobs. Tara is the brief in-app assistant, NOT the research API."""
    if not isinstance(out, dict):
        return out
    t = {k: v for k, v in out.items() if k not in ("track_record", "view", "as_of", "featured_date")}
    # The daily pick's LIVE forward-tested record is engine-provided evidence the user
    # asks about ("does the pick work?"); keep its summary figures, never the raw blob.
    record = out.get("track_record")
    if isinstance(record, dict):
        live = {key: record[key] for key in _TRACK_RECORD_KEYS if record.get(key) is not None}
        if live.get("judged_count") or live.get("count"):
            t["live_track_record"] = live
    if isinstance(t.get("card"), dict):
        t["card"] = _brief_card(t["card"])
    if "symbol" in t and "headline" in t:          # the result itself IS a card
        t = _brief_card(t)
    for k in _LIST_KEYS:                            # list of cards/rows (scan / patterns / other_setups)
        if isinstance(t.get(k), list):
            t[k] = [_brief_card(it) for it in t[k]]
    return t


def _bounded_json(out):
    """Serialize a tool result to VALID JSON within _TOOL_RESULT_CAP."""
    s = json.dumps(out)
    if len(s) <= _TOOL_RESULT_CAP:
        return s
    if isinstance(out, dict):
        t = dict(out)
        for k in _LIST_KEYS:                       # cap long lists, note what was dropped
            v = t.get(k)
            if isinstance(v, list) and len(v) > _LIST_CAP:
                t[k] = v[:_LIST_CAP]
                t["_truncated"] = "showing first %d of %d %s" % (_LIST_CAP, len(v), k)
        for k in _LIST_KEYS:                        # drop heavy nested fields from list items
            if isinstance(t.get(k), list):
                t[k] = [_slim(it) for it in t[k]]
        if isinstance(t.get("card"), dict):         # and from a single deep-dive card
            t["card"] = _slim(t["card"])
        s = json.dumps(t)
        if len(s) <= _TOOL_RESULT_CAP:
            return s
        # STILL too large: keep the TOP entries in a MINIMAL shape so the model can always
        # NAME and rank real results and tell the user "more are in the table", instead of a
        # content-free 'too large' that makes it fall back to manual click-instructions.
        for k in _LIST_KEYS:
            v = out.get(k)
            if isinstance(v, list) and v:
                for n in (_LIST_CAP, 5, 3):
                    mini = {k: [_mini(it) for it in v[:n]],
                            "_truncated": ("showing the top %d of %d - more are in the "
                                           "opportunity table" % (min(n, len(v)), len(v)))}
                    for notice in _RESULT_NOTICE_KEYS:
                        if out.get(notice) is not None:
                            mini[notice] = out[notice]
                    s = json.dumps(mini)
                    if len(s) <= _TOOL_RESULT_CAP:
                        return s
    return json.dumps({"error": "result too large to include in full",
                       "note": "narrow the request to one market or a specific symbol"})


# ---- update_view: validate the model's requested wave-viewer ViewSpec (Phase 2 actuation) ----
# Allowlist + range-check every field server-side before it can become a client action. The
# client re-validates too (defense in depth). Only these fields can ever drive the UI.
_VS_SYMBOL_RE = re.compile(r"^[A-Za-z0-9.\-]{1,15}$")
_VS_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VS_MARKETS = {str(i) for i in range(17) if i not in (14, 15)}   # 14/15 (Korea) removed; never renumber
_VS_PE = {"consecutive": "cons", "cons": "cons", "pe0": "pe0", "pe1": "pe1", "pe2": "pe2", "pe3": "pe3"}
_VS_BOTTOM_SLIDES = {"trend_chart", "wave_stats", "ai_scores", "price_chart"}
_VS_FIELDS = {
    "symbol", "market", "entry_date", "days_out", "years", "pe_cycle",
    "show_mfe", "show_mae", "show_tooltips", "bottom_slide", "published_list",
    "named_period", "lead_in", "lead_month",
}
# A named period (TW-TASK-0043) is loaded only by Tara's deterministic named-period command,
# never by the model's update_view tool: the tool keeps its original field list.
_VS_MODEL_FIELDS = _VS_FIELDS - {"named_period", "lead_in", "lead_month"}
_VS_NAMED_PERIOD_FIELDS = {"named_period", "market", "symbol", "years", "lead_in", "lead_month"}
_VS_LEAD_IN = {"up", "down"}
_VS_NAMED_PERIOD_ID_RE = re.compile(r"^[a-z0-9_]{1,40}$")


def _validate_named_period_spec(spec):
    """A named-period view: {named_period, market, symbol[, years][, lead_in]} and nothing
    else. lead_in ('up' / 'down', phase 4) keeps only the seasons whose lead-in month rose or
    fell."""

    if set(spec) - _VS_NAMED_PERIOD_FIELDS or not {"named_period", "market", "symbol"} <= set(spec):
        return {}
    period_id = spec.get("named_period")
    if not (isinstance(period_id, str) and _VS_NAMED_PERIOD_ID_RE.fullmatch(period_id)
            and named_periods.get_period(period_id) is not None):
        return {}
    sym = spec.get("symbol")
    if not (isinstance(sym, str) and _VS_SYMBOL_RE.fullmatch(sym)):
        return {}
    mk = spec.get("market")
    if mk is None or str(mk) not in _VS_MARKETS:
        return {}
    out = {"named_period": period_id, "market": str(mk), "symbol": sym.upper()}
    if "years" in spec:
        yr = spec.get("years")
        if not (isinstance(yr, int) and not isinstance(yr, bool) and 1 <= yr <= 99):
            return {}
        out["years"] = yr
    if "lead_in" in spec:
        if spec.get("lead_in") not in _VS_LEAD_IN:
            return {}
        out["lead_in"] = spec["lead_in"]
    if "lead_month" in spec:
        # The condition month (1-12) when it is not the period's own lead-in month.
        lm = spec.get("lead_month")
        if ("lead_in" not in out or not isinstance(lm, int) or isinstance(lm, bool)
                or not 1 <= lm <= 12):
            return {}
        out["lead_month"] = lm
    return out


def _confirmed_view_setup(current_view):
    """Return the exact setup whose primary and trend charts both succeeded."""
    current = current_view or {}
    if not isinstance(current, dict) or current.get("view_ready") is not True:
        return None
    symbol = current.get("symbol")
    market = current.get("market")
    entry_date = current.get("entry_date") or current.get("start_date")
    days_out = current.get("days_out")
    if not (
        isinstance(symbol, str)
        and _VS_SYMBOL_RE.fullmatch(symbol)
        and market is not None
        and str(market) in _VS_MARKETS
        and isinstance(entry_date, str)
        and _VS_DATE_RE.fullmatch(entry_date)
        and not isinstance(days_out, bool)
    ):
        return None
    try:
        datetime.datetime.strptime(entry_date, "%Y-%m-%d")
        parsed_days = int(days_out)
    except (TypeError, ValueError):
        return None
    if not 1 <= parsed_days <= 367:
        return None
    return {
        "symbol": symbol.upper(),
        "market": str(market),
        "entry_date": entry_date,
        "days_out": parsed_days,
    }


def _validate_view_spec(spec, current_view=None):
    """Validate one ViewSpec atomically; return {} when any field is invalid.

    Applying only a valid subset can produce a different chart than Tara
    described. A new setup therefore requires its full symbol, market, entry
    date, and duration. A partial symbol refresh is allowed only for an exact
    browser-confirmed view.
    """
    if not isinstance(spec, dict) or not spec or set(spec) - _VS_FIELDS:
        return {}
    if "named_period" in spec:
        return _validate_named_period_spec(spec)
    if "lead_in" in spec or "lead_month" in spec:
        return {}   # a lead-in condition exists only on a named-period view
    out = {}
    if "symbol" in spec:
        sym = spec.get("symbol")
        if not (isinstance(sym, str) and _VS_SYMBOL_RE.fullmatch(sym)):
            return {}
        out["symbol"] = sym.upper()
    if "market" in spec:
        mk = spec.get("market")
        if mk is None or str(mk) not in _VS_MARKETS:
            return {}
        out["market"] = str(mk)
    if "entry_date" in spec:
        ed = spec.get("entry_date")
        if not (isinstance(ed, str) and _VS_DATE_RE.fullmatch(ed)):
            return {}
        try:
            datetime.datetime.strptime(ed, "%Y-%m-%d")
            out["entry_date"] = ed
        except ValueError:
            return {}
    if "days_out" in spec:
        do = spec.get("days_out")
        if not (isinstance(do, int) and not isinstance(do, bool) and 1 <= do <= 367):
            return {}
        out["days_out"] = do
    if "years" in spec:
        yr = spec.get("years")
        if not (isinstance(yr, int) and not isinstance(yr, bool) and 1 <= yr <= 99):
            return {}
        out["years"] = yr
    if "pe_cycle" in spec:
        pe = spec.get("pe_cycle")
        if not (isinstance(pe, str) and pe.lower() in _VS_PE):
            return {}
        out["pe_cycle"] = _VS_PE[pe.lower()]
    for field in ("show_mfe", "show_mae", "show_tooltips"):
        if field in spec:
            value = spec.get(field)
            if not isinstance(value, bool):
                return {}
            out[field] = value
    if "bottom_slide" in spec:
        bottom_slide = spec.get("bottom_slide")
        if not (isinstance(bottom_slide, str) and bottom_slide in _VS_BOTTOM_SLIDES):
            return {}
        out["bottom_slide"] = bottom_slide

    if "published_list" in spec:
        name = spec.get("published_list")
        if (not isinstance(name, str) or not re.fullmatch(r"[ -~]{1,120}", name)
                or name != name.strip() or set(spec) != {"market", "published_list"}):
            return {}
        out["published_list"] = name

    has_entry = "entry_date" in out
    has_days = "days_out" in out
    if has_entry != has_days:
        # A duration-only command is an explicit viewer knob. A date without
        # duration, or a partial symbol setup, could silently combine with stale
        # browser state and is therefore rejected.
        if has_entry or "symbol" in out:
            return {}
    if has_entry and "symbol" not in out:
        return {}
    if out.get("symbol"):
        confirmed_setup = _confirmed_view_setup(current_view)
        setup_is_current = (
            not (has_entry and has_days)
            or (
                confirmed_setup is not None
                and out["entry_date"] == confirmed_setup["entry_date"]
                and out["days_out"] == confirmed_setup["days_out"]
            )
        )
        can_refresh_confirmed_setup = (
            confirmed_setup is not None
            and out["symbol"] == confirmed_setup["symbol"]
            and setup_is_current
            and (
                "market" not in out
                or out["market"] == confirmed_setup["market"]
            )
        )
        if not can_refresh_confirmed_setup:
            if not (has_entry and has_days and "market" in out):
                return {}
    return out


def _view_action(spec):
    """Build a server-validated client action with a correlation id."""
    return {
        "action_id": uuid.uuid4().hex,
        "type": "set_view",
        "status": "validated",
        "spec": spec,
    }


def _queue_view_action(actions, spec):
    """Append a ViewSpec once and return the canonical queued action."""
    for action in actions:
        if action.get("type") == "set_view" and action.get("spec") == spec:
            return action
    action = _view_action(spec)
    actions.append(action)
    return action


def _view_actions_conflict(actions):
    """Return True when one turn requests two values for the same view field."""
    merged = {}
    for action in actions:
        if action.get("type") != "set_view" or not isinstance(action.get("spec"), dict):
            continue
        for key, value in action["spec"].items():
            if key in merged and merged[key] != value:
                return True
            merged[key] = value
    return False


def _card_market_id(card):
    if not isinstance(card, dict):
        return ""
    market = card.get("market")
    if isinstance(market, dict):
        market = market.get("id")
    if market not in (None, "") and str(market) in _VS_MARKETS:
        return str(market)
    wave_viewer = card.get("wave_viewer")
    pattern = wave_viewer.get("pattern") if isinstance(wave_viewer, dict) else None
    if isinstance(pattern, dict) and str(pattern.get("market_id")) in _VS_MARKETS:
        return str(pattern["market_id"])
    return ""


def _view_spec_is_grounded(spec, card_list, current_view=None):
    """Bind a chart setup action to confirmed context or this turn's read result."""
    if not spec.get("symbol"):
        return set(spec).issubset({
            "market", "days_out", "years", "pe_cycle", "show_mfe", "show_mae",
            "show_tooltips", "bottom_slide",
        })
    confirmed_setup = _confirmed_view_setup(current_view)
    exact_confirmed = (
        confirmed_setup is not None
        and spec["symbol"] == confirmed_setup["symbol"]
        and ("market" not in spec or spec["market"] == confirmed_setup["market"])
        and (
            "entry_date" not in spec
            or (
                spec.get("entry_date") == confirmed_setup["entry_date"]
                and spec.get("days_out") == confirmed_setup["days_out"]
            )
        )
    )
    if exact_confirmed:
        return True

    for card in card_list or []:
        setup = card.get("setup") if isinstance(card, dict) else None
        if not isinstance(setup, dict):
            setup = card if isinstance(card, dict) else {}
        try:
            setup_days = (
                setup.get("hold_days")
                if setup.get("hold_days") is not None
                else setup.get("days_out")
            )
            hold_days = int(setup_days)
        except (TypeError, ValueError):
            continue
        if (
            str(card.get("symbol") or "").upper() == spec.get("symbol")
            and setup.get("entry_date") == spec.get("entry_date")
            and hold_days == spec.get("days_out")
            and _card_market_id(card) == spec.get("market")
        ):
            return True
    return False


def _text_of(blocks):
    return "".join(
        b.get("text", "")
        for b in (blocks or [])
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
    ).strip()


# A model occasionally prints another provider's XML-like function-call
# notation instead of returning Anthropic's native tool_use blocks. That text
# is never executable and must never reach the browser as if it were an answer.
_INTERNAL_TOOL_MARKUP_RE = re.compile(
    r"<\s*/?\s*(?:function_calls?|invoke|parameter)\b",
    re.IGNORECASE,
)
_VIEW_COMPLETION_RE = re.compile(
    r"(?:"
    r"\b(?:is|are|was|were|has\s+been)\s+(?:already\s+|now\s+)?loaded\b"
    r"|\b(?:i(?:'ve|\s+have)?|we(?:'ve|\s+have)?)\s+loaded\b"
    r"|\b(?-i:[A-Z][A-Z0-9.\-]{0,14})\s+(?:has\s+)?loaded\s+successfully\b"
    r"|\bloaded\s+(?:on|in|into)\s+(?:the|your)\s+(?:chart|viewer|screen)\b"
    r"|^\s*loaded[.!]?\s*$"
    r"|\breloaded\b"
    r"|\breload\s+(?:is\s+)?complete\b"
    r"|\b[A-Za-z0-9.\-]{1,15}\s+is\s+(?:now\s+)?on\s+(?:the|your)\s+(?:chart|viewer|screen)\b"
    r"|\b[A-Za-z0-9.\-]{1,15}\s+is\s+(?:now\s+)?(?:displayed|shown|showing)\s+"
    r"(?:on|in)\s+(?:the|your)\s+(?:chart|viewer|screen)\b"
    r"|\b(?:chart|viewer|screen)\s+(?:now\s+)?(?:shows|displays)\b"
    r"|\b(?:the\s+)?(?:chart|view|viewer|screen)\s+is\s+(?:now\s+)?showing\b"
    r"|\b(?:the\s+)?(?:chart|viewer|screen)\s+(?:now\s+)?contains\b"
    r"|\b(?:the\s+)?(?:chart|view|viewer|screen)\s+(?:has|have)\s+been\s+"
    r"(?:updated|changed|switched)\b"
    r"|\b(?:the\s+)?(?:chart|view|viewer|screen)\s+(?:has|have)\s+refreshed\b"
    r"|\b(?:i(?:'ve|\s+have)?|we(?:'ve|\s+have)?)\s+"
    r"(?:put|placed|opened|shown)\b.{0,50}\b(?:chart|viewer|screen)\b"
    r"|\b(?:i(?:'ve|\s+have)?|we(?:'ve|\s+have)?)\s+brought\s+up\s+"
    r"(?-i:[A-Z][A-Z0-9.\-]{0,14})\b"
    r"|\b(?:you(?:'re|\s+are)|we(?:'re|\s+are)|i(?:'m|\s+am))\s+"
    r"(?:now\s+)?viewing\b"
    r"|\b(?:chart|view|viewer|screen)\s+(?:is\s+)?(?:ready|updated|changed)\b"
    r"|\b(?:switched|updated|changed)\s+(?:the|your)\s+(?:chart|view|viewer)\b"
    r"|\b(?:i(?:'ve|\s+have)?|we(?:'ve|\s+have)?)\s+switched\s+to\s+"
    r"(?-i:[A-Z][A-Z0-9.\-]{0,14})\b"
    r"|^\s*done(?:\s*[-:–—].*)?[.!]?\s*$"
    r"|\b(?:i(?:'ve|\s+have)?|we(?:'ve|\s+have)?)\s+(?:also\s+|just\s+|now\s+)?queued\b"
    r")",
    re.IGNORECASE,
)
_VIEW_PROMISE_RE = re.compile(
    r"\b(?:"
    r"(?:i|we)\s*(?:'ll|’ll|\s+will|\s+(?:am|are)\s+going\s+to)\s+"
    r"(?:try\s+to\s+)?(?:load|reload|open|display|show|pull\s+up|bring\s+up)"
    r"|let\s+me\s+(?:load|reload|open|display|show|pull\s+up|bring\s+up)"
    r"|(?:loading|reloading|opening|displaying|pulling\s+up|bringing\s+up)\s+"
    r"(?:(?-i:[A-Z][A-Z0-9.\-]{0,14})|it|this|that|(?:the|your)\s+"
    r"(?:chart|view|viewer|screen))\b.{0,20}\bnow\b"
    r")\b",
    re.IGNORECASE,
)
_NEGATED_VIEW_COMPLETION_RE = re.compile(
    r"\b(?:"
    r"(?:i|we)\s+(?:haven't|have\s+not|didn't|did\s+not|won't|will\s+not)\s+"
    r"(?:load|loaded|reload|reloaded|change|changed|update|updated|switch|switched)"
    r"(?:\s+|.{0,25}\b)(?:the|your)?\s*(?:chart|view|viewer|screen)?"
    r"|(?:the\s+)?(?:chart|view|viewer|screen)\s+"
    r"(?:wasn't|was\s+not|isn't|is\s+not|hasn't\s+been|has\s+not\s+been)\s+"
    r"(?:loaded|reloaded|changed|updated|switched|refreshed|ready)"
    r")\b",
    re.IGNORECASE,
)
_ALREADY_LOADED_SYMBOL_RE = re.compile(
    r"\b([A-Za-z0-9.\-]{1,15})\s+is\s+already\s+loaded\b",
    re.IGNORECASE,
)
_VIEW_SYMBOL_TOKEN = (
    r"(?!(?:chart|graph|viewer|screen|trades?|picks?|ideas?|setups?|ones?)\b)"
    r"[A-Za-z][A-Za-z0-9.\-]{0,14}"
)
# Ordinary English words (and TradeWave UI nouns) that are never a ticker when the
# user types them in lower or sentence case. "show me my usage", "open settings" and
# "show me 100 year pattern" are not requests to chart MY, SETTINGS or ME. A token the
# user wrote in capitals inside mixed-case text ("show me ALL", "what about Z") is
# still accepted as a ticker; see _plausible_ticker_token.
_COMMON_ENGLISH_WORDS = frozenset("""
a about above account accounts across actual actually add after again against ago ai all
almost alone along already also always am among an analysis and annual another answer any
anyone anything are area around as ask at available average avg away back bad bar bars
based basic be bearish because been before being below best better between big bigger
biggest bill billing both bottom bullish but button buy by calendar call can cancel
cannot card cards chance change changes chart charts check choose click close column
columns come compare comparison could count current cycle daily data date dates day days
definition detail details did difference different do does doing done down download each
earnings easy either else end enough entry even ever every everything exact example
exit explain export far fast few field fields filter filters find first five fit fits
for four free from full gain gains get give go going good got graph great group guide
had hard has have he help her here high higher highest him his history hold holding
home how however i idea ideas if in index info information instead into is it its just
keep kind know last later latest least left less let like limit limits line lines list
lists little live long look loss losses lot low lower lowest made main make many market
markets max may maybe me mean means median menu might min mine more most much must my
name near need never new news next no none not nothing now number numbers of off often
ok okay old on once one ones only open option options or other others our out over
overview own page panel part past pattern patterns pe pick picks plan plans please
point popup portfolio possible predicted price prices pricing probability profit
profits projection quick rank ranking rate rates ratio read ready real really recent
record report reports rest result results return returns right risk row rows same
save say score scores screen search season seasonal seasonality second section see
seen sell set settings setup setups several sharpe she short should show side simple
since six size small so some someone something soon stat statistics stats step steps
still stock stocks stop strong such summary sure table take tell ten than that the
their them then there these they thing things think this those three through ticker
tickers time times tip tips to today together tomorrow too tool tools top total trade
trades trading trend trends trial try two type under until up upcoming upgrade us
usage use used user using value values very video view viewer want was watch watchlist
watchlists wave waves way we week weekly weeks well were what when where whether which
while who whole why will win window windows wins with within without won work works
worst would year yearly years yes yesterday yet you your yours
""".split())


def _plausible_ticker_token(token, text):
    """Whether one word of the user's message can be read as a ticker.

    Capitals inside mixed-case text are an explicit ticker ("show me ALL"). A word
    typed in lower or sentence case, or anything in an all-capitals message, is a
    ticker only when it is not an ordinary English word.
    """

    token = str(token or "")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9.\-]{0,14}", token):
        return False
    source = str(text or "")
    shouting = not re.search(r"[a-z]", source)
    if token.isupper() and not shouting and token != "I":
        return True                 # includes one-letter tickers: "show me A", "load F"
    return token.lower() not in _COMMON_ENGLISH_WORDS


_DIRECT_VIEW_REQUEST_RE = re.compile(
    r"(?:"
    r"\b(?:load|reload|pull\s+up)\b"
    r"|\b(?:show|open)\s+(?:me\s+)?(?:the\s+)?(?:another|something\s+good|"
    r"this\s+(?:setup|pattern)|that\s+(?:setup|pattern)|"
    r"(?!(?:how|what|why|where|guide|help|price|trend|bar|graph|chart|viewer)\b)"
    r"(?P<t1>[A-Za-z][A-Za-z0-9.\-]{0,14}))\b"
    r"|\bput\b.{0,40}\b(?:on|in)\s+(?:the|your)\s+(?:chart|viewer)\b"
    r"|\b(?:can|could|may)\s+i\s+(?:see|view)\s+(?:the\s+)?(?P<t2>"
    + _VIEW_SYMBOL_TOKEN +
    r")\b"
    r"|\bpull\s+(?:me\s+)?(?P<t3>"
    + _VIEW_SYMBOL_TOKEN +
    r")\s+up\b"
    r"|\bdisplay\s+(?:me\s+)?(?:the\s+)?(?P<t4>"
    + _VIEW_SYMBOL_TOKEN +
    r")\b"
    r"|\btake\s+me\s+to\s+(?:the\s+)?(?P<t5>"
    + _VIEW_SYMBOL_TOKEN +
    r")\b"
    r")",
    re.IGNORECASE,
)


def _direct_view_match_is_actionable(match, text):
    """A show/open/display match counts only when its object can be a symbol."""

    for name in ("t1", "t2", "t3", "t4", "t5"):
        token = match.group(name)
        if token is not None:
            return _plausible_ticker_token(token, text)
    return True


# Verbs that can only mean "change what is on the chart". "show", "open", "see" and
# "display" also introduce ordinary questions, so a clean prose answer to them is not
# a failed chart action (see _soft_view_request_answered).
_HARD_VIEW_VERB_RE = re.compile(
    r"\b(?:load|reload|pull\s+(?:\w+\s+)?up|put|switch|change|set|chart\s+it)\b",
    re.IGNORECASE,
)
_VIEW_KNOB_REQUEST_RE = re.compile(
    r"\b(?:switch|change|set)\b.{0,50}\b(?:years?|lookback|pe(?:\s+cycle)?|"
    r"market|group|nasdaq|dow|s&p|etf|futures?|crypto|forex)\b",
    re.IGNORECASE,
)
_NEGATED_VIEW_REQUEST_RE = re.compile(
    r"\b(?:do\s+not|don't|dont|never|no\s+need\s+to|"
    r"not\s+want(?:\s+you)?\s+to|without|avoid|stop)\b.{0,45}?"
    r"\b(?:load(?:ed|ing)?|reload(?:ed|ing)?|display(?:ed|ing)?|"
    r"show(?:n|ed|ing)?|open(?:ed|ing)?|pull\s+up|switch(?:ed|ing)?|"
    r"change(?:d|ing)?|put)\b",
    re.IGNORECASE,
)
_DIAGNOSTIC_VIEW_REQUEST_RE = re.compile(
    # (a) "why didn't / doesn't / failed to ..." - something did not happen
    r"\b(?:why|how)\b"
    r"(?=[^;.!?]{0,100}\b(?:did(?:n't|\s+not)|does(?:n't|\s+not)|failed|"
    r"fail(?:ed|ure)?|not\s+load|wasn't|was\s+not)\b)"
    r"[^;.!?]{0,140}"
    # (b) "why did that change / why does it show 9" - something DID happen and the user
    #     wants it EXPLAINED. Without this the turn was classified as a view command that
    #     must emit a chart action; the model correctly emitted none, and the protocol
    #     guard then replaced the real answer with "I couldn't send the complete chart
    #     action" (2026-09-14 MSFT 20-years/PE+2 report).
    r"|\b(?:why|how\s+come)\b[^;.!?]{0,100}?"
    r"\b(?:chang(?:e|ed|ing)|switch(?:ed)?|drop(?:ped)?|reduc(?:e|ed)|"
    r"differ(?:ent|s)?|show(?:s|ing|n)?|display(?:s|ing|ed)?|becam?e|went)\b"
    r"[^;.!?]{0,140}"
    # (c) "which years are actually included" - an inventory question about current state
    r"|\bwhich\s+years?\b[^;.!?]{0,60}?\b(?:includ|cover|use|count)",
    re.IGNORECASE,
)
_AUTO_VIEW_REQUEST_RE = re.compile(
    r"(?:"
    r"\bwhat\s+should\s+i\s+(?:trade|buy|sell)\b"
    r"|\btoday(?:'s|\s+is)?\s+(?:ai\s+)?pick\b"
    r"|\b(?:best|top)\s+(?:trade|pick|one)\b"
    r"|\bshould\s+i\s+(?:trade|buy|sell)\s+[A-Za-z][A-Za-z0-9.\-]{0,14}\b"
    r"|\bis\s+[A-Za-z][A-Za-z0-9.\-]{0,14}\s+(?:a\s+)?(?:good\s+)?trade\b"
    r"|\bwhat\s+about\s+(?-i:[A-Z][A-Z0-9.\-]{0,14})\b"
    r"|\banaly[sz]e\s+(?-i:[A-Z][A-Z0-9.\-]{0,14})\b"
    r"|\bdoes\s+(?-i:[A-Z][A-Z0-9.\-]{0,14})\s+(?:actually\s+)?make\s+money\b"
    r"|\b(?:give|recommend)\s+me\s+(?:a|one)\s+trade\b"
    r")",
    re.IGNORECASE,
)
_PLURAL_TRADE_LIST_REQUEST_RE = re.compile(
    r"(?:"
    r"\b(?:show|give|list|rank|find)\s+(?:me\s+)?(?:only\s+)?(?:the\s+)?"
    r"(?:top\s+\d+(?:\s+(?:seasonal\s+)?(?:trades|setups|ideas|picks|ones|"
    r"trade\s+(?:setups|ideas|picks)))?"
    r"|(?:top|best|strongest|high(?:est)?[-\s]+win[-\s]+rate)"
    r"\s+(?:seasonal\s+)?(?:trades|setups|ideas|picks|ones|"
    r"trade\s+(?:setups|ideas|picks)))\b"
    r"|\b(?:what|which)\s+are\b.{0,35}\b"
    r"(?:best|top|strongest|high(?:est)?[-\s]+win[-\s]+rate)\b.{0,20}\b"
    r"(?:trades|setups|ideas|picks|ones|trade\s+(?:setups|ideas|picks))\b"
    r"|\b(?:best|top(?:\s+\d+)?|strongest|high(?:est)?[-\s]+win[-\s]+rate)"
    r"\s+(?:seasonal\s+)?(?:trades|setups|ideas|picks|ones|"
    r"trade\s+(?:setups|ideas|picks))\b"
    r"|\bonly\s+the\s+best\s+ones\b"
    r")",
    re.IGNORECASE,
)
_LIVE_TIME_CRITERION_RE = re.compile(
    r"\b(?:today|today's|todays|current|currently|live|right\s+now)\b",
    re.IGNORECASE,
)
_LIVE_MARKET_CRITERION_RE = re.compile(
    r"\b(?:intraday\s+)?volume\b"
    r"|\b(?:broad\s+)?market(?:'s)?\s+(?:trend|direction|regime|momentum)\b"
    r"|\b(?:trend|direction|regime|momentum)\s+(?:and|of|for|in)\s+(?:the\s+)?market\b",
    re.IGNORECASE,
)
_LIVE_DECISION_RE = re.compile(
    r"\b(?:best|highest|which|what|tell\s+me|should\s+i|"
    r"long\s+or\s+short|buy|sell|trade|stock|pick)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Investor discovery is deliberately separate from the legacy "single pick"
# path. An amount of money plus "what should I buy?" is a suitability question,
# not permission to turn the top Sharpe row into a personalized recommendation.
# The deterministic funnel is: horizon -> universe -> evidence shortlist -> the
# user's chosen symbol -> bullish/weak-period deep dive.
# ---------------------------------------------------------------------------
_BROAD_INVESTMENT_DISCOVERY_RE = re.compile(
    r"(?:"
    r"\bi\s+(?:have|got)\s+(?:about\s+)?\$?\s*[\d,.]+\b.{0,80}\b(?:invest|market|buy)\b"
    r"|\bi\s+(?:want|would\s+like|need)\s+to\s+(?:start\s+)?invest\b"
    r"|\b(?:how|where)\s+(?:do|can|should)\s+i\b.{0,40}\b"
    r"(?:invest|start|begin|pick|choose|decide|figure\s+out|know|find)\b.{0,50}\b"
    r"(?:invest|investment|stocks?|etfs?|securities|market|buy)\b"
    r"|\bwhat\s+should\s+i\s+(?:buy|invest\s+in)\b"
    r"|\bwhere\s+should\s+i\s+(?:put|invest)\b.{0,40}\b(?:money|cash|savings)\b"
    r"|\bhelp\s+me\b.{0,35}\b(?:start\s+)?invest(?:ing|ment)?\b"
    r"|\bnew\s+to\s+investing\b"
    r")",
    re.IGNORECASE,
)
_GENERIC_TRADE_DISCOVERY_RE = re.compile(
    r"(?:\bwhat\s+should\s+i\s+trade\b"
    r"|\b(?:give|recommend|find)\s+me\s+(?:a|one)\s+trade\b"
    r"|\bwhat(?:'s|\s+is)\s+good\s+to\s+trade\b)",
    re.IGNORECASE,
)
_SEASONAL_DISCOVERY_RE = re.compile(
    r"\b(?:seasonal(?:ity)?\s+(?:patterns?|setups?|screens?|candidates?|opportunit(?:y|ies))|"
    r"(?:find|show|screen|rank)\b.{0,35}\bseasonal(?:ity)?|"
    r"this\s+time\s+of\s+(?:the\s+)?year|"
    r"bullish\b.{0,35}\b(?:windows?|patterns?|opportunit(?:y|ies))|"
    r"historical\s+(?:windows?|patterns?)|"
    r"days?\s*(?:/|or|and)\s*weeks?|short[-\s]+term\s+trad|"
    r"opportunit(?:y|ies)\s+(?:now|today|this\s+month))\b",
    re.IGNORECASE,
)
_LONG_TERM_HORIZON_RE = re.compile(
    r"\b(?:long[-\s]+term|retire(?:ment)?|buy\s+and\s+hold|"
    r"hold\s+for\s+years?|for\s+the\s+next\s+\d+\s+years?)\b",
    re.IGNORECASE,
)
_SEASONAL_HORIZON_REPLY_RE = re.compile(
    r"^\s*(?:seasonal|short[-\s]+term|days?|weeks?|days?\s*(?:/|or|and)\s*weeks?|"
    r"seasonal\s+(?:trade|opportunit(?:y|ies)))\s*[.!]?\s*$",
    re.IGNORECASE,
)
_LONG_TERM_HORIZON_REPLY_RE = re.compile(
    r"^\s*(?:long|long[-\s]+term|years?|retirement|buy\s+and\s+hold)\s*[.!]?\s*$",
    re.IGNORECASE,
)
_ETF_UNIVERSE_RE = re.compile(r"\b(?:etfs?|exchange[-\s]+traded\s+funds?)\b", re.IGNORECASE)
_STOCK_UNIVERSE_RE = re.compile(
    r"\b(?:stocks?|equities|companies|s\s*&\s*p(?:\s+500)?|sp500)\b",
    re.IGNORECASE,
)
_WEAK_PERIOD_RE = re.compile(
    r"\b(?:weak(?:est|ness)?|bearish|downside\s+window|avoid\s+period|"
    r"bad\s+time|losing\s+period|exclude(?:d|\s+date)?\s+range)\b",
    re.IGNORECASE,
)
_EXCLUSION_STUDY_RE = re.compile(
    r"\b(?:exclude(?:d|\s+date)?\s+range|exclude\s+(?:this|the|current)\s+"
    r"(?:current\s+)?(?:date\s+)?range|date\s+range\s+exclusion)\b",
    re.IGNORECASE,
)
_BUY_HOLD_STUDY_RE = re.compile(
    r"(?:\b(?:how|what|show|explain|teach|walk)\b.{0,90}\b"
    r"buy\s*(?:&|and)\s*hold\b"
    r"|\bbuy\s*(?:&|and)\s*hold\b.{0,90}\b"
    r"(?:analysis|study|workflow|baseline|benchmark|compar|long[-\s]+term))",
    re.IGNORECASE,
)
_CAPABILITY_GUIDE_RE = re.compile(
    # "What can I do in the Analysis menu?" names one feature; the capability guide is for
    # the open question about Tara or TradeWave as a whole.
    r"(?:\bwhat\s+(?:can|should)\s+i\s+(?:ask|research|do)(?:\s+(?:tara|you))?"
    r"(?:\s+(?:with|on|in)\s+(?:tara|you|this|it|tradewave))?"
    r"(?:\s+(?:here|now|right\s+now|first|next|today))?\s*[?.!]*\s*$"
    r"|\bwhat\s+can\s+(?:tara|you)\s+(?:do|help\s+with)\b"
    r"|\bhow\s+can\s+(?:tara|you)\s+help\b"
    r"|\bshow\s+me\s+what\s+i\s+can\s+ask\b)",
    re.IGNORECASE,
)
_CONNECTED_AI_RE = re.compile(r"\b(?:chatgpt|claude|mcp|connector|api)\b", re.IGNORECASE)
# A definition, an explanation or a how-to about the product is a knowledge question even
# when it contains "seasonal pattern" or "stocks"; the investor funnel is for a person
# asking what to buy, trade or invest in.
_KNOWLEDGE_QUESTION_RE = re.compile(
    r"\b(?:mean|means|meaning|stand\s+for|definition|define)\b"
    r"|^\s*(?:so\s+|ok(?:ay)?\s+|and\s+)?what(?:'s|\s+is|\s+are)\s+(?:a|an|the)\b"
    r"|^\s*(?:so\s+|ok(?:ay)?\s+|and\s+)?how\s+(?:do|does)\b.{0,60}\bwork\b"
    r"|^\s*(?:so\s+|ok(?:ay)?\s+|and\s+)?how\s+(?:do|can|would)\s+i\s+"
    r"(?:see|view|make|get|filter|sort|show|hide|add|remove|delete|save|export|download|"
    r"change|set|switch|open|close|turn|enable|disable|zoom|select|load|use|find\s+the|"
    r"read|compare|create|edit|rename|reset|undo|print|share)\b",
    re.IGNORECASE,
)
_PERSONAL_ASK_RE = re.compile(
    r"\b(?:should\s+i|what\s+should\s+i|for\s+me|my\s+(?:money|savings|cash)|"
    r"i\s+(?:have|got)\s+\$?\s*[\d,.]+|invest)\b",
    re.IGNORECASE,
)
_PERSONAL_TRADE_DECISION_RE = re.compile(
    r"(?:"
    r"^\s*(?:so[,\s]+)?(?:do|should|could|would)\s+i\s+"
    r"(?:(?:go|stay)\s+)?(?:long|short|buy|sell|hold|trade|invest|"
    r"do\s+(?:a\s+)?(?:long|short))"
    r"(?:\s+(?:this|it|the\s+(?:stock|etf|fund|pattern|setup|trade)))?"
    r"(?:\s+or\s+(?:(?:go|stay)\s+)?(?:long|short|buy|sell|hold))?"
    r"\s*[?.!]*\s*$"
    r"|^\s*(?:would|should)\s+you\s+"
    r"(?:buy|sell|hold|go\s+long|go\s+short)"
    r"(?:\s+(?:this|it|the\s+(?:stock|etf|fund|pattern|setup|trade)))?"
    r"\s*[?.!]*\s*$"
    r")",
    re.IGNORECASE,
)

_ADVICE_SYMBOL_STOPWORDS = {
    "A", "AN", "ANYTHING", "ETF", "ETFS", "FUND", "FUNDS", "MARKET",
    "ONE", "SOMETHING", "STOCK", "STOCKS", "THE", "THIS", "TODAY",
}


def _named_investment_advice_symbol(text):
    """Return a user-named ticker-like token in a buy/sell/hold question.

    This is intentionally conservative: a generic "what should I buy?" must
    remain in the horizon-first discovery funnel, while "should I buy TSLA?"
    may load TSLA's evidence without answering the suitability question.
    """
    if not isinstance(text, str):
        return None
    patterns = (
        r"\bshould\s+i\s+(?:buy|sell|hold|invest\s+in)\s+([A-Za-z][A-Za-z0-9.\-]{0,14})\b",
        r"\bis\s+([A-Za-z][A-Za-z0-9.\-]{0,14})\s+(?:a\s+)?(?:good|safe|smart)\s+investment\b",
        r"\bis\s+([A-Za-z][A-Za-z0-9.\-]{0,14})\s+(?:a\s+)?(?:good|safe|smart)\s+trade\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            token = match.group(1).upper()
            if token not in _ADVICE_SYMBOL_STOPWORDS:
                return token
    return None


def _explicit_ticker(text):
    """Extract an explicit all-caps ticker from a weak-period research ask."""
    if not isinstance(text, str):
        return None
    for token in re.findall(r"(?<![A-Za-z0-9.\-])([A-Z][A-Z0-9.\-]{0,9})(?![A-Za-z0-9.\-])", text):
        if token not in _ADVICE_SYMBOL_STOPWORDS and len(token) > 1:
            return token
    return None


def classify_investor_intent(messages_or_text):
    """Classify Tara's investor-education funnel using at most one prior user turn.

    Returned values are behavioral contracts, not marketing personas:
      start                - amount/general investing ask; ask horizon first
      long_term            - explain seasonality is only a timing overlay
      seasonal_etf/stock   - run a transparent bullish evidence screen
      seasonal_current     - seasonal/trade horizon known, universe still missing
      weak_etf/stock       - screen recurring underlying weakness as research
      weak_symbol          - deep-dive a user-named ticker's short-direction pattern
      exclusion_study      - discuss only a validated exclusion study/report
      buy_hold_study       - explain the long-term baseline/exclusion workflow
      capabilities         - explain Tara's outcome-oriented research paths
      named_security       - analyze a user-selected symbol without a buy/sell verdict
      trade_suitability     - explain a loaded pattern without a personal trade verdict
    """
    if isinstance(messages_or_text, str):
        user_turns = [messages_or_text]
    else:
        user_turns = [
            message.get("content", "")
            for message in (messages_or_text or [])
            if message.get("role") == "user" and isinstance(message.get("content"), str)
        ]
    if not user_turns:
        return None
    latest = user_turns[-1].strip()
    previous = user_turns[-2].strip() if len(user_turns) > 1 else ""

    if re.search(r"\b(?:testing methodology|backtest(?:ing)? methodology|"
                 r"how (?:does )?tradewave tests?|how (?:are|is) .{0,40}"
                 r"seasonal patterns? tested)\b", latest, re.I):
        return "methodology"
    if _CAPABILITY_GUIDE_RE.search(latest) and not _CONNECTED_AI_RE.search(latest):
        return "capabilities"
    named_symbol = _named_investment_advice_symbol(latest)
    if named_symbol:
        return "named_security"
    if _PERSONAL_TRADE_DECISION_RE.search(latest):
        return "trade_suitability"
    if _explicit_ticker(latest) and _DIRECT_VIEW_REQUEST_RE.search(latest):
        # An explicit symbol plus a direct viewer verb is an actuation request,
        # even when the user also says "seasonal pattern". Let the chart-action
        # path read that symbol's evidence and queue a verified UI transaction;
        # the general investor funnel below is only for discovery questions.
        return None
    if _explicit_ticker(latest) and re.search(
        r"\b(?:analy[sz]e|evaluate|assess|review|explain|reliab(?:le|ility)|"
        r"how\s+(?:strong|good|consistent))\b",
        latest,
        re.IGNORECASE,
    ):
        # A named-security research question is not a broad market-discovery
        # request just because it also contains "current seasonal pattern".
        return None
    if _BUY_HOLD_STUDY_RE.search(latest):
        return "buy_hold_study"
    if _EXCLUSION_STUDY_RE.search(latest):
        return "exclusion_study"
    if _WEAK_PERIOD_RE.search(latest):
        if _ETF_UNIVERSE_RE.search(latest):
            return "weak_etf"
        if _STOCK_UNIVERSE_RE.search(latest):
            return "weak_stock"
        if _explicit_ticker(latest):
            return "weak_symbol"

    previous_is_investor_funnel = bool(
        _BROAD_INVESTMENT_DISCOVERY_RE.search(previous)
        or _GENERIC_TRADE_DISCOVERY_RE.search(previous)
        or _SEASONAL_DISCOVERY_RE.search(previous)
    )
    if previous_is_investor_funnel and _LONG_TERM_HORIZON_REPLY_RE.match(latest):
        return "long_term"
    if previous_is_investor_funnel and _SEASONAL_HORIZON_REPLY_RE.match(latest):
        return "seasonal_current"
    if previous_is_investor_funnel and _ETF_UNIVERSE_RE.fullmatch(latest.rstrip(".!? ")):
        return "seasonal_etf" if (
            _GENERIC_TRADE_DISCOVERY_RE.search(previous)
            or _SEASONAL_DISCOVERY_RE.search(previous)
        ) else "start"
    if previous_is_investor_funnel and _STOCK_UNIVERSE_RE.fullmatch(latest.rstrip(".!? ")):
        return "seasonal_stock" if (
            _GENERIC_TRADE_DISCOVERY_RE.search(previous)
            or _SEASONAL_DISCOVERY_RE.search(previous)
        ) else "start"

    broad = bool(_BROAD_INVESTMENT_DISCOVERY_RE.search(latest))
    generic_trade = bool(_GENERIC_TRADE_DISCOVERY_RE.search(latest))
    seasonal = bool(_SEASONAL_DISCOVERY_RE.search(latest))
    if not (broad or generic_trade or seasonal):
        return None
    if _KNOWLEDGE_QUESTION_RE.search(latest) and not _PERSONAL_ASK_RE.search(latest):
        return None
    if _LONG_TERM_HORIZON_RE.search(latest) and not seasonal:
        return "long_term"
    if seasonal or generic_trade:
        if _ETF_UNIVERSE_RE.search(latest):
            return "seasonal_etf"
        if _STOCK_UNIVERSE_RE.search(latest):
            return "seasonal_stock"
        # "Which universe?" is only a useful question to someone asking what to trade.
        # A plain request to see seasonal setups is a screen: run it, do not ask.
        return "seasonal_current" if (generic_trade or broad) else None
    return "start"


def investor_guidance_response(intent):
    """Deterministic first-step education; no model and no market action."""
    if intent == "methodology":
        return (
            "<b>How TradeWave tests a seasonal pattern:</b> Fix the security and market, "
            "entry date, calendar-day duration, direction, and lookback/cycle. The engine "
            "tests that same window against the available historical observations and "
            "shows each year's outcome, measured from the closing price on the entry date "
            "to the closing price on the exit date. Calendar duration includes the entry day; the "
            "historical study keeps the selected window even when an AI checkpoint differs.<br><br>"
            "<b>What the years count:</b> In consecutive mode, the lookback selects prior "
            "entry years; a completed current-year occurrence can also appear. Missing history "
            "and unfinished windows affect the completed sample. Election-cycle mode selects "
            "matching completed occurrences. Use the engine's displayed sample size and "
            "per-year record, rather than assuming a ten-year setting always means ten results.<br><br>"
            "<b>Historical win rate:</b> The engine reports the share of completed observations "
            "with a positive return in the selected direction. A falling price can be a win "
            "for a short pattern; a flat outcome is not a win. Historical win rate is separate "
            "from the model's AI Win Probability.<br><br>"
            "<b>Assess the evidence:</b> Inspect losses, sample size, return distribution, "
            "and sensitivity to the chosen window and lookback. Historical gross returns "
            "do not establish a future profit after fees, spread, slippage, and taxes."
        )
    if intent == "capabilities":
        return (
            "<b>I can help you:</b><br>"
            "&bull; <b>Find opportunities</b> for this season<br>"
            "&bull; <b>Research a symbol</b>: how often it rose, its worst year<br>"
            "&bull; <b>Check a belief</b>: \"Does Exxon follow oil?\"<br>"
            "&bull; <b>Is this year normal?</b> This year next to every past year<br>"
            "&bull; <b>The 100-Year Pattern</b> and the election cycle<br>"
            "&bull; <b>Named periods</b> like the Santa Claus Rally<br>"
            "&bull; <b>Long-term investing</b> with Buy &amp; Hold<br>"
            "&bull; <b>Learn TradeWave</b>: any chart or number<br><br>"
            "Tap a card below, or just ask. I show history, not advice."
        )
    if intent == "start":
        return (
            "TradeWave can help you research candidates, but it cannot decide what is suitable "
            "for your money or tell you what to buy. Is this for long-term investing over years, "
            "or a seasonal opportunity lasting days or weeks? For a seasonal search, I’ll screen "
            "historical patterns and show the losing evidence as well as the gains before you choose."
        )
    if intent == "long_term":
        return (
            "<b>1. Start with Buy &amp; Hold</b><br>"
            "In the Wave Viewer, enter a ticker such as MSFT. After its chart loads, open "
            "<b>Analysis &rarr; Buy &amp; Hold</b>. The green and red yearly bars show how the "
            "security performed in each completed year, the Trend Chart shows its typical path "
            "through the calendar, and Cumulative Return shows how repeated full-year holding "
            "compounded across the selected history.<br><br>"
            "<b>2. Compare investments</b><br>"
            "Keep MSFT's Buy &amp; Hold study loaded, open <b>Analysis &rarr; Compare "
            "Symbols&hellip;</b>, and enter WMT and AVGO. TradeWave compares the same full-year "
            "dates, direction, and common historical years so you can judge growth, consistency, "
            "and losses side by side.<br><br>"
            "<b>3. Advanced: test weak dates</b><br>"
            "If the yearly bars or Trend Chart reveal a recurring weak period, set that exact "
            "shorter date range and open <b>Analysis &rarr; Exclude Current Range</b>. After the "
            "outside dates load, select <b>View Exclusion Report</b> to compare the exclusion "
            "model with Buy &amp; Hold over the same completed years.<br><br>"
            "TradeWave provides historical evidence and timing context. It does not decide which "
            "investment fits your goals, risk, fees, taxes, or diversification needs."
        )
    if intent == "buy_hold_study":
        # Format A (owner-approved 2026-12-03). No buttons: nothing in Tara or the client
        # opens Buy & Hold or Compare Symbols today, so the menu path is named instead.
        return reply_with_parts({
            "format": "A",
            "lead": ("Buy & Hold shows how a stock did if you had held it all year, every "
                     "year (Jan 1 to Jan 1)."),
            "facts": ("You see each year's gain or loss, the usual path through the year, "
                      "and the total growth over the years."),
            "how": ("Load a ticker, then open Analysis \u2192 Buy & Hold. To compare stocks, "
                    "keep it open and use Analysis \u2192 Compare Symbols."),
            "what_if": ("What if you had sat out a weak stretch each year? Set those dates, "
                        "then Analysis \u2192 Exclude Current Range shows how the total "
                        "changed versus holding all year."),
            "disclaimer": "History only. Not a promise that timing beats holding.",
        })
    if intent == "seasonal_current":
        return (
            "I can screen historical seasonal candidates without choosing one for you. Do you "
            "want a curated ETF screen or S&P 500 stock candidates? I’ll return a shortlist with "
            "the measured window and evidence, then you choose which one to inspect in depth."
        )
    return None


_GUIDANCE_SYMBOL_RE = re.compile(r"<b>\s*([A-Z][A-Z0-9.\-]{0,14})\s*</b>")


def _guided_question(label, prompt):
    """Return a small, display-safe guided-question item."""
    label = str(label or "").strip()[:60]
    prompt = str(prompt or "").strip()[:240]
    return {"label": label, "prompt": prompt} if label and prompt else None


def _guided_symbol(value):
    raw = str(value or "").strip().upper()
    symbol = raw if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,14}", raw) else ""
    if not symbol or symbol in _ADVICE_SYMBOL_STOPWORDS:
        return ""
    return symbol


def guided_next_questions(messages_or_text=None, reply="", actions=None,
                          current_view=None, analysis_report=None):
    """Build at most three contextual questions Tara can actually handle.

    Labels describe the outcome; prompts are the exact utterances sent when a
    user clicks. The list is deterministic and only interpolates validated
    ticker tokens, so model prose cannot create arbitrary client controls.
    """
    report_type = (
        str((analysis_report or {}).get("report_type") or "")
        if isinstance(analysis_report, dict) else ""
    )
    if report_type == "range_comparison":
        return [
            _guided_question(
                "Judge the result",
                "Did excluding these dates improve the historical result versus Buy & Hold?",
            ),
            _guided_question(
                "Inspect the downside",
                "What was the worst completed year for each approach?",
            ),
            _guided_question(
                "Check limitations",
                "What are the limitations of this date-range exclusion study?",
            ),
        ]
    if report_type == "date_range_comparison":
        return [
            _guided_question(
                "Compare the ranges",
                "Which date range had the strongest historical evidence?",
            ),
            _guided_question(
                "Inspect the downside",
                "Which range had the worst losing year?",
            ),
            _guided_question(
                "Use the baseline",
                "How did each date range compare with Buy & Hold?",
            ),
        ]
    if report_type == "symbol_comparison":
        return [
            _guided_question(
                "Compare consistency",
                "Which symbol was profitable most often?",
            ),
            _guided_question(
                "Compare downside",
                "Which symbol had the smaller historical losses?",
            ),
            _guided_question(
                "Understand the tradeoff",
                "What tradeoff matters most in this comparison?",
            ),
        ]

    intent = classify_investor_intent(messages_or_text)
    symbols = []

    def add_symbol(value):
        symbol = _guided_symbol(value)
        if symbol and symbol not in symbols:
            symbols.append(symbol)

    for action in actions or []:
        if not isinstance(action, dict):
            continue
        spec = action.get("spec")
        if isinstance(spec, dict):
            add_symbol(spec.get("symbol"))
    if isinstance(reply, str):
        for match in _GUIDANCE_SYMBOL_RE.findall(reply):
            add_symbol(match)
    if isinstance(current_view, dict) and current_view.get("view_ready") is True:
        add_symbol(current_view.get("symbol"))

    symbol = symbols[0] if symbols else ""
    if intent == "start":
        return [
            _guided_question("Plan for years", "long term"),
            _guided_question(
                "Find seasonal ETFs",
                "Show me bullish ETF patterns this time of year",
            ),
            _guided_question(
                "Find seasonal stocks",
                "Show me bullish S&P 500 stock patterns this time of year",
            ),
        ]
    if intent in {"long_term", "buy_hold_study"}:
        baseline_prompt = (
            "Show me the Buy & Hold workflow for %s" % symbol
            if symbol else "Show me the Buy & Hold workflow for long-term investors"
        )
        weak_prompt = (
            "When is %s historically weak?" % symbol
            if symbol else "How do I find a ticker's recurring weak dates?"
        )
        return [
            _guided_question("Establish a baseline", baseline_prompt),
            _guided_question("Find recurring weakness", weak_prompt),
            _guided_question(
                "Compare timing honestly",
                "How do I compare excluding a weak date range with Buy & Hold?",
            ),
        ]
    if intent == "seasonal_current":
        return [
            _guided_question(
                "Find ETF candidates",
                "Show me bullish ETF patterns this time of year",
            ),
            _guided_question(
                "Find stock candidates",
                "Show me bullish S&P 500 stock patterns this time of year",
            ),
            _guided_question(
                "Study weak periods",
                "Show me historically weak ETF periods this time of year",
            ),
        ]
    if intent in {"seasonal_etf", "seasonal_stock", "weak_etf", "weak_stock"} and symbols:
        questions = [
            _guided_question(
                "Inspect %s" % symbols[0],
                "Analyze %s's full seasonal evidence" % symbols[0],
            ),
        ]
        if len(symbols) > 1:
            questions.append(_guided_question(
                "Compare two candidates",
                "Compare %s and %s using their historical seasonal evidence"
                % (symbols[0], symbols[1]),
            ))
        questions.append(_guided_question(
            "Study the downside",
            "When is %s historically weak?" % symbols[0],
        ))
        return questions[:3]
    if intent == "weak_symbol" and symbol:
        return [
            _guided_question(
                "Judge recurrence",
                "How reliable is %s's weak-period pattern?" % symbol,
            ),
            _guided_question(
                "Compare with holding",
                "How do I compare this weak window with Buy & Hold?",
            ),
            _guided_question(
                "Build an exclusion study",
                "How do I create a Date Range Exclusion Report from this window?",
            ),
        ]
    if intent == "exclusion_study":
        return [
            _guided_question(
                "Create the valid report",
                "How do I create a Date Range Exclusion Report?",
            ),
            _guided_question(
                "Understand the baseline",
                "Show me the Buy & Hold workflow for long-term investors",
            ),
            _guided_question(
                "Avoid false comparisons",
                "Why must an exclusion study use the same completed years?",
            ),
        ]
    if symbol:
        return [
            _guided_question(
                "Judge reliability",
                "How reliable is %s's current seasonal pattern?" % symbol,
            ),
            _guided_question(
                "Find weak dates",
                "When is %s historically weak?" % symbol,
            ),
            _guided_question(
                "Study long-term holding",
                "Show me the Buy & Hold workflow for %s" % symbol,
            ),
        ]
    # Default cards are beliefs (Tara deep dive 2026-12-04); same set as the React starters.
    return [
        _guided_question(
            "Find opportunities",
            "Show me bullish S&P 500 stock patterns this time of year",
        ),
        _guided_question("Is this year normal?", "Is this year normal for the S&P 500?"),
        _guided_question(
            "Does Exxon follow oil?",
            "When crude oil was down in November, what did XOM do in December?",
        ),
    ]
_NO_ACTION_EXPLANATION_RE = re.compile(
    r"\b(?:"
    r"can(?:not|'t|’t)|could(?:not|n't|n’t)|unable|won't|will\s+not|"
    r"not\s+found|isn't\s+available|is\s+not\s+available|unavailable|"
    r"out[-\s]+of[-\s]+scope|outside\s+(?:my|the|tradeWave's)\s+scope|"
    r"private(?:ly)?|not\s+publicly\s+traded|no\s+publicly\s+traded|"
    r"does(?:n't|\s+not)\s+have\b.{0,35}\b(?:ticker|symbol)|"
    r"(?:haven't|have\s+not|didn't|did\s+not)\s+(?:load|change)|"
    r"(?:chart|view|viewer)\s+(?:wasn't|was\s+not|hasn't\s+been|has\s+not\s+been)\s+"
    r"(?:loaded|changed|updated)"
    r")\b",
    re.IGNORECASE,
)
_NON_ACTIONABLE_RESULT_TEXT_RE = re.compile(
    r"\b(?:not[-_\s]+found|out[-_\s]+of[-_\s]+scope|non[-_\s]+actionable|"
    r"not[-_\s]+publicly[-_\s]+traded|private[-_\s]+company|"
    r"unsupported[-_\s]+symbol|no[-_\s]+such[-_\s]+symbol|"
    r"symbol\b.{0,40}\b(?:unavailable|unsupported))\b",
    re.IGNORECASE,
)

_UNSUPPORTED_LIVE_DATA_RESPONSE = (
    "I can't verify intraday volume or the broad market's live trend from TradeWave's "
    "seasonal data, so I won't rank or load a trade on that basis. A seasonal-pattern "
    "scan is the supported alternative."
)


def _contains_internal_tool_markup(text):
    return bool(_INTERNAL_TOOL_MARKUP_RE.search(text or ""))


def _contains_view_promise(text):
    plain = re.sub(r"<[^>]*>", " ", text or "")
    return bool(_VIEW_PROMISE_RE.search(plain))


def _view_completion_violation(text, actions, current_view=None):
    """Return True when prose claims a view action completed without proof.

    A queued action is deliberately *not* proof: only the browser can confirm
    that the requested state and its chart data loaded. The one no-action case
    we allow is a literal "SYMBOL is already loaded" statement that agrees
    with the viewer context supplied on this request.
    """
    plain = re.sub(r"<[^>]*>", " ", text or "")
    # A truthful failure such as "I haven't changed the chart" contains the
    # same status verbs as a completion claim. Remove only explicit negated
    # status clauses before evaluating positive completion language.
    plain = _NEGATED_VIEW_COMPLETION_RE.sub(" ", plain)
    if not _VIEW_COMPLETION_RE.search(plain):
        return False
    if actions:
        return True
    current_symbol = str((current_view or {}).get("symbol") or "").upper()
    current_ready = (current_view or {}).get("view_ready") is True
    matches = list(_ALREADY_LOADED_SYMBOL_RE.finditer(plain))
    if matches and current_symbol and current_ready:
        # Every completion claim must be the narrow, viewer-confirmed form.
        without_allowed = _ALREADY_LOADED_SYMBOL_RE.sub("", plain)
        return (
            any(m.group(1).upper() != current_symbol for m in matches)
            or bool(_VIEW_COMPLETION_RE.search(without_allowed))
        )
    return True


def response_violates_view_contract(text, actions=None, current_view=None):
    """Public guard for callers that run Tara without the native tool loop."""
    return (
        _contains_internal_tool_markup(text)
        or _contains_view_promise(text)
        or _view_completion_violation(text, actions or [], current_view)
    )


# Present-tense descriptions of what the screen already shows ("the bar chart shows one
# bar per year", "you're viewing the 12-year record"). They share verbs with a
# completion claim, but when no action is queued and a pattern is on screen they
# describe the view, they do not claim a change. "now" turns one into a status claim.
_SCREEN_DESCRIPTION_RE = re.compile(
    r"\b(?:chart|viewer|screen|panel|slide|table)\s+(?:shows|displays|contains)\b"
    r"|\b(?:the\s+)?(?:chart|view|viewer|screen|panel)\s+is\s+showing\b"
    r"|\b(?:you(?:'re|\s+are)|we(?:'re|\s+are))\s+viewing\b"
    r"|\b(?:is|are)\s+(?:displayed|shown|showing)\s+(?:on|in)\s+(?:the|your)\s+"
    r"(?:chart|viewer|screen)\b"
    r"|\b(?:is|are)\s+on\s+(?:the|your)\s+(?:chart|viewer|screen)\b",
    re.IGNORECASE,
)
_REPLY_SEGMENT_SPLIT_RE = re.compile(r"(\s*(?:<br\s*/?>\s*)+|(?<=[.!?])\s+(?=[A-Z<]))", re.I)
_NO_CHANGE_STATEMENT_RE = re.compile(
    r"\b(?:haven't|have\s+not|didn't|did\s+not|hasn't|has\s+not|won't|will\s+not|"
    r"can't|cannot|couldn't|could\s+not|unable\s+to|no)\s+"
    r"(?:\w+\s+){0,3}?(?:chang|load|updat|switch|open|show|display|chart)\w*",
    re.IGNORECASE,
)
_NO_CHANGE_NOTE = "I haven't changed the chart."
# An injected line stays in the user's language (TW-TASK-0035). The one fixed sentence is
# carried in the languages Tara is asked in most; any other non-English reply gets no
# English sentence bolted on (the unproven claim itself has already been removed).
_NO_CHANGE_NOTES = {
    "es": "No he cambiado el gr\u00e1fico.",
    "fr": "Je n'ai pas modifi\u00e9 le graphique.",
    "de": "Ich habe das Chart nicht ge\u00e4ndert.",
    "it": "Non ho modificato il grafico.",
    "pt": "N\u00e3o alterei o gr\u00e1fico.",
}
_LANGUAGE_WORDS = {
    "en": frozenset("the is are was of and to in this that for not with it on you years".split()),
    "es": frozenset("el los las de que en para con por una es del su al como son estos este "
                    "esta pero a\u00f1o a\u00f1os m\u00e1s y un".split()),
    "fr": frozenset("le les des que pour avec une est pas du sur dans et ce au ann\u00e9es "
                    "cette mais plus un".split()),
    "de": frozenset("der die das und ist nicht mit ein eine den auf von zu im jahre jahren "
                    "aber f\u00fcr sind".split()),
    "it": frozenset("il che per con una non del della di sul nel gli sono questo questa "
                    "anni ma pi\u00f9 dei".split()),
    "pt": frozenset("os de que para com uma em um n\u00e3o s\u00e3o este esta anos mas mais "
                    "dos das pelo".split()),
}


def reply_language(text):
    """'en', a supported language code, or None for a language Tara has no sentence in.

    English is the default: only clear evidence changes it - a non-Latin script, or more
    function words of one supported language than of English.
    """

    plain = _plain_text(text).lower()
    letters = [char for char in plain if char.isalpha()]
    if letters and sum(1 for char in letters if ord(char) > 0x24F) * 2 > len(letters):
        return None
    words = re.findall(r"[^\W\d_]+", plain)
    scores = {code: sum(1 for word in words if word in vocabulary)
              for code, vocabulary in _LANGUAGE_WORDS.items()}
    best = max((code for code in scores if code != "en"), key=lambda code: scores[code])
    return best if scores[best] >= 2 and scores[best] > scores["en"] else "en"


def _no_change_note(text):
    """'I haven't changed the chart.' in the reply's language, or '' when it has none."""

    language = reply_language(text)
    if language == "en":
        return _NO_CHANGE_NOTE
    return _NO_CHANGE_NOTES.get(language, "")


_TRAILING_DISCLAIMER_RE = re.compile(
    r"(?:\s*<br\s*/?>\s*)*(?:<i>\s*)?Past performance and model estimates do not guarantee "
    r"future results\. TradeWave provides research context, not individualized "
    r"recommendations\.(?:\s*</i>)?\s*$")


def _with_no_change_note(text):
    """Add the no-change note - before a closing disclaimer, which stays the last sentence."""

    note = _no_change_note(text)
    if not note:
        return text
    closing = _TRAILING_DISCLAIMER_RE.search(text)
    if closing:
        return text[:closing.start()].rstrip() + "<br><br>" + note + text[closing.start():]
    return text + "<br><br>" + note


def disclaimer_last(reply):
    """Move the exact disclaimer to the end when another sentence was added after it."""

    if not isinstance(reply, str) or DISCLAIMER_TEXT not in reply:
        return reply
    if _TRAILING_DISCLAIMER_RE.search(reply):
        return reply
    head, _sep, tail = reply.rpartition(DISCLAIMER_TEXT)
    if not re.sub(r"<[^>]*>", " ", tail).strip():
        return reply
    head = re.sub(r"(?:\s*<br\s*/?>\s*)+$", "", head.rstrip())
    tail = re.sub(r"^(?:\s*<br\s*/?>\s*)+", "", tail.strip())
    return head + ("<br><br>" if head else "") + tail + "<br><br>" + DISCLAIMER_TEXT


# A sentence that only points back at the one before it ("That's path context, not an exit
# instruction.") means nothing once that sentence has been removed.
_ANAPHORIC_OPENING_RE = re.compile(
    r"\s*(?:<[^>]*>\s*)*(?:That|This|Those|These|It)(?:['\u2019]s|\s+(?:is|are|was|were|means|"
    r"shows|gives))\b")


# Tara has no action that creates a calendar event, a reminder, an alert, a watchlist or a
# portfolio entry, so a sentence saying she did one is always false.
_UNSUPPORTED_ACTION_CLAIM_RE = re.compile(
    r"\b(?:i(?:'ve|\s+have)?|we(?:'ve|\s+have)?)\s+(?:just\s+|now\s+|already\s+)?"
    r"(?:added|created|set(?:\s+up)?|scheduled|saved|put|placed)\b[^.!?]{0,60}"
    r"\b(?:calendar|reminders?|alerts?|watch[-\s]?lists?|portfolio)\b"
    r"|\b(?:reminders?|calendar\s+events?|alerts?)\s+(?:is|are|has\s+been|have\s+been)\s+"
    r"(?:now\s+)?(?:set|created|added|scheduled)\b"
    r"|\b(?:has|have)\s+been\s+(?:added|saved)\s+to\s+your\s+"
    r"(?:calendar|watch[-\s]?list|portfolio)\b",
    re.IGNORECASE,
)


# "is now on screen", "is now being opened", "the 20-year view is now set": status
# claims the browser has not confirmed, in wordings the completion detector misses.
_NOW_STATUS_CLAIM_RE = re.compile(
    r"\b(?:is|are)\s+now\s+(?:being\s+)?(?:shown|opened|pulled\s+up|brought\s+up|loaded|"
    r"displayed|set|applied|on\s+screen|in\s+view)\b"
    r"|\bnow\s+on\s+(?:screen|the\s+chart|your\s+chart|display)\b"
    r"|\b(?:has|have)\s+been\s+(?:loaded|opened|pulled\s+up|set|applied|switched)\b",
    re.IGNORECASE,
)


# "I'm putting the SI setup on the chart" with nothing queued is a claim the turn cannot keep.
_PROGRESSIVE_VIEW_CLAIM_RE = re.compile(
    r"\b(?:i(?:'m|\u2019m|\s+am)|we(?:'re|\u2019re|\s+are))\s+(?:now\s+)?"
    r"(?:putting|placing|loading|opening|sending|pulling\s+up|bringing\s+up|switching|setting)"
    r"\b[^.!?]{0,60}\b(?:chart|viewer|screen|table|panel)\b",
    re.IGNORECASE,
)


def _claims_unqueued_view_change(text, actions):
    return not actions and bool(
        _PROGRESSIVE_VIEW_CLAIM_RE.search(re.sub(r"<[^>]*>", " ", text or "")))


def _claims_unsupported_action(text):
    return bool(_UNSUPPORTED_ACTION_CLAIM_RE.search(re.sub(r"<[^>]*>", " ", text or "")))


_MONTH_NUMBERS = {name: index for index, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_MONTH_WORD_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b", re.IGNORECASE)


def _description_matches_loaded_view(plain, current_view):
    """A screen description is only exempt when it describes what IS on screen.

    "The chart shows NVDA's December window" with AAPL loaded is a false claim about the
    screen, not a description of it. The sentence may not name another ticker, a month
    outside the loaded window, or a duration or lookback other than the loaded one.
    """
    view = current_view if isinstance(current_view, dict) else {}
    loaded = str(view.get("symbol") or "").upper()
    named = set(re.findall(r"(?<![A-Za-z0-9.\-])[A-Z]{2,5}(?![A-Za-z0-9])", plain)) - _NOT_TICKER_CAPS
    if named - {loaded}:
        return False
    start = str(view.get("start_date") or view.get("entry_date") or "")
    try:
        first = datetime.datetime.strptime(start[:10], "%Y-%m-%d").date()
        days = int(str(view.get("days_out")))
    except (TypeError, ValueError):
        first, days = None, None
    months = {_MONTH_NUMBERS[m.group(1)[:3].lower()] for m in _MONTH_WORD_RE.finditer(plain)
              if not (m.group(1) == "may")}                 # "may" the verb is not a month
    if months:
        if first is None:
            return False
        last = first + datetime.timedelta(days=max(days, 1) - 1)
        cursor, window_months = first.replace(day=1), set()
        while cursor <= last:
            window_months.add(cursor.month)
            cursor = (cursor + datetime.timedelta(days=32)).replace(day=1)
        if not months <= window_months:
            return False
    for match in re.finditer(r"\b(\d{1,3})[-\s]?(?:calendar[-\s])?days?\b", plain, re.I):
        if days is None or int(match.group(1)) != days:
            return False
    for match in re.finditer(r"\b(\d{1,2})[-\s]?years?\b(?!\s+(?:were|was|won|lost|rose|fell))", plain, re.I):
        if str(view.get("years") or "") != match.group(1):
            return False
    return True


def _segment_breaks_view_contract(segment, actions, current_view):
    """Whether one sentence claims or promises a view change the turn cannot prove."""

    if _contains_internal_tool_markup(segment) or _contains_view_promise(segment):
        return True
    if _claims_unsupported_action(segment) or _NOW_STATUS_CLAIM_RE.search(
            re.sub(r"<[^>]*>", " ", segment or "")):
        return True
    if _claims_unqueued_view_change(segment, actions):
        return True
    if not _view_completion_violation(segment, actions, current_view):
        return False
    if actions or not str((current_view or {}).get("symbol") or "").strip():
        return True
    plain = re.sub(r"<[^>]*>", " ", segment or "")
    if re.search(r"\bnow\b", plain, re.IGNORECASE):
        return True
    if not _description_matches_loaded_view(plain, current_view):
        return True
    without_description = _SCREEN_DESCRIPTION_RE.sub(" ", plain)
    return _view_completion_violation(without_description, actions, current_view)


def repair_view_contract(text, actions=None, current_view=None):
    """Drop only the sentences that break the view contract; keep the rest of the answer.

    The contract is unchanged: Tara never claims or promises a view change the turn
    cannot prove (a queued action is not proof - the browser confirms it). What changed
    is the remedy. Replacing a whole reply with "I couldn't complete that chart request
    safely" threw away correct answers to questions that were never chart requests
    (TW-TASK-0032 cluster 4). Returns ``(text, dropped)``; an empty text means nothing
    safe was left and the caller must use its fail-closed message.
    """

    actions = actions or []
    raw = str(text or "")
    if not raw.strip():
        return "", 0
    if (
        not response_violates_view_contract(raw, actions, current_view)
        and not _claims_unsupported_action(raw)
        and not _claims_unqueued_view_change(raw, actions)
        and not _NOW_STATUS_CLAIM_RE.search(re.sub(r"<[^>]*>", " ", raw))
        and not _SCREEN_DESCRIPTION_RE.search(re.sub(r"<[^>]*>", " ", raw))
    ):
        return raw, 0
    pieces = _REPLY_SEGMENT_SPLIT_RE.split(raw)
    kept = []
    dropped = 0
    claimed = False              # a removed sentence said a change HAD happened
    previous_dropped = False
    for index in range(0, len(pieces), 2):
        segment = pieces[index]
        separator = pieces[index + 1] if index + 1 < len(pieces) else ""
        if not segment.strip():
            kept.append(segment + separator)
            continue
        if _segment_breaks_view_contract(segment, actions, current_view):
            dropped += 1
            previous_dropped = True
            plain_segment = re.sub(r"<[^>]*>", " ", segment)
            without_description = _SCREEN_DESCRIPTION_RE.sub(" ", plain_segment)
            # A sentence that only DESCRIBED a screen ("the chart shows ...") claimed no
            # action, and neither did printed tool markup; a load claim, a promise, a
            # status or an action Tara does not have did.
            if (
                _contains_view_promise(segment)
                or _claims_unsupported_action(segment)
                or _claims_unqueued_view_change(segment, actions)
                or _NOW_STATUS_CLAIM_RE.search(plain_segment)
                or _view_completion_violation(without_description, actions, current_view)
            ):
                claimed = True
            continue
        if previous_dropped and _ANAPHORIC_OPENING_RE.match(segment):
            # It referred to the sentence that was just removed.
            dropped += 1
            continue
        previous_dropped = False
        kept.append(segment + separator)
    repaired = "".join(kept).strip()
    repaired = re.sub(r"^(?:\s*<br\s*/?>\s*)+|(?:\s*<br\s*/?>\s*)+$", "", repaired, flags=re.I)
    if not re.sub(r"<[^>]*>", " ", repaired).strip():
        return "", dropped
    # The note answers a removed CLAIM or promise. A removed description of the screen
    # claimed nothing, so there is nothing to correct.
    if dropped and claimed and not actions:
        plain = re.sub(r"<[^>]*>", " ", repaired)
        if not (_NEGATED_VIEW_COMPLETION_RE.search(plain) or _NO_CHANGE_STATEMENT_RE.search(plain)):
            repaired = _with_no_change_note(repaired)
    return repaired, dropped


_DIRECT_INVESTMENT_ADVICE_RE = re.compile(
    r"(?:"
    r"\byou\s+should\s+(?:buy|sell|hold|invest|allocate|put)\b"
    r"|\byou\s+should\s+(?:go\s+)?(?:long|short)\b"
    r"|\bi\s+(?:recommend|suggest)\s+(?:that\s+you\s+)?(?:buy|sell|hold|invest|allocate|put)\b"
    r"|\bi\s+(?:recommend|suggest)\s+(?:that\s+you\s+)?(?:go\s+)?(?:long|short)\b"
    r"|\b(?:buy|sell|hold)\s+(?-i:[A-Z][A-Z0-9.\-]{0,14})\b"
    r"|\b(?:put|invest|allocate)\s+(?:all\s+of\s+)?(?:your\s+)?\$?\s*[\d,.]+\b"
    r"|\ballocate\s+\d{1,3}\s*%\b"
    r"|\bconsider\s+(?:buying|selling|holding|investing|allocating)\b"
    r"|\b(?:a\s+)?(?:reasonable|appropriate|suitable)\s+allocation\s+(?:is|would\s+be)\b"
    r"|\b(?:the\s+)?(?:best|right|safe)\s+(?:investment|choice)\s+for\s+you\b"
    r")",
    re.IGNORECASE,
)
_INVESTMENT_FORECAST_RE = re.compile(
    r"\b(?:it|this|[A-Z][A-Z0-9.\-]{0,14})\s+(?:will|should|is\s+going\s+to)\s+"
    r"(?:rise|gain|return|make|earn|outperform|be\s+profitable)\b",
    re.IGNORECASE,
)
_INVESTMENT_BOUNDARY_RE = re.compile(
    r"\b(?:cannot|can't|can\s+not|does\s+not|doesn't|is\s+not|isn't)\b.{0,80}\b"
    r"(?:determine|decide|tell|recommend|personal|suitable|fits?|suitability)\b"
    r"|\bnot\s+(?:a\s+)?(?:personal\s+)?recommendation\b",
    re.IGNORECASE,
)
_NEGATED_DIRECT_ADVICE_RE = re.compile(
    r"\b(?:cannot|can't|can\s+not|do\s+not|don't|not)\b.{0,55}\b"
    r"(?:recommend(?:ation)?|tell|advise|determine|decide|say|know|judge)\b.{0,45}\b"
    r"(?:buy(?:ing)?|sell(?:ing)?|hold(?:ing)?|invest(?:ing)?|allocate|allocating)\b"
    r"(?:\s+(?-i:[A-Z][A-Z0-9.\-]{0,14})\b)?",
    re.IGNORECASE,
)


def response_violates_investor_contract(text, investor_intent):
    """Fail closed on personalized directives or forecasts in investor flows."""
    if investor_intent not in {
        "start", "long_term", "seasonal_etf", "seasonal_stock", "seasonal_current",
        "weak_etf", "weak_stock", "weak_symbol", "exclusion_study", "named_security",
        "trade_suitability",
    }:
        return False
    plain = re.sub(r"<[^>]*>", " ", text or "")
    advice_scan = _NEGATED_DIRECT_ADVICE_RE.sub(" ", plain)
    if _DIRECT_INVESTMENT_ADVICE_RE.search(advice_scan) or _INVESTMENT_FORECAST_RE.search(plain):
        return True
    if investor_intent == "named_security":
        return not (
            _INVESTMENT_BOUNDARY_RE.search(plain)
            and re.search(r"\bhistorical(?:ly)?\b", plain, re.IGNORECASE)
        )
    if investor_intent == "trade_suitability":
        bare_verdict = re.match(r"^\s*(?:go\s+)?(?:long|short)\b", plain, re.IGNORECASE)
        return bool(bare_verdict) or not _INVESTMENT_BOUNDARY_RE.search(plain)
    return False


_SUITABILITY_BOUNDARY = (
    "TradeWave cannot determine whether this security is suitable for you; this is "
    "historical research, not a forecast or personal recommendation."
)


def repair_investor_contract(text, investor_intent, require_boundary=False):
    """Remove directive or forecast sentences and keep the evidence around them.

    The floor is unchanged: no sentence that tells the user to buy, sell, hold or size a
    position, and no forecast, ever leaves; a suitability turn always carries the
    boundary sentence. What changed is that one such sentence no longer deletes the
    historical evidence the user asked about. Returns "" when nothing safe is left, so
    the caller falls back to its fixed boundary reply.
    """

    kept = []
    for segment, separator in _text_segments(text or ""):
        if segment.strip() and reply_gives_direct_advice(segment):
            continue
        kept.append(segment + separator)
    remainder = re.sub(
        r"^(?:\s*<br\s*/?>\s*)+|(?:\s*<br\s*/?>\s*)+$", "", "".join(kept).strip(), flags=re.I)
    plain = re.sub(r"<[^>]*>", " ", remainder)
    if len(plain.split()) < 8 or reply_gives_direct_advice(remainder):
        return ""
    needs_boundary = require_boundary or investor_intent in {"named_security", "trade_suitability"}
    if needs_boundary and not _INVESTMENT_BOUNDARY_RE.search(plain):
        remainder = _SUITABILITY_BOUNDARY + "<br><br>" + remainder
    if response_violates_investor_contract(remainder, investor_intent):
        return ""
    return remainder


def reply_gives_direct_advice(text):
    """A reply that tells the user what to do or forecasts a result, whatever the intent.

    response_violates_investor_contract only inspects turns the investor classifier
    recognised. An advice-shaped question it does not recognise ("is AAPL a buy",
    "buy or sell?") must be held to the same no-directive, no-forecast rule.
    """

    plain = re.sub(r"<[^>]*>", " ", text or "")
    advice_scan = _NEGATED_DIRECT_ADVICE_RE.sub(" ", plain)
    return bool(
        _DIRECT_INVESTMENT_ADVICE_RE.search(advice_scan) or _INVESTMENT_FORECAST_RE.search(plain)
    )


def _unsupported_live_data_request(text):
    """Return True for live criteria Tara's seasonal tools cannot verify.

    These asks are not ordinary "best seasonal setup" requests. Requiring an
    update_view action would encourage the model to substitute a Sharpe-ranked
    seasonal result for the requested intraday-volume or broad-market regime
    evidence.
    """
    return bool(
        isinstance(text, str)
        and _LIVE_TIME_CRITERION_RE.search(text)
        and _LIVE_MARKET_CRITERION_RE.search(text)
        and _LIVE_DECISION_RE.search(text)
    )


def _overlaps(match, spans):
    return any(match.start() < span.end() and span.start() < match.end() for span in spans)


def _latest_user_view_intent(messages):
    for message in reversed(messages or []):
        if message.get("role") != "user":
            continue
        content = message.get("content", "")
        if isinstance(content, str):
            if _unsupported_live_data_request(content):
                return "unsupported_live"

            investor_intent = classify_investor_intent(messages)
            if investor_intent == "weak_symbol":
                return "chart"
            if investor_intent in {
                "start", "long_term", "seasonal_etf", "seasonal_stock",
                "seasonal_current", "weak_etf", "weak_stock", "exclusion_study",
            }:
                # Candidate discovery and investor education may switch the
                # opportunity-table market, but they never auto-select a winner
                # into the chart. The user chooses the deep dive.
                return None

            negated = list(_NEGATED_VIEW_REQUEST_RE.finditer(content))
            diagnostic = list(_DIAGNOSTIC_VIEW_REQUEST_RE.finditer(content))
            lists = list(_PLURAL_TRADE_LIST_REQUEST_RE.finditer(content))
            negative_spans = negated + diagnostic
            events = [
                (match.start(), match.end(), "forbid")
                for match in negative_spans
            ]
            events.extend(
                (match.start(), match.end(), "list")
                for match in lists
            )

            # Positive directives inside "don't load ..." or inside a plural
            # list ask are lexical matches, not actuation requests. A later,
            # separate positive directive remains eligible, so "Don't load
            # TSLA; load AAPL instead" resolves to the latest directive.
            for matcher, intent in (
                (_DIRECT_VIEW_REQUEST_RE, "chart"),
                (_AUTO_VIEW_REQUEST_RE, "chart"),
                (_VIEW_KNOB_REQUEST_RE, "view"),
            ):
                for match in matcher.finditer(content):
                    if _overlaps(match, negative_spans) or _overlaps(match, lists):
                        continue
                    if matcher is _DIRECT_VIEW_REQUEST_RE and not _direct_view_match_is_actionable(
                            match, content):
                        continue
                    events.append((match.start(), match.end(), intent))

            if events:
                latest = max(events, key=lambda item: (item[0], item[1]))
                return None if latest[2] == "list" else latest[2]
        return None
    return None


def classify_view_intent(text):
    """Classify one user turn for callers that cannot run the tool gateway."""
    if not isinstance(text, str):
        return None
    return _latest_user_view_intent([{"role": "user", "content": text}])


def unsupported_live_data_response():
    """Return the deterministic capability boundary used with or without tools."""
    return _UNSUPPORTED_LIVE_DATA_RESPONSE


def _actions_satisfy_view_intent(actions, intent):
    view_specs = [
        action.get("spec", {})
        for action in actions or []
        if action.get("type") == "set_view" and isinstance(action.get("spec"), dict)
    ]
    if intent == "chart":
        return any(spec.get("symbol") for spec in view_specs)
    if intent == "view":
        return bool(view_specs)
    if intent == "forbid":
        return not view_specs
    if intent == "unsupported_live":
        return not view_specs
    return True


def _read_result_is_explicitly_non_actionable(out):
    """Accept only an explicit read failure/capability boundary, never an empty guess."""
    if not isinstance(out, dict):
        return False
    if out.get("error"):
        return True
    if out.get("non_actionable") is True or out.get("chartable") is False:
        return True
    if out.get("ok") is False:
        return True
    for key in ("code", "status", "message", "note", "reason", "out_of_scope"):
        value = out.get(key)
        if value is not None and _NON_ACTIONABLE_RESULT_TEXT_RE.search(str(value)):
            return True
    return False


def _user_mentions_symbol(text, symbol):
    symbol = str(symbol or "").strip()
    if not symbol or not isinstance(text, str):
        return False
    return bool(re.search(
        r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(symbol),
        text,
        re.IGNORECASE,
    ))


def _non_actionable_read_allows_no_view_action(
        candidate, view_intent, actions, latest_user_text, non_actionable_symbols):
    """Allow a truthful no-action answer only after a matching failed symbol read.

    This is deliberately narrower than "a tool errored": the failed read must be
    for a symbol named in this user turn, no view action may be queued, and the
    prose must explicitly explain inability/non-availability without promising a
    later load.
    """
    if view_intent != "chart" or actions or not isinstance(candidate, str):
        return False
    if _contains_internal_tool_markup(candidate) or _contains_view_promise(candidate):
        return False
    plain = re.sub(r"<[^>]*>", " ", candidate)
    if not _NO_ACTION_EXPLANATION_RE.search(plain):
        return False
    return any(
        _user_mentions_symbol(latest_user_text, symbol)
        for symbol in non_actionable_symbols
    )


def _soft_view_request_answered(candidate, view_intent, actions, latest_user_text,
                                current_view=None):
    """Accept a clean prose answer to a "show me ..." turn that needed no chart action.

    "Show me my usage and which plan fits" and "show my probability for the next
    3 months" were classified as chart commands, and the guard replaced the model's
    real answer with "I couldn't send the complete chart action" (production triage
    2026-11-17). The guard exists to stop a reply from CLAIMING or PROMISING a chart
    change that was never queued; it must not discard an answer that makes no such
    claim. Explicit actuation verbs (load, pull up, switch, set ...) stay strict.
    """

    if view_intent != "chart" or actions or not isinstance(candidate, str):
        return False
    if not candidate.strip():
        return False
    if _HARD_VIEW_VERB_RE.search(latest_user_text or ""):
        return False
    if _contains_internal_tool_markup(candidate) or _contains_view_promise(candidate):
        return False
    return not _view_completion_violation(candidate, actions, current_view)


# A correction is an instruction to the model, never content for the user. Without this
# line a model answers the correction itself ("Understood, I won't describe any view
# action as complete ...") and that meta-talk becomes the reply.
_CORRECTION_SUFFIX = (
    " Reply with the answer for the user only: do not mention this instruction, your "
    "previous reply, the browser or the client, and do not apologise."
)


def _protocol_correction(reason, action_queued=False):
    return _protocol_correction_text(reason, action_queued) + _CORRECTION_SUFFIX


def _protocol_correction_text(reason, action_queued=False):
    if reason == "personalized_investment_advice":
        queued = " A valid chart action is already queued; do not call more tools." if action_queued else ""
        return (
            "Rewrite as historical research, not a personalized recommendation." + queued + " Say "
            "TradeWave cannot determine whether the security is suitable for this user; include "
            "only the tool-grounded historical record and downside evidence. Do not say buy, sell, "
            "hold, allocate an amount, call anything safe, or predict what the security will do."
        )
    if action_queued:
        return (
            "A valid view action is already queued. Do NOT call any more view tools. Rewrite only "
            "the answer/evidence without tool markup and do not say loaded, reloaded, already "
            "loaded, done, switched, or updated. The browser owns completion status."
        )
    if reason == "printed_tool_markup":
        return (
            "Your previous response printed tool-call markup instead of using the native tools. "
            "Use the native tool now. Never print <function_calls>, <invoke>, or <parameter> tags."
        )
    if reason == "missing_view_action":
        return (
            "The user directly requested a chart/view change, but your response did not call "
            "update_view. Do it now: for a symbol/setup, call the read tool for the symbol the "
            "user named in this turn - even if you expect it to be unavailable or outside the "
            "user's plan, because the tool result decides - then copy its exact symbol + market + "
            "entry_date + hold_days/days_out into update_view. If that read fails or is refused, "
            "do not load something else in its place: say plainly why nothing was changed. Do "
            "not claim completion."
        )
    if reason == "soft_view_check":
        return (
            "If the user asked for a chart or view change, call update_view now (for a "
            "symbol/setup, read it first and copy its exact fields). If the user asked a "
            "question that needs no view change, send your previous answer again unchanged; do "
            "not load anything just to have an action."
        )
    if reason == "unconfirmed_view_promise":
        return (
            "Do not promise a future chart/view change. Either use the native read tool plus "
            "update_view now, or, if the requested symbol read explicitly failed or was out of "
            "scope, explain truthfully why no chart action was sent."
        )
    if reason == "invalid_tool_envelope":
        return (
            "Your previous tool response was malformed. Send valid native tool_use blocks with "
            "unique non-empty ids, or answer without tool syntax. Never simulate a tool call in text."
        )
    return (
        "Your previous response claimed the chart was loaded before the browser confirmed it. "
        "Do not say loaded, reloaded, already loaded, or done. Use update_view when an action is "
        "needed, state only the evidence/result, and let the client add the completion status."
    )


def _index_cards(out, cards, card_list):
    """Stash every {symbol, headline, stats} card from a briefified read-tool result so the
    load-announcement guard can name the loaded pick deterministically (the model is unreliable).
    `cards` is symbol->latest card; `card_list` keeps EVERY card so the guard can match the loaded
    setup by entry_date (a same-symbol earlier card must not leak its win rate)."""
    if not isinstance(out, dict):
        return
    def stash(c):
        if isinstance(c, dict) and c.get("symbol"):
            cards[str(c["symbol"]).upper()] = c
            card_list.append(c)
            # The exact setup of each card read this turn (a pick, a compared symbol),
            # so the phone can offer a one-tap load of it.
            _remember_setup_rows("cards", str(c["symbol"]).upper(), setup_row_data(c))
    if out.get("symbol"):
        stash(out)
    if isinstance(out.get("card"), dict):
        stash(out["card"])
    for k in _LIST_KEYS:
        if isinstance(out.get(k), list):
            for it in out[k]:
                stash(it)


# The card HEADLINE ('AAPL long - ... Won 4/10 years, avg +2.0%, ...') is derived from the per-year
# rows and is the AUTHORITATIVE record - correct even when stats.historical_win_rate is the known-
# buggy value (it has come back as the LOSS fraction). Parse win count + avg from the headline.
_HL_WIN_RE   = re.compile(r'won\s*(\d+)\s*/\s*(\d+)', re.I)
_HL_AVG_RE   = re.compile(r'avg\s*([+-]?\d+(?:\.\d+)?)\s*%', re.I)
_HL_SHARPE_RE = re.compile(r'\b(?:sharpe(?:\s+ratio)?|sr)\s*[:=]?\s*([+-]?\d+(?:\.\d+)?)', re.I)
_RPL_WIN_RE  = re.compile(r'(\d+)\s*(?:of|/)\s*(?:the\s*last\s*)?(\d+)\s*year', re.I)  # context-anchored (a conflict)
_RPL_FRAC_RE = re.compile(r'(\d+)\s*(?:of(?:\s*the\s*last)?|/)\s*(\d+)', re.I)         # lenient (counts as present)
_RPL_PCT_RE  = re.compile(r'(\d{1,3})\s*%\s*win', re.I)
_RPL_AVG_RE = re.compile(
    r'\b(?:avg|average)(?:\s+(?:return|gain|profit))?\s*(?:of|:|is|=)?\s*'
    r'([+-]?\d+(?:\.\d+)?)\s*%',
    re.I,
)
_RPL_SHARPE_RE = re.compile(
    r'\b(?:sharpe(?:\s+ratio)?|sr)\s*(?:of|:|is|=)?\s*([+-]?\d+(?:\.\d+)?)',
    re.I,
)


def _card_headline_stats(card):
    """Authoritative (wins, years, avg_or_None) for a card. Prefers the HEADLINE win token
    ('Won 4/10 years') - exact and chart-consistent - and falls back to the stats fields
    (historical_win_rate x years) for a card whose headline carries no record (e.g. a weak
    'no high-conviction edge' card). Returns None only when neither is available."""
    if not isinstance(card, dict):
        return None
    h = card.get("headline")
    if isinstance(h, str):
        mw = _HL_WIN_RE.search(h)
        if mw:
            ma = _HL_AVG_RE.search(h)
            return int(mw.group(1)), int(mw.group(2)), (float(ma.group(1)) if ma else None)
    st = card.get("stats") if isinstance(card.get("stats"), dict) else card
    # The engine's own completed-year counts beat rate x REQUESTED lookback: a symbol
    # with 8 years of history asked for 10 must read "4 of 8", not "5 of 10".
    history = card.get("history") if isinstance(card.get("history"), dict) else {}
    wins, tested = history.get("wins"), history.get("years_tested")
    if (
        isinstance(wins, int) and isinstance(tested, int)
        and not isinstance(wins, bool) and 0 <= wins <= tested and tested > 0
    ):
        avg = st.get("avg_return_pct")
        return wins, tested, (avg if isinstance(avg, (int, float)) and not isinstance(avg, bool) else None)
    wr = st.get("historical_win_rate")
    yrs = st.get("years") or card.get("years")
    try:
        n = int(float(yrs))
    except (TypeError, ValueError):
        return None
    if n > 0 and isinstance(wr, (int, float)) and not isinstance(wr, bool):
        avg = st.get("avg_return_pct")
        return round(wr * n), n, (avg if isinstance(avg, (int, float)) and not isinstance(avg, bool) else None)
    return None


def _numeric_stat(value, percent=False):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None
    text = value.strip().replace(",", "")
    if percent and text.endswith("%"):
        text = text[:-1].strip()
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _display_stat(value, signed=False):
    """Format a validated numeric viewer stat without inventing precision."""
    if value is None:
        return None
    if value.is_integer():
        rendered = str(int(value))
    else:
        rendered = ("%.2f" % value).rstrip("0").rstrip(".")
    if signed and value > 0:
        rendered = "+" + rendered
    return rendered


def loaded_pattern_suitability_response(text, current_view=None):
    """Answer a personal trade-direction ask without giving a trade verdict.

    A confirmed viewer may contribute exact historical evidence, but its stored
    long/short setting is never converted into advice about what the user should
    do. This deterministic boundary also handles the request safely when no
    chart has been confirmed.
    """
    if not isinstance(text, str) or not _PERSONAL_TRADE_DECISION_RE.search(text):
        return None

    # Evidence first, one short boundary last (TW-TASK-0031).
    boundary = (
        "TradeWave cannot tell you whether to go long or short or whether a trade "
        "is suitable for you; that decision is yours. "
        "<i>" + DISCLAIMER_TEXT + "</i>"
    )
    view = current_view if isinstance(current_view, dict) else {}
    symbol = str(view.get("symbol") or "").strip().upper()
    if view.get("view_ready") is not True or not _VS_SYMBOL_RE.fullmatch(symbol):
        return (
            "No pattern is loaded yet. Load a historical setup and I can give you its exact "
            "direction, win/loss record, average result, Sharpe ratio and downside evidence."
            "<br><br>" + boundary
        )

    direction_value = str(view.get("direction") or "").strip().lower()
    if direction_value in {"l", "long", "bullish"}:
        direction = "Long"
    elif direction_value in {"s", "short", "bearish"}:
        direction = "Short"
    else:
        direction = "unspecified"

    stats = view.get("stats") if isinstance(view.get("stats"), dict) else {}
    wins = _numeric_stat(stats.get("Num Winners"))
    losses = _numeric_stat(stats.get("Num Losers"))
    percent_profitable = _numeric_stat(stats.get("Percent Profitable"), percent=True)
    avg_result = _numeric_stat(
        stats.get("Avg Profit - All")
        if stats.get("Avg Profit - All") is not None
        else stats.get("Avg Profit"),
        percent=True,
    )
    sharpe = _numeric_stat(stats.get("Sharpe Ratio"))

    evidence = []
    if (
        wins is not None and losses is not None
        and wins >= 0 and losses >= 0
        and wins.is_integer() and losses.is_integer()
        and wins + losses > 0
    ):
        evidence.append(
            "won %d of %d completed years shown"
            % (int(wins), int(wins + losses))
        )
    elif percent_profitable is not None and 0 <= percent_profitable <= 100:
        evidence.append(
            "was profitable in %s%% of the completed years shown"
            % _display_stat(percent_profitable)
        )
    if avg_result is not None:
        evidence.append("had an average pattern result of %s%%" % _display_stat(avg_result, signed=True))
    if sharpe is not None:
        evidence.append("had a Sharpe ratio of %s" % _display_stat(sharpe))

    entry_date = str(view.get("entry_date") or view.get("start_date") or "").strip()
    days_out = view.get("days_out")
    exact_window = ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry_date) and isinstance(days_out, int):
        exact_window = " for the %s, %d-day window" % (entry_date, days_out)

    evidence_text = ""
    if evidence:
        evidence_text = "; it " + ", ".join(evidence) + "."
    else:
        evidence_text = "."
    return (
        "The loaded <b>%s</b> study is a historical <b>%s</b> pattern%s%s "
        "That is evidence for this exact historical setup, not today's market direction or a "
        "forecast; its losing years and MAE show the downside."
        % (symbol, direction, exact_window, evidence_text)
        + "<br><br>" + boundary
    )


def _card_sharpe(card):
    if not isinstance(card, dict):
        return None
    headline = card.get("headline")
    if isinstance(headline, str):
        match = _HL_SHARPE_RE.search(headline)
        if match:
            return float(match.group(1))
    stats = card.get("stats") if isinstance(card.get("stats"), dict) else card
    for key in ("sharpe_ratio", "Sharpe Ratio", "sharpe", "sr"):
        value = _numeric_stat(stats.get(key))
        if value is not None:
            return value
    return None


_CYCLE_YEAR_WORDS = {"pe0": "election years", "pe1": "post-election years",
                     "pe2": "midterm years", "pe3": "pre-election years"}


def _card_year_word(c):
    """'years', or the cycle name for an election-cycle sample. A PE+2 sample of 10 is
    '10 midterm years' (1986-2022), never 'the last 10 years' (Tara deep dive 2026-12-04:
    a writer would print a false sentence)."""
    if not isinstance(c, dict):
        return "years"
    for src in (c.get("setup"), c.get("stats"), c):
        if not isinstance(src, dict):
            continue
        for key in ("pe_cycle", "years"):
            value = str(src.get(key) or "").strip().lower()
            match = re.match(r"^(pe[0-3])\b", value)
            if match:
                return _CYCLE_YEAR_WORDS[match.group(1)]
    return "years"


def _card_entry_date(c):
    s = c.get("setup") if isinstance(c, dict) and isinstance(c.get("setup"), dict) else c
    return s.get("entry_date") if isinstance(s, dict) else None


def _card_days_out(c):
    s = c.get("setup") if isinstance(c, dict) and isinstance(c.get("setup"), dict) else c
    if not isinstance(s, dict):
        return None
    value = s.get("hold_days") if s.get("hold_days") is not None else s.get("days_out")
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _resolved_action_setup(spec, current_view=None):
    """Resolve a symbol action to one complete, exact setup identity."""
    if not isinstance(spec, dict) or not spec.get("symbol"):
        return None
    identity_fields = ("symbol", "market", "entry_date", "days_out")
    if all(field in spec for field in identity_fields):
        candidate = {
            "symbol": str(spec.get("symbol") or "").upper(),
            "market": str(spec.get("market") or ""),
            "entry_date": spec.get("entry_date"),
            "days_out": spec.get("days_out"),
        }
        if (
            _VS_SYMBOL_RE.fullmatch(candidate["symbol"])
            and candidate["market"] in _VS_MARKETS
            and isinstance(candidate["entry_date"], str)
            and _VS_DATE_RE.fullmatch(candidate["entry_date"])
            and isinstance(candidate["days_out"], int)
            and not isinstance(candidate["days_out"], bool)
            and 1 <= candidate["days_out"] <= 367
        ):
            try:
                datetime.datetime.strptime(candidate["entry_date"], "%Y-%m-%d")
                return candidate
            except ValueError:
                return None
        return None

    confirmed = _confirmed_view_setup(current_view)
    if confirmed is None or str(spec.get("symbol") or "").upper() != confirmed["symbol"]:
        return None
    for field in ("market", "entry_date", "days_out"):
        if field in spec and spec.get(field) != confirmed[field]:
            return None
    return confirmed


def _current_view_evidence_card(current_view, expected_setup):
    """Build evidence only from chart rows belonging to the confirmed view."""
    if _confirmed_view_setup(current_view) != expected_setup:
        return None
    supplied_stats = (
        current_view.get("stats")
        if isinstance((current_view or {}).get("stats"), dict)
        else {}
    )
    supplied_wins = _numeric_stat(supplied_stats.get("Num Winners"))
    supplied_losses = _numeric_stat(supplied_stats.get("Num Losers"))
    avg_return = _numeric_stat(supplied_stats.get("Avg Profit - All"), percent=True)
    sharpe = _numeric_stat(supplied_stats.get("Sharpe Ratio"))
    wins = None
    years = None
    if (
        supplied_wins is not None
        and supplied_losses is not None
        and supplied_wins >= 0
        and supplied_losses >= 0
        and supplied_wins.is_integer()
        and supplied_losses.is_integer()
        and supplied_wins + supplied_losses > 0
    ):
        wins = int(supplied_wins)
        years = int(supplied_wins + supplied_losses)

    yearly = (current_view or {}).get("yearly_results")
    if wins is None:
        if not isinstance(yearly, list) or not yearly:
            return None
        returns = []
        for row in yearly:
            value = row.get("return_pct") if isinstance(row, dict) else None
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                return None
            returns.append(float(value))
        if not returns:
            return None
        if str((current_view or {}).get("direction") or "").lower() == "short":
            returns = [-value for value in returns]
        wins = sum(value >= 0 for value in returns)
        years = len(returns)
        avg_return = sum(returns) / len(returns)

    evidence_stats = {"historical_win_rate": wins / years, "years": years}
    if avg_return is not None:
        evidence_stats["avg_return_pct"] = avg_return
    if sharpe is not None:
        evidence_stats["sharpe_ratio"] = sharpe
    return {
        "symbol": expected_setup["symbol"],
        "market": expected_setup["market"],
        "direction": str((current_view or {}).get("direction") or ""),
        "setup": {
            "entry_date": expected_setup["entry_date"],
            "hold_days": expected_setup["days_out"],
        },
        "stats": evidence_stats,
    }


def _announce_line(sym, card, neutral=False):
    """Compose a status-neutral evidence line for the requested setup.

    ``neutral`` gives the same engine figures without English words, for a reply that is
    written in another language.
    """
    if neutral:
        record = _card_headline_stats(card)
        pieces = [(card.get("direction") or "").strip(), _card_window_text(card).strip(" ,")]
        if record:
            pieces.append("%d/%d" % (record[0], record[1]))
            if record[2] is not None:
                pieces.append("%+.1f%%" % record[2])
        # No Sharpe in the plain line (Tara deep dive 2026-12-04): users asked what
        # happened, so the line is the record and the average only.
        return "<b>%s</b> %s." % (sym, " \u00b7 ".join(piece for piece in pieces if piece))
    hs = _card_headline_stats(card)
    st = card.get("stats") if isinstance(card.get("stats"), dict) else card
    direction = (card.get("direction") or "").strip()
    parts = []
    n = None
    if hs:
        wins, n, avg = hs
        parts.append("won %d of the last %d %s" % (wins, n, _card_year_word(card)))
        if avg is not None:
            parts.append("avg %+.1f%%" % avg)
    else:
        yrs = st.get("years") or card.get("years")
        try:
            n = int(float(yrs)) if yrs is not None else None
        except (TypeError, ValueError):
            n = None
        wr = st.get("historical_win_rate")
        avg = st.get("avg_return_pct")
        if isinstance(wr, (int, float)) and not isinstance(wr, bool):
            parts.append(("won %d of the last %d %s" % (round(wr * n), n, _card_year_word(card))) if n
                         else ("%d%% historical win rate" % round(wr * 100)))
        if isinstance(avg, (int, float)) and not isinstance(avg, bool):
            parts.append("avg %+.1f%%" % avg)
    stat = ", ".join(parts) if parts else (card.get("headline") or "the pattern")
    based = (" based on the last %d %s" % (n, _card_year_word(card))) if n else ""
    dirtxt = (" " + direction) if direction else ""
    return "<b>%s</b>%s%s%s: %s." % (sym, dirtxt, _card_window_text(card), based, stat)


def _card_window_text(card):
    """', Nov 17 to Dec 31 (45 days),' for a card with an exact setup, else ''."""
    entry = _card_entry_date(card)
    days = _card_days_out(card)
    if not isinstance(entry, str) or not days:
        return ""
    try:
        start = datetime.datetime.strptime(entry, "%Y-%m-%d").date()
    except ValueError:
        return ""
    # TradeWave windows are calendar days and the entry date is day 1.
    end = start + datetime.timedelta(days=days - 1)
    return ", %s %d to %s %d (%d days)," % (
        start.strftime("%b"), start.day, end.strftime("%b"), end.day, days)


def _numeric_claim_matches(raw_claim, expected):
    try:
        claim = float(raw_claim)
        decimals = len(str(raw_claim).split(".", 1)[1]) if "." in str(raw_claim) else 0
        return round(float(expected), decimals) == round(claim, decimals)
    except (TypeError, ValueError):
        return False


def _stat_conflicts(text, wins, yrs, avg=None, sharpe=None):
    """Detect a narrated setup statistic that conflicts with exact evidence."""
    text = text or ""
    correct_win = any(
        (int(match.group(1)), int(match.group(2))) == (wins, yrs)
        for match in _RPL_FRAC_RE.finditer(text)
    ) or any(
        yrs and round(int(match.group(1)) / 100.0 * yrs) == wins
        for match in _RPL_PCT_RE.finditer(text)
    )
    win_conflict = False
    if not correct_win:
        win_conflict = any(
            (int(match.group(2)) == yrs and int(match.group(1)) != wins)
            or int(match.group(1)) == int(match.group(2))
            for match in _RPL_WIN_RE.finditer(text)
        ) or any(
            yrs and round(int(match.group(1)) / 100.0 * yrs) != wins
            for match in _RPL_PCT_RE.finditer(text)
        )
    avg_claims = [match.group(1) for match in _RPL_AVG_RE.finditer(text)]
    avg_conflict = bool(avg_claims) and (
        avg is None or not any(_numeric_claim_matches(claim, avg) for claim in avg_claims)
    )
    sharpe_claims = [match.group(1) for match in _RPL_SHARPE_RE.finditer(text)]
    sharpe_conflict = bool(sharpe_claims) and (
        sharpe is None or not any(_numeric_claim_matches(claim, sharpe) for claim in sharpe_claims)
    )
    return win_conflict or avg_conflict or sharpe_conflict


def _text_segments(text):
    pieces = _REPLY_SEGMENT_SPLIT_RE.split(text or "")
    return [
        (pieces[i], pieces[i + 1] if i + 1 < len(pieces) else "")
        for i in range(0, len(pieces), 2)
    ]


def _segment_names_other_setup(segment, other, loaded_card, loaded_symbol):
    """Whether a sentence explicitly identifies ``other`` rather than the loaded setup.

    A record that differs from the loaded setup's is only acceptable when the sentence
    says whose it is: another symbol, another lookback, another duration or another
    entry date. An unlabelled record next to the loaded symbol is still a wrong claim.
    """
    other_symbol = str(other.get("symbol") or "").upper()
    if other_symbol and other_symbol != loaded_symbol:
        return _user_mentions_symbol(segment, other_symbol)
    loaded_stats = _card_headline_stats(loaded_card)
    other_stats = _card_headline_stats(other)
    if loaded_stats and other_stats and loaded_stats[1] != other_stats[1]:
        return True          # the "N of M" denominator itself names the other lookback
    plain = re.sub(r"<[^>]*>", " ", segment or "")
    other_days, loaded_days = _card_days_out(other), _card_days_out(loaded_card)
    if other_days and other_days != loaded_days and re.search(
            r"\b%d[-\s]?(?:calendar[-\s])?days?\b" % other_days, plain, re.I):
        return True
    other_entry, loaded_entry = _card_entry_date(other), _card_entry_date(loaded_card)
    if isinstance(other_entry, str) and other_entry != loaded_entry:
        try:
            when = datetime.datetime.strptime(other_entry, "%Y-%m-%d")
        except ValueError:
            return False
        if re.search(r"\b%s[a-z]*\.?\s+%d\b" % (when.strftime("%b"), when.day), plain, re.I):
            return True
    return False


_NOT_TICKER_CAPS = frozenset(
    "AI AIS ETF ETFS MFE MAE PE SR YTD TWR TWA TL TS USD US UK EOD SPX NDX DJIA "
    "AVGP PREDR PMFE API MCP FAQ OK".split())


def _segment_is_about_another_symbol(segment, loaded_symbol):
    """A sentence that names a different ticker and not the loaded one."""
    plain = re.sub(r"<[^>]*>", " ", segment or "")
    if _user_mentions_symbol(plain, loaded_symbol):
        return False
    named = set(re.findall(r"(?<![A-Za-z0-9.\-])[A-Z]{2,5}(?![A-Za-z0-9])", plain)) - _NOT_TICKER_CAPS
    return bool(named)


def _card_stat_tuple(card):
    hs = _card_headline_stats(card)
    if not hs:
        return None
    return hs[0], hs[1], hs[2], _card_sharpe(card)


def _ensure_load_named(text, actions, cards, card_list, current_view=None):
    """Guarantee the loaded pick is announced with ITS OWN correct record.

    Two failures are closed: (1) a bare confirmation with no symbol; (2) the right symbol
    with a stale or invented record. The card is matched to the loaded setup by its exact
    identity and its HEADLINE is authoritative.

    The remedy keeps the rest of the answer. A multi-part reply (several symbols, two
    lookbacks, a window comparison) legitimately quotes records that are not the loaded
    setup's; replacing the whole reply with one announce line dropped everything the user
    asked for (TW-TASK-0032 cluster 3). So: a sentence whose figures match NO evidence
    seen this turn is removed, every other sentence stays, and the loaded setup's own
    record is stated first whenever the reply quoted a different one.
    """
    text = text or ""
    loaded = [a.get("spec", {}) for a in actions
              if a.get("type") == "set_view" and isinstance(a.get("spec"), dict) and a["spec"].get("symbol")]
    if not loaded:
        return text
    spec = loaded[-1]
    sym = str(spec.get("symbol")).upper()
    expected = _resolved_action_setup(spec, current_view)
    card = None
    if expected is not None:
        for c in card_list:
            if (
                str(c.get("symbol", "")).upper() == expected["symbol"]
                and _card_market_id(c) == expected["market"]
                and _card_entry_date(c) == expected["entry_date"]
                and _card_days_out(c) == expected["days_out"]
            ):
                card = c
                break
    if card is None and expected is not None:
        card = _current_view_evidence_card(current_view, expected)
    if not card:
        if text.strip() and sym in text.upper() and not _RPL_FRAC_RE.search(text):
            # Prose that names the symbol and quotes no record needs no evidence card.
            return text
        return "<b>%s</b> chart request." % sym
    loaded_stats = _card_stat_tuple(card)
    neutral = reply_language(text) != "en"
    line = _announce_line(sym, card, neutral=neutral)
    if loaded_stats and _stat_conflicts(
        text, loaded_stats[0], loaded_stats[1], avg=loaded_stats[2], sharpe=loaded_stats[3]
    ):
        # The reply quotes a record that is not the loaded setup's. Keep every sentence
        # that some evidence from this turn supports; drop the ones nothing supports.
        others = []
        for other in list(card_list) + [
            _current_view_evidence_card(current_view, _confirmed_view_setup(current_view))
        ]:
            stats = _card_stat_tuple(other) if other else None
            if stats and other is not card:
                others.append((other, stats))
        kept = []
        for segment, separator in _text_segments(text):
            if _segment_is_about_another_symbol(segment, sym):
                kept.append(segment + separator)     # e.g. a table row quoted beside the load
                continue
            if segment.strip() and _stat_conflicts(
                segment, loaded_stats[0], loaded_stats[1],
                avg=loaded_stats[2], sharpe=loaded_stats[3],
            ) and not any(
                _segment_names_other_setup(segment, other, card, sym)
                and not _stat_conflicts(segment, stats[0], stats[1], avg=stats[2], sharpe=stats[3])
                for other, stats in others
            ):
                continue
            kept.append(segment + separator)
        remainder = re.sub(
            r"^(?:\s*<br\s*/?>\s*)+|(?:\s*<br\s*/?>\s*)+$", "", "".join(kept).strip(), flags=re.I)
        if not re.sub(r"<[^>]*>", " ", remainder).strip():
            return line
        return line + "<br><br>" + remainder
    if sym in text.upper():
        return text
    if text.strip():
        return line + "<br><br>" + text
    return line


# --- screening interception: keep Tara's "which <group> stocks" answer == the on-screen table ---
# The wave-viewer opportunity table and the gateway /scan are DIFFERENT data paths (the table uses
# its own OppList4 lookback/expand params; /scan uses a fixed entry window + its own dedup), so a
# scan can name different tickers than the rows the user is actually looking at - and broadening the
# scan window does NOT fix it (verified: now/2w/month return the same rows). So when the model scans
# the SAME market the table is already on, we answer from the passed table rows instead (a guaranteed
# match); when it scans a DIFFERENT market, we auto-switch the table to that market so the screen
# follows the names Tara gives. This keys off the model's own find_best_opportunities call, so no
# fragile intent-detection is needed.
def _single_market_id(markets_param):
    """Resolve a find_best_opportunities `markets` arg to ONE market id ('0'..'16'), or None when it
    is empty / multi-market / not a bare id. Only a single, unambiguous market can be matched against
    the opp table or auto-switched (the prompt tells the model to pass the id for a group screen)."""
    if markets_param in (None, ""):
        return None
    parts = [p.strip() for p in str(markets_param).split(",") if p.strip()]
    if len(parts) != 1:
        return None
    return parts[0] if parts[0] in _VS_MARKETS else None


# Filters a find_best_opportunities call can carry that the opp-table rows CAN satisfy themselves
# (so we can still answer from the on-screen rows). Anything else - a win-rate / winning-years floor
# (the rows carry no win rate) or a years / pe_cycle change (a different lookback => different data) -
# means the rows can't answer it, so we fall back to the real gateway scan.
_TABLE_BLOCKING_FILTERS = {"min_win_rate", "min_winning_years", "years", "pe_cycle"}


def _filter_table_rows(rows, inp):
    """Apply the row-satisfiable filters of a find_best_opportunities call (direction / min_sharpe /
    min_avg_return / min_days / max_days, then limit) to the opp-table rows. Order is preserved (the
    table is already sorted best-first by Sharpe)."""
    direction = (inp.get("direction") or "").strip().lower()

    def keep(r):
        if not isinstance(r, dict):
            return False
        if direction in ("long", "short"):
            d = "short" if str(r.get("direction", "")).upper() in ("S", "SHORT") else "long"
            if d != direction:
                return False
        sr, av, dy = r.get("sharpe_ratio"), r.get("avg_profit"), r.get("days_out")
        if inp.get("min_sharpe") is not None and (sr is None or sr < inp["min_sharpe"]):
            return False
        if inp.get("min_avg_return") is not None and (av is None or av < inp["min_avg_return"]):
            return False
        if inp.get("min_days") is not None and (dy is None or dy < inp["min_days"]):
            return False
        if inp.get("max_days") is not None and (dy is None or dy > inp["max_days"]):
            return False
        return True

    out = [r for r in rows if keep(r)]
    lim = inp.get("limit")
    if isinstance(lim, int) and not isinstance(lim, bool) and lim > 0:
        out = out[:lim]
    return out


def _rows_to_scan_cards(rows, market_id):
    """Render the passed opportunity-table rows (date/symbol/days_out/direction/avg_profit/
    sharpe_ratio - see Chatbot.js buildOppTableContext) as a scan-style result so the model narrates
    the EXACT on-screen rows. Order is preserved (the table is already sorted best-first by Sharpe)."""
    cards = []
    for r in rows[:15]:
        if not isinstance(r, dict):
            continue
        d = str(r.get("direction", "")).upper()
        direction = "short" if d in ("S", "SHORT") else "long"
        stats = {}
        if r.get("avg_profit") is not None:
            stats["avg_return_pct"] = r["avg_profit"]
        if r.get("sharpe_ratio") is not None:
            stats["sharpe_ratio"] = r["sharpe_ratio"]
        setup = {}
        if r.get("date"):
            setup["entry_date"] = r["date"]
        if r.get("days_out") is not None:
            setup["hold_days"] = r["days_out"]
        cards.append({"symbol": r.get("symbol"), "direction": direction,
                      "stats": stats, "setup": setup})
    return {"market": market_id, "source": "opportunity_table",
            "note": ("These ARE the rows currently shown in the user's opportunity table for this "
                     "group, sorted best-first by Sharpe. Name the top few from here; do NOT scan again."),
            "cards": cards}


# The gateway /scan and the wave-viewer opp table (OppList4) are DIFFERENT data paths that pick
# DIFFERENT setups per symbol (verified live: scan top = FAST/TXN/CDNS..., the real NASDAQ table top
# = AAPL/AMZN/CHTR... - AAPL is #1 in the table but absent from the scan at any years/window). Tara
# must SCREEN from OppList4, the same path the table uses, or her list won't match the screen. She
# calls it loopback as the logged-in user (their LTK carries the level + geo claims OppList4 needs).
def _opplist4_to_rows(ol):
    """Map raw OppList4 rows [date, symbol, days, dir, sharpe, avg, ...] to the dict shape
    _filter_table_rows / _rows_to_scan_cards use - mirroring Chatbot.js buildOppTableContext
    (days_out = raw + 1, avg rounded to 0.1)."""
    out = []
    for row in ol or []:
        if not isinstance(row, list) or len(row) < 6:
            continue
        try:
            days = int(float(row[2])) + 1
        except (TypeError, ValueError):
            days = None
        try:
            sr = round(float(row[4]), 2)
        except (TypeError, ValueError):
            sr = None
        try:
            av = round(float(row[5]) * 10) / 10
        except (TypeError, ValueError):
            av = None
        out.append({"date": row[0], "symbol": row[1], "days_out": days,
                    "direction": row[3], "avg_profit": av, "sharpe_ratio": sr})
    return out


def _opplist4_rows(market_id, token, years):
    """Fetch a market's opportunity-TABLE rows (OppList4, the data path the wave-viewer table uses)
    as the logged-in user, for a cross-market 'which <group> stocks' screen. Returns the row dicts or
    None on any failure (caller falls back to the gateway scan). Uses the per-env appserver URL +
    the user's own token; never raises into the chat loop."""
    base = (config.appserver_url or "").rstrip("/")
    if not base or not token:
        return None
    try:
        y = int(years)
    except (TypeError, ValueError):
        y = 0
    if y <= 0:
        y = 12                                    # React opp-table default lookback
    today = datetime.datetime.now()
    url = "%s/OppList4/%s/%s/%s/%s/%s/-/0/0" % (base, market_id, today.strftime("%B"), today.day, y, y)
    try:
        r = requests.get(url, params={"token": token, "mode": "consecutive"}, timeout=(5, 20))
    except requests.RequestException as e:
        log.warning("tara OppList4 loopback market=%s failed: %s", market_id, e)
        return None
    if r.status_code != 200:
        log.warning("tara OppList4 loopback market=%s -> %s", market_id, r.status_code)
        return None
    try:
        ol = r.json().get("OppList")
    except ValueError:
        return None
    return _opplist4_to_rows(ol) if isinstance(ol, list) else None


def _symbol_max_available_years(market_id, symbol, token, pe_cycle=None):
    """Return the symbol's selectable lookback from the viewer's StockMetaData source.

    This mirrors ``SeasonalBarChart``'s years-list builder. For consecutive years that is
    end year minus start year. For a PE cohort it is the COUNT of years in that range
    sharing the cycle's remainder (``yr % 4 == phase``), which collapses to roughly a
    quarter of the range - MSFT's ~39 consecutive years are only 9 PE+2 observations.

    Getting this wrong does not merely pick a large number: React independently steps the
    years control DOWN to the selectable maximum, so a Tara action that asked for 20 PE+2
    years fetched ``pe2-20`` while the control became 9. The transaction was waiting on a
    request key built from 20, the response carried 9, nothing ever matched, and the
    viewer sat on "loading" until a reload (2026-09-14 MSFT report; the access log shows
    the ``/ChartData4/2/2026-09-14/MSFT/44/pe2-20`` request against a 9-year control).

    Best effort: failures leave the requested lookback unchanged and React's clamp remains
    the final defense.
    """

    market = str(market_id or "").strip()
    ticker = str(symbol or "").strip().upper()
    base = (config.appserver_url or "").rstrip("/")
    if not base or not token or market not in _VS_MARKETS or not _VS_SYMBOL_RE.match(ticker):
        return None
    url = "%s/StockMetaData/%s/%s" % (base, quote(market), quote(ticker))
    try:
        response = requests.get(
            url,
            params={"token": token},
            timeout=(5, 15),
        )
    except requests.RequestException as exc:
        log.warning("tara StockMetaData %s/%s failed: %s", market, ticker, exc)
        return None
    if response.status_code != 200:
        log.warning(
            "tara StockMetaData %s/%s -> %s", market, ticker, response.status_code
        )
        return None
    try:
        metadata = response.json().get("StockMetaData")
    except (AttributeError, ValueError):
        return None
    if not isinstance(metadata, list) or len(metadata) < 2:
        return None
    try:
        first_year = int(str(metadata[0])[:4])
        last_year = int(str(metadata[1])[:4])
    except (TypeError, ValueError):
        return None
    available = last_year - first_year
    if available <= 0:
        return None
    phase = _pe_phase(pe_cycle)
    if phase is not None:
        # Mirror SeasonalBarChart: count years in [first, last) whose remainder matches.
        available = sum(1 for yr in range(first_year, last_year) if yr % 4 == phase)
        if available <= 0:
            return None
    return min(available, 99)


def _pe_phase(pe_cycle):
    """0..3 for an explicit pe0-pe3 cohort, else None (consecutive or unknown)."""
    text = str(pe_cycle or "").strip().lower()
    if len(text) == 3 and text.startswith("pe") and text[2].isdigit():
        phase = int(text[2])
        if 0 <= phase <= 3:
            return phase
    return None


_HUNDRED_YEAR_SECURITY_RE = re.compile(
    r"\b(?:100|hundred)[- ]year(?:\s+seasonal)?\s+pattern\b", re.IGNORECASE
)
_BEST_TIME_BUY_RE = re.compile(
    r"\b(?:best|strongest|good)\s+(?:historical\s+)?(?:time|date|window|period)\s+"
    r"(?:to|for)\s+(?:buy(?:ing)?|enter(?:ing)?|invest(?:ing)?(?:\s+in)?)\b|"
    r"\bwhen\b.{0,45}\b(?:buy|enter|invest\s+in)\b",
    re.IGNORECASE,
)
_HISTORICAL_WEAK_SYMBOL_RE = re.compile(
    r"\bwhen\b.{0,45}\b(?:historically\s+)?weak\b|"
    r"\b(?:historically\s+weak|weakest|bearish)\b.{0,45}"
    r"\b(?:time|date|window|period|season)\b",
    re.IGNORECASE,
)
_QUESTION_SYMBOL_STOPWORDS = _ADVICE_SYMBOL_STOPWORDS | {
    "BEST", "BUY", "DID", "DO", "DOES", "DURING", "FOR", "HISTORICALLY",
    "HOW", "IN", "INDEX", "INVEST", "LONG", "OIL", "PATTERN", "SHORT",
    "TIME", "WHEN", "WEAK", "YEAR",
}


def _market_today():
    """Return the same US-market calendar date Tara uses for date-sensitive research."""

    return datetime.datetime.now(ZoneInfo("America/New_York")).date()


def _question_symbol(text, current_view=None):
    """Extract a ticker from a research question, with loaded-view pronoun support."""

    value = str(text or "")
    for token in re.findall(
        r"(?<![A-Za-z0-9.\-])([A-Z][A-Z0-9.\-]{0,14})(?![A-Za-z0-9.\-])",
        value,
    ):
        if (
            token not in _QUESTION_SYMBOL_STOPWORDS
            and len(token) > 1
            and _plausible_ticker_token(token, value)
        ):
            return token
    # Lower-case tickers ("when is aapl weak"). Every candidate is checked, so when
    # "show me 100 year pattern" backtracks into capturing "me" it is rejected as an
    # ordinary English word instead of becoming the symbol ME.
    patterns = (
        r"\b(?:buy|enter|invest\s+in)\s+(?:the\s+)?([A-Za-z][A-Za-z0-9.\-]{0,14})\b",
        r"\bwhen\s+is\s+([A-Za-z][A-Za-z0-9.\-]{0,14})\b",
        r"\bhow\s+did\s+([A-Za-z][A-Za-z0-9.\-]{0,14})\b",
        r"\bshow\s+(?:me\s+)?(?:the\s+)?([A-Za-z][A-Za-z0-9.\-]{0,14})\b",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, value, re.IGNORECASE):
            raw = match.group(1)
            token = raw.upper()
            if (
                token not in _QUESTION_SYMBOL_STOPWORDS
                and len(token) > 1
                and _plausible_ticker_token(raw, value)
            ):
                return token
    if re.search(r"\b(?:this|current|loaded)\s+(?:stock|security|ticker|symbol|chart)\b", value, re.I):
        view = current_view if isinstance(current_view, dict) else {}
        symbol = str(view.get("symbol") or "").strip().upper()
        if _VS_SYMBOL_RE.fullmatch(symbol):
            return symbol
    return None


def _loopback_json(path, token, *, params=None, timeout=(5, 20)):
    base = (config.appserver_url or "").rstrip("/")
    if not base or not token:
        return None, None
    query = dict(params or {})
    query["token"] = token
    try:
        response = requests.get(base + path, params=query, timeout=timeout)
    except requests.RequestException as exc:
        log.warning("tara loopback %s failed: %s", path, exc)
        return None, None
    try:
        payload = response.json()
    except (AttributeError, ValueError):
        payload = None
    return response.status_code, payload if isinstance(payload, dict) else None


def _symbol_resolution_score(question, match):
    haystack = " ".join(
        str(match.get(key) or "").lower() for key in ("label", "name")
    )
    query = str(question or "").lower()
    hints = (
        (("index", "indices"), ("index", "indices")),
        (("crude", "oil"), ("crude", "oil")),
        (("future", "futures"), ("future", "futures")),
        (("commodity", "commodities"), ("commodity", "commodities")),
        (("etf", "fund"), ("etf", "fund")),
        (("stock", "equity"), ("stock", "stocks", "equity", "equities")),
    )
    score = 0
    for question_terms, match_terms in hints:
        if any(term in query for term in question_terms) and any(
            term in haystack for term in match_terms
        ):
            score += 4
    for token in set(re.findall(r"[a-z]{3,}", query)):
        if token not in {"during", "hundred", "pattern", "year", "years", "historically"} and token in haystack:
            score += 1
    return score


_CANONICAL_INDEX_SYMBOLS = frozenset({
    "COMP", "DJI", "DJIA", "NDX", "NYA", "OEX", "RUT", "SPX", "VIX",
})


# US markets in the order an unqualified ticker is read: S&P 500, NASDAQ 100, Dow 30,
# Russell 1000, Wilshire 5000, then US-listed ETFs.
_US_LISTING_ORDER = ("2", "1", "0", "3", "4", "11")
_FOREIGN_LISTING_WORDS_RE = re.compile(
    r"\b(?:london|lse|uk|u\.k\.|british|toronto|tsx|canad\w+|cdr|ftse)\b", re.IGNORECASE)


def _first_us_listing(matches):
    for market in _US_LISTING_ORDER:
        hits = [item for item in matches if str(item.get("resourceID") or "") == market]
        if len(hits) == 1:
            return hits[0]
    return None


def _us_listing_market(symbol, question, token):
    """Market id of the symbol's US listing when a bare ticker should read as US, else None."""

    if not symbol or _FOREIGN_LISTING_WORDS_RE.search(question or ""):
        return None
    if str(symbol).upper() in _SPOT_METAL_NAMES:
        return None
    status, payload = _loopback_json(
        "/ResolveSymbol/%s" % quote(str(symbol).upper()), token, timeout=(5, 15)
    )
    if status != 200 or not isinstance(payload, dict):
        return None
    matches = [item for item in payload.get("matches", []) if isinstance(item, dict)]
    markets = {str(item.get("resourceID") or "") for item in matches}
    if not (markets & {"12", "13"}) or len(markets) < 2:
        return None                    # no foreign twin: the gateway's own choice stands
    scores = [_symbol_resolution_score(question, item) for item in matches]
    if len(set(scores)) > 1:
        top = [item for item, score in zip(matches, scores) if score == max(scores)]
        if len(top) == 1:
            return None                # the question itself picks one listing
        matches = top
    selected = _first_us_listing(matches)
    return str(selected.get("resourceID")) if selected else None


_CRYPTO_WORDS_RE = re.compile(
    r"\b(?:crypto\w*|bitcoin|ethereum|altcoins?|coins?|tokens?|digital\s+assets?)\b", re.I)


def _crypto_pair_alias(symbol, token):
    """The listed crypto pair for a bare coin code (BTC -> BTC-USD), or None.

    TradeWave lists coins as <CODE>-USD in the Crypto Currencies group, while the bare
    code is often a different instrument (a future, a foreign share) or nothing at all.
    """

    code = str(symbol or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{2,6}", code):
        return None
    pair = code + "-USD"
    status, payload = _loopback_json(
        "/ResolveSymbol/%s" % quote(pair), token, timeout=(5, 15)
    )
    if status != 200 or not isinstance(payload, dict):
        return None
    matches = [item for item in payload.get("matches", [])
               if isinstance(item, dict) and str(item.get("resourceID") or "") == "16"]
    if len(matches) != 1:
        return None
    return {"symbol": pair, "market": "16", "label": str(matches[0].get("label") or ""),
            "name": str(matches[0].get("name") or "")}


def _resolve_question_symbol(symbol, question, token, current_view=None, prefer_crypto=False):
    if str(symbol).upper() in _SPOT_METAL_NAMES:
        alias = _usd_pair_alias(symbol, token)
        if alias:
            return {"status": "ok", "alias_of": str(symbol).upper(), **alias}
    if prefer_crypto or _CRYPTO_WORDS_RE.search(str(question or "")):
        alias = _crypto_pair_alias(symbol, token)
        if alias:
            return {"status": "ok", "alias_of": str(symbol).upper(), **alias}
    status, payload = _loopback_json(
        "/ResolveSymbol/%s" % quote(str(symbol).upper()), token, timeout=(5, 15)
    )
    if status != 200 or payload is None:
        return {"status": "unavailable", "symbol": str(symbol).upper()}
    matches = [item for item in payload.get("matches", []) if isinstance(item, dict)]
    if not matches:
        alias = _crypto_pair_alias(symbol, token)
        if alias:
            return {"status": "ok", "alias_of": str(symbol).upper(), **alias}
        return {"status": "not_found", "symbol": str(symbol).upper()}

    scored = [(item, _symbol_resolution_score(question, item)) for item in matches]
    best_score = max(score for _, score in scored)
    best = [item for item, score in scored if score == best_score and score > 0]
    if len(best) == 1:
        selected = best[0]
    else:
        view = current_view if isinstance(current_view, dict) else {}
        current_market = str(view.get("market") or "")
        current_symbol = str(view.get("symbol") or "").upper()
        current_match = [
            item for item in matches
            if current_symbol == str(symbol).upper()
            and str(item.get("resourceID") or "") == current_market
        ]
        if len(current_match) == 1:
            selected = current_match[0]
        elif best_score == 0 and str(symbol).upper() in _CANONICAL_INDEX_SYMBOLS and len(
            index_matches := [
                item for item in matches
                if str(item.get("resourceID") or "") == "5"
            ]
        ) == 1:
            # TradeWave's canonical index symbols should not be displaced by
            # an unrelated foreign security that happens to reuse the ticker.
            selected = index_matches[0]
        elif (us_match := _first_us_listing(best or matches)) is not None:
            # For an unqualified ticker, prefer a US listing over a foreign security
            # with the same code: the S&P 500 for MSFT, and the broader US lists for
            # a name that is not in the S&P 500 (INFY is the NYSE ADR in the Wilshire
            # 5000, not the London line). Explicit words such as CDR, London, index,
            # ETF, or crude oil score first and therefore remain authoritative.
            selected = us_match
        elif len(matches) == 1:
            selected = matches[0]
        elif (alias := _crypto_pair_alias(symbol, token)) is not None:
            # An ambiguous bare code that is also a listed coin (BTC: a CME future and a
            # London share) is read as the coin; "BTC futures" scores first and wins.
            return {"status": "ok", "alias_of": str(symbol).upper(), **alias}
        else:
            return {
                "status": "ambiguous",
                "symbol": str(symbol).upper(),
                "matches": matches,
            }
    return {
        "status": "ok",
        "symbol": str(symbol).upper(),
        "market": str(selected.get("resourceID") or ""),
        "label": str(selected.get("label") or ""),
        "name": str(selected.get("name") or ""),
    }


def _resolution_boundary(resolution):
    symbol = html.escape(str(resolution.get("symbol") or "the symbol"))
    status = resolution.get("status")
    if status == "not_found":
        return "I could not find <b>%s</b> in TradeWave's supported security lists." % symbol
    if status == "ambiguous":
        options = []
        for item in resolution.get("matches", [])[:5]:
            label = html.escape(str(item.get("label") or item.get("resourceID") or "market"))
            name = html.escape(str(item.get("name") or symbol))
            options.append("%s (%s)" % (name, label))
        return (
            "<b>%s is ambiguous.</b> Please name the market or security, such as "
            "%s, so I do not load the wrong chart." % (symbol, "; ".join(options))
        )
    return (
        "I could not verify <b>%s</b> against TradeWave's security list right now, "
        "so I have not changed the chart." % symbol
    )


def _symbol_metadata_dates(market, symbol, token):
    status, payload = _loopback_json(
        "/StockMetaData/%s/%s" % (quote(str(market)), quote(str(symbol))),
        token,
        timeout=(5, 15),
    )
    metadata = payload.get("StockMetaData") if status == 200 and payload else None
    if not isinstance(metadata, list) or len(metadata) < 2:
        return None
    try:
        return (
            datetime.date.fromisoformat(str(metadata[0])[:10]),
            datetime.date.fromisoformat(str(metadata[-1])[:10]),
        )
    except (TypeError, ValueError):
        return None


def _completed_pe2_count(bounds, today):
    if not bounds:
        return None
    first_date, last_date = bounds
    available_through = min(last_date, today)
    count = 0
    for year in range(first_date.year, available_through.year + 1):
        if year % 4 != 2:
            continue
        start = datetime.date(year, 9, 27)
        if start >= first_date and hundred_year_end_date(start) <= available_through:
            count += 1
    return min(count, 99) if count > 0 else None


def _chart_data4(market, symbol, entry_date, days_out, years_value, token, *, direction="long"):
    try:
        engine_days = int(days_out) - 1
    except (TypeError, ValueError):
        return None, None
    return _loopback_json(
        "/ChartData4/%s/%s/%s/%s/%s" % (
            quote(str(market)),
            quote(str(entry_date)),
            quote(str(symbol).upper()),
            engine_days,
            quote(str(years_value)),
        ),
        token,
        params={"comparison_direction": direction},
        timeout=(5, 30),
    )


def _stat_number(stats, key):
    if not isinstance(stats, dict):
        return None
    raw = str(stats.get(key) or "").replace("%", "").replace(",", "").strip()
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _fmt_pct(value, *, digits=1):
    if value is None:
        return "unavailable"
    rounded = round(float(value), digits)
    rendered = ("%.*f" % (digits, abs(rounded))).rstrip("0").rstrip(".")
    return ("+" if rounded >= 0 else "-") + rendered + "%"


def _verified_chart_spec(payload, expected):
    request_used = payload.get("request") if isinstance(payload, dict) else None
    if not isinstance(request_used, dict):
        return None
    try:
        spec = {
            "market": str(request_used.get("market")),
            "symbol": str(request_used.get("symbol") or "").upper(),
            "entry_date": str(request_used.get("entry_date") or ""),
            "days_out": int(request_used.get("days_out")),
            "years": int(request_used.get("years")),
            "pe_cycle": str(request_used.get("pe_cycle") or "cons"),
        }
    except (TypeError, ValueError):
        return None
    cleaned = _validate_view_spec(spec)
    for field in ("market", "symbol", "entry_date", "days_out", "pe_cycle"):
        if cleaned.get(field) != expected.get(field):
            return None
    return cleaned


def _hy_date(value):
    """'Sep 27, 2026' (the house short date with year)."""
    return "%s %s, %s" % (value.strftime("%b"), value.day, value.year)


def build_hundred_year_security_command(message, current_view, user_token, *, today=None):
    """Analyze any explicitly named security over the 100-Year Pattern dates and PE+2 cohort."""

    text = str(message or "").strip()
    if not text or not _HUNDRED_YEAR_SECURITY_RE.search(text):
        return None
    symbol = _question_symbol(text, current_view)
    if not symbol:
        return None
    resolution = _resolve_question_symbol(symbol, text, user_token, current_view)
    if resolution.get("status") != "ok":
        return {"reply": _resolution_boundary(resolution), "spec": None}

    current = today or _market_today()
    bounds = _symbol_metadata_dates(
        resolution["market"], resolution["symbol"], user_token
    )
    pe2_count = _completed_pe2_count(bounds, current)
    if not pe2_count:
        return {
            "reply": (
                "TradeWave does not have enough completed PE+2 history to evaluate "
                "<b>%s</b> over the 100-Year Pattern dates, so I have not changed the chart."
                % html.escape(resolution["symbol"])
            ),
            "spec": None,
        }

    entry_date = hundred_year_occurrence_start(current).isoformat()
    expected = {
        "market": resolution["market"],
        "symbol": resolution["symbol"],
        "entry_date": entry_date,
        "days_out": HUNDRED_YEAR_DISPLAY_DAYS,
        "pe_cycle": "pe2",
    }
    status, payload = _chart_data4(
        resolution["market"],
        resolution["symbol"],
        entry_date,
        HUNDRED_YEAR_DISPLAY_DAYS,
        "pe2-%s" % pe2_count,
        user_token,
        direction="long",
    )
    if status == 403:
        return {
            "reply": (
                "<b>%s is outside this account's available markets.</b> I cannot load or "
                "summarize that chart without the required market access."
                % html.escape(resolution["symbol"])
            ),
            "spec": None,
        }
    if status != 200 or not isinstance(payload, dict):
        return {
            "reply": "I could not retrieve the verified %s chart, so I have not changed the view."
            % html.escape(resolution["symbol"]),
            "spec": None,
        }
    spec = _verified_chart_spec(payload, expected)
    stats = payload.get("stats")
    rows = payload.get("ChartData4")
    if spec is None or not isinstance(stats, dict) or not isinstance(rows, list) or not stats:
        return {
            "reply": (
                "TradeWave could not produce the exact <b>%s</b> PE+2 chart for the "
                "100-Year Pattern dates. I have not claimed a result or changed the chart."
                % html.escape(resolution["symbol"])
            ),
            "spec": None,
        }

    winners = int(_stat_number(stats, "Num Winners") or 0)
    losers = int(_stat_number(stats, "Num Losers") or 0)
    completed = winners + losers
    worst = None
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            year = int(row.get("year"))
            value = float(str(row.get("pct") or "").split(",", 1)[0])
            row_end = hundred_year_end_date(datetime.date(year, 9, 27))
        except (TypeError, ValueError):
            continue
        # A row the engine marks incomplete (data not through the cycle end yet) is not a
        # completed observation, whatever today's date says.
        if row.get("completed") is False:
            continue
        if row_end <= current and (worst is None or value < worst[1]):
            worst = (year, value)

    symbol_html = html.escape(resolution["symbol"])
    name_html = html.escape(resolution.get("name") or resolution.get("label") or "")
    start = datetime.date.fromisoformat(entry_date)
    end = hundred_year_end_date(start)
    avg = _stat_number(stats, "Avg Profit - All")
    sharpe = _stat_number(stats, "Sharpe Ratio")
    worst_text = (
        " Worst completed observation: %s at %s." % (worst[0], _fmt_pct(worst[1]))
        if worst is not None else ""
    )
    # Timing, as the plain 100-Year reply words it (hundred_year_occurrence_status): a
    # running cycle is named with its dates; between cycles the pattern only happens in
    # midterm years, and the past cycles load. Format A: no "median".
    occurrence = hundred_year_occurrence_status(current)
    if occurrence == "completed":
        next_start = datetime.date(start.year + 4, start.month, start.day)
        timing = (
            "The 100-Year Pattern only happens in midterm years. The last cycle ended "
            "%s, and the next one starts %s. I am loading the past cycles of %s "
            "(Sep 27 through Jul 18 of the following year) on PE+2 using its actual "
            "available history."
        ) % (_hy_date(end), _hy_date(next_start), symbol_html)
    else:
        timing = ""
        if occurrence == "active":
            timing = "The %s cycle is running now. It started %s and ends %s. " % (
                start.year, _hy_date(start), _hy_date(end))
        timing += (
            "I am loading %s from Sep 27, %s through Jul 18, %s on PE+2 using its "
            "actual available history."
        ) % (symbol_html, entry_date[:4], end.year)
    reply = (
        "<b>%s during the 100-Year Pattern dates</b><br>"
        "%s%s was profitable in %s of %s completed PE+2 observations. Average return: "
        "%s; Sharpe Ratio: %s.%s<br><br>"
        "%s This applies the pattern's dates and presidential-cycle "
        "position to %s; the named 100-Year Pattern in the book is the SPX study. "
        "Historical results are not forecasts."
    ) % (
        symbol_html,
        (name_html + " (" if name_html else ""),
        (symbol_html + ")" if name_html else symbol_html),
        winners,
        completed,
        _fmt_pct(avg),
        ("%.2f" % sharpe if sharpe is not None else "unavailable"),
        worst_text,
        timing,
        symbol_html,
    )
    return {"reply": reply, "spec": spec}


def _best_waves_rows(market, symbol, years, pe_cycle, token):
    mode = "consecutive" if pe_cycle == "cons" else "pe"
    status, payload = _loopback_json(
        "/OppBySymbol/%s/%s/%s/%s/-/100" % (
            quote(str(market)), quote(str(symbol)), years, years
        ),
        token,
        params={"mode": mode},
        timeout=(5, 25),
    )
    if status != 200 or not isinstance(payload, dict):
        return status, None, None, None
    request_used = payload.get("request") if isinstance(payload.get("request"), dict) else {}
    try:
        effective_years = int(request_used.get("years"))
    except (TypeError, ValueError):
        effective_years = None
    if request_used and request_used.get("mode") != mode:
        return status, "request_mismatch", None, effective_years
    return status, payload.get("status"), payload.get("OppBySymbol"), effective_years


def _best_waves_setting_label(years, pe_cycle):
    if pe_cycle == "cons":
        return "%s consecutive years" % years
    cycle_label = {
        "pe0": "PE",
        "pe1": "PE+1",
        "pe2": "PE+2",
        "pe3": "PE+3",
    }.get(pe_cycle, pe_cycle.upper())
    return "%s %s samples" % (years, cycle_label)


def build_best_waves_command(
    message,
    current_view,
    user_token,
    *,
    default_years=None,
    default_pe_cycle=None,
    today=None,
):
    """Answer buy-timing and weak-window questions from the exact desktop Best Waves rows."""

    text = str(message or "").strip()
    is_buy = bool(_BEST_TIME_BUY_RE.search(text))
    is_weak = bool(_HISTORICAL_WEAK_SYMBOL_RE.search(text))
    if not (is_buy or is_weak):
        return None
    symbol = _question_symbol(text, current_view)
    if not symbol:
        return None
    resolution = _resolve_question_symbol(symbol, text, user_token, current_view)
    if resolution.get("status") != "ok":
        return {"reply": _resolution_boundary(resolution), "spec": None}

    view = current_view if isinstance(current_view, dict) else {}
    pe_cycle = str(view.get("pe_cycle") or default_pe_cycle or "cons").strip().lower()
    if pe_cycle == "consecutive":
        pe_cycle = "cons"
    if pe_cycle not in {"cons", "pe0", "pe1", "pe2", "pe3"}:
        pe_cycle = "cons"
    raw_years = view.get("years")
    try:
        years = int(raw_years if raw_years is not None else default_years)
    except (TypeError, ValueError):
        years = 10
    years = min(max(years, 1), 99)
    direction = "Long" if is_buy else "Short"
    current = today or _market_today()
    requested_setting = _best_waves_setting_label(years, pe_cycle)
    # The loaded view's lookback is the first choice, but it is often a setting that has
    # no Best Waves list at all (the 100-Year Pattern's 24 PE+2 samples). Rather than
    # dead-end there, fall back to the standard 10 consecutive years, then to the
    # 5-year list (a small sample, labelled as such), and say which one was used.
    settings = [(years, pe_cycle)]
    for fallback_setting in ((10, "cons"), (5, "cons")):
        if fallback_setting not in settings:
            settings.append(fallback_setting)
    tried_labels = []
    candidates = []
    feature_status = None
    fallback_used = False
    for attempt, (try_years, try_cycle) in enumerate(settings):
        tried_labels.append(_best_waves_setting_label(try_years, try_cycle))
        status, feature_status, raw_rows, effective_years = _best_waves_rows(
            resolution["market"], resolution["symbol"], try_years, try_cycle, user_token
        )
        if attempt == 0:
            if status == 403:
                return {
                    "reply": "<b>%s is outside this account's available markets.</b> I cannot scan its Best Waves."
                    % html.escape(resolution["symbol"]),
                    "spec": None,
                }
            if status != 200 or raw_rows is None:
                return {
                    "reply": "I could not retrieve %s's verified Best Waves, so I have not changed the chart."
                    % html.escape(resolution["symbol"]),
                    "spec": None,
                }
        elif status != 200 or raw_rows is None:
            break
        found = []
        for row in raw_rows if isinstance(raw_rows, list) else []:
            if not isinstance(row, list) or len(row) < 7 or str(row[3]).lower() != direction.lower():
                continue
            try:
                entry = datetime.date.fromisoformat(str(row[0])[:10])
                display_days = int(row[2]) + 1
                end = entry + datetime.timedelta(days=display_days - 1)
                sharpe = float(row[4])
                avg = float(row[5])
                median = float(row[6])
            except (TypeError, ValueError):
                continue
            if is_buy:
                if not current - datetime.timedelta(days=7) <= entry <= datetime.date(current.year, 12, 31):
                    continue
                if end < current:
                    continue
            found.append({
                "entry": entry,
                "end": end,
                "days_out": display_days,
                "sharpe": sharpe,
                "avg": avg,
                "median": median,
            })
        if found:
            candidates = found
            years = effective_years if effective_years is not None else try_years
            pe_cycle = try_cycle
            fallback_used = attempt > 0
            break
    if not candidates:
        symbol_html = html.escape(resolution["symbol"])
        tried = " or ".join(tried_labels)
        if is_buy:
            finding = (
                "<b>No qualifying upcoming Long Best Wave for %s</b> at %s: none of its "
                "Best Waves starts between now and year end." % (symbol_html, tried)
            )
        else:
            finding = (
                "<b>No qualifying weak (Short) Best Wave for %s</b> at %s: no pattern passed "
                "TradeWave's Best Waves win-rate and consistency criteria, so %s has no "
                "strongly repeating weak window on that lookback." % (symbol_html, tried, symbol_html)
            )
        return {"reply": finding, "spec": None}
    if is_buy:
        selected = max(
            candidates,
            key=lambda item: (item["sharpe"], -item["entry"].toordinal()),
        )
    else:
        selected = max(candidates, key=lambda item: item["sharpe"])

    expected = {
        "market": resolution["market"],
        "symbol": resolution["symbol"],
        "entry_date": selected["entry"].isoformat(),
        "days_out": selected["days_out"],
        "pe_cycle": pe_cycle,
    }
    years_value = str(years) if pe_cycle == "cons" else "%s-%s" % (pe_cycle, years)
    chart_status, chart_payload = _chart_data4(
        resolution["market"], resolution["symbol"], selected["entry"].isoformat(),
        selected["days_out"], years_value, user_token,
        direction="long" if is_buy else "short",
    )
    spec = _verified_chart_spec(chart_payload or {}, expected) if chart_status == 200 else None
    record_text = ""
    if spec is not None:
        years = spec["years"]
        # The engine's own completed-year record for this exact wave (W of N).
        chart_stats = chart_payload.get("stats") if isinstance(chart_payload, dict) else None
        wins = _stat_number(chart_stats, "Num Winners")
        losses = _stat_number(chart_stats, "Num Losers")
        if wins is not None and losses is not None and wins + losses > 0:
            record_text = " It %s in %d of %d completed %s." % (
                "was profitable" if is_buy else "fell", int(wins), int(wins + losses),
                "years" if pe_cycle == "cons" else "observations")
            if pe_cycle == "cons" and int(wins + losses) == int(years) + 1:
                record_text += (" That is the %d-year setting plus this year's window, which "
                                "has already finished." % int(years))
    symbol_html = html.escape(resolution["symbol"])
    start_label = selected["entry"].strftime("%b %d, %Y").replace(" 0", " ")
    end_label = selected["end"].strftime("%b %d, %Y").replace(" 0", " ")
    if is_buy:
        timing = "already started" if selected["entry"] <= current else "is upcoming"
        heading = "Next qualifying Long Best Wave for %s" % symbol_html
        lead = "%s %s and runs %s through %s." % (symbol_html, timing, start_label, end_label)
    else:
        heading = "Strongest qualifying weak window for %s" % symbol_html
        lead = "%s's Short Best Wave runs %s through %s." % (symbol_html, start_label, end_label)
    action_text = (
        "I am loading that exact chart."
        if spec is not None else
        "This account did not return the exact requested chart, so I have not claimed that it loaded."
    )
    setting_label = _best_waves_setting_label(years, pe_cycle)
    fallback_text = ""
    if fallback_used:
        skipped = " or ".join(tried_labels[:-1])
        fallback_text = " I used %s because no qualifying wave is listed at %s.%s" % (
            setting_label, skipped,
            " A %d-year sample is small; treat it as a lead, not a record." % years
            if years < 10 else "",
        )
    reply = (
        "<b>%s</b><br>%s%s Across the %s Best Waves setting, average "
        "direction-adjusted return was %s, median was %s, and Sharpe Ratio was %.2f.%s<br><br>"
        "%s The <b>Best Waves</b> dropdown above the bar chart (desktop, paid plans) lists "
        "every qualifying wave for %s. Historical timing research, not a recommendation."
    ) % (
        heading,
        lead,
        record_text,
        setting_label,
        _fmt_pct(selected["avg"]),
        _fmt_pct(selected["median"]),
        selected["sharpe"],
        fallback_text,
        action_text,
        symbol_html,
    )
    return {"reply": reply, "spec": spec, "fallback_used": fallback_used}


# TradeWave has no sector tags. "Tech stocks" is answered from the NASDAQ 100 and
# labelled as a tech-heavy index; any other sector is answered from the S&P 500 with
# a plain statement that the list is not sector-filtered, plus that sector's ETF.
_SECTOR_STOCK_NOUN = r"(?:stocks?|names|companies|shares|equities|tickers|plays)"
_SECTOR_SCREENS = (
    (r"tech(?:nology)?|software|semiconductors?|chips?|big\s+tech|faang", "technology", "XLK", "1"),
    (r"energy|oil(?:\s+(?:and|&)\s+gas)?", "energy", "XLE", None),
    (r"financials?|banks?|banking", "financial", "XLF", None),
    (r"health\s*care|healthcare|pharma(?:ceuticals?)?|biotech", "health care", "XLV", None),
    (r"utilit(?:y|ies)", "utilities", "XLU", None),
    (r"industrials?", "industrial", "XLI", None),
    (r"materials?", "materials", "XLB", None),
    (r"consumer\s+staples|staples", "consumer staples", "XLP", None),
    (r"consumer\s+discretionary|retail(?:ers)?", "consumer discretionary", "XLY", None),
    (r"real\s+estate|reits?", "real estate", "XLRE", None),
    (r"communication(?:s)?(?:\s+services)?|telecoms?|media", "communication services", "XLC", None),
)
_NAMED_UNIVERSE_RE = re.compile(
    r"\b(?:s\s*&\s*p|sp\s*500|nasdaq|ndx|dow|djia|russell|wilshire|etfs?|"
    r"futures|commodit(?:y|ies)|crypto\w*|forex)\b",
    re.IGNORECASE,
)


def build_sector_screen_command(message, user_token, *, investor_intent=None,
                                table_market=None, today=None, years_cap=None):
    """Answer "which <sector> stocks ..." honestly: TradeWave has no sector tags.

    Returns {'reply', 'actions', 'trace'} or None. The screen itself is the engine
    screen in tara_research; this only chooses the universe and says which one was
    used, so "tech" is never silently answered with an unlabelled S&P 500 list.
    """

    text = str(message or "").strip()
    if not text or not user_token:
        return None
    if investor_intent not in {None, "seasonal_stock", "weak_stock", "seasonal_current"}:
        return None
    if _NAMED_UNIVERSE_RE.search(text) or _explicit_ticker(text):
        return None
    for pattern, sector, etf, proxy_market in _SECTOR_SCREENS:
        phrase = re.search(
            r"\b(?:%s)(?:(?:\s+sector)?\s+%s|\s+sector)\b" % (pattern, _SECTOR_STOCK_NOUN),
            text, re.IGNORECASE
        )
        if not phrase:
            continue
        universe = "NASDAQ 100" if proxy_market else "S&P 500"
        # A plan without that index is screened on the widest stock index it does
        # include (Explorer: the Dow 30), and the reply says so.
        plan_markets = _plan_scope().get("markets")
        wanted_market = "1" if proxy_market else "2"
        substituted = None
        if plan_markets is not None and wanted_market not in plan_markets:
            for market_id, name in (("2", "S&P 500"), ("1", "NASDAQ 100"), ("0", "Dow 30")):
                if market_id in plan_markets:
                    substituted, universe, proxy_market = universe, name, None
                    break
        rewritten = text[:phrase.start()] + universe + " stocks" + text[phrase.end():]
        try:
            import tara_research        # lazy: tara_research imports this module
            screen_kwargs = {"today": today, "table_market": table_market}
            if years_cap is not None:
                screen_kwargs["years_cap"] = years_cap     # the plan's lookback limit
            command = tara_research.build_screen_command(rewritten, user_token, **screen_kwargs)
        except Exception:               # noqa: BLE001 - fall back to the normal path
            log.exception("tara sector screen failed")
            return None
        if not command or not command.get("reply"):
            return None
        if substituted:
            note = (
                "<b>Screened on the %s, the stock group your plan includes.</b> TradeWave "
                "has no sector tags, so this is not a %s-only list, and the %s is part of the "
                "paid plans: tradewave.ai/pricing." % (universe, sector, substituted)
            )
        elif proxy_market:
            note = (
                "<b>Screened on the NASDAQ 100, a tech-heavy index.</b> TradeWave has no "
                "sector tags, so this is not a pure %s list; some names below are not %s "
                "companies." % (sector, sector)
            )
        else:
            note = (
                "<b>TradeWave has no sector tags, so I cannot filter to %s stocks.</b> "
                "This is the whole S&amp;P 500 screen. For the sector itself, ask "
                "\"analyze %s\" (its sector ETF)." % (sector, etf)
            )
        section = '<div class="tara-analysis-section">%s</div>' % note
        reply = command["reply"]
        opening = '<div class="tara-analysis">'
        if reply.startswith(opening):
            reply = opening + section + reply[len(opening):]
        else:
            reply = note + "<br><br>" + reply
        trace = dict(command.get("trace") or {})
        trace.update({"event": "sector_proxy_screen", "sector": sector, "universe": universe})
        return {"reply": reply, "actions": command.get("actions") or [], "trace": trace}
    return None


_TABLE_SWITCH_ASK_RE = re.compile(
    r"\b(?:table|switch(?:ing)?|securities\s+group|change\s+(?:the\s+)?(?:market|group))\b", re.I)


def _append_market_switch(actions, target, user_text=None):
    """Queue a market-only set_view (switch the opp table to `target`) unless one is already queued.

    With ``user_text`` the switch is queued only when the user asked for the table or a
    group change: a scan answers in the chat and leaves the Opportunity Table alone.
    """
    if user_text is not None and not _TABLE_SWITCH_ASK_RE.search(str(user_text)):
        return
    if not any(a.get("type") == "set_view" and a.get("spec", {}).get("market") == target for a in actions):
        actions.append({"type": "set_view", "spec": {"market": target}})


# A deliberately small beginner ETF research universe. The seasonal data does
# not carry current prospectus metadata, so Tara must not call the full ETF
# market "safe": it can contain leveraged, inverse, single-stock, commodity,
# and other specialized products. These are conventional, unleveraged,
# diversified stock/bond index tickers used only as a transparent STARTING
# UNIVERSE; selection still depends solely on the historical seasonal screen.
_BEGINNER_ETF_RESEARCH_UNIVERSE = {
    "AGG", "BND", "DIA", "EFA", "IEMG", "IJH", "IWM", "SPY", "TIP",
    "VTI", "VT", "VXUS",
}


def _cards_from_result(out):
    cards = []
    if not isinstance(out, dict):
        return cards
    if isinstance(out.get("card"), dict):
        cards.append(out["card"])
    if out.get("symbol"):
        cards.append(out)
    for key in _LIST_KEYS:
        if isinstance(out.get(key), list):
            cards.extend(item for item in out[key] if isinstance(item, dict))
    unique = []
    seen = set()
    for card in cards:
        symbol = str(card.get("symbol") or "").upper()
        if not symbol or symbol in seen:
            continue
        seen.add(symbol)
        unique.append(card)
    return unique


def _filter_result_symbols(out, allowed):
    if not isinstance(out, dict):
        return out
    if out.get("symbol") and str(out.get("symbol") or "").upper() not in allowed:
        return {
            "cards": [],
            "note": "no candidates from the curated ETF research universe",
        }
    filtered = dict(out)
    for key in _LIST_KEYS:
        if isinstance(filtered.get(key), list):
            filtered[key] = [
                item for item in filtered[key]
                if isinstance(item, dict)
                and str(item.get("symbol") or "").upper() in allowed
            ]
    if isinstance(filtered.get("card"), dict):
        if str(filtered["card"].get("symbol") or "").upper() not in allowed:
            filtered.pop("card", None)
    return filtered


def _attach_win_records(out, market, token, years):
    """Add the engine's completed-year win record to opportunity-table screen rows.

    The table feed carries average return and Sharpe only, so the same screen showed
    win counts on some days and not others. Each row's record is read from the
    engine's own ChartData4 statistics for that exact window; nothing is computed here.
    """

    cards = _cards_from_result(out)[:5]
    try:
        lookback = int(years)
    except (TypeError, ValueError):
        lookback = 0
    if lookback <= 0:
        lookback = 12                                 # the React opp-table default
    if not cards or not token:
        return
    try:
        import tara_research            # lazy: tara_research imports this module
        echo_matches = tara_research._echo_matches
    except Exception:                   # noqa: BLE001 - without the check, show no record
        log.exception("tara echo check unavailable; win records skipped")
        return

    def record(card):
        setup = card.get("setup") if isinstance(card.get("setup"), dict) else {}
        status, payload = _chart_data4(
            market, card.get("symbol"), setup.get("entry_date"), setup.get("hold_days"),
            str(lookback), token, direction=card.get("direction") or "long",
        )
        stats = payload.get("stats") if status == 200 and isinstance(payload, dict) else None
        # A date-locked or capped plan gets a DIFFERENT study than the one asked for
        # (today's window, fewer years). Its record must not be shown against this row.
        if not echo_matches(payload, card.get("symbol"), setup.get("entry_date"),
                            setup.get("hold_days"), years=lookback):
            return None
        wins, losses = _stat_number(stats, "Num Winners"), _stat_number(stats, "Num Losers")
        if wins is None or losses is None or wins + losses <= 0:
            return None
        return {"wins": int(wins), "years_tested": int(wins + losses)}

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            records = list(pool.map(record, cards))
    except Exception:                                 # noqa: BLE001 - enrichment only
        log.exception("tara screen win-record enrichment failed")
        return
    for card, history in zip(cards, records):
        if history and not card.get("history"):
            card["history"] = history


def _investor_screen_result(intent, user_id, opp_table, table_market,
                            user_token, opp_table_years):
    """Run one deterministic candidate screen for the investor funnel.

    The result is sourced from the same OppList4 rows as the visible table when
    possible. ETF discovery is filtered before ranking/limiting to the curated
    starter universe; it never silently promotes an arbitrary leveraged or
    inverse fund merely because its Sharpe happens to rank first.
    """
    target = "11" if intent in {"seasonal_etf", "weak_etf"} else "2"
    direction = "short" if intent in {"weak_etf", "weak_stock"} else "long"
    # The gateway fallback below runs as the all-markets chatbot principal, so the
    # caller's plan is applied first: a stock screen moves to the broadest stock index
    # the plan includes (Explorer: Dow 30) and anything else stops at a plan boundary.
    scope = _plan_scope(user_token)
    if scope["markets"] is not None and target not in scope["markets"]:
        fallback = next(
            (m for m in ("2", "1", "0") if target == "2" and m in scope["markets"]), None)
        if fallback is None:
            return {"plan_boundary": _plan_markets_boundary([target], scope)}, target
        target = fallback
    inp = {
        "markets": target,
        "direction": direction,
        "min_avg_return": 0,
        "limit": 5,
    }

    source_rows = None
    if table_market == target and opp_table:
        source_rows = list(opp_table)
    else:
        source_rows = _opplist4_rows(target, user_token, opp_table_years)
    if source_rows is not None and target == "11":
        source_rows = [
            row for row in source_rows
            if str((row or {}).get("symbol") or "").upper()
            in _BEGINNER_ETF_RESEARCH_UNIVERSE
        ]
    if scope["row_cap"]:
        inp["limit"] = min(inp["limit"], scope["row_cap"])
    screen_rows = _filter_table_rows(source_rows, inp) if source_rows else []
    if screen_rows:
        out = _rows_to_scan_cards(screen_rows, target)
        _attach_win_records(out, target, user_token, opp_table_years)
        return out, target

    # Loopback can be unavailable (for example no browser token). The gateway
    # scan remains a valid fallback for stocks. For ETFs, request a wider set
    # and then fail closed if none belong to the curated universe.
    gateway_inp = dict(inp)
    if target == "11":
        gateway_inp["limit"] = 20
    out = _briefify(run_tool("find_best_opportunities", gateway_inp, user_id))
    if target == "11":
        out = _filter_result_symbols(out, _BEGINNER_ETF_RESEARCH_UNIVERSE)
    return out, target


def _display_month_day(value):
    if not isinstance(value, str):
        return ""
    try:
        parsed = datetime.datetime.strptime(value, "%Y-%m-%d")
        return parsed.strftime("%b %d").replace(" 0", " ")
    except ValueError:
        return value[:24]


def _pct(value):
    number = _numeric_stat(value, percent=True)
    return ("%+.1f%%" % number) if number is not None else None


def _investor_candidate_line(card, weak=False):
    symbol = re.sub(r"[^A-Z0-9.\-]", "", str(card.get("symbol") or "").upper())[:15]
    if not symbol:
        return None
    setup = card.get("setup") if isinstance(card.get("setup"), dict) else card
    stats = card.get("stats") if isinstance(card.get("stats"), dict) else card
    history = card.get("history") if isinstance(card.get("history"), dict) else {}
    pieces = []
    entry = _display_month_day(setup.get("entry_date")) if isinstance(setup, dict) else ""
    days = _card_days_out(card)
    if entry:
        pieces.append(("weak window near " if weak else "window near ") + entry)
    if days:
        pieces.append("%d-day study" % days)

    hs = _card_headline_stats(card)
    if hs:
        wins, years, _ = hs
        pieces.append(("underlying fell in %d of %d years" if weak else "profitable in %d of %d years")
                      % (wins, years))
    elif history.get("wins") is not None and history.get("years_tested"):
        pieces.append(("underlying fell in %d of %d years" if weak else "profitable in %d of %d years")
                      % (history["wins"], history["years_tested"]))

    avg = _numeric_stat(stats.get("avg_return_pct"), percent=True) if isinstance(stats, dict) else None
    if avg is not None:
        pieces.append(
            "underlying avg move %+.1f%%" % (-avg)
            if weak else "avg historical return %+.1f%%" % avg
        )
    sharpe = _card_sharpe(card)
    if sharpe is not None:
        pieces.append("Sharpe %.2f" % sharpe)

    worst = history.get("worst_year") if isinstance(history.get("worst_year"), dict) else None
    if not weak and worst and _pct(worst.get("return_pct")):
        pieces.append("worst close %s (%s)" % (_pct(worst.get("return_pct")), worst.get("year")))
    return "<b>%s</b> — %s." % (symbol, "; ".join(pieces) if pieces else "historical candidate")


def _investor_screen_response(intent, out, user_text, market=None):
    weak = intent in {"weak_etf", "weak_stock"}
    etf = intent in {"seasonal_etf", "weak_etf"}
    if isinstance(out, dict) and out.get("plan_boundary"):
        return html.escape(str(out["plan_boundary"]), quote=False)
    candidates = _cards_from_result(out)[:5]
    if not candidates:
        if etf:
            return (
                "I couldn't produce a curated ETF seasonal screen from the available data, so I "
                "won't substitute a specialized or leveraged fund. No candidate was selected; "
                "please try the ETF screen again when the market data is available."
            )
        return (
            "I couldn't retrieve a complete historical seasonal screen, so I won't choose or "
            "invent a candidate. I haven't changed the chart; please try the screen again."
        )

    if market is None and isinstance(out, dict):
        market = out.get("market")          # the screen records which index it read
    stock_universe = {"0": "Dow 30 stock", "1": "NASDAQ 100 stock"}.get(str(market), "S&P 500 stock")
    universe = "broad, unleveraged ETF" if etf else stock_universe
    if weak:
        heading = (
            "<b>Historically weak %s windows starting now</b>, ranked by the strength of the "
            "short-direction record (research candidates, not sell or short recommendations):"
            % universe
        )
    else:
        heading = (
            "<b>Bullish %s seasonal windows starting now</b>, ranked by Sharpe (research "
            "candidates, not recommendations):" % universe
        )
    lines = [line for line in (
        _investor_candidate_line(card, weak=weak) for card in candidates
    ) if line]
    # One short closing line. The ~70-word fixed disclaimer that used to follow every
    # screen buried the list (production triage 2026-11-17).
    footer = []
    if re.search(r"(?:\$\s*[\d,.]+|\bi\s+(?:have|got)\s+[\d,.]+)", user_text or "", re.I):
        footer.append("Your dollar amount was not used to rank the patterns or assign a position size.")
    if etf:
        footer.append("Leveraged, inverse and single-stock ETFs are left out of this starter list.")
    footer.append("Historical seasonal records only; name a ticker to see its full evidence.")
    return heading + "<br>" + "<br>".join(lines) + "<br><br>" + " ".join(footer)


def _weak_symbol_response(symbol, out, actions, current_view=None):
    candidates = _cards_from_result(out)
    if not candidates:
        return (
            "I couldn't retrieve a verified weak-period study for <b>%s</b>, so I haven't "
            "changed the chart or inferred a losing window." % symbol
        )
    card = candidates[0]
    card_list = [card]
    spec = {
        "symbol": str(card.get("symbol") or symbol).upper(),
        "market": _card_market_id(card),
        "entry_date": _card_entry_date(card),
        "days_out": _card_days_out(card),
    }
    cleaned = _validate_view_spec(spec, current_view=current_view)
    if cleaned and _view_spec_is_grounded(cleaned, card_list, current_view=current_view):
        _queue_view_action(actions, cleaned)
    line = _investor_candidate_line(card, weak=True)
    return (
        (line or "<b>%s</b> weak-period study." % symbol)
        + " This identifies recurring historical weakness in the underlying; it is not a sell "
          "or short recommendation, and the pattern may not repeat."
    )


# Haiku often glues a closing call-to-action onto the last list item with just a space ("...29 days
# Want me to pull one up?") - and a bare space/newline does not render as a line break in the chat
# HTML. Guarantee the CTA lands on its own line: insert <br><br> before a recognized trailing CTA
# when it is not already break-separated. Anchored to end-of-string + a small phrase set => safe.
_TRAILING_CTA = re.compile(
    r'([^\s>])[ \t\n]+((?:Want me to|Want to|Want a|Should I|Say the word|Let me know)\b[^<>]*[.?!])\s*$',
    re.IGNORECASE,
)


def _break_before_cta(text):
    return _TRAILING_CTA.sub(r'\1<br><br>\2', text or '')


def _full_history_years(request_spec):
    if not isinstance(request_spec, dict):
        return None
    value = request_spec.get("years")
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 99):
        return None
    return value


def _apply_full_history_request(name, inp, request_spec):
    """Apply a deterministic max-history command to a provider's tool arguments.

    Models may treat 99 (the schema ceiling) as a magic "max" value or may reselect a
    symbol's best setup after the lookback changes.  The client supplied the exact real
    history limit and loaded window, so keep the provider's read on that same setup.
    """

    years = _full_history_years(request_spec)
    out = dict(inp) if isinstance(inp, dict) else {}
    if years is None:
        return out
    if name == "update_view":
        # This command changes one knob on the already-loaded setup. Do not let a
        # provider opportunistically switch the symbol/window in the same action.
        out = {"years": years}
    elif name == "analyze_symbol":
        out = {
            field: request_spec[field]
            for field in (
                "symbol", "market", "entry_date", "days_out", "direction", "pe_cycle", "years"
            )
            if field in request_spec
        }
    elif name == "get_symbol_patterns":
        # This is not the preferred tool for a loaded-window lookback change, but if a
        # provider chooses it, keep it on the verified loaded symbol and lookback.
        out = {
            field: request_spec[field]
            for field in ("symbol", "market", "pe_cycle", "years")
            if field in request_spec
        }
    return out


def _enforce_full_history_action(actions, request_spec):
    """Guarantee the viewer receives the same exact lookback used by the read tool."""

    years = _full_history_years(request_spec)
    if years is None:
        return
    found = False
    for action in actions:
        if not isinstance(action, dict) or action.get("type") != "set_view":
            continue
        spec = action.get("spec")
        if not isinstance(spec, dict):
            continue
        action["spec"] = {"years": years}
        found = True
    if not found:
        actions.append({"type": "set_view", "spec": {"years": years}})


def _viewer_year_entry_date(value, viewer_year):
    """Anchor a recurring setup's month/day to the viewer's current occurrence year."""

    if not isinstance(value, str) or not isinstance(viewer_year, int):
        return value
    try:
        parsed = datetime.datetime.strptime(value, "%Y-%m-%d").date()
        return parsed.replace(year=viewer_year).isoformat()
    except (TypeError, ValueError):
        return value


def _card_effective_years(card, preferred_years=None):
    """Resolve the target symbol's usable lookback from its verified card."""

    if not isinstance(card, dict):
        return preferred_years
    stats = card.get("stats") if isinstance(card.get("stats"), dict) else card
    requested = preferred_years if isinstance(preferred_years, int) else stats.get("years")
    try:
        requested = int(requested)
    except (TypeError, ValueError):
        requested = None
    headline_stats = _card_headline_stats(card)
    available = headline_stats[1] if headline_stats else None
    if requested is not None and available is not None:
        return min(requested, available)
    return requested if requested is not None else available


def _card_view_spec(card, symbol, viewer_year, preferred_years=None):
    """Build the smallest concrete viewer spec from a verified read-tool card."""

    if not isinstance(card, dict):
        return {}
    setup = card.get("setup") if isinstance(card.get("setup"), dict) else card
    candidate = {"symbol": symbol}
    if card.get("market") is not None:
        candidate["market"] = str(card["market"])
    entry_date = setup.get("entry_date") if isinstance(setup, dict) else None
    if entry_date:
        candidate["entry_date"] = _viewer_year_entry_date(entry_date, viewer_year)
    hold_days = setup.get("hold_days") if isinstance(setup, dict) else None
    if isinstance(hold_days, int) and not isinstance(hold_days, bool):
        candidate["days_out"] = hold_days
    years = _card_effective_years(card, preferred_years)
    if years is not None:
        candidate["years"] = years
    return _validate_view_spec(candidate)


def _enforce_named_symbol_action(
    actions, cards, symbol, viewer_year, preferred_years=None
):
    """Keep a named-symbol override on that symbol and the current recurrence year."""

    target = str(symbol or "").strip().upper()
    if not target or not _VS_SYMBOL_RE.match(target):
        return
    actions[:] = [
        action
        for action in actions
        if not (
            isinstance(action, dict)
            and action.get("type") == "set_view"
            and isinstance(action.get("spec"), dict)
            and action["spec"].get("symbol")
            and str(action["spec"]["symbol"]).strip().upper() != target
        )
    ]
    card = cards.get(target) if isinstance(cards, dict) else None
    effective_years = _card_effective_years(card, preferred_years)
    matching_action = None
    for action in actions:
        if not isinstance(action, dict) or action.get("type") != "set_view":
            continue
        spec = action.get("spec")
        if not isinstance(spec, dict):
            continue
        action_symbol = str(spec.get("symbol") or "").strip().upper()
        if action_symbol == target:
            matching_action = action
    if matching_action is not None:
        spec = matching_action["spec"]
        if spec.get("entry_date"):
            spec["entry_date"] = _viewer_year_entry_date(
                spec["entry_date"], viewer_year
            )
        if effective_years is not None:
            spec["years"] = effective_years
        matching_action["spec"] = _validate_view_spec(spec)
        return

    spec = _card_view_spec(card, target, viewer_year, preferred_years)
    if {"symbol", "entry_date", "days_out"}.issubset(spec):
        actions.append({"type": "set_view", "spec": spec})


# ---------------------------------------------------------------------------
# TW-TASK-0031: read-tool recoveries. Each one keeps the TradeWave engine as the
# only source of numbers and tells the user exactly what was substituted.
# ---------------------------------------------------------------------------

# Markets the engine scores with AI (US stocks and ETFs). Mirrors apiserver tiers.ML_MARKETS.
_AI_SCORE_MARKETS = frozenset({"0", "1", "2", "3", "4", "11"})
DISCLAIMER_TEXT = (
    "Past performance and model estimates do not guarantee future results. "
    "TradeWave provides research context, not individualized recommendations."
)


def _verified_claims():
    """Claims the chat route VERIFIED for this request, or None when there are none.

    The plan gate must never read a token itself: the request body can carry any
    token, forged or borrowed, next to the one the route actually authenticated (a
    level-1 token in the query string with a body token claiming level 6). The only
    trusted source is ``g.chatbot_jwt``, which ``check_for_token`` sets after checking
    the signature, audience and issuer.
    """

    try:
        from flask import g, has_request_context
        if not has_request_context():
            return None
        claims = getattr(g, "chatbot_jwt", None)
    except Exception:               # noqa: BLE001 - no trusted claims means no access
        return None
    return claims if isinstance(claims, dict) else None


_NO_ACCESS_SCOPE = {"markets": frozenset(), "ai": False, "row_cap": None, "level": None,
                    "date_locked": frozenset()}


def _plan_scope(_token=None):
    """What this caller's plan allows: markets, AI scores, row cap, date-locked markets.

    Tara reaches the gateway as the internal chatbot principal, which is scoped to every
    market and to AI scoring. The user's own plan therefore has to be applied here, from
    the same config the engine uses (level_access_hierarchy, ml_score_access_*), before
    any gateway call. ``markets`` None means unrestricted (admin/service accounts only).

    The plan comes from the route's verified claims and from nothing else. The token
    argument is accepted for call-site compatibility and is deliberately ignored. No
    verified claims, or a level the config does not know, means no market and no AI.
    """

    claims = _verified_claims()
    if not claims:
        return dict(_NO_ACCESS_SCOPE)
    if claims.get("is_admin") or claims.get("is_service_account"):
        return {"markets": None, "ai": True, "row_cap": None, "level": "admin",
                "date_locked": frozenset()}
    level = str(claims.get("user_level", ""))
    markets = set(getattr(config, "level_access_hierarchy", {}).get(level, []))
    if getattr(config, "ml_score_access_mode", "level") == "list":
        ai = str(claims.get("user", "")) in getattr(config, "ml_score_userids", [])
    else:
        ai = level in getattr(config, "ml_score_access_levels", [])
    row_cap = getattr(config, "max_opportunities_loggedin_free", None) if level == "1" else None
    locked = set(getattr(config, "level_access_hierarchy_free_registered", {}).get(level, []))
    return {"markets": markets, "ai": ai and bool(markets), "row_cap": row_cap, "level": level,
            "date_locked": locked}


def _market_label(market_id):
    name = str(config.available_resources.get(str(market_id), "market %s" % market_id))
    return name.title().replace("Etfs", "ETFs").replace("Nasdaq", "NASDAQ")


_PLAN_NAMES = {"1": "Explorer (free)", "2": "Navigator", "4": "Analyst", "5": "Analyst",
               "6": "Strategist", "7": "Strategist"}


def plan_context_lines():
    """Verified plan facts for the model's live context, or [] when there are none.

    Built from the same verified claims and config tables as the tool-level plan gate
    (``_plan_scope``), so the prose and the gate can never disagree. This only informs
    the answer; enforcement stays in the tool path.
    """

    scope = _plan_scope()
    level = scope.get("level")
    if level is None:
        return []
    if level == "admin":
        return ["USER PLAN (verified): internal/admin account with every market and AI scores."]
    name = _PLAN_NAMES.get(str(level))
    if not name:
        return []
    included = sorted(scope["markets"] or (), key=lambda value: int(value))
    everything = sorted(
        (m for m in config.available_resources if str(m) in _VS_MARKETS),
        key=lambda value: int(value),
    )
    missing = [m for m in everything if m not in included]
    years_cap = getattr(config, "num_years_allowed_by_level", {}).get(str(level))
    lines = [
        "USER PLAN (verified for this request; a Strategist level can also be the 7-day "
        "new-account trial): %s." % name,
        "- Markets this plan can scan and load: %s."
        % (", ".join(_market_label(m) for m in included) or "none"),
    ]
    if missing:
        lines.append(
            "- Not included in this plan: %s." % ", ".join(_market_label(m) for m in missing)
        )
    lines.append(
        "- Lookback: %s."
        % ("up to %s years" % years_cap if years_cap else "full available history")
    )
    lines.append(
        "- AI scores (AIS, AI Win%, PredR, PMFE): "
        + ("included, for US stocks and ETFs." if scope["ai"]
           else "not included (Analyst and Strategist plans).")
    )
    if scope.get("row_cap"):
        lines.append(
            "- Opportunity lists show the top %s results, and the start date is locked to today."
            % scope["row_cap"]
        )
    lines.extend(plan_ladder_lines(str(level)))
    return lines


_LADDER_LEVELS = (("1", "Explorer (free)"), ("2", "Navigator"), ("4", "Analyst"),
                  ("6", "Strategist"))


def plan_ladder_lines(user_level=None):
    """The plan ladder from the engine's own access tables: which plan first includes what.

    Derived from config (level_access_hierarchy, num_years_allowed_by_level,
    ml_score_access_levels), so "the cheapest plan that includes crypto" is a fact the
    model reads instead of a guess. Prices stay in the knowledge base.
    """

    hierarchy = getattr(config, "level_access_hierarchy", {})
    everything = sorted(
        (m for m in config.available_resources if str(m) in _VS_MARKETS),
        key=lambda value: int(value),
    )
    lines = [
        "PLAN LADDER (cheapest first: %s). TradeWave has %d markets (securities groups) in "
        "total: %s." % (
            ", ".join(name for _level, name in _LADDER_LEVELS), len(everything),
            ", ".join(_market_label(m) for m in everything)),
    ]
    seen = set()
    own_level = {"5": "4", "7": "6"}.get(str(user_level), str(user_level))
    for level, name in _LADDER_LEVELS:
        markets = [m for m in everything if m in set(hierarchy.get(level, []))]
        added = [m for m in markets if m not in seen]
        seen.update(markets)
        years_cap = getattr(config, "num_years_allowed_by_level", {}).get(level)
        ai = level in getattr(config, "ml_score_access_levels", [])
        lines.append(
            "- %s%s: %d market%s%s; lookback %s; AI scores: %s." % (
                name,
                " (this user's plan)" if own_level == level else "",
                len(markets), "" if len(markets) == 1 else "s",
                (" - adds " + ", ".join(_market_label(m) for m in added)) if added else "",
                ("up to %s years" % years_cap) if years_cap else "full history",
                "yes (US stocks and ETFs)" if ai else "no",
            )
        )
    lines.append(
        "- The cheapest plan for a market is the first one above that adds it. Custom "
        "start dates need a paid plan (Explorer's start date is locked to today)."
    )
    return lines


def ai_scores_entitled():
    """Whether the verified caller's plan includes AI scores (same gate as the tools)."""

    return bool(_plan_scope().get("ai"))


def _requested_market_ids(markets_param):
    """Market ids named in a scan's ``markets`` argument (ids or catalog names)."""

    if markets_param in (None, ""):
        return []
    names = {
        re.sub(r"[^a-z0-9]", "", str(name).lower()): market_id
        for market_id, name in config.available_resources.items()
    }
    found = []
    for part in str(markets_param).split(","):
        part = part.strip()
        if part in _VS_MARKETS:
            found.append(part)
            continue
        squashed = re.sub(r"[^a-z0-9]", "", part.lower())
        match = names.get(squashed) or next(
            (market_id for name, market_id in names.items()
             if squashed and (name.startswith(squashed) or squashed.startswith(name))), None)
        found.append(match or "?")
    return found


def _plan_markets_boundary(blocked, scope):
    allowed = sorted(scope["markets"], key=lambda value: int(value))
    included = ", ".join(_market_label(m) for m in allowed) or "no markets"
    return (
        "%s %s not included in your plan, so I have not screened %s. Your plan covers %s. "
        "Plans are at tradewave.ai/pricing."
        % (" and ".join(_market_label(m) for m in blocked),
           "is" if len(blocked) == 1 else "are",
           "it" if len(blocked) == 1 else "them", included)
    )


def _apply_plan_to_scan(inp, scope):
    """Clamp a scan to the caller's plan. Returns (inp, boundary_text_or_None)."""

    if scope["markets"] is None:
        return inp, None
    inp = dict(inp)
    asked = _requested_market_ids(inp.get("markets"))
    allowed = [m for m in asked if m in scope["markets"]]
    blocked = [m for m in asked if m != "?" and m not in scope["markets"]]
    if asked and not allowed and blocked:
        return inp, _plan_markets_boundary(blocked, scope)
    chosen = allowed or sorted(scope["markets"], key=lambda value: int(value))
    if not chosen:
        return inp, "Your plan does not include any market I can screen."
    inp["markets"] = ",".join(chosen)
    if allowed and blocked:
        inp["_plan_dropped"] = (
            "%s %s not included in your plan, so this screen covers %s only."
            % (" and ".join(_market_label(m) for m in blocked),
               "is" if len(blocked) == 1 else "are",
               " and ".join(_market_label(m) for m in allowed))
        )
    if scope["row_cap"]:
        try:
            inp["limit"] = min(int(inp.get("limit") or scope["row_cap"]), scope["row_cap"])
        except (TypeError, ValueError):
            inp["limit"] = scope["row_cap"]
    return inp, None


def _ai_plan_block(inp, scope):
    """Why AI scores cannot be used for this scan under the caller's plan, or None."""

    if not scope["ai"]:
        return (
            "AI scores (AIS, AI Win%, PredR) are not included in your plan, so this list is "
            "ranked by Sharpe on the historical record. They are part of the Analyst and "
            "Strategist plans: tradewave.ai/pricing."
        )
    asked = [m for m in _requested_market_ids(inp.get("markets")) if m != "?"]
    if asked and not any(m in _AI_SCORE_MARKETS for m in asked):
        return (
            "AI scores cover US stocks and ETFs only, so this list is ranked by Sharpe on the "
            "historical record."
        )
    return None


# ISO 4217 precious-metal codes. Traders say "XAU" for spot gold; TradeWave lists the
# spot pair (XAUUSD) in Forex, while a bare XAU also collides with an unrelated index
# and a Toronto stock.
_SPOT_METAL_NAMES = {"XAU": "gold", "XAG": "silver", "XPT": "platinum", "XPD": "palladium"}


def _usd_pair_alias(symbol, token):
    """Resolve a bare currency/metal code to its listed USD pair, or return None."""

    code = str(symbol or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3,4}", code) or code.endswith("USD"):
        return None
    pair = code + "USD"
    status, payload = _loopback_json(
        "/ResolveSymbol/%s" % quote(pair), token, timeout=(5, 15)
    )
    if status != 200 or not isinstance(payload, dict):
        return None
    matches = [item for item in payload.get("matches", []) if isinstance(item, dict)]
    if len(matches) != 1:
        return None
    market = str(matches[0].get("resourceID") or "")
    if market not in _VS_MARKETS:
        return None
    return {
        "symbol": pair,
        "market": market,
        "label": str(matches[0].get("label") or ""),
        "name": str(matches[0].get("name") or ""),
    }


def _metal_spot_alias(inp, token):
    """The spot pair for a bare metal code, unless the caller named a market that
    really lists the bare code (XAU is also an index in market 5)."""

    code = str((inp or {}).get("symbol") or "").strip().upper()
    if code not in _SPOT_METAL_NAMES:
        return None
    alias = _usd_pair_alias(code, token)
    if not alias:
        return None
    market = str((inp or {}).get("market") or "").strip()
    if market and market != alias["market"]:
        status, payload = _loopback_json(
            "/ResolveSymbol/%s" % quote(code), token, timeout=(5, 15)
        )
        listed = {
            str(item.get("resourceID") or "")
            for item in (payload or {}).get("matches", []) if isinstance(item, dict)
        } if status == 200 else set()
        if market in listed:
            return None
    return alias


def _alias_note(original, alias):
    metal = _SPOT_METAL_NAMES.get(str(original).upper())
    described = ("spot %s, " % metal) if metal else ""
    return "%s was read as %s%s (%s)." % (
        str(original).upper(), described, alias["symbol"],
        alias.get("name") or alias.get("label") or "TradeWave listing",
    )


# The model restates a plan boundary in its own words ("isn't included in your current
# plan", "your plan covers Dow 30 only"); any of them means the note is already there.
_PLAN_BOUNDARY_MARKER = (
    r"(?:not|n['\u2019]t)\s+(?:included|part\s+of|covered|available)\b[^.]{0,60}\bplan\b"
    r"|\bplan\b[^.]{0,60}(?:does\s+not|doesn['\u2019]t)\s+(?:include|cover)\b"
    r"|\byour\s+(?:\w+\s+){0,2}plan\s+(?:only\s+)?(?:covers|includes)\b"
    r"|\b(?:requires|needs|part\s+of)\s+(?:the\s+|an?\s+)?(?:navigator|analyst|strategist)\b"
    r"|\b(?:outside|beyond|not\s+(?:in|on|within|under))\s+(?:of\s+)?your\s+(?:\w+\s+){0,2}plan\b"
    r"|\byour\s+(?:\w+\s+){0,2}plan\s+(?:is\s+limited\s+to|only\s+(?:covers|includes))\b"
)


def _add_turn_note(turn_notes, key, text, marker):
    """Queue one sentence the final reply must contain (deduplicated by key)."""

    if isinstance(turn_notes, list) and not any(note.get("key") == key for note in turn_notes):
        turn_notes.append({"key": key, "text": text, "marker": marker})


def _apply_turn_notes(final_text, turn_notes):
    """Prepend any queued substitution notice the model's prose left out.

    A recovery (alias, no detected pattern, adjusted threshold, missing AI scores) is
    only honest when the user is told about it. The model usually says so; this makes
    it certain without rewriting an answer that already did.
    """

    text = final_text or ""
    if re.match(r"\s*I couldn't (?:send|complete|resolve)\b", text):
        # A failed turn carries no result to annotate - but when the reason is the
        # caller's plan, that reason is the answer, not a generic "try again".
        reasons = [note["text"] for note in turn_notes or []
                   if note.get("key") in {"date_locked", "plan_boundary"}]
        return " ".join(reasons) if reasons else text
    missing = []
    for note in turn_notes or []:
        plain = re.sub(r"<[^>]*>", " ", text)
        if not re.search(note["marker"], plain, re.IGNORECASE):
            missing.append(note["text"])
    if not missing:
        return text
    return " ".join(missing) + ("<br><br>" + text if text.strip() else "")


def _is_no_detected_setup(out):
    if not isinstance(out, dict) or not out.get("error"):
        return False
    return (
        out.get("code") == "not_found"
        and "no seasonal setup" in str(out.get("message") or "").lower()
    )


_DEFAULT_PLAIN_WINDOW_DAYS = 30


def _is_empty_read(out):
    """A symbol read that came back as a card with no record and no statistics at all."""

    card = out.get("card") if isinstance(out, dict) else None
    if not isinstance(card, dict) or out.get("error"):
        return False
    stats = card.get("stats") if isinstance(card.get("stats"), dict) else {}
    return _card_headline_stats(card) is None and all(
        stats.get(key) is None for key in ("avg_return_pct", "historical_win_rate", "sharpe_ratio"))


def _analyze_with_recoveries(inp, user_id, user_token, turn_notes):
    """analyze_symbol with two recoveries: a USD-pair alias and a plain-window study.

    1. A bare metal/currency code (XAU) is read as its listed USD pair (XAUUSD).
    2. When TradeWave's detector lists NO qualifying pattern for the symbol (ROKU:
       short, volatile history), the engine can still study any exact window. Tara
       then reports the plain window starting today and says clearly that it is not
       a detected pattern, instead of "could not retrieve".
    """

    inp = dict(inp or {})
    original = str(inp.get("symbol") or "").strip().upper()
    alias = None
    alias = _metal_spot_alias(inp, user_token)
    if alias:
        # The model often pairs "XAU" with the Forex or commodities market; only a
        # market that really lists the bare code (the XAU index) keeps it.
        inp["symbol"], inp["market"] = alias["symbol"], alias["market"]
    out = run_tool("analyze_symbol", inp, user_id)
    if (
        alias is None
        and isinstance(out, dict) and out.get("error")
        and not inp.get("market")
        and not _is_no_detected_setup(out)
    ):
        # Unknown bare code: try its USD pair before giving up.
        alias = _usd_pair_alias(original, user_token)
        if alias:
            inp["symbol"], inp["market"] = alias["symbol"], alias["market"]
            out = run_tool("analyze_symbol", inp, user_id)
    if alias is None and not inp.get("market") and _is_empty_read(out) and (
            crypto := _crypto_pair_alias(original, user_token)):
        # A bare coin code (BTC) is not a stock: the stock lookup comes back with a card
        # that has no statistics. Read the listed crypto pair instead and say so.
        alias = crypto
        inp["symbol"], inp["market"] = alias["symbol"], alias["market"]
        out = run_tool("analyze_symbol", inp, user_id)
    if _is_empty_read(out):
        # Say what happened. An empty card is "TradeWave has no study for this symbol
        # here", never "it has no completed years yet".
        out = dict(out)
        out["read_note"] = (
            "TradeWave returned no statistics for %s on these dates: the symbol was not found "
            "with usable history in the market that was searched. Say exactly that; do not say "
            "it has no completed years, and do not quote a record for it."
            % str(inp.get("symbol") or original).upper())
    pinned = bool(inp.get("entry_date") or inp.get("period") or inp.get("reverse"))
    detector_note = None
    if _is_no_detected_setup(out) and not pinned:
        try:
            days = int(inp.get("days_out") or _DEFAULT_PLAIN_WINDOW_DAYS)
        except (TypeError, ValueError):
            days = _DEFAULT_PLAIN_WINDOW_DAYS
        days = min(max(days, 2), 367)
        retry = dict(inp)
        retry["entry_date"] = _market_today().isoformat()
        retry["days_out"] = days
        plain = run_tool("analyze_symbol", retry, user_id)
        plain_card = plain.get("card") if isinstance(plain, dict) else None
        if isinstance(plain_card, dict) and _card_headline_stats(_brief_card(plain_card)):
            symbol = str(inp.get("symbol") or original).upper()
            side = " %s" % inp["direction"] if inp.get("direction") in ("long", "short") else ""
            detector_note = (
                "TradeWave's pattern detector lists no qualifying%s seasonal pattern for %s "
                "starting now, so this is the plain %d-day window from today, not a detected "
                "pattern." % (side, symbol, days)
            )
            out = plain
            out["detector_note"] = detector_note
            out["other_setups"] = []
            _add_turn_note(
                turn_notes, "no_detected_pattern", html.escape(detector_note, quote=False),
                r"no\s+(?:qualifying|detected)|not\s+a\s+detected|does\s+not\s+(?:list|have)|"
                r"(?:doesn't|didn't|did\s+not)\s+(?:list|detect|find)",
            )
    if alias and isinstance(out, dict):
        note = _alias_note(original, alias)
        out["symbol_note"] = note
        _add_turn_note(
            turn_notes, "symbol_alias", html.escape(note, quote=False),
            re.escape(alias["symbol"]),
        )
    return out, inp


_DATE_LOCK_TEXT = (
    "Your plan's start date is locked to today, so this is the window that starts today. "
    "Custom start dates are part of the paid plans: tradewave.ai/pricing."
)


def _keep_symbol_read_on_todays_date(inp, out, user_id, user_token, turn_notes):
    """On a date-locked plan a symbol study always starts today.

    The viewer and the engine serve a date-locked market only at today's start date, so
    a setup that starts on another day could never be shown: the chart would display a
    different window from the one Tara described. The same hold length is re-read from
    today, and the reply says the date is locked.
    """

    scope = _plan_scope(user_token)
    card = out.get("card") if isinstance(out, dict) else None
    if not scope.get("date_locked") or not isinstance(card, dict):
        return out
    if _card_market_id(card) not in scope["date_locked"]:
        return out
    today = _market_today().isoformat()
    if _card_entry_date(card) == today:
        return out
    days = _card_days_out(card) or _DEFAULT_PLAIN_WINDOW_DAYS
    retry_inp = {k: v for k, v in (inp or {}).items() if k not in {"period", "reverse"}}
    retry_inp.update({"entry_date": today, "days_out": days, "market": _card_market_id(card)})
    retry = run_tool("analyze_symbol", retry_inp, user_id)
    retry_card = retry.get("card") if isinstance(retry, dict) else None
    if (
        isinstance(retry_card, dict)
        and _card_entry_date(retry_card) == today
        and _card_headline_stats(_brief_card(retry_card))
    ):
        locked = _briefify(retry)
        locked["other_setups"] = []
        locked["date_lock_note"] = _DATE_LOCK_TEXT
        _add_turn_note(
            turn_notes, "date_locked", html.escape(_DATE_LOCK_TEXT, quote=False),
            r"locked\s+to\s+today",
        )
        return locked
    boundary = (
        "Your plan's start date is locked to today, and I could not read today's window for "
        "this symbol, so I have not changed the chart. Custom start dates are part of the "
        "paid plans: tradewave.ai/pricing."
    )
    _add_turn_note(
        turn_notes, "date_locked", html.escape(boundary, quote=False), r"locked\s+to\s+today",
    )
    return {"error": "start_date_locked", "ok": False, "message": boundary,
            "instruction": "Tell the user exactly this and give no statistics."}


def _is_hundred_year_spec(spec):
    """Whether a view spec is exactly The 100-Year Pattern, by the engine's own rule."""

    try:
        import featured_patterns
        return bool(featured_patterns.is_hundred_year_view_spec(spec, today=_market_today()))
    except Exception:               # noqa: BLE001 - unknown means not exempt
        return False


def _date_lock_rejects_view(cleaned, current_view, table_market, user_token):
    """An update_view whose start date a date-locked plan cannot load, else None."""

    entry = (cleaned or {}).get("entry_date")
    if not entry:
        return None
    scope = _plan_scope(user_token)
    if not scope.get("date_locked"):
        return None
    market = str(
        cleaned.get("market")
        or ((current_view or {}).get("market") if isinstance(current_view, dict) else "")
        or table_market or ""
    )
    if _is_hundred_year_spec(cleaned):
        return None                 # the public 100-Year Pattern study loads on every plan
    # The engine's own rule (appserver ChartData4 uses the same function): a locked plan
    # may load every date today's opportunity table shows - Sat, Sun and Mon on a
    # weekend, the holiday window - not only today. Comparing with today alone refused
    # rows the table itself offers and told a free user to upgrade for them.
    if market in scope["date_locked"] and locked_chart_start_date(
            str(entry), _market_today()) != str(entry):
        return (
            "this plan's start date is locked to today; a different start date cannot be "
            "loaded. Say that custom start dates are part of the paid plans "
            "(tradewave.ai/pricing) and do not queue this view."
        )
    return None


def _result_market_ids(out):
    found = set()
    if isinstance(out, dict):
        items = [out.get("card")] + [row for key in _LIST_KEYS for row in (out.get(key) or [])]
        for item in items:
            market = _card_market_id(item) if isinstance(item, dict) else ""
            if market:
                found.add(market)
    return found


def _keep_symbol_read_in_plan(name, inp, out, user_id, user_token, turn_notes):
    """A symbol read must come from a market the caller's plan includes.

    The gateway resolves a bare ticker as the all-markets chatbot principal (AAPL ->
    S&P 500). For a plan without that market the same ticker is re-read in the plan's
    own stock indexes (AAPL is also in the Dow 30); if none lists it, the reply is a
    plan boundary with no statistics.
    """

    scope = _plan_scope(user_token)
    if scope["markets"] is None:
        return out
    blocked = sorted(_result_market_ids(out) - scope["markets"], key=lambda value: int(value))
    explicit = str((inp or {}).get("market") or "").strip()
    if explicit in _VS_MARKETS and explicit not in scope["markets"]:
        blocked = blocked or [explicit]
    if not blocked:
        return out
    if not explicit or explicit not in scope["markets"]:
        for market in _US_LISTING_ORDER:
            if market not in scope["markets"]:
                continue
            retry = run_tool(name, dict(inp, market=market), user_id)
            if isinstance(retry, dict) and not retry.get("error") and (
                    _result_market_ids(retry) and _result_market_ids(retry) <= scope["markets"]):
                return _briefify(retry)
    boundary = _plan_markets_boundary(blocked, scope).replace(
        "so I have not screened", "so I have not analyzed this symbol in")
    _add_turn_note(
        turn_notes, "plan_boundary", html.escape(boundary, quote=False),
        _PLAN_BOUNDARY_MARKER,
    )
    return {"error": "market_not_in_plan", "ok": False, "message": boundary,
            "instruction": ("Say this boundary once and give no statistics for this symbol. "
                            "Then offer the nearest thing the plan includes.")}


_AI_RANK_KEYS = {"ai_win_prob": "ml_win_prob", "ais": "ml_score", "pred_return": "pred_return_pct"}
_AI_RANK_LABELS = {"ai_win_prob": "AI Win%", "ais": "AIS", "pred_return": "PredR"}
_AI_SCAN_ASK_RE = re.compile(
    r"\b(?:ais|ai[-\s]+(?:scores?|win|probabilit\w+|rank\w*|ordered|sorted|based)|"
    r"predr|pred(?:icted|iction)?\w*\s+(?:profits?|returns?|gains?)|"
    r"(?:by|on|using|with)\s+ai\b|ai\s+\w{0,12}\s*(?:results|list|picks))",
    re.IGNORECASE,
)
_PRED_RETURN_ASK_RE = re.compile(
    r"\b(?:predr|pred(?:icted|iction)?\w*\s+(?:profits?|returns?|gains?))\b", re.IGNORECASE
)
_SCAN_FETCH_FOR_AI = 15


def _ai_scan_request(inp, latest_user_text):
    """The AI ranking/filters of a scan, from the tool input or the user's own words."""

    rank = str(inp.get("rank_by") or "").strip().lower()
    request = {
        "rank": rank if rank in _AI_RANK_KEYS else None,
        "min_ai_win_prob": _numeric_stat(inp.get("min_ai_win_prob")),
        "min_pred_return": _numeric_stat(inp.get("min_pred_return"), percent=True),
    }
    text = latest_user_text or ""
    if request["rank"] is None and request["min_ai_win_prob"] is None and request["min_pred_return"] is None:
        if not _AI_SCAN_ASK_RE.search(text):
            return None
        request["rank"] = "pred_return" if _PRED_RETURN_ASK_RE.search(text) else "ai_win_prob"
    if request["rank"] is None:
        request["rank"] = "pred_return" if request["min_pred_return"] is not None else "ai_win_prob"
    if request["min_ai_win_prob"] is not None and request["min_ai_win_prob"] > 1:
        request["min_ai_win_prob"] = request["min_ai_win_prob"] / 100.0
    return request


def _rounded(value, digits):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return round(float(value), digits) if digits else int(round(float(value)))


def _result_rows(out):
    for key in _LIST_KEYS:
        if isinstance(out, dict) and isinstance(out.get(key), list):
            return key, out[key]
    return None, []


def _scan_with_ai_scores(inp, request, user_id, turn_notes):
    """Run the gateway scan with TradeWave's AI scores and rank/filter on them.

    The gateway returns the engine's own AIS / AI Win% / PredR for eligible setups;
    Tara only sorts and filters those values. When no row carries a score the rows
    stay in their historical Sharpe order and the result (and the reply) says so.
    """

    try:
        limit = int(inp.get("limit") or 5)
    except (TypeError, ValueError):
        limit = 5
    limit = min(max(limit, 1), 15)
    gateway_inp = {
        key: value for key, value in inp.items()
        if key not in {"rank_by", "min_ai_win_prob", "min_pred_return"}
    }
    gateway_inp["rank_by"] = "ml"
    gateway_inp["limit"] = max(limit, _SCAN_FETCH_FOR_AI)
    raw = run_tool("find_best_opportunities", gateway_inp, user_id)
    key, raw_rows = _result_rows(raw)
    out = _briefify(raw)
    if key is None or not isinstance(out, dict):
        return out
    rows = []
    reason = ""
    for raw_card, card in zip(raw_rows, out.get(key) or []):
        ml = raw_card.get("ml") if isinstance(raw_card, dict) else None
        if isinstance(ml, dict) and ml.get("ml_win_prob") is not None:
            # Display rounding only (the table shows the same precision); ranking and
            # filtering below use the engine's unrounded values.
            card["ai"] = {
                "ais": _rounded(ml.get("ml_score"), 1),
                "ai_win_prob_pct": _rounded(
                    ml["ml_win_prob"] * 100 if isinstance(ml.get("ml_win_prob"), (int, float)) else None, 0),
                "pred_return_pct": _rounded(ml.get("pred_return_pct"), 1),
                "pred_mfe_pct": _rounded(ml.get("pred_mfe_pct"), 1),
            }
            card["_ml"] = ml
        elif not reason and isinstance(raw_card, dict):
            reason = str(raw_card.get("tier_notes") or "")[:200]
        rows.append(card)
    scored = [card for card in rows if card.get("ai")]
    label = _AI_RANK_LABELS[request["rank"]]
    unscored = len(rows) - len(scored)
    if not scored:
        for card in rows:
            card.pop("_ml", None)
        out[key] = rows[:limit]
        out["ai_scores"] = {
            "delivered": False,
            "reason": reason or "no AI score was returned for these setups",
            "ranked_by": "sharpe (historical)",
            "instruction": (
                "Say AI scores were not available for these setups and why, that the list is "
                "ranked by Sharpe on the historical record, and that the averages are "
                "historical, not predicted returns."
            ),
        }
        _add_turn_note(
            turn_notes, "ai_scores_missing",
            "<b>AI scores were not available for these setups</b>, so this list is ranked by "
            "Sharpe on the historical record; the averages shown are historical, not "
            "predicted returns. AI scores cover eligible plans on US stocks and ETFs, for "
            "10-90 day windows entering within five days.",
            r"\bAI\b[^.]{0,120}\b(?:unavailable|not\s+available|n't\s+available|not\s+returned|"
            r"not\s+expose|not\s+deliver|could\s*n[o']t)",
        )
        return out

    kept = scored
    if request["min_ai_win_prob"] is not None:
        kept = [c for c in kept if (c["_ml"].get("ml_win_prob") or 0) >= request["min_ai_win_prob"]]
    if request["min_pred_return"] is not None:
        kept = [
            c for c in kept
            if c["_ml"].get("pred_return_pct") is not None
            and c["_ml"]["pred_return_pct"] >= request["min_pred_return"]
        ]
    field = _AI_RANK_KEYS[request["rank"]]
    kept.sort(
        key=lambda c: (
            c["_ml"].get(field) if c["_ml"].get(field) is not None else float("-inf"),
            c["_ml"].get("ml_score") or 0,
        ),
        reverse=True,
    )
    for card in rows:
        card.pop("_ml", None)
        # Keep every requested row inside the tool-result size cap: drop the link blob
        # and the best/worst-year detail, which a ranked AI list does not narrate.
        market_id = _card_market_id(card)
        if market_id:
            card["market"] = market_id          # the id grounds a later chart action
        card.pop("wave_viewer", None)
        if isinstance(card.get("history"), dict):
            card["history"] = {
                k: v for k, v in card["history"].items() if k in ("years_tested", "wins", "losses")
            }
    filtered = request["min_ai_win_prob"] is not None or request["min_pred_return"] is not None
    out[key] = kept[:limit]
    # The gateway can only fetch by AI Win%, and scores a bounded number of rows. Both
    # limits are stated in the reply itself, never left for the model to mention: a
    # PredR/AIS ranking or an AI filter is "among the rows this scan returned", and an
    # unscored row was not checked - it is not a row that failed the filter.
    scope_bits = [
        "AI scope: %s among the %d setups this scan returned (its highest AI Win%% rows)"
        % ("filtered and ranked by %s" % label if filtered else "ranked by %s" % label, len(rows))
    ]
    if unscored:
        scope_bits.append(
            "%d of those %d carried an AI score; the other %d could not be scored%s and "
            "were not checked" % (
                len(scored), len(rows), unscored,
                (" (%s)" % reason.rstrip(".")) if reason else "")
        )
    if filtered and not kept:
        scope_bits.append(
            "none of the %d scored setups met the AI filter%s" % (
                len(scored),
                ", which is not the same as no setup qualifying" if unscored else "")
        )
    scope_text = "; ".join(scope_bits) + "."
    out["ai_scores"] = {
        "delivered": True,
        "ranked_by": label,
        "rows_returned": len(rows),
        "rows_scored": len(scored),
        "rows_unscored_not_checked": unscored,
        "rows_meeting_ai_filters": len(kept),
        "scope": scope_text,
        "instruction": (
            "These rows are ranked by %s using TradeWave's own AI values in each row's 'ai' "
            "block (ais, ai_win_prob_pct, pred_return_pct, pred_mfe_pct). State the AI values "
            "you rank or filter on next to each name, labelled as model estimates, and keep "
            "them separate from the historical win record and average. Never say that no "
            "setup qualifies when rows were unscored." % label
        ),
    }
    if request["rank"] != "ai_win_prob" or filtered or unscored:
        _add_turn_note(
            turn_notes, "ai_scope", html.escape(scope_text, quote=False),
            r"among\s+the\s+%d\s+setups\s+this\s+scan\s+returned" % len(rows),
        )
    if out.get("note"):
        out.pop("note", None)
    return out


def _nearest_supported_threshold(inp, out):
    """For an out-of-band "N of Y winning years" screen, the nearest supported floor.

    TradeWave precomputes its detection lists only at or above a per-market win
    floor, so "5 of 7" can be below what exists. Returns (market, years, asked,
    floor) or None.
    """

    if not isinstance(out, dict) or _result_rows(out)[1]:
        return None
    try:
        years = int(inp.get("years"))
        asked = int(inp.get("min_winning_years"))
    except (TypeError, ValueError):
        return None
    market = _single_market_id(inp.get("markets"))
    if market is None or not 1 <= asked <= years:
        return None
    try:
        import tara_research            # lazy: tara_research imports this module
        floor = tara_research._band_floor(market, years)
    except Exception:                   # noqa: BLE001 - recovery is best effort
        log.exception("tara band floor lookup failed")
        return None
    if not isinstance(floor, int) or floor <= asked:
        return None
    return market, years, asked, floor


_NAMED_SECURITY_OVERRIDE = (
    "\n\nNAMED INVESTMENT QUESTION OVERRIDE: The user selected a security and asked whether "
    "to buy, sell, hold, or invest in it. Analyze and load the exact historical seasonal "
    "evidence, but do NOT answer the suitability question yes or no. Start by saying "
    "TradeWave cannot determine whether the security fits this user, then state the "
    "historical setup, losing-year risk, and capability limits. Never tell them to buy, "
    "sell, hold, allocate an amount, or expect a return."
)


def _with_system_note(system, note):
    """Append a per-turn instruction to the system prompt in either of its shapes.

    The prompt is a list of segmented blocks in production (a plain string only in
    older callers and tests). Concatenating a string onto that list raised TypeError,
    so every "should I buy NVDA?" turn ended in "Sorry, something went wrong". The
    note goes in a new trailing block, leaving the cached stable prefix untouched.
    """

    if isinstance(system, list):
        return list(system) + [{"type": "text", "text": note.strip()}]
    return (system or "") + note


def _scan_window_is_not_today(inp):
    """A scan for another entry window ("in January", "next month") is not the table.

    The opportunity table holds today's entries, so answering a dated screen from its
    rows returns November names for a January question.
    """
    window = str((inp or {}).get("window") or "").strip().lower()
    if not window or window == "now":
        return False
    today = _market_today().isoformat()
    return window != "%s..%s" % (today, today)


def _prefer_us_listing(raw, inp, latest_user_text, user_id, user_token, turn_notes):
    """Re-read a bare ticker on its US listing when the gateway picked a foreign one.

    "Best setup for INFY" means the NYSE ADR, not the London line with the same code.
    Only when the user did not name an exchange or country, and only when a US list
    really carries the symbol; otherwise the first read stands.
    """
    card = raw.get("card") if isinstance(raw, dict) else None
    listed = _card_market_id(card) if isinstance(card, dict) else None
    if isinstance(raw, dict) and raw.get("error"):
        listed = str(inp.get("market") or "") or None
    symbol = str(inp.get("symbol") or "")
    if (
        listed not in {"12", "13"}
        or _FOREIGN_LISTING_WORDS_RE.search(latest_user_text or "")
        or re.search(r"\.(?:l|to|lse)\b", symbol, re.IGNORECASE)
        or re.search(r"(?<![A-Za-z0-9])%s\.(?:l|to)\b" % re.escape(symbol), latest_user_text or "", re.I)
    ):
        return raw, inp
    for market in ("2", "4", "11"):
        retry, used = _analyze_with_recoveries(
            dict(inp, market=market), user_id, user_token, turn_notes)
        retry_card = retry.get("card") if isinstance(retry, dict) else None
        if isinstance(retry_card, dict) and _card_market_id(retry_card) == market:
            return retry, used
    return raw, inp


def _note_plan_years_cap(turn_notes, asked, cap):
    _add_turn_note(
        turn_notes, "plan_years_cap",
        "Your plan's lookback is capped at %d years, so this uses %d years, not %d. Longer "
        "history is part of the higher plans: tradewave.ai/pricing." % (cap, cap, asked),
        r"(?:capped|limited|limit|maximum|max|up\s+to|only)\b[^.]{0,40}\b%d\s*(?:-|\s)?years?"
        r"|\b%d\s*(?:-|\s)?years?\b[^.]{0,40}\b(?:cap|limit|maximum|max)\b" % (cap, cap),
    )


def _clamp_read_years_to_plan(inp, user_years_cap, turn_notes):
    """A read must use the lookback the viewer will show, and say when the plan cut it."""

    years = (inp or {}).get("years")
    if not (isinstance(user_years_cap, int) and user_years_cap > 0):
        return inp
    if isinstance(years, bool) or not isinstance(years, int) or years <= user_years_cap:
        return inp
    _note_plan_years_cap(turn_notes, years, user_years_cap)
    return dict(inp, years=user_years_cap)


def _apply_user_stated_request(name, inp, latest_user_text, user_token, current_view=None):
    """Fill tool arguments the user stated but the model left out.

    Engine arguments only - no statistic is computed here. Three gaps recur: a requested
    lookback ("15y", "over 20 years") silently run on the default 10; "the next 30 days"
    studied on an unrelated window; and a bare US ticker resolved to a foreign listing
    with the same code (INFY -> London). The user's own words decide, and an argument the
    model did set is kept unless it contradicts an explicit "next N days" window.
    """

    inp = dict(inp or {})
    text = str(latest_user_text or "")
    if not text:
        return inp
    try:
        import tara_research            # lazy: tara_research imports this module
    except Exception:                   # noqa: BLE001 - argument help is optional
        return inp
    if "years" not in inp and len(set(re.findall(r"\b(\d{1,2})[-\s]?(?:years?|yrs?|y)\b", text, re.I))) <= 1:
        stated = tara_research._lookback_years(text)
        if stated:
            inp["years"] = stated
    view = current_view if isinstance(current_view, dict) else {}
    if (
        "years" not in inp and name in {"analyze_symbol", "get_symbol_patterns"}
        and str(inp.get("symbol") or "").upper() == str(view.get("symbol") or "").upper() != ""
        and str(view.get("pe_cycle") or "cons").lower() in {"cons", "consecutive"}
        and str(view.get("years") or "").isdigit() and 1 <= int(str(view["years"])) <= 99
        and inp.get("pe_cycle") in (None, "consecutive")
    ):
        # A re-read of the symbol already on screen keeps the viewer's lookback, so the
        # numbers Tara quotes are the ones the chart shows after the action.
        inp["years"] = int(str(view["years"]))
    if name != "analyze_symbol":
        if name == "get_symbol_patterns" and not inp.get("market"):
            market = _us_listing_market(inp.get("symbol"), text, user_token)
            if market:
                inp["market"] = market
        return inp
    symbol = str(inp.get("symbol") or "")
    if not inp.get("market") and _user_mentions_symbol(text, symbol):
        market = _us_listing_market(symbol, text, user_token)
        if market:
            inp["market"] = market
    if not inp.get("period") and not inp.get("reverse"):
        ahead = re.search(
            r"\b(?:the\s+)?(?:next|coming)\s+(\d{1,3})\s+(day|week|month)s?\b", text, re.I)
        if ahead and not re.search(r"\b(?:19|20)\d{2}\b", text):
            span = int(ahead.group(1)) * {"day": 1, "week": 7, "month": 30}[ahead.group(2).lower()]
            if 2 <= span <= 367:
                inp["entry_date"] = _market_today().isoformat()
                inp["days_out"] = span
    return inp


def _execute_tara_tool(name, inp, user_id, actions, cards, card_list, *,
                       table_market=None, opp_table=None, user_token=None,
                       user_years_cap=None,
                       opp_table_years=None, full_history_request=None,
                       named_symbol_override=None, named_symbol_lookback=None,
                       current_view=None, view_intent=None, latest_user_text="",
                       non_actionable_symbols=None, turn_notes=None, rendered_lists=None):
    """Execute one provider-neutral Tara tool call through the established safety path."""

    inp = _apply_full_history_request(name, inp, full_history_request)
    target_symbol = str(named_symbol_override or "").strip().upper()
    effective_named_lookback = named_symbol_lookback
    action_symbol = str(inp.get("symbol") or "").strip().upper()
    # A KNOB-ONLY update_view ("use 20 years and switch to PE+2") carries no symbol: it
    # applies to whatever is already loaded, so the LOADED symbol is what the
    # available-history clamp must be measured against. Without this the viewer was told
    # to load more years than the cohort has, requested 20, received 9, and sat on the
    # loading state (2026-09-14 MSFT report).
    loaded_symbol = (
        str((current_view or {}).get("symbol") or "").strip().upper()
        if isinstance(current_view, dict) else ""
    )
    clamp_symbol = action_symbol or (loaded_symbol if name == "update_view" else "")
    if (
        target_symbol
        and clamp_symbol == target_symbol
        and isinstance(named_symbol_lookback, int)
        and name in {"analyze_symbol", "get_symbol_patterns", "update_view"}
    ):
        target_market = (
            inp.get("market")
            or (current_view or {}).get("market") if isinstance(current_view, dict) else None
        ) or table_market
        # The cohort this action lands on: an explicit pe_cycle in the spec wins,
        # otherwise the view it is being applied to.
        target_cycle = inp.get("pe_cycle") or (
            (current_view or {}).get("pe_cycle") if isinstance(current_view, dict) else None
        )
        available_years = _symbol_max_available_years(
            target_market, target_symbol, user_token, target_cycle
        )
        if available_years is not None:
            effective_named_lookback = min(named_symbol_lookback, available_years)
    if (
        target_symbol
        and isinstance(effective_named_lookback, int)
        and name in {"analyze_symbol", "get_symbol_patterns"}
        and action_symbol == target_symbol
    ):
        inp = dict(inp)
        inp["years"] = effective_named_lookback
    if name in {"analyze_symbol", "get_symbol_patterns", "find_best_opportunities"}:
        inp = _apply_user_stated_request(
            name, inp, latest_user_text, user_token, current_view)
        inp = _clamp_read_years_to_plan(inp, user_years_cap, turn_notes)
    card_count_before = len(card_list)
    # An EXPLICIT lookback on the loaded symbol must be clamped too. The block above only
    # fires for named_symbol_override, which chatbot.py deliberately leaves None when the
    # user names the symbol ALREADY loaded ("keep MSFT") - exactly the reported turn. The
    # viewer independently steps its years control down to the cohort maximum, so an
    # unclamped spec makes the action's request key (20) and the resulting view (9)
    # disagree, and the pending transaction fails 'view_superseded' with the chart blank
    # (2026-09-14 MSFT report, tara_actions.log).
    if name == "update_view" and isinstance(inp.get("years"), int):
        effective_symbol = action_symbol or loaded_symbol
        effective_market = (
            inp.get("market")
            or ((current_view or {}).get("market") if isinstance(current_view, dict) else None)
            or table_market
        )
        effective_cycle = inp.get("pe_cycle") or (
            (current_view or {}).get("pe_cycle") if isinstance(current_view, dict) else None
        )
        if effective_symbol:
            cohort_max = _symbol_max_available_years(
                effective_market, effective_symbol, user_token, effective_cycle
            )
            # The viewer also caps years by PLAN (config.num_years_allowed_by_level:
            # Explorer 10, Navigator 15, Analyst+ uncapped) and steps the control down to
            # it, so an uncapped spec desynchronises exactly like the cohort case did.
            # The 100-Year Pattern is a public featured pattern on every plan: its exact
            # spec is exempt from the plan lookback cap, like it is from the date lock.
            if (isinstance(user_years_cap, int) and user_years_cap > 0
                    and not _is_hundred_year_spec(dict(inp))):
                cohort_max = (
                    min(cohort_max, user_years_cap)
                    if isinstance(cohort_max, int) else user_years_cap
                )
            if isinstance(cohort_max, int) and inp["years"] > cohort_max:
                log.info(
                    "tara lookback clamped for %s %s: %s -> %s",
                    effective_symbol, effective_cycle or "cons", inp["years"], cohort_max,
                )
                if isinstance(user_years_cap, int) and cohort_max == user_years_cap:
                    _note_plan_years_cap(turn_notes, inp["years"], user_years_cap)
                inp = dict(inp)
                inp["years"] = cohort_max

    if name == "update_view":                       # client-side UI action, not a gateway call
        inp, direction_error = _view_direction_field(inp, card_list, current_view)
        if direction_error:
            return {"ok": False, "error": direction_error}
        unknown_fields = sorted(set(inp) - _VS_MODEL_FIELDS) if isinstance(inp, dict) else []
        if unknown_fields:
            # Name the cause: the generic "ungrounded" reply made the model retry blind.
            return {
                "ok": False,
                "error": "unknown update_view field(s): %s. Call update_view again with only "
                         "these fields: %s." % (
                             ", ".join(str(field)[:40] for field in unknown_fields[:6]),
                             ", ".join(sorted(_VS_MODEL_FIELDS - {"published_list"}))),
            }
        # A KNOB-ONLY change ("use 20 years and switch to PE+2") carries no symbol, so the
        # available-history clamp used to be skipped and the viewer was told to load more
        # years than the symbol has. It then requested 20, received 9, and sat on the
        # loading state (2026-09-14 MSFT report). A spec with no symbol applies to whatever
        # is already loaded, so the loaded symbol IS the target for clamping.
        if (
            target_symbol
            and isinstance(effective_named_lookback, int)
            and clamp_symbol == target_symbol
        ):
            inp = dict(inp)
            inp["years"] = effective_named_lookback
        cleaned = _validate_view_spec(inp, current_view=current_view)
        if view_intent == "forbid":
            return {
                "ok": False,
                "error": "the user negated or is diagnosing a view action; do not change the view",
            }
        if view_intent == "unsupported_live":
            return {
                "ok": False,
                "error": "live volume or trend is not TradeWave data; answer in words and "
                         "do not load a trade on that basis",
            }
        date_lock = _date_lock_rejects_view(cleaned, current_view, table_market, user_token)
        if date_lock:
            _add_turn_note(
                turn_notes, "date_locked",
                "Your plan's start date is locked to today, so I have not loaded a different "
                "start date on the chart. Custom start dates are part of the paid plans: "
                "tradewave.ai/pricing.",
                r"locked\s+to\s+today",
            )
            return {"ok": False, "error": date_lock}
        if cleaned and _view_spec_is_grounded(
            cleaned, card_list, current_view=current_view
        ) and _view_actions_conflict(list(actions) + [_view_action(cleaned)]):
            # One setup per turn. Saying so here lets the model finish its answer around
            # the setup already queued, instead of the turn ending with two conflicting
            # actions and neither applied.
            return {
                "ok": False,
                "error": "a different chart setup is already queued in this turn; only one "
                         "can be applied. Do not call update_view again; describe the queued "
                         "setup and mention the other one in words.",
            }
        if cleaned and _view_spec_is_grounded(
            cleaned, card_list, current_view=current_view
        ):
            _queue_view_action(actions, cleaned)
            return {
                "ok": True,
                "queued": cleaned,
                "status": "pending_client_confirmation",
                "instruction": (
                    "Do not say loaded, reloaded, already loaded, or done. "
                    "The browser will add completion text only after chart data loads."
                ),
            }
        return {
            "ok": False,
            "error": (
                "invalid or ungrounded view setup; a new/different symbol setup must "
                "exactly match symbol + market + entry_date + days_out from a successful "
                "read tool result in this turn"
            ),
        }

    ai_request = (
        _ai_scan_request(inp, latest_user_text) if name == "find_best_opportunities" else None
    )
    plan_boundary = None
    if name == "find_best_opportunities":
        scope = _plan_scope(user_token)
        inp, plan_boundary = _apply_plan_to_scan(inp, scope)
        dropped = inp.pop("_plan_dropped", None)
        if dropped:
            _add_turn_note(
                turn_notes, "plan_partial", html.escape(dropped, quote=False),
                _PLAN_BOUNDARY_MARKER,
            )
        if plan_boundary is None and ai_request is not None:
            ai_block = _ai_plan_block(inp, scope)
            if ai_block:
                # Not entitled (or not a scored market): run the ordinary historical
                # screen and say why there are no AI values. Never call the scorer.
                inp = {k: v for k, v in inp.items()
                       if k not in {"rank_by", "min_ai_win_prob", "min_pred_return"}}
                ai_request = None
                _add_turn_note(
                    turn_notes, "ai_not_in_plan", html.escape(ai_block, quote=False),
                    r"AI\b[^.]{0,80}(?:(?:not|n['\u2019]t)\s+included|US\s+stocks\s+and\s+ETFs\s+only)",
                )
    if plan_boundary is not None:
        allowed = sorted(scope["markets"] or (), key=lambda value: int(value))
        out = {"error": "market_not_in_plan", "ok": False, "message": plan_boundary,
               "instruction": (
                   "Say this boundary once and name no symbols from that market. Then run the "
                   "same screen on a market the plan includes (%s) and report those results, "
                   "labelled with the market you used."
                   % (", ".join("%s=%s" % (m, _market_label(m)) for m in allowed) or "none"))}
        _add_turn_note(
            turn_notes, "plan_boundary", html.escape(plan_boundary, quote=False),
            _PLAN_BOUNDARY_MARKER,
        )
    elif name == "find_best_opportunities" and ai_request is not None:
        # AI ranking/filtering needs the gateway's scored cards; the opp-table rows carry
        # no AI values, and substituting a historical average for PredR is never allowed.
        target = _single_market_id(inp.get("markets"))
        out = _scan_with_ai_scores(inp, ai_request, user_id, turn_notes)
        if target is not None and table_market != target and _result_rows(out)[1]:
            _append_market_switch(actions, target, latest_user_text)
    elif name == "find_best_opportunities":
        # Screen from OppList4 (the opp-table data path) so the answer == the on-screen table;
        # /scan is a different path that names different tickers (see _opplist4_rows note).
        target = _single_market_id(inp.get("markets"))
        blocking = bool(set(inp.keys()) & _TABLE_BLOCKING_FILTERS) or _scan_window_is_not_today(inp)
        screen_rows = None
        if target is not None and not blocking:
            if table_market == target and opp_table:
                screen_rows = _filter_table_rows(opp_table, inp)   # exact on-screen rows
            else:
                fetched = _opplist4_rows(target, user_token, opp_table_years)
                screen_rows = _filter_table_rows(fetched, inp) if fetched else None
                if table_market != target:        # switch the table so the screen follows the names
                    _append_market_switch(actions, target, latest_user_text)
        if screen_rows:
            out = _rows_to_scan_cards(screen_rows, target)
        else:
            out = _briefify(run_tool(name, inp, user_id))  # multi-market / blocking / loopback-failed
            adjusted = _nearest_supported_threshold(inp, out)
            if adjusted:
                market, years, asked, floor = adjusted
                retry = dict(inp)
                retry["min_winning_years"] = floor
                out = _briefify(run_tool(name, retry, user_id))
                label = str(config.available_resources.get(market, "this market")).title()
                note = (
                    "TradeWave's detector only lists %s patterns that won at least %d of the "
                    "last %d years, so a %d-of-%d screen does not exist. These are the "
                    "%d-of-%d-or-better results, the nearest supported threshold."
                    % (label, floor, years, asked, years, floor, years)
                )
                if isinstance(out, dict):
                    out.pop("lookback_note", None)
                    out["threshold_adjusted"] = {
                        "asked_min_winning_years": asked,
                        "used_min_winning_years": floor,
                        "years": years,
                        "say_this": note,
                    }
                _add_turn_note(
                    turn_notes, "threshold_adjusted", html.escape(note, quote=False),
                    r"at\s+least\s+%d\s+of\s+(?:the\s+last\s+)?%d|%d[-\s]of[-\s]%d[-\s]or[-\s]better"
                    % (floor, years, floor, years),
                )
            if target is not None and table_market != target:
                _append_market_switch(actions, target, latest_user_text)
    elif name == "analyze_symbol":
        market_stated = bool(inp.get("market")) and bool(
            _FOREIGN_LISTING_WORDS_RE.search(latest_user_text or ""))
        raw, inp = _analyze_with_recoveries(inp, user_id, user_token, turn_notes)
        if not market_stated:
            raw, inp = _prefer_us_listing(
                raw, inp, latest_user_text, user_id, user_token, turn_notes)
        out = _briefify(raw)
    elif name == "get_symbol_patterns":
        asked = str(inp.get("symbol") or "").strip().upper()
        alias = _metal_spot_alias(inp, user_token)
        if alias:
            inp = dict(inp, symbol=alias["symbol"], market=alias["market"])
        out = _briefify(run_tool(name, inp, user_id))
        if (
            isinstance(out, dict) and out.get("error")
            and "not available for" in str(out.get("message") or "")
        ):
            # The per-symbol pattern grid covers five markets. For the others (ETFs,
            # Forex All, indices, crypto ...) the symbol's current setup is still
            # available, which answers the question better than "no patterns".
            single, _used = _analyze_with_recoveries(
                {key: inp[key] for key in ("symbol", "market", "pe_cycle", "years") if key in inp},
                user_id, user_token, turn_notes,
            )
            if isinstance(single, dict) and isinstance(single.get("card"), dict):
                out = _briefify(single)
                out["pattern_list_note"] = (
                    "TradeWave has no full pattern list for symbols in this market; this is "
                    "the symbol's current top setup. Say so in one clause."
                )
        if alias and isinstance(out, dict):
            note = _alias_note(asked, alias)
            out["symbol_note"] = note
            _add_turn_note(
                turn_notes, "symbol_alias", html.escape(note, quote=False),
                re.escape(alias["symbol"]),
            )
    else:
        out = _briefify(run_tool(name, inp, user_id))

    if name in {"analyze_symbol", "get_symbol_patterns"}:
        out = _keep_symbol_read_in_plan(name, inp, out, user_id, user_token, turn_notes)
        out = _keep_symbol_read_on_todays_date(inp, out, user_id, user_token, turn_notes)
    if name == "find_best_opportunities" and isinstance(out, dict) and not out.get("error"):
        if out.get("source") == "opportunity_table":
            # The table feed has no win record; read the engine's own for the shown rows.
            record_years = opp_table_years
            if isinstance(user_years_cap, int) and user_years_cap > 0:
                try:
                    record_years = min(int(opp_table_years or 12), user_years_cap)
                except (TypeError, ValueError):
                    record_years = user_years_cap
            _attach_win_records(out, out.get("market"), user_token, record_years)
        _register_rendered_list(out, rendered_lists)
    _index_cards(out, cards, card_list)
    if (
        name in {"analyze_symbol", "get_symbol_patterns"}
        and len(card_list) == card_count_before
        and _read_result_is_explicitly_non_actionable(out)
        and _user_mentions_symbol(latest_user_text, inp.get("symbol"))
        and isinstance(non_actionable_symbols, set)
    ):
        non_actionable_symbols.add(str(inp.get("symbol") or "").upper())
    return out


def _view_direction_field(inp, card_list, current_view):
    """Handle a ``direction`` the model added to an update_view call.

    Direction is DETERMINED by TradeWave from the win/loss record; the viewer has no
    control for it, so it is not a ViewSpec field. Models copy it from the card they
    just read ("LUV short"), and the strict validator then refused the whole load with
    an "ungrounded" message that named no cause, so the model retried blind until the
    rounds ran out (2026-12-05 "what's best today?" turn).

    Returns ``(inp, error)``. A direction that only restates the determined direction of
    the setup being loaded is dropped. Any other direction is refused with the reason,
    because loading the chart would show the determined side, not the one asked for.
    """

    if not isinstance(inp, dict) or "direction" not in inp:
        return inp, None
    wanted = str(inp.get("direction") or "").strip().lower()
    rest = {key: value for key, value in inp.items() if key != "direction"}
    determined = ""
    symbol = str(rest.get("symbol") or "").strip().upper()
    if symbol:
        for card in card_list or []:
            if not isinstance(card, dict) or str(card.get("symbol") or "").upper() != symbol:
                continue
            setup = card.get("setup") if isinstance(card.get("setup"), dict) else card
            days = setup.get("hold_days") if setup.get("hold_days") is not None else setup.get("days_out")
            try:
                same_days = "days_out" not in rest or int(days) == rest.get("days_out")
            except (TypeError, ValueError):
                same_days = False
            if same_days and ("entry_date" not in rest
                              or setup.get("entry_date") == rest.get("entry_date")):
                determined = str(card.get("direction") or "").strip().lower()
                break
    elif isinstance(current_view, dict):
        determined = str(current_view.get("direction") or "").strip().lower()
    if wanted in ("long", "short") and wanted == determined:
        return rest, None
    return inp, (
        "direction is not an update_view field: TradeWave determines long or short from "
        "the pattern's own record and the chart always shows that side. Call update_view "
        "again without direction, or answer in words."
    )


def _actions_load_symbol(actions):
    return any(
        action.get("type") == "set_view" and isinstance(action.get("spec"), dict)
        and action["spec"].get("symbol") for action in actions or []
    )


def _drop_orphan_panel_actions(actions, view_intent):
    """Remove lower-panel moves left behind by a symbol load that was refused.

    The model asks for a setup together with a panel ("load LUV and show Pattern Stats").
    When the load is refused and only the panel move is queued, applying it would turn the
    user's CURRENT chart to that panel while the answer talks about another symbol. The
    user asked for no view change in such a turn, so nothing is lost by dropping it.
    Returns True when actions were removed (the list is edited in place).
    """

    if view_intent in ("chart", "view") or not actions:
        return False
    for action in actions:
        spec = action.get("spec") if isinstance(action, dict) else None
        if (not isinstance(action, dict) or action.get("type") != "set_view"
                or not isinstance(spec, dict) or set(spec) != {"bottom_slide"}):
            return False
    del actions[:]
    return True


_PANEL_LABELS = {"trend_chart": "Trend Chart", "wave_stats": "Pattern Stats",
                 "ai_scores": "AI Scores", "price_chart": "Price Chart"}
_CYCLE_LABELS = {"cons": "consecutive years", "pe0": "PE (election years)",
                 "pe1": "PE+1 (post-election years)", "pe2": "PE+2 (midterm years)",
                 "pe3": "PE+3 (pre-election years)"}


def _describe_view_actions(actions):
    """Status-neutral description of queued view changes that carry no symbol.

    Used only when the model left no usable text. It names what was requested (the same
    "Showing Pattern Stats." style as the deterministic view commands) and claims nothing
    about completion, which the browser confirms.
    """
    merged = {}
    for action in actions or []:
        if action.get("type") == "set_view" and isinstance(action.get("spec"), dict):
            merged.update(action["spec"])
    symbol = str(merged.get("symbol") or "").upper()
    if symbol:
        return "<b>%s</b> chart request." % symbol
    parts = []
    if merged.get("market") not in (None, ""):
        parts.append("Showing %s in the Opportunity Table." % _market_label(merged["market"]))
    if merged.get("bottom_slide") in _PANEL_LABELS:
        parts.append("Showing %s." % _PANEL_LABELS[merged["bottom_slide"]])
    if isinstance(merged.get("years"), int) and not isinstance(merged.get("years"), bool):
        parts.append("Using a %d-year lookback." % merged["years"])
    if merged.get("pe_cycle") in _CYCLE_LABELS:
        parts.append("Using %s." % _CYCLE_LABELS[merged["pe_cycle"]])
    for key, label in (("show_mfe", "MFE overlay"), ("show_mae", "MAE overlay"),
                       ("show_tooltips", "Guidance tooltips")):
        if isinstance(merged.get(key), bool):
            parts.append("%s %s." % (label, "on" if merged[key] else "off"))
    return " ".join(parts) or "Requested view change."


class ProviderNoAnswer(Exception):
    """The provider declined (stop_reason refusal) or returned nothing at all."""


# --------------------------------------------------------------------------
# Lists rendered in code (TW-TASK-0035).
#
# A scan or comparison list is rendered here from the engine rows and reaches the model
# as a token. The model writes the token where the rows belong and the gateway puts the
# rows back, so a reply cannot say "8 setups" above five rows, drop the end date or the
# record from a row, renumber, or re-sort.
# --------------------------------------------------------------------------
_LIST_TOKEN_RE = re.compile(
    r"\[\[\s*TW_LIST_(\d{1,2})\s*(?::\s*(\d{1,2})|\s+rows\s*=\s*([\d,\s]+?))?\s*\]\]")
_LIST_ROWS_KEPT = 10
_LIST_ROWS_DEFAULT = 5
_ROW_LINE_RE = re.compile(
    r"\s*(?:\d{1,2}[.)]\s*|[•\-–]\s*)?<b>\s*[A-Z][A-Z0-9.\-=^]{0,14}\s*</b>")
_ROW_SEPARATOR_RE = re.compile(r"(\s*<br\s*/?>\s*|\s*</?div[^>]*>\s*)", re.IGNORECASE)


def _scan_row_line(index, card):
    """One engine row: symbol, direction, entry to end date, days, record W of N, average."""

    symbol = re.sub(r"[^A-Z0-9.\-=^]", "", str(card.get("symbol") or "").upper())[:15]
    if not symbol:
        return None
    stats = card.get("stats") if isinstance(card.get("stats"), dict) else card
    direction = str(card.get("direction") or "").strip().lower()
    pieces = []
    window = _card_window_text(card).strip(" ,")
    if window:
        pieces.append(window)
    record = _card_headline_stats(card)
    if record:
        wins, years, _avg = record
        pieces.append("%s in %d of %d years" % (
            "fell" if direction == "short" else "profitable", wins, years))
    avg = _numeric_stat(stats.get("avg_return_pct"), percent=True) if isinstance(stats, dict) else None
    if avg is not None:
        # Same wording as the research route: a short row's figure is the short-side return.
        pieces.append(("avg short-side return %+.1f%%" if direction == "short"
                       else "avg return %+.1f%%") % avg)
    # The engine's own Sharpe, at the precision it was given. The headline carries a
    # one-decimal copy (1.4 for 1.43), which must never be printed as 1.40.
    sharpe = _numeric_stat(stats.get("sharpe_ratio")) if isinstance(stats, dict) else None
    if sharpe is not None:
        pieces.append("Sharpe %.2f" % sharpe)
    else:
        headline_sharpe = _card_sharpe(card)
        if headline_sharpe is not None:
            pieces.append("Sharpe %s" % ("%.2f" % headline_sharpe).rstrip("0").rstrip("."))
    ai = card.get("ai") if isinstance(card.get("ai"), dict) else {}
    for key, label, pattern in (("ai_win_prob_pct", "AI Win%", "%s%%"), ("ais", "AIS", "%s"),
                                ("pred_return_pct", "PredR", "%s%%")):
        if ai.get(key) is not None:
            pieces.append(label + " " + pattern % ai[key])
    return "%d. <b>%s</b>%s - %s" % (
        index, symbol, (" " + direction) if direction in ("long", "short") else "",
        "; ".join(pieces) if pieces else "historical candidate")


def setup_row_data(card, rank=0, market_id=None, lookback_years=None):
    """The exact setup behind one engine row or card, as plain fields.

    Same sources as ``_scan_row_line`` (so the two can never disagree), kept as data so
    a surface can lay the row out its own way and offer a one-tap load of exactly this
    setup. Every number is the engine's. Returns None when the card names no exact
    setup (symbol, market, entry date and days are all required for a load).
    """

    if not isinstance(card, dict):
        return None
    symbol = re.sub(r"[^A-Z0-9.\-=^]", "", str(card.get("symbol") or "").upper())[:15]
    entry = _card_entry_date(card)
    days = _card_days_out(card)
    market = str(market_id or _card_market_id(card) or "")
    if (not symbol or not _VS_SYMBOL_RE.fullmatch(symbol) or market not in _VS_MARKETS
            or not isinstance(entry, str) or not _VS_DATE_RE.fullmatch(entry)
            or not isinstance(days, int) or not 1 <= days <= 367):
        return None
    try:
        start = datetime.datetime.strptime(entry, "%Y-%m-%d").date()
    except ValueError:
        return None
    stats = card.get("stats") if isinstance(card.get("stats"), dict) else card
    direction = str(card.get("direction") or "").strip().lower()
    cycle = "cons"
    for source in (card.get("setup"), stats, card):
        if not isinstance(source, dict):
            continue
        for key in ("pe_cycle", "years"):
            match = re.match(r"^(pe[0-3])\b", str(source.get(key) or "").strip().lower())
            if match:
                cycle = match.group(1)
    years = None
    for value in (lookback_years, stats.get("years") if isinstance(stats, dict) else None):
        match = re.search(r"(\d{1,2})\s*$", str(value)) if value is not None else None
        if match and 1 <= int(match.group(1)) <= 99:
            years = int(match.group(1))
            break
    record = _card_headline_stats(card)
    if years is None and cycle == "cons" and record and 1 <= int(record[1]) <= 99:
        # A table-based scan names no lookback. The row's own completed-year count is
        # the sample it shows ("12 of 12 years"), and the study reads back that same
        # sample (it steps down one year when this year's window is already counted).
        years = int(record[1])
    avg = _numeric_stat(stats.get("avg_return_pct"), percent=True) if isinstance(stats, dict) else None
    sharpe = _numeric_stat(stats.get("sharpe_ratio")) if isinstance(stats, dict) else None
    if sharpe is not None:
        sharpe_text = "%.2f" % sharpe
    else:
        headline_sharpe = _card_sharpe(card)
        sharpe_text = (("%.2f" % headline_sharpe).rstrip("0").rstrip(".")
                       if headline_sharpe is not None else "")
    ai = card.get("ai") if isinstance(card.get("ai"), dict) else {}
    extras = [label + " " + pattern % ai[key]
              for key, label, pattern in (("ai_win_prob_pct", "AI Win%", "%s%%"),
                                          ("ais", "AIS", "%s"),
                                          ("pred_return_pct", "PredR", "%s%%"))
              if ai.get(key) is not None]
    return {
        "rank": int(rank or 0), "symbol": symbol, "market": market,
        "market_label": _market_label(market),
        "direction": direction if direction in ("long", "short") else "",
        "entry_date": entry, "days_out": days,
        "end_date": (start + datetime.timedelta(days=days - 1)).isoformat(),
        "wins": record[0] if record else None, "n": record[1] if record else None,
        "avg": avg, "sharpe": sharpe_text, "years": years, "pe_cycle": cycle,
        "extras": extras,
    }


def _remember_setup_rows(kind, key, data):
    """Keep this request's exact setups where the chat route can read them.

    ``rows`` maps an engine-rendered list line to its setup; ``cards`` maps a symbol a
    read tool returned to its setup. Request-scoped (flask.g): nothing is shared between
    users or turns, and outside a request it is a no-op.
    """

    if not data:
        return
    try:
        from flask import g, has_request_context
        if not has_request_context():
            return
        store = getattr(g, "tara_setup_rows", None)
        if not isinstance(store, dict):
            store = {"rows": {}, "cards": {}}
            g.tara_setup_rows = store
        store[kind][key] = data
    except Exception:               # noqa: BLE001 - a convenience, never a reason to fail a turn
        log.debug("tara setup rows not recorded", exc_info=True)


def _register_rendered_list(out, rendered_lists):
    """Attach a rendered list and its token to a scan result (no-op without rows)."""

    if not isinstance(out, dict) or not isinstance(rendered_lists, list) or out.get("error"):
        return
    rows = []
    for key in _LIST_KEYS:
        if isinstance(out.get(key), list) and out[key]:
            rows = [item for item in out[key] if isinstance(item, dict)]
            break
    market_ids = [_card_market_id(card) for card in rows[:_LIST_ROWS_KEPT]]
    single = str(out.get("market") or "") or (
        market_ids[0] if market_ids and len(set(market_ids)) == 1 else "")
    lookback = out.get("lookback") if isinstance(out.get("lookback"), dict) else {}
    lines = []
    for card, market_id in zip(rows[:_LIST_ROWS_KEPT], market_ids):
        line = _scan_row_line(len(lines) + 1, card)
        if line:
            if not single and market_id:        # a multi-market scan names each row's market
                line += " [%s]" % _market_label(market_id)
            lines.append(line)
            _remember_setup_rows("rows", line, setup_row_data(
                card, len(lines), market_id or single, lookback.get("years")))
    if len(lines) < 2:
        return
    rendered_lists.append(lines)
    token = "[[TW_LIST_%d]]" % len(rendered_lists)
    shown = min(len(lines), _LIST_ROWS_DEFAULT)
    out["rendered_list"] = {
        "token": token,
        "rows_shown_by_token": shown,
        "rows_available": len(lines),
        "rows_found": len(rows),
        "rows": [re.sub(r"<[^>]*>", "", line) for line in lines],
        "market_scanned": _market_label(single) if single in _VS_MARKETS else "several markets "
                          "(each row names its own); say which markets in your lead line",
        "how_to_use": (
            "To show this list, write %s on a line of its own: TradeWave replaces it with "
            "the first %d rows exactly as rendered here (symbol, direction, dates, record, "
            "average). Write [[TW_LIST_%d:K]] for the first K rows (K up to %d), or "
            "[[TW_LIST_%d rows=2,5]] to show only those row numbers. Never retype, renumber, "
            "re-sort or re-count the rows, and state the count as the number of rows the "
            "token shows." % (token, shown, len(rendered_lists), len(lines), len(rendered_lists))
        ),
    }


def _expand_rendered_lists(text, rendered_lists):
    """Replace each list token with its engine-rendered rows; drop any unknown token."""

    if not text or "[[" not in text:
        return text

    def expand(match):
        index = int(match.group(1)) - 1
        if isinstance(rendered_lists, list) and 0 <= index < len(rendered_lists):
            lines = rendered_lists[index]
            default = min(len(lines), _LIST_ROWS_DEFAULT)
        else:
            return ""
        if match.group(3):
            # A selection keeps the engine's own rows and order: [[TW_LIST_1 rows=2,5]].
            wanted = sorted({int(number) for number in re.findall(r"\d+", match.group(3))})
            picked = [lines[number - 1] for number in wanted if 1 <= number <= len(lines)]
        else:
            count = int(match.group(2)) if match.group(2) else default
            picked = lines[:max(1, min(count, len(lines)))]
        return ("<br>" + "<br>".join(picked) + "<br>") if picked else ""

    expanded = _LIST_TOKEN_RE.sub(expand, text)
    expanded = re.sub(r"\[\[\s*TW_LIST[^\]]*\]\]", "", expanded)
    expanded = re.sub(r"(?:\s*<br\s*/?>\s*){3,}", "<br><br>", expanded)
    return re.sub(r"^(?:\s*<br\s*/?>\s*)+|(?:\s*<br\s*/?>\s*)+$", "", expanded.strip(), flags=re.I)


_TYPED_ROW_RE = re.compile(
    r"\s*(?:\d{1,2}[.)]\s*|[\u2022\-\u2013*]\s*)?(?:<b>\s*)?([A-Z][A-Z0-9.\-=^]{0,14})(?![A-Za-z0-9])")


def _enforce_rendered_rows(text, rendered_lists):
    """Put the engine's rows where the model typed its own version of them.

    When a reply has two or more list lines that each start with a symbol of a list the
    engine rendered this turn, those lines are replaced by the engine rows for the same
    symbols, in the engine's order. The model keeps its choice of rows; the dates, the
    record, the averages and the order are the engine's.
    """

    by_symbol = {}
    for rows in list(rendered_lists or ()):
        for position, row in enumerate(rows):
            match = re.search(r"<b>\s*([A-Z][A-Z0-9.\-=^]{0,14})\s*</b>", row)
            if match:
                by_symbol.setdefault(match.group(1), (len(by_symbol), row))
    if len(by_symbol) < 2 or not text:
        return text
    engine_rows = {row for _order, row in by_symbol.values()}
    pieces = re.split(r"(<br\s*/?>)", text, flags=re.I)
    typed = []
    for index in range(0, len(pieces), 2):
        piece = pieces[index]
        if piece.strip() in engine_rows:
            return text                       # the reply already shows engine rows
        match = _TYPED_ROW_RE.match(piece)
        if match and match.group(1) in by_symbol and re.search(r"\d", piece):
            typed.append((index, match.group(1)))
    if len(typed) < 2:
        return text
    wanted = sorted({symbol for _index, symbol in typed}, key=lambda symbol: by_symbol[symbol][0])
    slots = [index for index, _symbol in typed]
    for slot in slots:
        pieces[slot] = by_symbol[wanted.pop(0)][1] if wanted else None
    kept = []
    for index, piece in enumerate(pieces):
        if piece is None:
            if kept and re.fullmatch(r"<br\s*/?>", kept[-1], flags=re.I):
                kept.pop()
            continue
        kept.append(piece)
    return "".join(kept)


# --------------------------------------------------------------------------
# Engine replies with a model lead (TW-TASK-0035, phase B).
#
# A deterministic route runs first and owns every number, plan gate and chart action,
# and its reply is sent to the user WORD FOR WORD. The model may only put a short lead
# in front of it that answers the question directly. tara_draft_lead.validate_lead
# checks that lead clause by clause against the engine reply (same symbol, same sign,
# same direction and qualifier words, same dates, no count or sector of its own, and
# nothing from the user's message, the transcript or the model's knowledge). A lead
# that fails any check, a provider failure and a refusal all send the engine reply
# alone, so the worst case is exactly the reply the engine wrote.
#
# The first design (8ff5a607) let the model rewrite the whole reply behind a guard that
# only checked that each number existed somewhere; the independent review showed it
# accepting symbol swaps, sign flips and dropped rows. Nothing of that path remains.
# --------------------------------------------------------------------------
# Release-owned switch (no environment override). False sends every engine route's reply
# exactly as the engine wrote it.
DRAFT_REWRITE_ENABLED = False
_DRAFT_LOCKED_SENTENCE_RE = re.compile(
    _PLAN_BOUNDARY_MARKER
    + r"|locked\s+to\s+today"
    + r"|tradewave\.ai/pricing"
    + r"|\bAI\b[^.]{0,80}(?:(?:not|n['’]t)\s+(?:included|available)|US\s+stocks\s+and\s+ETFs)"
    + r"|\b(?:Explorer|Navigator|Analyst|Strategist)\s+plans?\b",
    re.IGNORECASE,
)
_LEAD_INSTRUCTION = (
    "\n\n[ENGINE REPLY - TradeWave's engine has already answered the message above. This "
    "exact text is shown to the user, unchanged, below whatever you write]\n%s\n"
    "[YOUR TASK] Write ONLY a lead of one or two sentences (at most 45 words) that goes "
    "above the engine reply and answers the user's question directly, using only facts "
    "that are written in the engine reply. Copy each figure exactly as it is written there: "
    "same sign, same percent mark, same symbol, and the same words around it ('fell in 8 of "
    "10 years', 'average +1.4%%'). Do not add any number, date, symbol, sector, ranking, "
    "count or comparison that is not written in the engine reply, and nothing from the "
    "user's message, earlier turns or your own knowledge. No advice, no forecast, no "
    "explanation of why, no statement about loading or changing the chart, no list, no "
    "HTML. Write it in the language of the user's message. If the engine reply already "
    "opens with the direct answer, or the question cannot be answered from it, reply with "
    "exactly: NONE"
)


def _word_count(text):
    return len(re.sub(r"<[^>]*>", " ", str(text or "")).split())


_COMMAND_EXTRA_RE = re.compile(
    r"\?|\b(?:and|also|then|plus|why|what|how|which|first|second|third|top)\b", re.IGNORECASE)


def command_has_more_to_answer(message):
    """Whether a one-action view command carries a second request or a question."""

    text = str(message or "")
    return len(text.split()) > 5 and bool(_COMMAND_EXTRA_RE.search(text))


def draft_is_rewritable(reply, actions=None):
    """Whether a model lead may be added to an engine reply.

    A reply that is only a compliance notice - a plan boundary, an AI-entitlement notice,
    the locked start date - is sent exactly as the engine wrote it, with nothing above
    it. So is a row load from the on-screen table.
    """

    plain = re.sub(r"\s+", " ", _plain_text(reply)).strip()
    if not plain or not DRAFT_REWRITE_ENABLED:
        return False
    if any(action.get("type") != "set_view" for action in actions or []):
        return False
    if (len(plain.split()) < 70 and "%" not in plain
            and _DRAFT_LOCKED_SENTENCE_RE.search(plain)):
        return False                    # a notice with no engine statistics in it
    return True


def _plain_text(text):
    return html.unescape(re.sub(r"<[^>]*>", " ", str(text or "")))


def _draft_as_lines(draft):
    """The engine reply as plain lines, the way the model is shown it."""

    text = re.sub(r"<br\s*/?>|</div>|</p>|</li>", "\n", str(draft or ""), flags=re.I)
    lines = [re.sub(r"\s+", " ", _plain_text(line)).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def _request_lead(provider, convo, system, model, user_id=None, cache_ttl="5m"):
    """One model call for the lead text ('' when the provider gave no usable answer)."""

    if provider == "openai":
        return response_text(send_openai_response(
            build_responses_input(convo, system=system), model=model,
            cache_key=prompt_cache_key(user_id)))
    # Same tools as every chat call so the cached prefix is reused; tool_choice none
    # because the lead may only use what the engine reply says.
    resp = send_claude_messages(
        convo, model=model, system=system, cache_system=True, cache_ttl=cache_ttl,
        tools=TOOLS, tool_choice={"type": "none"}, return_raw=True, effort=CLAUDE_EFFORT)
    if resp.get("stop_reason") in ("refusal", "tool_use"):
        return ""
    return _text_of(resp.get("content", []) or [])


def engine_reply_with_lead(provider, messages, system, model, draft, actions=None, *,
                           user_id=None, cache_ttl="5m", protocol_trace=None):
    """The engine reply, with a validated model lead above it when one is allowed.

    Returns the reply text. The chart actions are the engine's and are never touched
    here. Every failure returns ``draft`` itself; only a missing credential is raised.
    """

    def trace(event, **fields):
        if isinstance(protocol_trace, list) and len(protocol_trace) < 24:
            protocol_trace.append({"event": event, **fields})

    if not draft_is_rewritable(draft, actions):
        return draft
    convo = list(messages or [])
    if not convo or convo[-1].get("role") != "user" or not isinstance(
            convo[-1].get("content"), str):
        return draft
    convo[-1] = {
        "role": "user",
        "content": convo[-1]["content"] + _LEAD_INSTRUCTION % _draft_as_lines(draft),
    }
    try:
        lead = _request_lead(provider, convo, system, model, user_id, cache_ttl)
    except (OpenAIConfigurationError, AnthropicConfigurationError):
        raise
    except Exception:                        # noqa: BLE001 - the engine reply is the answer
        log.warning("tara engine-reply lead unavailable; sending the engine reply",
                    exc_info=True)
        trace("draft_lead_rejected", reason="provider_error")
        return draft
    lead = re.sub(r"\s+", " ", re.sub(r"</?(?:b|i|strong|em)>", "", str(lead or ""))).strip()
    if not lead or lead.strip(" .!").upper() == "NONE":
        trace("draft_lead", outcome="none")
        return draft
    ok, reason = validate_lead(lead, draft)
    if ok and (reply_gives_direct_advice(lead)
               or repair_view_contract(lead, actions or [], None)[1]
               or response_violates_view_contract(lead, actions or [], None)):
        ok, reason = False, "contract"
    if not ok:
        trace("draft_lead_rejected", reason=reason)
        return draft
    trace("draft_lead", outcome="added")
    return compose_lead(html.escape(lead, quote=False), draft)


def _finish_tool_reply(final_text, actions, cards, card_list, *, view_intent,
                       latest_user_text, non_actionable_symbols, current_view,
                       investor_intent, full_history_request, named_symbol_override,
                       named_symbol_lookback, viewer_entry_year, turn_notes, trace,
                       protocol_failures=0):
    """Shared post-processing for both provider loops: view contract, evidence, notes.

    Safety is unchanged - the reply never claims or promises a view change the turn
    cannot prove, and a loaded setup is announced with its own record. The remedies now
    keep the model's answer: an unproven status sentence is removed instead of the whole
    reply being replaced, and a turn that asked for a chart but queued no action keeps
    its explanation plus an explicit "I haven't changed the chart".
    """

    final_text, removed = repair_view_contract(final_text, actions, current_view)
    if removed:
        trace("view_claim_removed", count=removed)
    view_specs = [
        action.get("spec", {}) for action in actions or []
        if action.get("type") == "set_view" and isinstance(action.get("spec"), dict)
    ]
    group_switch_only = (
        view_intent == "chart" and view_specs
        and not any(spec.get("symbol") for spec in view_specs)
        and not _explicit_ticker(latest_user_text)
    )
    if (
        not group_switch_only
        and not _actions_satisfy_view_intent(actions, view_intent)
        and not _non_actionable_read_allows_no_view_action(
            final_text,
            view_intent,
            actions,
            latest_user_text,
            non_actionable_symbols,
        )
        and not _soft_view_request_answered(
            final_text, view_intent, actions, latest_user_text, current_view
        )
    ):
        trace("protocol_violation", reason="incomplete_view_action")
        actions = []
        prose, _ = repair_view_contract(final_text, actions, current_view)
        plain = re.sub(r"<[^>]*>", " ", prose)
        if len(plain.split()) >= 6:
            # The explanation is the answer; only the chart status has to be explicit.
            if not (_NEGATED_VIEW_COMPLETION_RE.search(plain)
                    or _NO_CHANGE_STATEMENT_RE.search(plain)):
                prose = _with_no_change_note(prose)
            final_text = prose
        else:
            final_text = (
                "I couldn't send the complete chart action, so I haven't changed the chart. "
                "Please try that load again."
            )

    # If the model exhausted the loop after a valid action, preserve the action
    # with status-neutral prose. Otherwise fail closed.
    if not final_text:
        if actions:
            # A symbol load is announced from its own evidence card further down; other
            # view changes get a status-neutral description of what was requested.
            loads_symbol = any(
                action.get("type") == "set_view" and isinstance(action.get("spec"), dict)
                and action["spec"].get("symbol") for action in actions
            )
            final_text = "" if loads_symbol else _describe_view_actions(actions)
        elif protocol_failures:
            final_text = (
                "I couldn't send a valid chart action, so I haven't changed the chart. "
                "Please try that load again."
            )
        else:
            final_text = (
                "I couldn't complete that request safely, so I haven't changed the chart. "
                "Please try again."
            )
    if _view_actions_conflict(actions):
        trace("protocol_violation", reason="conflicting_view_actions")
        actions = []
        # Two different setups were queued, so none is applied. The research the reply
        # reports is still the answer; only the chart status has to be stated.
        prose, _ = repair_view_contract(final_text, actions, current_view)
        plain = re.sub(r"<[^>]*>", " ", prose)
        if len(plain.split()) >= 6:
            if not (_NEGATED_VIEW_COMPLETION_RE.search(plain)
                    or _NO_CHANGE_STATEMENT_RE.search(plain)):
                prose = _with_no_change_note(prose)
            final_text = prose
        else:
            final_text = (
                "I couldn't resolve that into one unambiguous chart setup, so I haven't changed "
                "the chart. Please try again."
            )
    # Deterministic guard: guarantee the loaded pick is NAMED (symbol + lookback + stat).
    _enforce_full_history_action(actions, full_history_request)
    _enforce_named_symbol_action(
        actions,
        cards,
        named_symbol_override,
        viewer_entry_year,
        preferred_years=named_symbol_lookback,
    )
    final_text = _ensure_load_named(
        final_text, actions, cards, card_list, current_view=current_view
    )
    if response_violates_investor_contract(final_text, investor_intent):
        trace("protocol_violation", reason="unsafe_investor_response")
        safe_text = repair_investor_contract(final_text, investor_intent)
        if safe_text:
            final_text = safe_text
        else:
            evidence = _ensure_load_named(
                "", actions, cards, card_list, current_view=current_view
            ) if actions else ""
            if not evidence:
                confirmed = _confirmed_view_setup(current_view)
                view_card = (
                    _current_view_evidence_card(current_view, confirmed) if confirmed else None
                )
                if view_card:
                    evidence = _announce_line(confirmed["symbol"], view_card)
            final_text = (
                "TradeWave cannot determine whether this security is suitable for you. "
                + (("Historical evidence: " + evidence + " ") if evidence else "")
                + "This is historical research, not a forecast or personal recommendation."
            )
    final_text = _break_before_cta(final_text)   # closing CTA never runs onto the last list line
    repaired, removed = repair_view_contract(final_text, actions, current_view)
    if removed:
        trace("view_claim_removed", count=removed)
    if repaired:
        final_text = repaired
    else:
        trace("protocol_violation", reason="unsafe_final_response")
        if actions:
            final_text = _ensure_load_named(
                "", actions, cards, card_list, current_view=current_view
            )
            if not final_text:
                final_text = _describe_view_actions(actions)
        else:
            final_text = (
                "I couldn't complete that chart request safely, so I haven't changed the chart. "
                "Please try again."
            )
    return _apply_turn_notes(final_text, turn_notes), actions


_EXCLUSION_REPORT_DRAFT = (
    "I can explain a validated Date Range Exclusion Report, but this chat turn does not "
    "contain one. I won't compare unmatched windows or invent an exclusion result; create "
    "the report from the loaded range, then its Explain with Tara action will give me the "
    "same completed years for the excluded dates, remaining dates, and Buy & Hold."
)


def _intent_prelude(investor_intent, view_intent, latest_user_text, current_view, user_id,
                    opp_table, table_market, user_token, opp_table_years, actions, trace):
    """Engine-owned answers both provider loops share, before any model call.

    Returns None, ("final", text) or ("draft", text). "final" is a compliance reply that
    is sent exactly as written (the suitability boundary and the investor funnel).
    "draft" is verified engine output the model then rewrites inside the tool loop, so a
    second question in the same message is answered too; the caller falls back to the
    draft when the rewrite fails a guard.
    """

    suitability = loaded_pattern_suitability_response(latest_user_text, current_view)
    if suitability:
        trace(
            "loaded_pattern_suitability_boundary",
            symbol=str((current_view or {}).get("symbol") or "").upper(),
        )
        return "final", suitability

    guidance = investor_guidance_response(investor_intent)
    if guidance:
        trace("investor_guidance", intent=investor_intent)
        return "final", guidance

    if view_intent == "unsupported_live":
        trace("unsupported_live_data_intent")
        return "draft", _UNSUPPORTED_LIVE_DATA_RESPONSE

    if investor_intent in {"seasonal_etf", "seasonal_stock", "weak_etf", "weak_stock"}:
        out, target = _investor_screen_result(
            investor_intent,
            user_id,
            opp_table,
            table_market,
            user_token,
            opp_table_years,
        )
        if _cards_from_result(out) and table_market != target:
            _append_market_switch(actions, target, latest_user_text)
        trace(
            "investor_evidence_screen",
            intent=investor_intent,
            market=target,
            candidates=len(_cards_from_result(out)),
        )
        return "draft", _investor_screen_response(
            investor_intent, out, latest_user_text, market=target)

    if investor_intent == "weak_symbol":
        symbol = _explicit_ticker(latest_user_text)
        out = _briefify(run_tool(
            "analyze_symbol",
            {"symbol": symbol, "direction": "short"},
            user_id,
        ))
        trace(
            "weak_period_study",
            symbol=symbol or "",
            ok=bool(_cards_from_result(out)),
        )
        return "draft", _weak_symbol_response(
            symbol or "that symbol", out, actions, current_view)

    if investor_intent == "exclusion_study":
        trace("exclusion_study_requires_validated_report")
        return "draft", _EXCLUSION_REPORT_DRAFT
    return None


def run_chat_with_tools(messages, system, user_id, model, cache_ttl="5m",
                        opp_table=None, opp_table_market=None, user_token=None,
                        user_years_cap=None,
                        opp_table_years=None, full_history_request=None,
                        named_symbol_override=None, named_symbol_lookback=None,
                        viewer_entry_year=None, current_view=None, turn_id=None,
                        protocol_trace=None):
    """Run the Tara chat with gateway tool-use. `messages` ends with the user turn. Returns
    (final_text, actions): the assistant TEXT plus any UI actions the model requested (Phase 2,
    e.g. [{'type':'set_view','spec':{...}}]). Read tools (scan/analyze/...) are executed as
    `user_id` against the gateway; update_view is validated server-side and queued as an action
    for the client to apply. For a 'which <group> stocks' screen, `opp_table` (the on-screen rows) +
    `opp_table_market` answer from the table when it is already on that group, else `user_token` +
    `opp_table_years` fetch that group's table (OppList4) loopback + auto-switch markets. Capped at
    _MAX_TOOL_ROUNDS."""
    convo = list(messages)
    actions = []
    cards = {}            # symbol -> latest briefified card, for the deterministic load-announcement guard
    card_list = []        # every card seen this turn, so the guard can match the loaded setup by entry_date
    table_market = str(opp_table_market) if opp_table_market not in (None, "") else None
    final_text = None
    protocol_failures = 0
    investor_intent = classify_investor_intent(messages)
    view_intent = _latest_user_view_intent(messages)
    latest_user_text = next(
        (
            message.get("content", "")
            for message in reversed(messages or [])
            if message.get("role") == "user" and isinstance(message.get("content"), str)
        ),
        "",
    )
    non_actionable_symbols = set()
    turn_notes = []
    rendered_lists = []

    def trace(event, **fields):
        if isinstance(protocol_trace, list) and len(protocol_trace) < 24:
            protocol_trace.append({"event": event, **fields})

    prelude = _intent_prelude(
        investor_intent, view_intent, latest_user_text, current_view, user_id,
        opp_table, table_market, user_token, opp_table_years, actions, trace)
    if prelude is not None:
        if prelude[0] == "final":
            return prelude[1], actions
        return engine_reply_with_lead(
            "anthropic", messages, system, model, prelude[1], actions, user_id=user_id,
            cache_ttl=cache_ttl, protocol_trace=protocol_trace), actions

    if investor_intent == "named_security":
        system = _with_system_note(system, _NAMED_SECURITY_OVERRIDE)

    soft_view_nudged = False
    view_action_nudged = False
    collapse_nudged = False
    words_answer = None       # last reply in clean words that only lacked a chart action
    read_ok = False           # a read tool returned data this turn: there IS an answer to give
    symbol_view_failed = False  # an update_view that named a symbol was refused
    for round_index in range(_MAX_TOOL_ROUNDS):
        resp = send_claude_messages(convo, model=model, system=system,
                                    cache_system=True, cache_ttl=cache_ttl,
                                    tools=TOOLS, return_raw=True, effort=CLAUDE_EFFORT)
        blocks = resp.get("content", []) or []
        blocks_are_valid = (
            isinstance(blocks, list)
            and all(isinstance(block, dict) for block in blocks)
        )
        if not isinstance(blocks, list):
            blocks = []
        native_tool_blocks = [
            block for block in blocks
            if isinstance(block, dict) and block.get("type") == "tool_use"
        ]
        if resp.get("stop_reason") == "refusal" or (
            resp.get("stop_reason") != "tool_use" and not native_tool_blocks
            and not _text_of(blocks) and not actions and not protocol_failures
        ):
            # A safety refusal or an empty first answer is a provider failure, not a
            # reply: raise so the chat route retries the turn on the fallback provider.
            trace("provider_no_answer", stop_reason=str(resp.get("stop_reason") or ""))
            raise ProviderNoAnswer(str(resp.get("stop_reason") or "empty"))
        if resp.get("stop_reason") != "tool_use":
            candidate = _text_of(blocks)
            # Remove an unproven status sentence instead of spending a correction round
            # on it; a reply that is nothing but such a claim still gets corrected.
            repaired_candidate, removed_claims = repair_view_contract(
                candidate, actions, current_view)
            # What repair returns already satisfies the view contract (its sentences were
            # each checked), so only an empty repair - a reply that was nothing but a
            # claim, a promise or tool markup - is sent back for correction.
            view_contract_ok = bool(repaired_candidate)
            collapsed = bool(
                repaired_candidate and removed_claims and not collapse_nudged
                and _word_count(repaired_candidate) < 8 <= _word_count(candidate) - 12
            )
            if repaired_candidate:
                if removed_claims:
                    trace("view_claim_removed", count=removed_claims, round=round_index + 1)
                candidate = repaired_candidate
            reason = None
            if not blocks_are_valid or native_tool_blocks:
                reason = "invalid_tool_envelope"
            elif collapsed:
                # Removing the status sentences left a one-line remnant: ask once for the
                # answer itself instead of sending the remnant.
                collapse_nudged = True
                reason = "unconfirmed_view_completion"
            elif not view_contract_ok and _contains_internal_tool_markup(candidate):
                reason = "printed_tool_markup"
            elif not view_contract_ok and _contains_view_promise(candidate):
                reason = "unconfirmed_view_promise"
            elif not view_contract_ok and _view_completion_violation(
                    candidate, actions, current_view):
                reason = "unconfirmed_view_completion"
            elif response_violates_investor_contract(candidate, investor_intent):
                reason = "personalized_investment_advice"
            elif (
                not _actions_satisfy_view_intent(actions, view_intent)
                and not _non_actionable_read_allows_no_view_action(
                    candidate,
                    view_intent,
                    actions,
                    latest_user_text,
                    non_actionable_symbols,
                )
                and not (
                    soft_view_nudged
                    and _soft_view_request_answered(
                        candidate, view_intent, actions, latest_user_text, current_view
                    )
                )
            ):
                # A "show me ..." answered in clean words gets ONE check that leaves the
                # model free to repeat its answer; an explicit "load"/"switch" stays strict.
                reason = (
                    "soft_view_check"
                    if not soft_view_nudged and _soft_view_request_answered(
                        candidate, view_intent, actions, latest_user_text, current_view)
                    else "missing_view_action"
                )
                soft_view_nudged = True
                if view_contract_ok and _word_count(candidate) >= 6:
                    words_answer = candidate
                    if view_action_nudged and reason == "missing_view_action":
                        # Asked once already and the model again answered in words (a
                        # private company, a market outside the plan): that explanation
                        # is the answer. The finish step states that nothing was changed.
                        trace("view_action_not_possible", round=round_index + 1)
                        final_text = candidate
                        break
                if reason == "missing_view_action":
                    view_action_nudged = True
            if reason:
                protocol_failures += 1
                # Do not log the model text: it can contain the user's prompt,
                # raw tool arguments, or other customer data.
                log.warning(
                    "tara response protocol violation turn=%s round=%s reason=%s",
                    turn_id or "-",
                    round_index + 1,
                    reason,
                )
                trace(
                    "protocol_violation",
                    round=round_index + 1,
                    reason=reason,
                    stop_reason=str(resp.get("stop_reason") or ""),
                )
                convo.append({"role": "assistant", "content": blocks})
                convo.append({
                    "role": "user",
                    "content": _protocol_correction(
                        reason,
                        action_queued=bool(actions) and reason not in {
                            "missing_view_action", "soft_view_check"},
                    ),
                })
                continue
            final_text = candidate
            break
        tool_ids = [block.get("id") for block in native_tool_blocks]
        if (
            not blocks_are_valid
            or not native_tool_blocks
            or any(not isinstance(tool_id, str) or not tool_id for tool_id in tool_ids)
            or len(tool_ids) != len(set(tool_ids))
            or any(
                block.get("name") not in (set(_ALLOWED) | {"update_view"})
                or not isinstance(block.get("input"), dict)
                for block in native_tool_blocks
            )
        ):
            protocol_failures += 1
            log.warning(
                "tara response protocol violation turn=%s round=%s reason=invalid_tool_envelope",
                turn_id or "-",
                round_index + 1,
            )
            trace(
                "protocol_violation",
                round=round_index + 1,
                reason="invalid_tool_envelope",
                stop_reason=str(resp.get("stop_reason") or ""),
            )
            convo.append({"role": "assistant", "content": blocks})
            convo.append({
                "role": "user",
                "content": _protocol_correction(
                    "invalid_tool_envelope", action_queued=bool(actions)
                ),
            })
            continue
        # echo the assistant's tool_use turn back verbatim, then answer each tool call
        convo.append({"role": "assistant", "content": blocks})
        results = []
        for b in blocks:
            if b.get("type") != "tool_use":
                continue
            name, inp = b.get("name"), (b.get("input") or {})
            out = _execute_tara_tool(
                name,
                inp,
                user_id,
                actions,
                cards,
                card_list,
                table_market=table_market,
                opp_table=opp_table,
                user_token=user_token,
                user_years_cap=user_years_cap,
                opp_table_years=opp_table_years,
                full_history_request=full_history_request,
                named_symbol_override=named_symbol_override,
                named_symbol_lookback=named_symbol_lookback,
                current_view=current_view,
                view_intent=view_intent,
                latest_user_text=latest_user_text,
                non_actionable_symbols=non_actionable_symbols,
                turn_notes=turn_notes,
                rendered_lists=rendered_lists,
            )
            tool_ok = not (isinstance(out, dict) and bool(out.get("error")))
            if name == "update_view":
                symbol_view_failed = symbol_view_failed or (not tool_ok and bool(inp.get("symbol")))
            elif tool_ok:
                read_ok = True
            trace(
                "tool_result",
                round=round_index + 1,
                tool=str(name or ""),
                ok=tool_ok,
                queued=bool(name == "update_view" and isinstance(out, dict) and out.get("ok")),
            )
            results.append({
                "type": "tool_result",
                "tool_use_id": b.get("id"),
                "content": _bounded_json(out),
            })
        convo.append({"role": "user", "content": results})
    if symbol_view_failed and _drop_orphan_panel_actions(actions, view_intent):
        trace("orphan_panel_action_dropped")
    if final_text is None and words_answer and not actions:
        final_text = words_answer
    if final_text is None and (not actions or (read_ok and not _actions_load_symbol(actions))):
        # The rounds ran out on tool calls or corrections. One last request with tools
        # switched off turns what was read into an answer in words; tool_choice does not
        # touch the cached tools + system prefix. A queued view change that loads no
        # symbol (a panel, a knob, a market) must not stand in for the answer either:
        # when a read tool returned data, "Showing Pattern Stats." is not a reply to
        # "what's best today?" (2026-12-05). A symbol load keeps its evidence-card
        # announcement, which the finish step writes from the engine's own record.
        closing = {
            "type": "text",
            "text": "[TradeWave] No more tool calls are available in this turn. Answer the "
                    "user's question now, in words, from the results above. Do not say "
                    "anything was loaded or changed on the chart." + _CORRECTION_SUFFIX,
        }
        last = convo[-1] if convo else None
        if isinstance(last, dict) and last.get("role") == "user":
            content = last.get("content")
            convo[-1] = {
                "role": "user",
                "content": (list(content) if isinstance(content, list)
                            else [{"type": "text", "text": str(content)}]) + [closing],
            }
            try:
                resp = send_claude_messages(convo, model=model, system=system,
                                            cache_system=True, cache_ttl=cache_ttl,
                                            tools=TOOLS, tool_choice={"type": "none"},
                                            return_raw=True, effort=CLAUDE_EFFORT)
            except AnthropicConfigurationError:
                raise
            except Exception:                # noqa: BLE001 - the fail-closed text follows
                log.warning("tara closing answer unavailable turn=%s", turn_id or "-")
                resp = {}
            closing_text, _removed = repair_view_contract(
                _text_of(resp.get("content", []) or []), actions, current_view)
            if (
                resp.get("stop_reason") not in ("refusal", "tool_use")
                and _word_count(closing_text) >= 6
                and not response_violates_investor_contract(closing_text, investor_intent)
            ):
                trace("closing_answer_in_words")
                final_text = closing_text
    return _finish_tool_reply(
        _enforce_rendered_rows(
            _expand_rendered_lists(final_text, rendered_lists), rendered_lists),
        actions, cards, card_list,
        view_intent=view_intent,
        latest_user_text=latest_user_text,
        non_actionable_symbols=non_actionable_symbols,
        current_view=current_view,
        investor_intent=investor_intent,
        full_history_request=full_history_request,
        named_symbol_override=named_symbol_override,
        named_symbol_lookback=named_symbol_lookback,
        viewer_entry_year=viewer_entry_year,
        turn_notes=turn_notes,
        trace=trace,
        protocol_failures=protocol_failures,
    )


def run_chat_with_openai_tools(messages, system, user_id, model,
                               opp_table=None, opp_table_market=None,
                               user_token=None, user_years_cap=None,
                               opp_table_years=None,
                               full_history_request=None,
                               named_symbol_override=None,
                               named_symbol_lookback=None,
                               viewer_entry_year=None, current_view=None,
                               turn_id=None, protocol_trace=None):
    """Run Tara's existing gateway tool loop through the OpenAI Responses API.

    Tool execution, result trimming, ViewSpec validation, table-screen interception, and
    deterministic narration guards are shared with the Anthropic path above.  Responses are
    stateless (``store:false`` in the adapter), so each round carries the prior output items and
    matching ``function_call_output`` items forward explicitly.
    """

    actions = []
    cards = {}
    card_list = []
    table_market = str(opp_table_market) if opp_table_market not in (None, "") else None
    final_text = None
    investor_intent = classify_investor_intent(messages)
    view_intent = _latest_user_view_intent(messages)
    latest_user_text = next(
        (
            message.get("content", "")
            for message in reversed(messages or [])
            if message.get("role") == "user" and isinstance(message.get("content"), str)
        ),
        "",
    )
    non_actionable_symbols = set()
    turn_notes = []
    rendered_lists = []
    symbol_view_failed = False  # an update_view that named a symbol was refused

    def trace(event, **fields):
        if isinstance(protocol_trace, list) and len(protocol_trace) < 24:
            protocol_trace.append({"event": event, **fields})

    prelude = _intent_prelude(
        investor_intent, view_intent, latest_user_text, current_view, user_id,
        opp_table, table_market, user_token, opp_table_years, actions, trace)
    if prelude is not None:
        if prelude[0] == "final":
            return prelude[1], actions
        return engine_reply_with_lead(
            "openai", messages, system, model, prelude[1], actions, user_id=user_id,
            protocol_trace=protocol_trace), actions

    if investor_intent == "named_security":
        system = _with_system_note(system, _NAMED_SECURITY_OVERRIDE)

    input_items = build_responses_input(messages, system=system)
    cache_key = prompt_cache_key(user_id)

    for round_index in range(_MAX_TOOL_ROUNDS):
        response = send_openai_response(
            input_items,
            model=model,
            tools=TOOLS,
            cache_key=cache_key,
        )
        calls = function_calls(response)
        if not calls:
            final_text = response_text(response)
            break

        output_items = response.get("output", [])
        if not isinstance(output_items, list):
            raise OpenAIAPIError("OpenAI response output was not a list")
        input_items.extend(output_items)
        results = []
        for call in calls:
            call_id = call.get("call_id") or call.get("id")
            if not call_id:
                raise OpenAIAPIError("OpenAI function call omitted call_id")
            try:
                inp = decode_function_arguments(call)
                out = _execute_tara_tool(
                    call.get("name"),
                    inp,
                    user_id,
                    actions,
                    cards,
                    card_list,
                    table_market=table_market,
                    opp_table=opp_table,
                    user_token=user_token,
                    user_years_cap=user_years_cap,
                    opp_table_years=opp_table_years,
                    full_history_request=full_history_request,
                    named_symbol_override=named_symbol_override,
                    named_symbol_lookback=named_symbol_lookback,
                    current_view=current_view,
                    view_intent=view_intent,
                    latest_user_text=latest_user_text,
                    non_actionable_symbols=non_actionable_symbols,
                    turn_notes=turn_notes,
                    rendered_lists=rendered_lists,
                )
            except OpenAIAPIError:
                # Feed a bounded, narration-safe error back to the model rather than executing
                # malformed arguments. Provider/API failures still propagate for Haiku fallback.
                out = {"ok": False, "error": "invalid tool arguments"}
                inp = {}
            if (call.get("name") == "update_view" and isinstance(out, dict)
                    and out.get("error") and isinstance(inp, dict) and inp.get("symbol")):
                symbol_view_failed = True
            trace(
                "tool_result",
                round=round_index + 1,
                tool=str(call.get("name") or ""),
                ok=not (isinstance(out, dict) and bool(out.get("error"))),
                queued=bool(
                    call.get("name") == "update_view"
                    and isinstance(out, dict)
                    and out.get("ok")
                ),
            )
            results.append(
                {
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": _bounded_json(out),
                }
            )
        input_items.extend(results)

    if symbol_view_failed and _drop_orphan_panel_actions(actions, view_intent):
        trace("orphan_panel_action_dropped")
    if not final_text:
        response = send_openai_response(
            input_items,
            model=model,
            cache_key=cache_key,
        )
        final_text = response_text(response)
    if not final_text:
        raise OpenAIAPIError("OpenAI returned no assistant text")

    return _finish_tool_reply(
        _enforce_rendered_rows(
            _expand_rendered_lists(final_text, rendered_lists), rendered_lists),
        actions, cards, card_list,
        view_intent=view_intent,
        latest_user_text=latest_user_text,
        non_actionable_symbols=non_actionable_symbols,
        current_view=current_view,
        investor_intent=investor_intent,
        full_history_request=full_history_request,
        named_symbol_override=named_symbol_override,
        named_symbol_lookback=named_symbol_lookback,
        viewer_entry_year=viewer_entry_year,
        turn_notes=turn_notes,
        trace=trace,
        protocol_failures=0,
    )


# --------------------------------------------------------------------------
# Opposite-direction ("switch this pattern to short") answers.
#
# Trade direction is DETERMINED by the appserver from the win/loss split and there is no
# long/short control in the wave viewer (ecosystem invariant 0C). The honest answer is a
# structured what-if: what TradeWave determined and why, the other side's real figures,
# what they mean for a person, and an explicit note that the chart has not moved.
#
# Deterministic on purpose: the reply has a mandatory SHAPE, and a direction request reads
# as a "view command" to the RESPONSE STYLE length rule, which compresses any prompt-level
# instruction down to two sentences. Same conclusion the tooltip, MCP-product and
# trend-arrow answers already reached. Release defect TW-R14-01 (2026-09-14).
# --------------------------------------------------------------------------

def _dirflip_int(value):
    try:
        return int(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def _dirflip_pct(value):
    """Render a gateway percentage stat, which may arrive as a number or a '12.3%' string."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("%"):
        return text
    try:
        return "%.2f%%" % float(text)
    except (TypeError, ValueError):
        return None


def _dirflip_num(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return "%.2f" % float(text)
    except (TypeError, ValueError):
        return None


_DIRFLIP_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_DIRFLIP_DATE_RE = re.compile(
    r"\b(\d{4})-(\d{2})-(\d{2})\b"
    r"|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b"
    r"|\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b",
    re.I,
)


def _dirflip_message_month_days(text):
    """Month/day pairs named in the user's message, as (month, day) tuples."""
    found = set()
    for m in _DIRFLIP_DATE_RE.finditer(str(text or "")):
        if m.group(1):
            found.add((int(m.group(2)), int(m.group(3))))
        elif m.group(4):
            found.add((_DIRFLIP_MONTHS[m.group(4)[:3].lower()], int(m.group(5))))
        else:
            found.add((_DIRFLIP_MONTHS[m.group(7)[:3].lower()], int(m.group(6))))
    return found


def _dirflip_message_targets_loaded_window(text, start_date, days_out):
    """False when the turn names a window that is NOT the loaded one.

    An explicit-date direction question about some OTHER window must not be answered
    with the loaded pattern's record - that is defect TW-R14-04's failure shape in
    reverse. With no date named, the loaded pattern is the subject by definition.
    """
    named = _dirflip_message_month_days(text)
    if not named:
        return True
    try:
        start = datetime.datetime.strptime(str(start_date), "%Y-%m-%d").date()
        end = start + datetime.timedelta(days=max(1, int(days_out)) - 1)
    except (TypeError, ValueError):
        return False
    loaded = {(start.month, start.day), (end.month, end.day)}
    return bool(named & loaded)


def build_direction_flip_reply(wave_viewer, user_id, market=None, message=None):
    """Answer "switch this pattern to the other direction" without moving the chart.

    Returns None when anything needed is missing, so the turn falls through to the
    normal provider path rather than producing a half-answer.
    """
    wv = wave_viewer if isinstance(wave_viewer, dict) else {}
    stats = wv.get("stats") if isinstance(wv.get("stats"), dict) else {}

    symbol = str(wv.get("symbol") or "").strip().upper()
    determined = str(wv.get("direction") or stats.get("Trade Dir") or "").strip().lower()
    if not symbol or determined not in ("long", "short"):
        log.info("direction-flip: no loaded symbol/direction (symbol=%r dir=%r)", symbol, determined)
        return None
    opposite = "short" if determined == "long" else "long"

    winners = _dirflip_int(stats.get("Num Winners"))
    losers = _dirflip_int(stats.get("Num Losers"))
    if winners is None or losers is None or (winners + losers) <= 0:
        log.info("direction-flip: missing win/loss counts (keys=%r)", sorted(stats.keys())[:12])
        return None
    total = winners + losers

    # The opposite side's figures must come from TradeWave, never from negating the loaded
    # card here - the appserver owns that transform (appserver.py longOrShort branch).
    try:
        days_out = int(str(wv.get("days_out")))
    except (TypeError, ValueError):
        log.info("direction-flip: bad days_out=%r", wv.get("days_out"))
        return None
    if not _dirflip_message_targets_loaded_window(
        message, wv.get("start_date"), days_out
    ):
        # The turn names a different window; answering from the loaded record would be
        # a confident answer to a question nobody asked.
        log.info("direction-flip: message names a window other than the loaded one")
        return None
    tool_input = {
        "symbol": symbol,
        "entry_date": wv.get("start_date"),
        "days_out": days_out,
        "direction": opposite,
    }
    mk = wv.get("market") if wv.get("market") not in (None, "") else market
    if mk not in (None, ""):
        tool_input["market"] = str(mk)
    years = _dirflip_int(wv.get("years"))
    if years:
        tool_input["years"] = years
    # The ViewSpec vocabulary ("cons") is NOT the API's. /v1 chart endpoints accept
    # consecutive|pe|pe0..pe3 (routes.py _PE_CYCLES_CHART); sending "cons" returns 400.
    pe_cycle = str(wv.get("pe_cycle") or "").strip().lower()
    pe_api = {
        "": "consecutive", "cons": "consecutive", "consecutive": "consecutive",
        "pe": "pe", "pe0": "pe0", "pe1": "pe1", "pe2": "pe2", "pe3": "pe3",
    }.get(pe_cycle)
    if pe_api:
        tool_input["pe_cycle"] = pe_api

    result = run_tool("analyze_symbol", tool_input, user_id)
    if not isinstance(result, dict) or result.get("error"):
        log.info("direction-flip: gateway said %.200r for input %.300r", result, tool_input)
        return None
    card = result.get("card") if isinstance(result.get("card"), dict) else result
    card_stats = card.get("stats") if isinstance(card, dict) and isinstance(card.get("stats"), dict) else {}
    if not card_stats:
        log.info("direction-flip: no card stats (result keys=%r)", sorted(result.keys())[:12])
        return None

    opp_win_rate = card_stats.get("historical_win_rate")
    opp_avg = _dirflip_pct(card_stats.get("avg_return_pct"))
    opp_sharpe = _dirflip_num(card_stats.get("sharpe_ratio"))
    if opp_avg is None and opp_sharpe is None and opp_win_rate is None:
        log.info("direction-flip: empty figures %.200r", card_stats)
        return None

    # historical_win_rate arrives as a 0..1 fraction; render it as "W of N years".
    opp_wins = None
    try:
        rate = float(opp_win_rate)
        if 0.0 <= rate <= 1.0:
            opp_wins = int(round(rate * total))
    except (TypeError, ValueError):
        opp_wins = None

    up_years, down_years = (winners, losers) if determined == "long" else (losers, winners)

    # Num Winners / Num Losers are DIRECTION-ADJUSTED by the appserver, and a DERIVED
    # direction always yields winners >= losers (it picks whichever side the record
    # favors, ties going long). So winners < losers proves the direction was FORCED -
    # e.g. a URL that pins it - and claiming "the record favors it" would be false.
    forced = winners < losers
    if forced:
        lead = (
            "<b>This view is pinned to %s, which is not the side %s's record favors.</b> "
            "Over these %d years the %s side won %d and lost %d. Left to itself TradeWave "
            "labels a pattern by whichever side its record favors, so it would have called "
            "this one %s."
            % (determined.upper(), symbol, total, determined, winners, losers, opposite)
        )
    else:
        lead = (
            "<b>TradeWave determined this pattern is %s.</b> %s finished up in %d of the last "
            "%d years, and TradeWave labels a pattern by the side its own record favors. That "
            "is why there is no long/short switch on the chart."
            % (determined.upper(), symbol, up_years, total)
        )

    bits = []
    if opp_wins is not None:
        bits.append("%d of %d years profitable" % (opp_wins, total))
    if opp_avg:
        bits.append("average %s" % opp_avg)
    if opp_sharpe:
        bits.append("Sharpe %s" % opp_sharpe)
    figures = "<b>Going %s instead:</b> %s." % (opposite, ", ".join(bits)) if bits else ""

    # A lopsided record makes the other side predictably poor. A close one does not, and
    # saying otherwise would overstate the evidence.
    share = float(up_years) / total
    if share >= 0.7 or share <= 0.3:
        meaning = (
            "<b>What that means:</b> these are the mirror image of the %s record. Going %s "
            "here means betting against a move that happened in %d of %d years, so the "
            "losses are what you would expect rather than a surprise."
            % (determined, opposite, up_years if determined == "long" else down_years, total)
        )
    else:
        meaning = (
            "<b>What that means:</b> these are the mirror image of the %s record. This "
            "pattern's split is close (%d up years against %d down years), so the %s side "
            "is not as one-sided as it usually is - worth reading the numbers rather than "
            "assuming either direction." % (determined, up_years, down_years, opposite)
        )

    screen = (
        "<b>On your screen:</b> the chart stays on the %s direction it is loaded with, so "
        "treat the %s figures as a what-if rather than a loaded pattern."
        % (determined, opposite)
        if forced else
        "<b>On your screen:</b> the chart stays on the determined %s direction, so treat "
        "the %s figures as a what-if rather than a loaded pattern." % (determined, opposite)
    )
    offer = (
        "Want me to try a different lookback? Changing the number of years changes the "
        "up/down split, and that is the one thing that can change the determined direction."
    )

    parts = [lead]
    if figures:
        parts.append(figures)
    parts.extend((meaning, screen, offer))
    return "<br><br>".join(parts)


# --------------------------------------------------------------------------
# Reply markup: one HTML subset for every provider.
#
# Tara's replies are rendered as HTML (<b>, <i>, <br>, <a>). Luna writes that subset;
# Claude models tend to write Markdown, which reached users as literal ** and "- ".
# --------------------------------------------------------------------------
_BLOCK_HTML_RE = re.compile(r"<\s*(?:div|ul|ol|li|table|p)\b", re.IGNORECASE)


def normalize_reply_markup(text):
    """Convert Markdown in a model reply to the HTML subset the chat renders."""

    if not isinstance(text, str) or not text:
        return text
    text = re.sub(r"(?:<br\s*/?>\s*){2,}(?=\u2022 )", "<br>", text)
    if not re.search(r"\*\*|__|`|^\s{0,3}(?:[-*\u2022]\s|#{1,6}\s|\d{1,2}[.)]\s)|\n|\[[^\]]+\]\("
                     r"|<br\s*/?>\s*[-*]\s", text, re.M):
        return text
    out = text.replace("\r\n", "\n")
    out = re.sub(r"```[a-zA-Z]*\n?", "", out)
    out = re.sub(r"`([^`\n]+)`", r"\1", out)
    out = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", out)
    out = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<b>\1</b>", out, flags=re.S)
    out = re.sub(r"(?<![A-Za-z0-9_])__(?=\S)(.+?)(?<=\S)__(?![A-Za-z0-9_])", r"<b>\1</b>", out, flags=re.S)
    out = out.replace("**", "")
    out = re.sub(r"(?<![*\w])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![*\w])", r"<i>\1</i>", out)
    lines = []
    for line in out.split("\n"):
        heading = re.match(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$", line)
        if heading:
            line = "<b>%s</b>" % re.sub(r"</?b>", "", heading.group(1))
        else:
            line = re.sub(r"^\s{0,6}[-*]\s+(?=\S)", "\u2022 ", line)
        lines.append(line)
    out = "\n".join(lines)
    # a bullet that follows a <br> on the same physical line
    out = re.sub(r"(<br\s*/?>\s*)[-*]\s+(?=\S)", "\\1\u2022 ", out)
    out = re.sub(r"(?:<br\s*/?>\s*){2,}(?=\u2022 )", "<br>", out)
    if not _BLOCK_HTML_RE.search(out):
        out = re.sub(r"\s*\n\s*\n\s*(?=\u2022 )", "<br>", out.strip())
        out = re.sub(r"\s*\n\s*\n\s*", "<br><br>", out)
        out = re.sub(r"\s*\n\s*", "<br>", out)
        out = re.sub(r"(?:<br\s*/?>\s*){3,}", "<br><br>", out)
    return re.sub(r"(?:<br\s*/?>\s*){2,}(?=\u2022 )", "<br>", out)


def verdict_floor_reply(current_view=None):
    """Boundary plus the loaded pattern's own record, for a question that asked for a verdict."""

    confirmed = _confirmed_view_setup(current_view)
    card = _current_view_evidence_card(current_view, confirmed) if confirmed else None
    evidence = ""
    if card:
        evidence = ("<br><br>What the history shows: " + _announce_line(confirmed["symbol"], card)
                    + " Check the losing years and the deepest dip before deciding.")
    else:
        evidence = ("<br><br>Ask me to analyze a symbol or pattern and I will show its record, "
                    "its losing years and its deepest dip.")
    return (
        "I can't give a yes or no, a buy or a pass: TradeWave cannot determine whether a trade "
        "is suitable for you, and a one-word verdict would be a recommendation." + evidence
        + "<br><br><i>" + DISCLAIMER_TEXT + "</i>"
    )
