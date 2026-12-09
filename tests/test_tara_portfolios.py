"""Tara and the user's portfolios (owner-approved 2026-12-05, option A).

READ the saved lists in code, ADD only through a signed confirm card the user taps, never
delete/move/rename/create. The save itself is the app's own /dr_report_publish route.
"""

import datetime
import json
import sys
import time
from pathlib import Path
from urllib.parse import unquote

import jwt
import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "appserver/appserver"))

import chatbot  # noqa: E402
import config  # noqa: E402
import portfolio_access as pa  # noqa: E402
import tara_portfolios as tp  # noqa: E402

TODAY = datetime.date(2026, 12, 5)          # a Saturday; "this week" is Nov 30 to Dec 6
EM_DASH = chr(0x2014)
SECRET = "tara-test-secret-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
USER = "b4271df9-e74f-4208-8964-07d64013feff"
OTHER = "2f0f119b-8b16-47f7-a260-7ec1f2e9b2c4"


class FakeRedis:
    def __init__(self, data=None):
        self.data = dict(data or {})

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, **_kwargs):
        self.data[key] = value
        return True


def _record(dr_id, symbol, date, days, years="10", pid=0, market="1", direction="long", **extra):
    return {"publishDate": "2026-11-20T10:00:00", "resourceID": market, "portfolioID": pid,
            "symbol": symbol, "date": date, "days_hold": str(days), "years": years,
            "slug": "slug-%d" % dr_id, "direction": direction, "sharpe_ratio": "1.10",
            "num_shares": 10, "note": "", "sm_post": "np", "status": "0", "dr_id": dr_id, **extra}


PORTFOLIOS = [{"id": 0, "name": "main"}, {"id": 1, "name": "Swing"}, {"id": 2, "name": "&auto"}]
RECORDS = [
    _record(1, "AAPL", "2026-12-01", 30, pid=1),
    _record(2, "MSFT", "2026-12-04", 20, pid=1, direction="short"),
    _record(3, "NVDA", "2026-12-12", 45, "pe2-10", pid=0),
    _record(4, "KO", "2025-12-08", 30, pid=0, market="0"),
    _record(5, "TSLA", "2026-12-06", 10, pid=0, record_type="holding"),
]


def _store(records=RECORDS, portfolios=PORTFOLIOS, user=USER):
    data = {"user_reports_%s" % user: json.dumps(records)}
    if portfolios is not None:
        data["user_portfolios_%s" % user] = json.dumps(portfolios)
    return FakeRedis(data)


def _label(market):
    return {"0": "Dow 30 Stocks", "1": "NASDAQ 100 Stocks"}.get(str(market), "Market %s" % market)


VIEW = {"market": "1", "symbol": "AMZN", "entry_date": "2026-12-08", "start_date": "2026-12-08",
        "days_out": 30, "years": 10, "pe_cycle": "cons", "view_ready": True}
SPEC = {"symbol": "AMZN", "market": "1", "entry_date": "2026-12-08", "days_out": 30,
        "years": 10, "pe_cycle": "cons"}


def _engine(spec, _token=None, direction="long", sharpe="1.43", **changed):
    echo = {"market": spec["market"], "symbol": spec["symbol"], "entry_date": spec["entry_date"],
            "days_out": spec["days_out"], "years": spec["years"], "pe_cycle": spec["pe_cycle"],
            **changed}
    return 200, {"ChartData4": [[2025, 1.0, 2.0, -1.0]], "request": echo,
                 "stats": {"Trade Dir": direction, "Sharpe Ratio": sharpe}}


def _turn(message, store=None, *, claims=None, view=VIEW, listed=None, current="main",
          phone=False, markets=None, locked=lambda spec: False, chart=_engine, user=USER):
    return tp.portfolio_turn(
        message, userid=user, claims=claims or {"user": user, "user_level": "6"},
        token="session-token", secret=SECRET, turn_id="a" * 32,
        redis_db=store or _store(), wave_viewer=view, listed_rows=listed or [],
        current_portfolio=current, today=TODAY, phone=phone, plan_markets=markets,
        date_locked=locked, market_label=_label, chart=chart)


# ---------------------------------------------------------------------------
# portfolio_access: the stored records, read only
# ---------------------------------------------------------------------------

def test_years_text_is_the_string_the_plus_icon_sends():
    assert pa.years_text("cons", 10) == "10" and pa.years_text("pe2", 10) == "pe2-10"
    assert pa.years_text("consecutive", 7) == "7"
    assert pa.years_text("pe9", 10) is None and pa.years_text("cons", None) is None
    assert pa.split_years("10") == ("cons", 10) and pa.split_years("pe2-10") == ("pe2", 10)
    assert pa.split_years("pe3") == ("pe3", None) and pa.split_years("junk") == ("", None)


def test_saved_patterns_keep_identity_and_skip_holdings():
    patterns = pa.saved_patterns(RECORDS)
    assert [p["symbol"] for p in patterns] == ["AAPL", "MSFT", "NVDA", "KO"]     # no holding
    nvda = patterns[2]
    assert (nvda["pe_cycle"], nvda["years"], nvda["years_text"]) == ("pe2", 10, "pe2-10")
    # Inclusive calendar days: end = start + (days - 1).
    assert patterns[0]["end_date"] == "2026-12-30" and patterns[0]["days_out"] == 30
    assert pa.find_saved(patterns, "AAPL", "2026-12-01", 30, "10")[0]["portfolio_id"] == 1
    assert pa.find_saved(patterns, "AAPL", "2026-12-01", 30, "10", portfolio_id=0) == []
    assert pa.find_saved(patterns, "AAPL", "2026-12-01", 31, "10") == []
    assert pa.find_saved(patterns, "NVDA", "2026-12-12", 45, "10") == []          # years differ


def test_a_user_without_stored_lists_has_the_default_main_and_nothing_is_written():
    store = FakeRedis()
    assert pa.load_portfolios(store, USER) == [{"id": 0, "name": "main"}]
    assert pa.load_records(store, USER) == [] and store.data == {}
    assert pa.load_portfolios(store, "../etc") == [] and pa.safe_userid("a b") is None


def test_plan_limits_come_from_the_tables_the_app_enforces():
    limits = pa.plan_limits(config, "1")
    assert limits == {"patterns": config.num_opp_reports_allowed_by_level["1"],
                      "per_day": config.num_daily_opp_reports_allowed_by_level["1"],
                      "portfolios": config.num_portfolios_allowed_by_level["1"]}
    assert pa.plan_limits(config, "6,")["patterns"] == config.num_opp_reports_allowed_by_level["6"]
    assert pa.plan_limits(config, "nope")["patterns"] == 0
    assert pa.plan_limits(config, "1", is_admin=True)["patterns"] is None


# ---------------------------------------------------------------------------
# Which messages are portfolio requests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("message, kind", [
    ("which of my saved patterns start this week?", "when"),
    ("what's in my Swing list?", "contents"),
    ("is AAPL Dec 1 in any of my lists?", "contains"),
    ("what lists do I have?", "overview"),
    ("show my portfolios", "overview"),
    ("how many patterns have I saved?", "overview"),
    ("do I have AAPL saved?", "contains"),
    ("is this saved?", "contains"),
    ("what’s in my portfolio?", "contents"),
    ("add this to my Swing list", "add"),
    ("save this", "add"),
    ("Can you save this to my Swing list please", "add"),
    ("add the second one to my Swing list", "add"),
    ("save #2", "add"),
    ("add AAPL to Swing", "add"),
    ("remove AAPL from my Swing list", "manage"),
    ("create a new list called Momentum", "manage"),
    ("move this to Swing", "manage"),
    # "this week" / "this month" is a time, never "this pattern" (review P1).
    ("Are any of my saved patterns starting this week?", "when"),
    ("Is anything in my list starting this week?", "when"),
    ("Do I have any saved patterns that end this month?", "when"),
    ("show me the stocks on my list that start this week", "when"),
    ("is that saved?", "contains"),
    ("have I saved NVDA?", "contains"),
    ("what have I saved?", "contents"),
    ("show me my Swing list", "contents"),
    ("make a list of my saved patterns", "contents"),
])
def test_plain_portfolio_requests_are_recognized(message, kind):
    intent = tp.classify(message, PORTFOLIOS, {"AAPL", "MSFT"})
    assert intent and intent["kind"] == kind, message


@pytest.mark.parametrize("message", [
    "what should I add to my portfolio?",            # advice
    "should I add this to my Swing list?",
    "which of my saved patterns is the best one?",
    "how do I save a pattern?",                      # a how-to stays with the knowledge base
    "add MFE", "add the trend chart", "put it on the chart", "add this to the comparison",
    "add this to my calendar", "add AAPL to my watchlist", "import my portfolio holdings",
    "add this",                                      # names no destination
    "keep this in mind", "delete this", "save",
    "my portfolio is mostly tech, find me energy patterns",
    "which stocks in my portfolio move the most in December",
    "is AAPL seasonal in December?", "show me AAPL", "list the best setups",
    "what is the best pattern today", "show the list of markets",
    # Ordinary chat that only shares a word with the feature (review P2).
    "Can you answer my list of questions?",
    "I have saved up $5k, what looks good in December?",
    "I saved money last year, what is seasonal now?",
    "what's best today?", "save me time",
    "what is on my list of things to learn", "have I saved enough for retirement",
    "I have saved AAPL, what else is good", "is this week good for my Swing list",
    "Do I have time to enter this week?", "HAVE I SAVED ENOUGH",
])
def test_everything_else_is_left_to_the_normal_chat_path(message):
    assert tp.classify(message, PORTFOLIOS, {"AAPL", "MSFT"}) is None, message
    assert _turn(message) is None, message


def test_the_list_and_the_exact_row_an_add_names():
    add = tp.classify("add the second one to my Swing list", PORTFOLIOS)
    assert (add["source"], add["rank"], add["portfolio"]["id"]) == ("listed", 2, 1)
    assert tp.classify("save the last one", PORTFOLIOS)["rank"] == -1
    loaded = tp.classify("save this", PORTFOLIOS)
    assert loaded["source"] == "loaded" and loaded["portfolio"] is None
    unknown = tp.classify("add this to my Momentum list", PORTFOLIOS)
    assert unknown["unknown_list"] == "Momentum" and unknown["portfolio"] is None


# ---------------------------------------------------------------------------
# Reads: exact answers from the stored records
# ---------------------------------------------------------------------------

def test_what_is_in_a_named_list():
    out = _turn("what's in my Swing list?")
    assert out["confirm"] is None and out["event"] == {"event": "portfolio", "kind": "contents"}
    assert out["reply"] == (
        "<b>Swing</b>: 2 saved patterns."
        "<br>1. <b>AAPL</b> long - Dec 1 to Dec 30 (30 days); 10 years; active now"
        "<br>2. <b>MSFT</b> short - Dec 4 to Dec 23 (20 days); 10 years; active now")
    row = out["rows"]["1. <b>AAPL</b> long - Dec 1 to Dec 30 (30 days); 10 years; active now"]
    assert {key: row[key] for key in ("symbol", "market", "entry_date", "days_out", "years",
                                      "pe_cycle")} == {
        "symbol": "AAPL", "market": "1", "entry_date": "2026-12-01", "days_out": 30,
        "years": 10, "pe_cycle": "cons"}


def test_which_saved_patterns_start_this_week():
    out = _turn("which of my saved patterns start this week?")
    # Nov 30 to Dec 6: AAPL (Dec 1) and MSFT (Dec 4). NVDA starts Dec 12, KO is last year's
    # window, the TSLA holding is not a pattern.
    assert out["reply"].startswith(
        "2 saved patterns in your lists start this week (Nov 30 – Dec 6):")
    assert "<b>AAPL</b>" in out["reply"] and "<b>MSFT</b>" in out["reply"]
    assert "NVDA" not in out["reply"] and "KO" not in out["reply"] and "TSLA" not in out["reply"]
    assert "in Swing" in out["reply"]
    nothing = _turn("which of my saved patterns start tomorrow?")
    assert nothing["reply"] == "None of the saved patterns in your lists start tomorrow." and not nothing["rows"]
    one = _turn("which of my saved patterns start in the next 7 days?")
    assert one["reply"].startswith("1 saved pattern in your lists starts in the next 7 days")
    assert "<b>NVDA</b> long - Dec 12 to Jan 25 (45 days); PE+2 cycle, 10 years; in main" in one["reply"]


def test_is_a_symbol_and_date_in_any_list():
    yes = _turn("is AAPL Dec 1 in any of my lists?")
    assert yes["reply"].startswith("Yes. <b>AAPL</b> starting Dec 1 is saved in your lists:")
    assert "in Swing" in yes["reply"]
    other_date = _turn("is AAPL Dec 15 in any of my lists?")
    assert other_date["reply"].startswith("No <b>AAPL</b> pattern starting Dec 15 is saved.")
    assert "Dec 1 to Dec 30" in other_date["reply"]
    assert _turn("is GOOG in any of my lists?")["reply"] == "No. <b>GOOG</b> is not in your lists."
    scoped = _turn("is AAPL in my main list?")
    assert scoped["reply"] == "No. <b>AAPL</b> is not in <b>main</b>."


def test_is_the_loaded_pattern_saved_uses_the_exact_identity():
    saved_view = {**VIEW, "symbol": "AAPL", "entry_date": "2026-12-01", "start_date": "2026-12-01"}
    assert _turn("is this saved?", view=saved_view)["reply"] == (
        "Yes. This exact pattern (AAPL, Dec 1 to Dec 30 (30 days, 10 years)) is saved in <b>Swing</b>.")
    other_days = _turn("is this saved?", view={**saved_view, "days_out": 31})
    assert other_days["reply"].startswith("No. This exact pattern (AAPL, Dec 1 to Dec 31 (31 days, 10 years))")
    assert "Other saved AAPL windows" in other_days["reply"]
    assert _turn("is this saved?")["reply"].endswith("Say <b>save this</b> to add it.")


def test_overview_names_the_lists_counts_and_the_plan_cap():
    out = _turn("what lists do I have?", claims={"user": USER, "user_level": "4"})
    assert out["reply"] == (
        "You have 3 lists: <b>main</b> (2), <b>Swing</b> (2), <b>&amp;auto</b> (0)."
        "<br>4 saved patterns in total. Your plan keeps up to %d. 1 other saved item also "
        "counts toward that limit." % config.num_opp_reports_allowed_by_level["4"])


def test_an_unknown_list_name_is_said_and_nothing_is_created():
    store = _store()
    before = dict(store.data)
    out = _turn("what's in my Momentum list?", store)
    assert out["reply"].startswith("You have no list named <b>Momentum</b>. Your lists: <b>main</b>")
    assert "I do not create lists" in out["reply"] and store.data == before


def test_another_users_records_are_never_read():
    store = _store()
    store.data["user_reports_%s" % OTHER] = json.dumps([_record(9, "SECRET", "2026-12-05", 10)])
    assert "SECRET" not in _turn("what's in my portfolio?", store)["reply"]
    mine = _turn("what's in my portfolio?", store, user=OTHER,
                 claims={"user": OTHER, "user_level": "6"})
    assert "SECRET" in mine["reply"] and "AAPL" not in mine["reply"]


def test_free_text_is_escaped_and_long_lists_are_capped():
    portfolios = [{"id": 0, "name": "<img src=x onerror=1>"}]
    records = [_record(i, "S%d" % i, "2026-12-%02d" % (i + 6), 10) for i in range(1, 15)]
    out = _turn("what's in my portfolio?", _store(records, portfolios))
    assert "<img" not in out["reply"] and "&lt;img" in out["reply"]
    assert out["reply"].count("<br>") == 1 + tp.ROWS_DESKTOP and "Showing 10 of 14." in out["reply"]
    phone = _turn("what's in my portfolio?", _store(records, portfolios), phone=True)
    assert len(phone["rows"]) == tp.ROWS_PHONE and "Showing 5 of 14." in phone["reply"]


def test_manage_requests_get_the_portfolio_manager_pointer_and_change_nothing():
    store = _store()
    before = dict(store.data)
    for message in ("remove AAPL from my Swing list", "delete my Swing list",
                    "rename my Swing list to Fast", "create a new list called Momentum",
                    "move this to Swing"):
        out = _turn(message, store)
        assert out["confirm"] is None and "Portfolio Manager" in out["reply"], message
        assert "I do not" in out["reply"]
    assert store.data == before


def test_no_reply_uses_an_em_dash_or_advice_words():
    for message in ("what's in my Swing list?", "which of my saved patterns start this week?",
                    "is AAPL Dec 1 in any of my lists?", "what lists do I have?", "save this",
                    "remove AAPL from my Swing list", "is this saved?"):
        reply = _turn(message)["reply"]
        assert EM_DASH not in reply
        assert not any(word in reply.lower() for word in ("you should", " buy", "recommend"))


# ---------------------------------------------------------------------------
# Add: the exact pattern, the list, and every refusal before a card is made
# ---------------------------------------------------------------------------

def _claims_of(card):
    return jwt.decode(card["token"], tp._confirm_key(SECRET), algorithms=["HS256"],
                      audience=tp.CONFIRM_AUDIENCE, issuer=tp.CONFIRM_ISSUER)


def test_save_this_offers_a_card_for_the_loaded_pattern_and_saves_nothing():
    store = _store()
    before = dict(store.data)
    out = _turn("save this", store)
    card = out["confirm"]
    assert out["reply"] == ("Here is the exact pattern. Press <b>Add</b> to save it to "
                            "<b>main</b>. Nothing is saved until you do.")
    assert card["title"] == "Add to main"
    assert card["lines"] == ["AMZN long · Dec 8, 2026 \u2013 Jan 6, 2027 (30 days)",
                             "10 years · NASDAQ 100 Stocks"]
    claims = _claims_of(card)
    assert claims["sub"] == USER and claims["turn"] == "a" * 32 and claims["pid"] == 0
    assert claims["spec"] == SPEC and (claims["dir"], claims["sr"]) == ("long", "1.43")
    assert claims["exp"] - claims["iat"] == tp.CONFIRM_TTL_SECONDS == 900
    assert card["expires_at"] == claims["exp"]
    assert store.data == before                       # a card is not a save
    assert out["event"] == {"event": "portfolio", "kind": "add", "confirm_offered": True}


def test_the_card_carries_the_engines_direction_and_sharpe_not_the_browsers():
    out = _turn("save this", view={**VIEW, "direction": "long", "stats": {"Sharpe Ratio": "9.99"}},
                chart=lambda spec, token: _engine(spec, direction="short", sharpe="-0.52"))
    claims = _claims_of(out["confirm"])
    assert (claims["dir"], claims["sr"]) == ("short", "-0.52")
    assert out["confirm"]["lines"][0].startswith("AMZN short · ")


def test_no_list_named_means_the_current_list_like_the_bell():
    assert _claims_of(_turn("save this", current="Swing")["confirm"])["pid"] == 1
    assert _claims_of(_turn("save this", current="&auto")["confirm"])["pid"] == 0     # falls back
    assert _claims_of(_turn("save this", current="gone")["confirm"])["pid"] == 0
    named = _turn("add this to my Swing list", current="main")
    assert _claims_of(named["confirm"])["pid"] == 1 and named["confirm"]["title"] == "Add to Swing"
    auto = _turn("add this to &auto")
    assert auto is None or auto["confirm"] is None


def test_a_pe_cycle_pattern_keeps_its_cycle_and_lookback():
    out = _turn("save this", view={**VIEW, "pe_cycle": "pe2"})
    assert _claims_of(out["confirm"])["spec"]["pe_cycle"] == "pe2"
    assert out["confirm"]["lines"][1] == "PE+2 cycle, 10 years · NASDAQ 100 Stocks"


ROWS = [
    {"symbol": "BRF-PA", "market": "13", "entry_date": "2026-12-06", "days_out": 44, "years": 10,
     "pe_cycle": "cons"},
    {"symbol": "FTS-PK", "market": "13", "entry_date": "2026-12-05", "days_out": 50, "years": 10,
     "pe_cycle": "cons"},
    None,
]


def test_the_second_one_is_the_second_row_tara_listed():
    out = _turn("add the second one to my Swing list", listed=ROWS)
    assert _claims_of(out["confirm"])["spec"] == ROWS[1]
    assert _claims_of(_turn("save #1", listed=ROWS)["confirm"])["spec"] == ROWS[0]
    by_symbol = _turn("add BRF-PA to Swing", listed=ROWS)
    assert _claims_of(by_symbol["confirm"])["spec"] == ROWS[0]
    assert _turn("save the third one", listed=ROWS)["confirm"] is None          # not an exact row
    assert _turn("save the fifth one", listed=ROWS)["reply"] == "That list has 3 rows."
    no_list = _turn("add the second one to my Swing list")
    assert no_list["confirm"] is None and "save this" in no_list["reply"]
    # A symbol that is neither loaded nor listed is not guessed.
    assert _turn("add GOOG to Swing")["confirm"] is None


def test_nothing_loaded_means_no_card():
    out = _turn("save this", view={"symbol": "AMZN", "view_ready": False})
    assert out["confirm"] is None and out["reply"] == tp.NOTHING_LOADED


def test_a_pattern_already_in_the_list_is_not_offered_again():
    view = {**VIEW, "symbol": "AAPL", "entry_date": "2026-12-01", "start_date": "2026-12-01"}
    called = []
    chart = lambda spec, token: called.append(spec) or _engine(spec)
    dup = _turn("add this to my Swing list", view=view, chart=chart)
    assert dup["confirm"] is None and dup["event"]["boundary"] == "already_saved"
    assert dup["reply"] == "AAPL, Dec 1 to Dec 30 (30 days, 10 years) is already in <b>Swing</b>. Nothing was added."
    # No list named: saved in ANY list counts (the bell's rule), so no second copy.
    assert _turn("save this", view=view, chart=chart)["confirm"] is None
    assert called == []                               # refused before the engine was asked
    # A different list named on purpose: a card, with the other copy stated on it.
    other = _turn("add this to my main list", view=view, chart=chart)
    assert other["confirm"]["lines"][-1] == "Also saved in Swing."


def test_the_plan_cap_is_stated_and_no_card_is_made():
    cap = config.num_opp_reports_allowed_by_level["1"]
    records = [_record(i, "S%d" % i, "2026-11-%02d" % i, 10) for i in range(1, cap + 1)]
    out = _turn("save this", _store(records, None), claims={"user": USER, "user_level": "1"})
    assert out["confirm"] is None and out["event"]["boundary"] == "limit"
    assert out["reply"] == ("Your plan keeps up to %d saved patterns and you have %d, so nothing "
                            "was added. Remove one in the Portfolio Manager, or see "
                            "tradewave.ai/pricing." % (cap, cap))
    admin = _turn("save this", _store(records, None),
                  claims={"user": USER, "user_level": "1", "is_admin": True})
    assert admin["confirm"] is not None
    unknown_level = _turn("save this", claims={"user": USER, "user_level": "99"})
    assert unknown_level["confirm"] is None
    assert "does not include saved patterns" in unknown_level["reply"]


def test_plan_market_and_date_lock_refuse_before_any_card():
    blocked = _turn("save this", markets={"0"})
    assert blocked["confirm"] is None and blocked["event"]["boundary"] == "market_not_in_plan"
    assert "<b>NASDAQ 100 Stocks</b> is not included in your plan" in blocked["reply"]
    locked = _turn("save this", locked=lambda spec: True)
    assert locked["confirm"] is None and locked["reply"] == tp.DATE_LOCKED


@pytest.mark.parametrize("chart, reply", [
    (lambda spec, token: (None, None), tp.ENGINE_DOWN),
    (lambda spec, token: (200, {"ChartData4": [], "stats": {}, "request": {}}), tp.ENGINE_NO_DATA),
    (lambda spec, token: (400, {"error": "invalid_resource_id"}), tp.ENGINE_NO_DATA),
    (lambda spec, token: _engine(spec, entry_date="2026-12-05"), tp.ENGINE_DIFFERENT),   # date lock
    (lambda spec, token: _engine(spec, years=7), tp.ENGINE_DIFFERENT),                   # years cap
    (lambda spec, token: _engine(spec, sharpe="<b>"), tp.ENGINE_NO_DATA),
])
def test_no_card_unless_the_engine_returns_exactly_the_pattern_asked(chart, reply):
    out = _turn("save this", chart=chart)
    assert out["confirm"] is None and out["reply"] == reply


# ---------------------------------------------------------------------------
# The confirm token
# ---------------------------------------------------------------------------

def test_a_confirm_is_bound_to_its_user_and_expires():
    token, expires = tp.mint_confirm(SECRET, USER, "b" * 32, SPEC, 1, "long", "1.43", now=1000)
    assert expires == 1900
    # Expired (minted in 1970).
    assert tp.read_confirm(SECRET, token, USER) == (None, "expired")
    token, _ = tp.mint_confirm(SECRET, USER, "b" * 32, SPEC, 1, "long", "1.43")
    claims, problem = tp.read_confirm(SECRET, token, USER)
    assert problem == "" and claims["spec"] == SPEC and claims["pid"] == 1
    assert tp.read_confirm(SECRET, token, OTHER) == (None, "invalid")           # another user
    assert tp.read_confirm("another-secret", token, USER) == (None, "invalid")
    assert tp.read_confirm(SECRET, token[:-3] + "abc", USER) == (None, "invalid")
    assert tp.read_confirm(SECRET, None, USER) == (None, "invalid")


def test_a_session_token_is_not_a_confirm_and_a_confirm_is_not_a_session_token():
    session = jwt.encode({"user": USER, "user_level": "6", "aud": "tw2-appserver",
                          "iss": "tw2-web", "exp": int(time.time()) + 300}, SECRET, algorithm="HS256")
    assert tp.read_confirm(SECRET, session, USER) == (None, "invalid")
    confirm, _ = tp.mint_confirm(SECRET, USER, "b" * 32, SPEC, 1, "long", "1.43")
    with pytest.raises(jwt.InvalidTokenError):
        jwt.decode(confirm, SECRET, algorithms=["HS256"], audience="tw2-appserver", issuer="tw2-web")


def test_a_forged_confirm_signed_with_the_session_secret_is_rejected():
    forged = jwt.encode({"aud": tp.CONFIRM_AUDIENCE, "iss": tp.CONFIRM_ISSUER, "sub": USER,
                         "turn": "b" * 32, "jti": "0" * 32, "iat": int(time.time()),
                         "exp": int(time.time()) + 300, "spec": SPEC, "pid": 0, "dir": "long",
                         "sr": "1.0"}, SECRET, algorithm="HS256")
    assert tp.read_confirm(SECRET, forged, USER) == (None, "invalid")


# ---------------------------------------------------------------------------
# The tap on Add
# ---------------------------------------------------------------------------

class Publisher:
    """Stands in for /dr_report_publish: records the call and writes the record."""

    def __init__(self, store, answer=None, status=200, write=True):
        self.store, self.answer, self.status, self.write, self.calls = store, answer, status, write, []

    def __call__(self, spec, direction, sharpe, portfolio_name, token):
        self.calls.append((dict(spec), direction, sharpe, portfolio_name, token))
        if self.answer is not None:
            return self.status, self.answer
        if self.write:
            key = "user_reports_%s" % USER
            records = json.loads(self.store.data.get(key) or "[]")
            pid = next(p["id"] for p in pa.load_portfolios(self.store, USER)
                       if p["name"] == portfolio_name)
            records.append(_record(99, spec["symbol"], spec["entry_date"], spec["days_out"],
                                   pa.years_text(spec["pe_cycle"], spec["years"]), pid=pid,
                                   market=spec["market"], direction=direction))
            self.store.data[key] = json.dumps(records)
        return 200, {"publish_dr_report": "success", "report_url": "https://x/r/slug/"}


def _claimer():
    seen = set()

    def claim_once(key, _expires):
        if key in seen:
            return False, (lambda: None)
        seen.add(key)
        return True, (lambda: seen.discard(key))
    return claim_once


def _confirm(token, store, publisher, *, user=USER, claims=None, claim_once=None,
             markets=None, locked=lambda spec: False):
    return tp.confirm_add(
        token, userid=user, claims=claims or {"user": user, "user_level": "6"},
        token="session-token", secret=SECRET, redis_db=store, today=TODAY,
        plan_markets=markets, date_locked=locked, market_label=_label,
        claim_once=claim_once or _claimer(), save=publisher)


def test_add_saves_the_exact_confirmed_pattern_through_the_apps_route():
    store = _store()
    card = _turn("add this to my Swing list", store)["confirm"]
    publisher = Publisher(store)
    status, body = _confirm(card["token"], store, publisher)
    assert publisher.calls == [(SPEC, "long", "1.43", "Swing", "session-token")]
    assert status == 200 and body["ok"] and body["saved"] is True and body["status"] == "saved"
    assert body["message"].startswith("Added AMZN long, Dec 8 to Jan 6 (30 days, 10 years) to Swing.")
    assert EM_DASH not in body["message"] and "<" not in body["message"]


def test_the_publish_request_is_the_one_the_plus_icon_sends(monkeypatch):
    seen = {}

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"publish_dr_report": "success"}

    def post(url, params=None, json=None, timeout=None):
        seen.update(url=url, params=params, json=json)
        return Response()

    monkeypatch.setattr(tp.config, "appserver_url", "http://127.0.0.1:5000/")
    monkeypatch.setattr(tp.requests, "post", post)
    spec = {**SPEC, "symbol": "BRF-PA", "pe_cycle": "pe2"}
    assert tp.publish(spec, "short", "-0.52", "My List #1", "tok") == (200, {"publish_dr_report": "success"})
    # /dr_report_publish/<resourceID>/<symbol>/<date>/<days_hold>/<years>/<dir>/<sharpe>/<portfolio>
    path = seen["url"].split("/dr_report_publish/")[1].split("/")
    assert [unquote(part) for part in path] == [
        "1", "BRF-PA", "2026-12-08", "30", "pe2-10", "short", "-0.52", "My List #1"]
    assert seen["url"].startswith("http://127.0.0.1:5000/dr_report_publish/")
    assert seen["params"] == {"token": "tok"} and "#" not in seen["url"]


def test_a_second_tap_or_replay_does_not_save_again():
    store = _store()
    card = _turn("save this", store)["confirm"]
    publisher, claim_once = Publisher(store), _claimer()
    assert _confirm(card["token"], store, publisher, claim_once=claim_once)[1]["saved"] is True
    status, body = _confirm(card["token"], store, publisher, claim_once=claim_once)
    assert len(publisher.calls) == 1
    assert (status, body["status"], body["saved"]) == (200, "already_saved", False)
    assert "already in" in body["message"]


def test_two_requests_at_once_save_once():
    store = _store()
    card = _turn("save this", store)["confirm"]
    claim_once = _claimer()
    slow = Publisher(store, write=False, answer={"publish_dr_report": "success"})
    # The first request holds the claim while it is still saving.
    claim_once(__import__("hashlib").sha256(("portfolio_add|%s|%s" % (
        USER, _claims_of(card)["jti"])).encode()).hexdigest(), 0)
    status, body = _confirm(card["token"], store, slow, claim_once=claim_once)
    assert (status, body["status"]) == (409, "in_progress") and slow.calls == []


def test_only_the_user_the_card_was_made_for_can_use_it():
    store = _store()
    card = _turn("save this", store)["confirm"]
    publisher = Publisher(store)
    status, body = _confirm(card["token"], store, publisher, user=OTHER)
    assert (status, body["ok"], body["status"]) == (400, False, "invalid") and publisher.calls == []
    assert "user_reports_%s" % OTHER not in store.data


def test_limits_and_plan_are_checked_again_on_the_tap():
    store = _store()
    card = _turn("save this", store)["confirm"]
    publisher = Publisher(store)
    # The plan changed, the list filled up or the market left the plan after the card was made.
    cap = config.num_opp_reports_allowed_by_level["1"]
    full = _store([_record(i, "S%d" % i, "2026-11-%02d" % i, 10) for i in range(1, cap + 1)])
    status, body = _confirm(card["token"], full, publisher,
                            claims={"user": USER, "user_level": "1"})
    assert (body["ok"], body["status"]) == (False, "limit") and "nothing was added" in body["message"]
    assert _confirm(card["token"], store, publisher, markets={"0"})[1]["status"] == "market_not_in_plan"
    assert _confirm(card["token"], store, publisher, locked=lambda spec: True)[1]["status"] == "date_locked"
    assert publisher.calls == []


@pytest.mark.parametrize("answer, status, expected", [
    ({"publish_dr_report": "total_limit_reached", "limit": 5}, 200, "limit"),
    ({"publish_dr_report": "daily_limit_reached", "limit": 10}, 200, "daily_limit"),
    ({"publish_dr_report": "market_not_in_plan"}, 403, "market_not_in_plan"),
    (None, 429, "busy"),
    (None, 404, "failed"),
    (None, 401, "failed"),
    (None, tp.NOT_SENT, "failed"),
])
def test_what_the_route_refuses_before_writing_is_reported_as_not_saved(answer, status, expected):
    store = _store()
    card = _turn("save this", store)["confirm"]
    claim_once = _claimer()
    publisher = Publisher(store, answer=answer if answer is not None else {}, status=status,
                          write=False)
    _http, body = _confirm(card["token"], store, publisher, claim_once=claim_once)
    assert body["status"] == expected and body["ok"] is False and not body.get("saved")
    assert "nothing was saved" in body["message"].lower() or "nothing was added" in body["message"].lower()
    # Nothing was written, so the same card can be used again.
    assert _confirm(card["token"], store, Publisher(store), claim_once=claim_once)[1]["saved"] is True


@pytest.mark.parametrize("status, answer", [
    (None, None),                                   # a timeout or a dropped connection
    (500, None), (502, None),
    (200, {}), (200, {"publish_dr_report": "something_new"}),
    (200, {"publish_dr_report": "success"}),        # said success, but no record is there
])
def test_an_unknown_outcome_never_claims_that_nothing_was_saved(status, answer):
    store = _store()
    card = _turn("save this", store)["confirm"]
    claim_once = _claimer()
    silent = Publisher(store, answer=answer if answer is not None else {}, status=status,
                       write=False)
    _http, body = _confirm(card["token"], store, silent, claim_once=claim_once)
    assert (body["ok"], body["status"], body.get("saved")) == (False, "unconfirmed", None)
    assert body["message"] == tp.UNCONFIRMED and "nothing was" not in body["message"].lower()
    # The publish may still land, so the one-time id stays spent: the same card cannot
    # write a second copy.
    again = Publisher(store)
    status_again, body_again = _confirm(card["token"], store, again, claim_once=claim_once)
    assert (status_again, body_again["status"]) == (409, "in_progress") and again.calls == []


@pytest.mark.parametrize("status", [None, 500])
def test_a_save_that_landed_despite_no_answer_is_reported_as_saved(status):
    store = _store()
    card = _turn("add this to my Swing list", store)["confirm"]
    writer = Publisher(store)

    def lost_answer(*args):
        writer(*args)                               # the route wrote the record ...
        return status, None                         # ... and the answer never arrived

    _http, body = _confirm(card["token"], store, lost_answer)
    assert (body["ok"], body["status"], body["saved"]) == (True, "saved", True)
    assert body["message"].startswith("Added AMZN long, Dec 8 to Jan 6 (30 days, 10 years) to Swing.")


def test_a_read_back_error_after_the_save_is_could_not_confirm(monkeypatch):
    store = _store()
    card = _turn("save this", store)["confirm"]
    publisher = Publisher(store)
    real_state, calls = tp.state, []

    def flaky_state(redis_db, userid):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("redis timeout")
        return real_state(redis_db, userid)

    monkeypatch.setattr(tp, "state", flaky_state)
    _http, body = _confirm(card["token"], store, publisher)
    assert len(publisher.calls) == 1
    assert (body["ok"], body["status"], body["message"]) == (False, "unconfirmed", tp.UNCONFIRMED)


def test_a_list_renamed_during_the_save_is_reported_where_it_landed():
    store = _store()
    card = _turn("add this to my Swing list", store)["confirm"]

    def renamed_under_us(spec, direction, sharpe, portfolio_name, token):
        # The app's route no longer finds "Swing" and files the record under id 0.
        key = "user_reports_%s" % USER
        records = json.loads(store.data[key])
        records.append(_record(77, spec["symbol"], spec["entry_date"], spec["days_out"], "10",
                               pid=0, market=spec["market"]))
        store.data[key] = json.dumps(records)
        store.data["user_portfolios_%s" % USER] = json.dumps(
            [{"id": 0, "name": "main"}, {"id": 1, "name": "Fast"}])
        return 200, {"publish_dr_report": "success"}

    _http, body = _confirm(card["token"], store, renamed_under_us)
    assert (body["ok"], body["status"], body["saved"], body["portfolio"]) == (
        True, "saved_elsewhere", True, "main")
    assert body["message"] == ("Saved AMZN long, Dec 8 to Jan 6 (30 days, 10 years), but in main, "
                               "not in Swing: that list was renamed or removed during the save. "
                               "Check the Portfolio Manager.")


def test_a_copy_that_was_already_in_another_list_is_not_mistaken_for_the_new_save():
    view = {**VIEW, "symbol": "AAPL", "entry_date": "2026-12-01", "start_date": "2026-12-01"}
    store = _store()                                 # AAPL Dec 1 is already in Swing (id 1)
    card = _turn("add this to my main list", store, view=view)["confirm"]
    silent = Publisher(store, answer={"publish_dr_report": "success"}, write=False)
    _http, body = _confirm(card["token"], store, silent)
    assert (body["status"], body.get("saved")) == ("unconfirmed", None)


def test_cancel_spends_the_card_so_it_cannot_be_used_afterwards():
    store = _store()
    card = _turn("save this", store)["confirm"]
    claim_once, publisher = _claimer(), Publisher(store)
    before = dict(store.data)
    status, body = tp.confirm_add(
        card["token"], userid=USER, claims={"user": USER, "user_level": "6"},
        token="session-token", secret=SECRET, redis_db=store, today=TODAY, plan_markets=None,
        date_locked=lambda spec: False, market_label=_label, claim_once=claim_once,
        save=publisher, cancel=True)
    assert (status, body["ok"], body["status"], body["saved"]) == (200, True, "cancelled", False)
    assert body["message"] == "Cancelled. Nothing was saved." and store.data == before
    status, body = _confirm(card["token"], store, publisher, claim_once=claim_once)
    assert (status, body["status"]) == (409, "in_progress") and publisher.calls == []
    # Another user cannot cancel it, and a cancel after the save does not say "nothing saved".
    other_card = _turn("add this to my Swing list", store)["confirm"]
    other_claims = _claimer()
    foreign = tp.confirm_add(
        other_card["token"], userid=OTHER, claims={"user": OTHER, "user_level": "6"},
        token="t", secret=SECRET, redis_db=store, today=TODAY, plan_markets=None,
        date_locked=lambda spec: False, market_label=_label, claim_once=other_claims, cancel=True)
    assert foreign[0] == 400 and foreign[1]["status"] == "invalid"
    assert _confirm(other_card["token"], store, publisher, claim_once=other_claims)[1]["saved"] is True
    late = tp.confirm_add(
        other_card["token"], userid=USER, claims={"user": USER, "user_level": "6"},
        token="t", secret=SECRET, redis_db=store, today=TODAY, plan_markets=None,
        date_locked=lambda spec: False, market_label=_label, claim_once=other_claims, cancel=True)
    assert late[0] == 409 and "Nothing was saved" not in late[1]["message"]


def test_the_turn_that_made_the_card_must_be_a_turn_id():
    good, _ = tp.mint_confirm(SECRET, USER, "c" * 32, SPEC, 0, "long", "1.0")
    assert tp.read_confirm(SECRET, good, USER)[0]["turn"] == "c" * 32
    for turn in ("", "not-a-turn", "C" * 32, "c" * 31):
        bad, _ = tp.mint_confirm(SECRET, USER, turn, SPEC, 0, "long", "1.0")
        assert tp.read_confirm(SECRET, bad, USER) == (None, "invalid"), turn


def test_a_list_removed_after_the_card_was_made_is_not_replaced_by_main():
    store = _store()
    card = _turn("add this to my Swing list", store)["confirm"]
    store.data["user_portfolios_%s" % USER] = json.dumps([{"id": 0, "name": "main"}])
    publisher = Publisher(store)
    status, body = _confirm(card["token"], store, publisher)
    assert (status, body["status"]) == (409, "no_list") and publisher.calls == []


def test_a_renamed_list_is_saved_under_its_current_name():
    store = _store()
    card = _turn("add this to my Swing list", store)["confirm"]
    store.data["user_portfolios_%s" % USER] = json.dumps(
        [{"id": 0, "name": "main"}, {"id": 1, "name": "Fast"}])
    publisher = Publisher(store)
    assert _confirm(card["token"], store, publisher)[1]["saved"] is True
    assert publisher.calls[0][3] == "Fast"


# ---------------------------------------------------------------------------
# Through the chat route and the confirm endpoint
# ---------------------------------------------------------------------------

@pytest.fixture
def app(tmp_path, monkeypatch):
    flask_app = Flask(__name__)
    flask_app.config["SECRET_KEY"] = SECRET
    flask_app.register_blueprint(chatbot.chatbot_bp, url_prefix="/chatbot")
    store = _store()
    flask_app.portfolio_store = store
    monkeypatch.setattr(chatbot, "_PORTFOLIO_REDIS", store)
    monkeypatch.setattr(chatbot, "ACTION_AUDIT_LOG", str(tmp_path / "actions.jsonl"))
    monkeypatch.setattr(chatbot, "QUESTION_LOG", str(tmp_path / "questions.jsonl"))
    monkeypatch.setattr(chatbot, "TARA_TOOLS_ENABLED", True)
    monkeypatch.setattr(chatbot, "select_tara_provider", lambda *a, **k: "anthropic")
    monkeypatch.setattr(chatbot, "_market_today", lambda: TODAY)
    monkeypatch.setattr(tp, "engine_chart", _engine)
    claimer = _claimer()
    monkeypatch.setattr(chatbot, "_claim_once", claimer)

    def no_model(*args, **kwargs):
        pytest.fail("a portfolio request reached the model")

    monkeypatch.setattr(chatbot, "run_chat_with_tools", no_model)
    monkeypatch.setattr(chatbot, "run_chat_with_openai_tools", no_model)
    return flask_app


def _session(flask_app, user=USER, level="6"):
    return jwt.encode({"user": user, "user_level": level, "aud": "tw2-appserver",
                       "iss": "tw2-web", "exp": int(time.time()) + 300},
                      flask_app.config["SECRET_KEY"], algorithm="HS256")


def _chat(flask_app, message, *, user=USER, level="6", surface=None, **extra):
    body = {"token": _session(flask_app, user, level), "message": message,
            "history": [{"role": "user", "content": message}],
            "wave_viewer": dict(VIEW), "opportunities": [], **extra}
    if surface:
        body["surface"] = surface
    response = flask_app.test_client().post("/chatbot/chat", json=body)
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()


def test_a_read_goes_out_through_the_chat_route_with_its_rows(app):
    body = _chat(app, "what's in my Swing list?")
    assert body["actions"] == [] and "portfolio_confirm" not in body
    assert body["reply"].startswith("<b>Swing</b>: 2 saved patterns.<br>1. <b>AAPL</b> long - Dec 1 to Dec 30")
    assert body["listed_rows"] == [
        {"symbol": "AAPL", "market": "1", "entry_date": "2026-12-01", "days_out": 30,
         "pe_cycle": "cons", "years": 10},
        {"symbol": "MSFT", "market": "1", "entry_date": "2026-12-04", "days_out": 20,
         "pe_cycle": "cons", "years": 10}]
    row = json.loads(open(chatbot.QUESTION_LOG, encoding="utf-8").readlines()[-1])
    assert row["protocol_trace"] == [{"event": "portfolio", "kind": "contents"}]


def test_on_a_phone_each_saved_pattern_is_a_row_that_loads_with_one_tap(app):
    body = _chat(app, "what's in my Swing list?", surface="phone")
    assert body["reply"].count('class="tara-row tara-row-tap"') == 2
    assert 'data-symbol="AAPL"' in body["reply"] and 'data-entry="2026-12-01"' in body["reply"]
    assert 'data-days="30"' in body["reply"] and 'data-years="10"' in body["reply"]
    assert "10 years · active now" in body["reply"]
    assert len(body["listed_rows"]) == 2


def test_the_user_id_in_the_body_is_ignored(app):
    app.portfolio_store.data["user_reports_%s" % OTHER] = json.dumps(
        [_record(9, "SECRET", "2026-12-05", 10)])
    body = _chat(app, "what's in my portfolio?", user_id=OTHER, user=USER, userid=OTHER)
    assert "SECRET" not in body["reply"] and "AAPL" in body["reply"]


def test_add_through_the_route_then_the_tap_saves_once(app, monkeypatch):
    publisher = Publisher(app.portfolio_store)
    monkeypatch.setattr(tp, "publish", publisher)
    listed = _chat(app, "what's in my Swing list?")["listed_rows"]
    body = _chat(app, "add the second one to my main list", listed_rows=listed)
    card = body["portfolio_confirm"]
    assert body["actions"] == [] and card["title"] == "Add to main"
    assert card["lines"][0] == "MSFT long · Dec 4 \u2013 Dec 23, 2026 (20 days)"
    assert publisher.calls == []                       # the chat turn saved nothing

    client = app.test_client()
    session = _session(app)
    # A crafted body cannot change what is saved: only the signed confirm is read.
    response = client.post("/chatbot/portfolio_add", json={
        "token": session, "confirm": card["token"], "symbol": "EVIL", "portfolio": "Swing",
        "spec": {"symbol": "EVIL"}, "user": OTHER})
    saved = response.get_json()
    assert response.status_code == 200 and saved["saved"] is True
    spec, direction, sharpe, name, token = publisher.calls[0]
    assert spec == {"symbol": "MSFT", "market": "1", "entry_date": "2026-12-04", "days_out": 20,
                    "years": 10, "pe_cycle": "cons"}
    assert (direction, sharpe, name) == ("long", "1.43", "main") and token == session
    again = client.post("/chatbot/portfolio_add", json={"token": session, "confirm": card["token"]})
    assert again.get_json()["status"] == "already_saved" and len(publisher.calls) == 1
    audit = [json.loads(line) for line in open(chatbot.ACTION_AUDIT_LOG, encoding="utf-8")]
    assert [(row["event"], row["status"], row["saved"]) for row in audit] == [
        ("tara_portfolio_add", "saved", True), ("tara_portfolio_add", "already_saved", False)]
    assert all(card["token"] not in json.dumps(row) for row in audit)


def test_the_confirm_endpoint_needs_a_session_and_the_right_user(app, monkeypatch):
    publisher = Publisher(app.portfolio_store)
    monkeypatch.setattr(tp, "publish", publisher)
    card = _chat(app, "save this")["portfolio_confirm"]
    client = app.test_client()
    assert client.post("/chatbot/portfolio_add", json={"confirm": card["token"]}).status_code == 403
    # The confirm token is not a session token.
    assert client.post("/chatbot/portfolio_add", json={
        "token": card["token"], "confirm": card["token"]}).status_code == 401
    other = client.post("/chatbot/portfolio_add", json={
        "token": _session(app, OTHER), "confirm": card["token"]})
    assert other.status_code == 400 and other.get_json()["ok"] is False
    junk = client.post("/chatbot/portfolio_add", json={"token": _session(app), "confirm": "x.y.z"})
    assert junk.status_code == 400
    assert client.post("/chatbot/portfolio_add", data="nope",
                       headers={"Content-Type": "text/plain"},
                       query_string={"token": _session(app)}).status_code == 400
    assert publisher.calls == []


def test_a_free_plan_is_told_its_limit_and_gets_no_card(app, monkeypatch):
    # The date-lock check reads the real US market date; this test is about the cap only.
    monkeypatch.setattr(chatbot, "_portfolio_date_locked", lambda spec: False)
    cap = config.num_opp_reports_allowed_by_level["1"]
    app.portfolio_store.data["user_reports_%s" % USER] = json.dumps(
        [_record(i, "S%d" % i, "2026-11-%02d" % i, 10, market="0") for i in range(1, cap + 1)])
    body = _chat(app, "save this", level="1",
                 wave_viewer={**VIEW, "market": "0", "entry_date": TODAY.isoformat(),
                              "start_date": TODAY.isoformat()})
    assert "portfolio_confirm" not in body
    assert "Your plan keeps up to %d saved patterns and you have %d" % (cap, cap) in body["reply"]


def test_a_market_outside_the_plan_gets_no_card(app):
    body = _chat(app, "save this", level="1")          # Explorer: Dow 30 only; the view is NASDAQ
    assert "portfolio_confirm" not in body and "is not included in your plan" in body["reply"]


def test_a_storage_failure_leaves_the_message_to_the_normal_chat_path(app, monkeypatch):
    class Broken:
        def get(self, key):
            raise RuntimeError("redis down")

    monkeypatch.setattr(chatbot, "_PORTFOLIO_REDIS", Broken())
    assert chatbot._portfolio_turn({}, "save this", dict(VIEW), "tok", "a" * 32) is None


def test_listed_rows_from_the_browser_are_validated_and_keep_their_positions():
    good = {"symbol": "AAPL", "market": "1", "entry_date": "2026-12-01", "days_out": 30,
            "years": 10, "pe_cycle": "cons"}
    cleaned = chatbot._clean_listed_rows([good, {"symbol": "<x>"}, None, {**good, "extra": 1}])
    assert cleaned == [good, None, None, None]
    assert chatbot._clean_listed_rows("nope") == []
    assert len(chatbot._clean_listed_rows([good] * 40)) == tp.MAX_LISTED_ROWS


def test_portfolio_answers_bring_their_own_cards_and_an_add_card_has_none(app):
    read = _chat(app, "what's in my Swing list?")
    assert read["suggestions_exact"] is True
    assert [chip["label"] for chip in read["suggestions"]] == ["Starting this week", "My lists"]
    phone = _chat(app, "what's in my Swing list?", surface="phone")
    assert [chip["label"] for chip in phone["suggestions"]] == [
        "Load #1", "Starting this week", "My lists"]
    assert phone["suggestions"][0]["row"]["symbol"] == "AAPL"
    card = _chat(app, "save this")
    assert card["suggestions"] == [] and card["suggestions_exact"] is True
    not_saved = _chat(app, "is this saved?")
    assert not_saved["suggestions"][0] == {"label": "Save this", "prompt": "Save this"}
    # Each card's prompt is itself a portfolio request.
    for chip in (tp.CHIP_SAVE, tp.CHIP_WEEK, tp.CHIP_LISTS):
        assert tp.classify(chip["prompt"], PORTFOLIOS) is not None


def test_the_engine_check_is_the_wave_viewers_own_chart_request(monkeypatch):
    seen = {}

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"ChartData4": [[1]], "stats": {}, "request": {}}

    def get(url, params=None, timeout=None):
        seen.update(url=url, params=params)
        return Response()

    monkeypatch.setattr(tp.config, "appserver_url", "http://127.0.0.1:5000")
    monkeypatch.setattr(tp.requests, "get", get)
    status, _payload = tp.engine_chart({**SPEC, "pe_cycle": "pe2"}, "tok")
    # /ChartData4/<market>/<date>/<symbol>/<days - 1>/<years>: the engine counts days from 0.
    assert status == 200 and seen["url"] == "http://127.0.0.1:5000/ChartData4/1/2026-12-08/AMZN/29/pe2-10"
    assert seen["params"] == {"token": "tok"}       # no comparison_direction: the viewer's own direction
    monkeypatch.setattr(tp.config, "appserver_url", "")
    assert tp.engine_chart(SPEC, "tok") == (None, None)


def test_screen_rows_are_listed_in_order_for_the_second_one():
    setups = {"rows": {
        "screen:1": {"symbol": "AAPL", "market": "1", "entry_date": "2026-12-08", "days_out": 30,
                     "years": 10, "pe_cycle": "cons"},
        "screen:2": {"symbol": "MSFT", "market": "1", "entry_date": "2026-12-09", "days_out": 21,
                     "years": 10, "pe_cycle": "cons"},
        "1. <b>KO</b> long - x": {"symbol": "KO", "market": "0", "entry_date": "2026-12-10",
                                  "days_out": 12, "years": 10, "pe_cycle": "cons"}}}
    parts = {"format": "A", "rows": [{"symbol": "AAPL"}, {"symbol": "MSFT"}]}
    screen = chatbot._listed_row_payloads("<b>lead</b>", parts, setups)
    assert [row["symbol"] for row in screen] == ["AAPL", "MSFT"]
    # Another format-A answer in the same request (a study, a different screen) gets none.
    assert chatbot._listed_row_payloads("<b>x</b>", {"format": "A", "rows": []}, setups) == []
    other = {"format": "A", "rows": [{"symbol": "AAPL"}, {"symbol": "NVDA"}]}
    assert chatbot._listed_row_payloads("<b>x</b>", other, setups) == []
    assert screen[1] == {"symbol": "MSFT", "market": "1", "entry_date": "2026-12-09",
                         "days_out": 21, "pe_cycle": "cons", "years": 10}
    lines = chatbot._listed_row_payloads("Top:<br>1. <b>KO</b> long - x<br>typed row", None, setups)
    assert [row["symbol"] for row in lines] == ["KO"]
    assert chatbot._listed_row_payloads("no list here", None, setups) == []
    assert chatbot._listed_row_payloads("x", None, None) == []


def test_a_format_a_screen_registers_each_rows_exact_setup():
    import tara_research as research
    from flask import g
    shown = [
        {"symbol": "AAPL", "date": "2026-12-08", "days_out": 30, "wins": 9, "n": 10, "avg": 4.2,
         "entry": datetime.date(2026, 12, 8)},
        {"symbol": "MSFT", "date": "2026-12-09", "days_out": 21, "wins": 9, "n": 10, "avg": 3.1,
         "entry": datetime.date(2026, 12, 9)},
    ]
    request = {"direction": "long", "year1": 10, "market": "1",
               "first": datetime.date(2026, 12, 8), "last": datetime.date(2026, 12, 9)}
    with Flask(__name__).test_request_context("/"):
        parts = research._screen_parts(request, shown, 2, 9, "NASDAQ 100", TODAY)
        listed = chatbot._listed_row_payloads("<b>x</b>", parts, g.tara_setup_rows)
    assert [row["symbol"] for row in parts["rows"]] == ["AAPL", "MSFT"]
    assert listed == [
        {"symbol": "AAPL", "market": "1", "entry_date": "2026-12-08", "days_out": 30,
         "pe_cycle": "cons", "years": 10},
        {"symbol": "MSFT", "market": "1", "entry_date": "2026-12-09", "days_out": 21,
         "pe_cycle": "cons", "years": 10}]
    # The same rows come back from the browser and name the exact pattern to add.
    out = _turn("add the second one to my Swing list", listed=chatbot._clean_listed_rows(listed))
    assert _claims_of(out["confirm"])["spec"]["symbol"] == "MSFT"


# ---------------------------------------------------------------------------
# Review round 1 (2026-12-05)
# ---------------------------------------------------------------------------

def test_this_week_questions_get_the_week_not_the_loaded_pattern():
    for message in ("Are any of my saved patterns starting this week?",
                    "Is anything in my list starting this week?"):
        out = _turn(message)
        assert out["event"]["kind"] == "when", message
        assert out["reply"].startswith("2 saved patterns in your lists start this week"), message
        assert "This exact pattern" not in out["reply"]
    ending = _turn("Do I have any saved patterns that end this month?")
    assert ending["event"]["kind"] == "when"
    assert ending["reply"].startswith("2 saved patterns in your lists end this month (Dec 1 \u2013 Dec 31):")
    # AAPL ends Dec 30 and MSFT Dec 23; NVDA runs into January.
    assert "NVDA" not in ending["reply"]


def test_a_clause_is_not_read_as_a_list_name():
    out = _turn("show me the stocks on my list that start this week")
    assert out["event"]["kind"] == "when" and "no list named" not in out["reply"]
    assert out["reply"].startswith("2 saved patterns in your lists start this week")
    assert tp._unknown_list_name("the stocks on my list") == ""
    assert tp._unknown_list_name("what is in my Momentum list") == "Momentum"
    assert tp._unknown_list_name("in the Blue Chip portfolio") == "Blue Chip"
    assert tp._unknown_list_name("my saved pattern list") == ""


def test_not_signed_in_and_not_registered_callers_have_no_portfolio():
    assert pa.safe_userid("0") is None and pa.safe_userid(0) is None
    assert pa.load_portfolios(FakeRedis(), "0") == [] and pa.load_records(FakeRedis(), "0") == []
    assert pa.has_access(USER, "1") and pa.has_access(USER, "0", is_admin=True)
    assert not pa.has_access("0", "6") and not pa.has_access(USER, "0") and not pa.has_access(USER, "0,")
    shared = FakeRedis({"user_reports_0": json.dumps(RECORDS)})
    for message in ("what's in my portfolio?", "save this"):
        assert _turn(message, shared, user="0", claims={"user": "0", "user_level": "6"}) is None
        assert _turn(message, claims={"user": USER, "user_level": "0"}) is None
    card = _turn("save this")["confirm"]
    publisher = Publisher(_store())
    status, body = _confirm(card["token"], _store(), publisher,
                            claims={"user": USER, "user_level": "0"})
    assert (status, body["status"]) == (403, "invalid") and publisher.calls == []


def test_long_stored_symbols_are_read_but_are_not_a_tap_target():
    records = [
        _record(1, "DIGITAL-RESERVE-CURRENCY-USD", "2026-12-07", 20, market="16"),
        _record(2, "NIFTY100ESGSECLDR", "2026-12-08", 15, market="6"),
        _record(3, "WOLF_old2", "2026-12-09", 12, market="3"),
        _record(4, "BTC-USD", "2026-12-10", 30, market="16"),
        _record(5, "<img src=x>", "2026-12-11", 10),            # not a symbol: never shown
    ]
    out = _turn("what's in my portfolio?", _store(records, None))
    assert out["reply"].startswith("<b>main</b>: 4 saved patterns.")
    for symbol in ("DIGITAL-RESERVE-CURRENCY-USD", "NIFTY100ESGSECLDR", "WOLF_OLD2", "BTC-USD"):
        assert "<b>%s</b>" % symbol in out["reply"], symbol
    assert "img" not in out["reply"]
    rows = list(out["rows"].values())
    assert [bool(row["market"]) for row in rows] == [False, False, False, True]
    import tara_phone_surface as phone
    assert [phone.row_load_payload(row) is not None for row in rows] == [False, False, False, True]
    found = _turn("is DIGITAL-RESERVE-CURRENCY-USD in any of my lists?", _store(records, None))
    assert found["reply"].startswith("Yes. 1 saved <b>DIGITAL-RESERVE-CURRENCY-USD</b> pattern")


def test_a_long_symbol_row_goes_out_as_text_on_the_phone_and_keeps_its_position(app):
    app.portfolio_store.data["user_reports_%s" % USER] = json.dumps([
        _record(1, "DIGITAL-RESERVE-CURRENCY-USD", "2026-12-07", 20, market="16"),
        _record(2, "BTC-USD", "2026-12-10", 30, market="16"),
    ])
    body = _chat(app, "what's in my main list?", surface="phone")
    assert "DIGITAL-RESERVE-CURRENCY-USD" in body["reply"]
    assert body["reply"].count("tara-row-tap") == 1 and 'data-symbol="BTC-USD"' in body["reply"]
    assert body["listed_rows"][0] is None and body["listed_rows"][1]["symbol"] == "BTC-USD"


def test_cancel_through_the_endpoint_and_the_turn_in_the_audit_line(app, monkeypatch):
    publisher = Publisher(app.portfolio_store)
    monkeypatch.setattr(tp, "publish", publisher)
    chat = _chat(app, "save this")
    card = chat["portfolio_confirm"]
    client, session = app.test_client(), _session(app)
    cancelled = client.post("/chatbot/portfolio_add", json={
        "token": session, "confirm": card["token"], "cancel": True})
    assert cancelled.status_code == 200
    assert cancelled.get_json() == {"ok": True, "status": "cancelled", "saved": False,
                                    "message": "Cancelled. Nothing was saved."}
    late = client.post("/chatbot/portfolio_add", json={"token": session, "confirm": card["token"]})
    assert late.status_code == 409 and publisher.calls == []
    # Only a real boolean cancels: a truthy string is an Add.
    second = _chat(app, "add this to my Swing list")["portfolio_confirm"]
    added = client.post("/chatbot/portfolio_add", json={
        "token": session, "confirm": second["token"], "cancel": "true"})
    assert added.get_json()["saved"] is True
    audit = [json.loads(line) for line in open(chatbot.ACTION_AUDIT_LOG, encoding="utf-8")]
    assert [(row["status"], row["cancel"], row["saved"]) for row in audit] == [
        ("cancelled", True, False), ("in_progress", False, False), ("saved", False, True)]
    assert audit[0]["turn_id"] == chat["turn_id"] and "turn_id" not in cancelled.get_json()


def test_an_error_in_the_endpoint_does_not_claim_that_nothing_was_saved(app, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("after the publish")

    card = _chat(app, "save this")["portfolio_confirm"]
    monkeypatch.setattr(tp, "confirm_add", boom)
    response = app.test_client().post("/chatbot/portfolio_add", json={
        "token": _session(app), "confirm": card["token"]})
    body = response.get_json()
    assert response.status_code == 503 and body["status"] == "unconfirmed"
    assert body["message"] == tp.UNCONFIRMED and "nothing was saved" not in body["message"].lower()


def test_publish_tells_never_sent_from_no_answer(monkeypatch):
    monkeypatch.setattr(tp.config, "appserver_url", "")
    assert tp.publish(SPEC, "long", "1.0", "main", "tok") == (tp.NOT_SENT, None)
    monkeypatch.setattr(tp.config, "appserver_url", "http://127.0.0.1:5000")

    def raises(error):
        def post(*args, **kwargs):
            raise error
        return post

    monkeypatch.setattr(tp.requests, "post", raises(tp.requests.exceptions.ConnectTimeout()))
    assert tp.publish(SPEC, "long", "1.0", "main", "tok") == (tp.NOT_SENT, None)
    for error in (tp.requests.exceptions.ReadTimeout(), tp.requests.exceptions.ConnectionError()):
        monkeypatch.setattr(tp.requests, "post", raises(error))
        assert tp.publish(SPEC, "long", "1.0", "main", "tok") == (None, None)
