"""Tara named periods (TW-TASK-0043 phase 3): recognition, non-hijack, engine-only replies,
the validated named_period view action, and the 100-Year Pattern 2027 wording."""

from __future__ import annotations

import datetime
import re

import pytest

import chatbot
import tara_gateway
import tara_named_periods as tnp
from tara_answer_planner import build_hundred_year_pattern_command
from featured_patterns import hundred_year_view_spec

pytestmark = pytest.mark.unit


def _plain(reply):
    return " ".join(re.sub(r"<[^>]*>", " ", str(reply)).split())


def _engine_payload(*, market="5", symbol="SPX", years=12, status="upcoming",
                    entry="2026-12-24", exit_="2027-01-05", today="2026-12-10",
                    year=2026, active_row=None):
    rows = [
        {"year": 2023, "pct": "1.24,1.8,-0.2", "price": "1,2", "completed": True,
         "entry_trade_date": "2023-12-22", "exit_trade_date": "2024-01-03",
         "period_exit_date": "2024-01-03"},
        {"year": 2024, "pct": "-0.53,0.4,-1.1", "price": "1,2", "completed": True,
         "entry_trade_date": "2024-12-24", "exit_trade_date": "2025-01-03",
         "period_exit_date": "2025-01-03"},
        {"year": 2025, "pct": "0.7,0.9,-0.3", "price": "1,2", "completed": True,
         "entry_trade_date": "2025-12-24", "exit_trade_date": "2026-01-05",
         "period_exit_date": "2026-01-05"},
    ]
    if active_row:
        rows.append(active_row)
    return {
        "NamedPeriod": rows,
        "stats": {
            "Trade Dir": "long",
            "Num Winners": "7",
            "Num Losers": "5",
            "Avg Profit - All": "-0.04%",
            "Median Profit": "0.21%",
            "Sharpe Ratio": "0.1",
        },
        "trend": {"base": "prior_close", "days": 8, "average": [], "years": {}},
        "period": {
            "id": "santa_claus_rally", "name": "Santa Claus Rally",
            "source": "Yale and Jeffrey Hirsch, Stock Trader's Almanac",
            "definition": ("The last 5 trading days of December and the first 2 trading "
                           "days of January, 7 trading days in all."),
            "today": today, "year": year, "entry": entry, "exit": exit_, "status": status,
            "next_start": entry,
            "last_completed": {"year": 2025, "entry": "2025-12-24", "exit": "2026-01-05"},
        },
        "request": {"market": market, "symbol": symbol, "period_id": "santa_claus_rally",
                    "years": years, "pe_cycle": "cons", "entry_price": "prior_close"},
    }


@pytest.fixture
def engine(monkeypatch):
    seen = []
    state = {"status": 200, "payload": None}

    def fake_loopback(path, token, **kwargs):
        seen.append({"path": path, "token": token, "params": kwargs.get("params")})
        if state["payload"] is None:
            parts = path.split("/")
            state_payload = _engine_payload(market=parts[2], symbol=parts[4],
                                            years=min(int(parts[5]), 12))
            return state["status"], state_payload
        return state["status"], state["payload"]

    monkeypatch.setattr(tara_gateway, "_loopback_json", fake_loopback)
    return {"seen": seen, "state": state}


def _no_securities(*args, **kwargs):
    return []


# ------------------------------------------------------------------------------------------
# Recognition
# ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("message", [
    "santa claus rally",
    "Santa Claus Rally",
    "santa rally",
    "the santa-claus rally",
    "how did the santa claus rally do",
    "show me the santa claus rally",
    "santa claus rally on gold",
    "santa rally for NVDA",
    "how did the santa claus rally do on the nasdaq 100",
    "what is the santa claus rally?",
    "santa",
    "Santa?",
    "santa for NVDA",
    "santa on gold",
    "santa clause rally",
    "how did the santa clause rally do",
])
def test_recognises_period_names_and_aliases(message):
    spec, match = tnp.match_named_period(message)
    assert spec is not None and spec["id"] == "santa_claus_rally"
    assert match is not None


@pytest.mark.parametrize("message", [
    "christmas gift ideas",
    "what does santa bring this year",
    "how did SPX do in december",
    "show me the 100 year pattern",
    "is there a christmas rally in gold",
    "",
])
def test_does_not_hijack_unrelated_messages(message, engine):
    assert tnp.match_named_period(message) == (None, None)
    assert tnp.build_named_period_command(message, {}, "tok") is None
    assert engine["seen"] == []


# ------------------------------------------------------------------------------------------
# Reply and engine call
# ------------------------------------------------------------------------------------------
def test_default_period_reply_uses_engine_values_only(engine):
    command = tnp.build_named_period_command("santa claus rally", {}, "user-token")

    assert engine["seen"] == [{
        "path": "/NamedPeriod/5/santa_claus_rally/SPX/20",
        "token": "user-token",
        "params": {"comparison_direction": "long"},
    }]
    assert command["spec"] == {"named_period": "santa_claus_rally", "market": "5",
                               "symbol": "SPX", "years": 12}
    parts = command["reply"].reply_parts
    assert parts["lead"] == "The Santa Claus Rally starts in 14 days: Dec 24, 2026 – Jan 5, 2027."
    assert parts["facts"] == (
        "SPX rose in 7 of the last 12 years and fell in 5. The average move was -0.04%. "
        "Last year (Dec 24, 2025 – Jan 5, 2026): +0.7%."
    )
    assert parts["how"] == (
        "The last 5 trading days of December and the first 2 trading days of January, "
        "7 trading days in all (Yale and Jeffrey Hirsch, Stock Trader's Almanac). "
        "Each bar is one year, measured on its own trading days."
    )
    assert "\u2014" not in command["reply"]


def test_active_season_reply_says_running_now_and_so_far(engine):
    engine["state"]["payload"] = _engine_payload(
        status="active", today="2026-12-29",
        active_row={"year": 2026, "pct": "0.31,0.5,-0.2", "price": "1,2", "completed": False,
                    "entry_trade_date": "2026-12-24", "exit_trade_date": "2026-12-28",
                    "period_exit_date": "2027-01-05"})
    command = tnp.build_named_period_command("how did the santa claus rally do", {}, "tok")
    parts = command["reply"].reply_parts
    assert parts["lead"] == ("The Santa Claus Rally is running now. It started Dec 24, 2026 "
                             "and ends Jan 5, 2027.")
    assert parts["facts"].endswith("This year so far: +0.31% through Dec 28, 2026.")


def test_named_market_and_symbol_are_resolved_and_echoed(engine, monkeypatch):
    calls = []

    def securities(text, token, current_view):
        calls.append(text)
        return [{"symbol": "NDX", "market": "5", "name": "NASDAQ 100"}]

    command = tnp.build_named_period_command(
        "how did the santa claus rally do on the nasdaq 100 over 10 years", {}, "tok",
        find_securities=securities)
    assert calls == ["how did   do on the nasdaq 100 over 10 years"]
    assert engine["seen"][0]["path"] == "/NamedPeriod/5/santa_claus_rally/NDX/10"
    assert command["spec"] == {"named_period": "santa_claus_rally", "market": "5",
                               "symbol": "NDX", "years": 10}
    assert command["reply"].reply_parts["facts"].startswith("NDX rose in 7 of the last 12")


def test_gold_resolves_through_the_real_security_finder(engine, monkeypatch):
    import tara_research

    def resolve(symbol, question, token, current_view=None, prefer_crypto=False):
        return {"status": "ok", "symbol": symbol, "market": "7", "label": "Futures",
                "name": "Gold"}

    monkeypatch.setattr(tara_gateway, "_resolve_question_symbol", resolve)
    monkeypatch.setattr(tara_research, "_company_index", lambda token: {})
    command = tnp.build_named_period_command("santa claus rally on gold", {}, "tok")
    assert engine["seen"][0]["path"] == "/NamedPeriod/7/santa_claus_rally/GC/20"
    assert command["spec"]["market"] == "7" and command["spec"]["symbol"] == "GC"


def test_ambiguous_symbol_returns_the_resolution_boundary(engine):
    def securities(text, token, current_view):
        return [{"symbol": "XYZ", "error": {"status": "not_found", "symbol": "XYZ"}}]

    command = tnp.build_named_period_command("santa rally for XYZ", {}, "tok",
                                             find_securities=securities)
    assert command["spec"] is None
    assert "XYZ" in command["reply"] and engine["seen"] == []


def test_market_not_in_plan_is_the_upsell(engine):
    engine["state"].update(status=403, payload={"error": "market_not_in_plan"})
    command = tnp.build_named_period_command("santa claus rally", {}, "tok")
    assert command["spec"] is None
    assert "not included in your plan" in command["reply"]
    assert "tradewave.ai/pricing" in command["reply"]
    assert "Santa Claus Rally on SPX" in command["reply"]


def test_date_locked_and_release_limit_boundaries(engine):
    engine["state"].update(status=403, payload={"error": "date_locked"})
    command = tnp.build_named_period_command("santa claus rally", {}, "tok")
    assert command["spec"] is None and "Custom dates are part of the paid plans" in command["reply"]

    engine["state"].update(status=400, payload={
        "error": "date_not_available_in_release", "message": "The 2026 release ends Dec 3."})
    command = tnp.build_named_period_command("santa claus rally", {}, "tok")
    assert command["spec"] is None and command["reply"] == "The 2026 release ends Dec 3."


@pytest.mark.parametrize("echo", [
    {"period_id": "other", "market": "5", "symbol": "SPX", "years": 12},
    {"period_id": "santa_claus_rally", "market": "2", "symbol": "SPX", "years": 12},
    {"period_id": "santa_claus_rally", "market": "5", "symbol": "SPY", "years": 12},
    None,
])
def test_unverified_echo_never_loads(engine, echo):
    payload = _engine_payload()
    payload["request"] = echo
    engine["state"]["payload"] = payload
    command = tnp.build_named_period_command("santa claus rally", {}, "tok")
    assert command["spec"] is None
    assert "could not retrieve the verified" in command["reply"]


def test_not_enough_data_does_not_load(engine):
    payload = _engine_payload()
    payload["NamedPeriod"] = "Not Enough Data"
    payload["stats"] = {}
    engine["state"]["payload"] = payload
    command = tnp.build_named_period_command("santa claus rally", {}, "tok")
    assert command["spec"] is None and "enough completed" in command["reply"]


# ------------------------------------------------------------------------------------------
# View action validation
# ------------------------------------------------------------------------------------------
def test_named_period_view_spec_validation():
    ok = {"named_period": "santa_claus_rally", "market": "5", "symbol": "spx", "years": 12}
    assert tara_gateway._validate_view_spec(ok) == {
        "named_period": "santa_claus_rally", "market": "5", "symbol": "SPX", "years": 12}
    assert tara_gateway._validate_view_spec(
        {"named_period": "santa_claus_rally", "market": "5", "symbol": "SPX"})["symbol"] == "SPX"
    for bad in (
        {**ok, "named_period": "unknown_period"},
        {**ok, "named_period": "Santa_Claus_Rally"},
        {**ok, "entry_date": "2026-12-24"},
        {**ok, "days_out": 7},
        {**ok, "pe_cycle": "pe2"},
        {**ok, "years": 0},
        {**ok, "years": True},
        {**ok, "market": "14"},
        {"named_period": "santa_claus_rally", "symbol": "SPX"},
        {"named_period": "santa_claus_rally", "market": "5"},
    ):
        assert tara_gateway._validate_view_spec(bad) == {}


def test_existing_view_specs_validate_exactly_as_before():
    full = {"symbol": "msft", "market": "2", "entry_date": "2026-03-02", "days_out": 20,
            "years": 10, "pe_cycle": "consecutive"}
    assert tara_gateway._validate_view_spec(full) == {
        "symbol": "MSFT", "market": "2", "entry_date": "2026-03-02", "days_out": 20,
        "years": 10, "pe_cycle": "cons"}
    assert tara_gateway._validate_view_spec({"years": 15}) == {"years": 15}
    assert tara_gateway._validate_view_spec({"market": "2", "published_list": "My List"}) == {
        "market": "2", "published_list": "My List"}
    assert tara_gateway._validate_view_spec({"symbol": "MSFT"}) == {}


def test_model_update_view_cannot_send_named_period():
    assert "named_period" not in tara_gateway._VS_MODEL_FIELDS
    assert "lead_in" not in tara_gateway._VS_MODEL_FIELDS
    assert "lead_month" not in tara_gateway._VS_MODEL_FIELDS
    assert tara_gateway._VS_MODEL_FIELDS | {"named_period", "lead_in", "lead_month"} == tara_gateway._VS_FIELDS


def test_signed_and_observed_named_spec_cleaners():
    spec = {"named_period": "santa_claus_rally", "market": "5", "symbol": "SPX", "years": 12}
    assert chatbot._clean_signed_spec(spec) == spec
    assert chatbot._clean_signed_spec({**spec, "entry_date": "2026-12-24", "days_out": 7}) is None
    assert chatbot._clean_signed_spec({"named_period": "santa_claus_rally", "market": "5"}) is None
    assert chatbot._clean_signed_spec({**spec, "named_period": "Bad Id"}) is None
    observed = chatbot._clean_observed_view({**spec, "pe_cycle": "cons"})
    assert observed["named_period"] == "santa_claus_rally"
    # Existing views are unchanged.
    plain = {"symbol": "MSFT", "market": "2", "entry_date": "2026-03-02", "days_out": 20}
    assert chatbot._clean_signed_spec(plain) == plain
    assert "named_period" not in chatbot._clean_observed_view(plain)


@pytest.mark.tara_rewrite_off
def test_chat_route_signs_the_named_period_action(engine, monkeypatch):
    from flask import Flask, g

    monkeypatch.setattr(chatbot, "select_tara_provider",
                        lambda *a, **k: pytest.fail("named periods bypass the model"))
    monkeypatch.setattr(chatbot, "log_question", lambda *args, **kwargs: None)
    message = "santa claus rally"
    app = Flask(__name__)
    body = {"message": message, "history": [{"role": "user", "content": message}],
            "token": "browser-token", "wave_viewer": {}, "screen_context": {},
            "opportunities": []}
    with app.test_request_context("/chatbot/chat", method="POST", json=body):
        claims = {"user": "named-period-test", "user_level": "6", "roles": ["user"],
                  "lid": list(chatbot.config.level_access_hierarchy["6"]), "is_admin": False}
        g.chatbot_jwt = claims
        g.chatbot_user_id = claims["user"]
        g.chatbot_token = "verified-token"
        response = chatbot.chat.__wrapped__()

    payload = response.get_json()
    assert len(payload["actions"]) == 1
    action = payload["actions"][0]
    assert action["type"] == "set_view" and action["status"] == "validated"
    assert action["spec"] == {"named_period": "santa_claus_rally", "market": "5",
                              "symbol": "SPX", "years": 12}
    assert len(action["receipt"]) == 64 and len(action["action_manifest"]) == 64
    assert "The Santa Claus Rally starts in 14 days" in payload["reply"]
    # The loopback runs as the token the route authenticated, not the body token.
    assert engine["seen"][0]["token"] == "verified-token"


@pytest.mark.tara_rewrite_off
@pytest.mark.parametrize("message", ["santa claus rally after a down december",
                                     "how did the santa claus rally do when december was down"])
def test_chat_route_sends_a_conditioned_period_to_the_period_not_the_study(engine, monkeypatch, message):
    """Found in the dev browser 2026-12-11: the Study handoff caught "after a down december"
    before the named-period command ran."""
    from flask import Flask, g

    engine["state"]["payload"] = _conditioned_payload()

    monkeypatch.setattr(chatbot, "select_tara_provider",
                        lambda *a, **k: pytest.fail("named periods bypass the model"))
    monkeypatch.setattr(chatbot, "log_question", lambda *args, **kwargs: None)
    app = Flask(__name__)
    body = {"message": message, "history": [{"role": "user", "content": message}],
            "token": "browser-token", "wave_viewer": {}, "screen_context": {},
            "opportunities": []}
    with app.test_request_context("/chatbot/chat", method="POST", json=body):
        claims = {"user": "named-period-test", "user_level": "6", "roles": ["user"],
                  "lid": list(chatbot.config.level_access_hierarchy["6"]), "is_admin": False}
        g.chatbot_jwt = claims
        g.chatbot_user_id = claims["user"]
        g.chatbot_token = "verified-token"
        response = chatbot.chat.__wrapped__()

    payload = response.get_json()
    assert "open_study" not in payload
    assert [a["spec"].get("named_period") for a in payload["actions"]] == ["santa_claus_rally"]
    assert payload["actions"][0]["spec"].get("lead_in") == "down"


def test_capability_list_mentions_named_periods():
    text = tara_gateway.investor_guidance_response("capabilities")
    assert "<b>Named periods</b> like the Santa Claus Rally" in text
    assert text.index("100-Year Pattern") < text.index("Named periods")


# ------------------------------------------------------------------------------------------
# 100-Year Pattern wording by date
# ------------------------------------------------------------------------------------------
def _hundred_year(today):
    command = build_hundred_year_pattern_command("the 100 year pattern", today=today)
    return command, _plain(command["reply"])


def test_hundred_year_today_is_unchanged_apart_from_wording():
    today = datetime.date(2026, 12, 10)
    command, plain = _hundred_year(today)
    assert command["spec"] == hundred_year_view_spec(today)
    assert command["spec"]["entry_date"] == "2026-09-27" and command["spec"]["years"] == 24
    assert "The 2026 cycle is running now. It started Sep 27, 2026 and ends Jul 18, 2027" in plain
    assert "active on calendar day 75 of 295" in plain


def test_hundred_year_pre_election_year_while_running():
    today = datetime.date(2027, 3, 1)
    command, plain = _hundred_year(today)
    assert command["spec"]["entry_date"] == "2026-09-27"
    assert command["spec"]["years"] == 24
    assert "The 2026 cycle is running now. It started Sep 27, 2026 and ends Jul 18, 2027" in plain
    assert "excluded from the completed n=24" in plain


@pytest.mark.parametrize("today, completed", [
    (datetime.date(2027, 9, 1), 25),
    (datetime.date(2028, 5, 1), 25),
])
def test_hundred_year_between_cycles(today, completed):
    command, plain = _hundred_year(today)
    # The viewer still loads the past cycles.
    assert command["spec"] == hundred_year_view_spec(today)
    assert command["spec"]["entry_date"] == "2026-09-27"
    assert command["spec"]["years"] == completed
    assert "Next cycle The 100-Year Pattern only happens in midterm years." in plain
    assert "The last cycle ended Jul 18, 2027, and the next one starts Sep 27, 2030." in plain
    assert "running now" not in plain


# ------------------------------------------------------------------------------------------
# Phase 4: more Almanac periods, lead-in conditions, 100-Year Pattern on a security
# ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("message, period_id", [
    ("first five days", "first_five_days"),
    ("how did the first 5 days of january do", "first_five_days"),
    ("first five days indicator", "first_five_days"),
    ("january barometer", "january_barometer"),
    ("as january goes", "january_barometer"),
    ("best six months", "best_six_months"),
    ("best 6 months on the dow", "best_six_months"),
    ("the halloween indicator", "best_six_months"),
    ("halloween effect", "best_six_months"),
    ("november to april", "best_six_months"),
    ("sell in may", "worst_six_months"),
    ("should I sell in may and go away?", "worst_six_months"),
    ("worst 6 months", "worst_six_months"),
    ("may to october", "worst_six_months"),
    ("september effect", "september"),
    ("the september slump", "september"),
    ("thanksgiving trade", "thanksgiving"),
    ("thanksgiving rally", "thanksgiving"),
    ("day before and after thanksgiving", "thanksgiving"),
])
def test_recognises_the_new_periods(message, period_id):
    spec, _ = tnp.match_named_period(message)
    assert spec is not None and spec["id"] == period_id


@pytest.mark.parametrize("message", [
    "what happened in september 2024",
    "september",
    "how did SPX do in september",
    "halloween costume ideas",
    "may stocks go up",
    "thanksgiving recipes",
    "best months to buy",
    "january",
    "first five minutes of trading",
])
def test_new_periods_do_not_hijack_plain_words(message, engine):
    assert tnp.match_named_period(message) == (None, None)
    assert tnp.build_named_period_command(message, {}, "tok") is None
    assert engine["seen"] == []


@pytest.mark.parametrize("message, expected", [
    ("santa claus rally after a down december", ("down", 12)),
    ("if December was down, how did the Santa Claus Rally do?", ("down", 12)),
    ("when december is negative how did the santa rally do", ("down", 12)),
    ("santa claus rally if december was up", ("up", 12)),
    ("best six months when october was positive", ("up", 10)),
    ("best six months after october was lower", ("down", 10)),
    ("thanksgiving trade following a higher november", ("up", 11)),
    ("santa claus rally if november was down", ("down", 11)),
    ("santa claus rally if dec was down", ("down", 12)),
])
def test_lead_in_phrases(message, expected):
    direction, month, _ = tnp.parse_lead_in(message)
    assert (direction, month) == expected


@pytest.mark.parametrize("message", [
    "santa claus rally", "how did december do", "was december down", "down december",
    "if the market was down",
])
def test_no_lead_in_phrase(message):
    assert tnp.parse_lead_in(message) is None


def _conditioned_payload(*, lead_in="down", matched=2, of_total=12):
    payload = _engine_payload()
    payload["NamedPeriod"] = [
        {"year": 2018, "pct": "1.12,1.5,-0.4", "price": "1,2", "completed": True,
         "entry_trade_date": "2018-12-24", "exit_trade_date": "2019-01-03",
         "period_exit_date": "2019-01-03", "lead_in_return": -9.8},
        {"year": 2024, "pct": "-0.53,0.4,-1.1", "price": "1,2", "completed": True,
         "entry_trade_date": "2024-12-24", "exit_trade_date": "2025-01-03",
         "period_exit_date": "2025-01-03", "lead_in_return": -0.97},
    ][:matched]
    payload["stats"] = {"Trade Dir": "long", "Num Winners": "1", "Num Losers": "1",
                        "Avg Profit - All": "0.3%", "Median Profit": "0.3%"} if matched else {}
    payload["condition"] = {"lead_in": lead_in, "month": 12, "month_name": "December",
                            "matched": matched, "of_total": of_total}
    payload["request"]["lead_in"] = lead_in
    return payload


def test_lead_in_condition_asks_the_engine_and_loads_the_conditioned_view(engine):
    engine["state"]["payload"] = _conditioned_payload()
    command = tnp.build_named_period_command(
        "santa claus rally after a down december", {}, "tok", find_securities=_no_securities)
    assert engine["seen"][0]["path"] == "/NamedPeriod/5/santa_claus_rally/SPX/20"
    assert engine["seen"][0]["params"] == {"comparison_direction": "long", "lead_in": "down"}
    assert command["spec"] == {"named_period": "santa_claus_rally", "market": "5",
                               "symbol": "SPX", "years": 12, "lead_in": "down"}
    parts = command["reply"].reply_parts
    assert parts["facts"] == (
        "In the 2 of 12 years when December was down before the Santa Claus Rally "
        "(measured from November's last close to the close before it started), SPX rose in 1 "
        "and fell in 1. The average move was +0.3%. Last matching year "
        "(Dec 24, 2024 – Jan 3, 2025): -0.53%, after December's -0.97% lead-in."
    )
    assert parts["how"].endswith("Only the years when December was down are shown.")
    assert "median" not in command["reply"].lower()


def test_lead_in_condition_echo_must_match(engine):
    payload = _conditioned_payload()
    payload["request"].pop("lead_in")
    engine["state"]["payload"] = payload
    command = tnp.build_named_period_command(
        "santa claus rally after a down december", {}, "tok", find_securities=_no_securities)
    assert command["spec"] is None


def test_lead_in_condition_with_no_matching_season(engine):
    engine["state"]["payload"] = _conditioned_payload(lead_in="up", matched=0, of_total=12)
    command = tnp.build_named_period_command(
        "santa claus rally if december was up", {}, "tok", find_securities=_no_securities)
    assert command["spec"] is None
    assert command["reply"] == (
        "December was not up before the Santa Claus Rally in any of the last 12 years for "
        "SPX, so there is no result for that condition and I have not changed the chart.")


def test_another_month_conditions_on_that_whole_month(engine):
    # Owner 2026-12-11: "if November was down, how did the Santa Claus Rally do" answered
    # an unconditioned record. November is now the condition: its whole calendar month.
    payload = _conditioned_payload()
    payload["condition"].update({"month": 11, "month_name": "November", "whole_month": True})
    payload["request"]["lead_month"] = 11
    engine["state"]["payload"] = payload
    command = tnp.build_named_period_command(
        "if november was down, how did santa claus rally do", {}, "tok",
        find_securities=_no_securities)
    assert engine["seen"][0]["params"] == {"comparison_direction": "long", "lead_in": "down",
                                           "lead_month": 11}
    assert command["spec"] == {"named_period": "santa_claus_rally", "market": "5",
                               "symbol": "SPX", "years": 12, "lead_in": "down",
                               "lead_month": 11}
    facts = command["reply"].reply_parts["facts"]
    assert facts.startswith(
        "In the 2 of 12 years when November was down before the Santa Claus Rally (the whole "
        "month, from October's last close to November's last close), SPX rose in 1 and fell "
        "in 1.")
    assert "lead-in month is" not in facts


def test_another_month_echo_must_match(engine):
    payload = _conditioned_payload()
    payload["condition"].update({"month": 11, "month_name": "November", "whole_month": True})
    engine["state"]["payload"] = payload     # no lead_month echoed
    command = tnp.build_named_period_command(
        "santa claus rally if november was down", {}, "tok", find_securities=_no_securities)
    assert command["spec"] is None


def test_lead_month_view_spec_rules():
    base = {"named_period": "santa_claus_rally", "market": "5", "symbol": "SPX"}
    assert tara_gateway._validate_view_spec({**base, "lead_in": "down", "lead_month": 11})[
        "lead_month"] == 11
    assert tara_gateway._validate_view_spec({**base, "lead_month": 11}) == {}
    assert tara_gateway._validate_view_spec({**base, "lead_in": "down", "lead_month": 13}) == {}
    assert tara_gateway._validate_view_spec({"symbol": "SPX", "lead_month": 11}) == {}
    spec = {**base, "years": 12, "lead_in": "down", "lead_month": 11}
    assert chatbot._clean_signed_spec(spec) == spec


def test_condition_words_are_not_sent_to_the_security_finder(engine):
    calls = []

    def finder(text, token, view):
        calls.append(text)
        return []

    engine["state"]["payload"] = _conditioned_payload()
    tnp.build_named_period_command("santa claus rally after a down december", {}, "tok",
                                   find_securities=finder)
    assert calls == []        # nothing but the period and the condition was asked


def _window_payload(market, entry, days_out, symbol, years):
    rows = [{"year": 2020 + k, "pct": "%s,2.0,-1.0" % (1.0 if k % 2 else -0.5),
             "price": "1,2", "completed": True} for k in range(int(years))]
    return {
        "ChartData4": rows,
        "stats": {"Num Winners": str(sum(1 for r in rows if not r["pct"].startswith("-"))),
                  "Num Losers": str(sum(1 for r in rows if r["pct"].startswith("-"))),
                  "Percent Profitable": "50%", "Avg Profit - All": "0.25%",
                  "Median Profit": "0.2%", "Avg Profit": "1.0%", "Avg Loss": "-0.5%",
                  "Sharpe Ratio": "0.4", "Trade Dir": "long"},
        "request": {"market": market, "symbol": symbol, "entry_date": entry,
                    "days_out": str(days_out), "years": str(years), "pe_cycle": "cons"},
    }


@pytest.mark.parametrize("message,period_id,entry,days_out,symbol", [
    ("september effect", "september", "2026-09-01", 30, "SPX"),
    ("sell in may and go away", "worst_six_months", "2026-05-01", 184, "DJI"),
    ("best six months", "best_six_months", "2026-11-01", 181, "DJI"),
    # TradeWave has no January 1 entry: the study starts January 2 and keeps the end date.
    ("january barometer", "january_barometer", "2026-01-02", 30, "SPX"),
])
def test_calendar_period_loads_an_ordinary_date_range(monkeypatch, message, period_id, entry,
                                                      days_out, symbol):
    """Owner 2026-12-11: a calendar period is an ordinary date range, not named mode, so
    leaving it does not remove the dates and the trend chart is the normal one."""
    import tara_research
    seen = []

    def fake_loopback(path, token, **kwargs):
        seen.append(path)
        parts = path.split("/")
        assert parts[1] == "ChartData4"
        return 200, _window_payload(parts[2], parts[3], int(parts[5]) + 1, parts[4],
                                    int(parts[6]))

    monkeypatch.setattr(tara_gateway, "_loopback_json", fake_loopback)
    monkeypatch.setattr(tara_gateway, "_market_today", lambda: datetime.date(2026, 12, 11))
    monkeypatch.setattr(tara_gateway, "_symbol_max_available_years", lambda *a, **k: 40)
    monkeypatch.setattr(tara_research, "_plan", lambda token, market: {"years_cap": None})
    assert tnp.match_named_period(message)[0]["id"] == period_id
    command = tnp.build_named_period_command(message, {}, "tok",
                                             find_securities=_no_securities)
    assert seen and all(path.startswith("/ChartData4/5/%s/%s/%d/" % (entry, symbol, days_out - 1))
                        for path in seen)
    spec = command["spec"]
    assert "named_period" not in spec
    assert spec["entry_date"] == entry and spec["days_out"] == days_out
    assert spec["symbol"] == symbol and spec["market"] == "5"
    assert tara_gateway._validate_view_spec(spec) == spec


def test_calendar_period_with_a_lead_in_keeps_named_mode(engine):
    """A lead-in condition filters the seasons, which only named mode can show."""
    payload = _engine_payload(entry="2027-09-01", exit_="2027-09-30", today="2026-12-11",
                              year=2027)
    payload["request"].update({"period_id": "september", "lead_in": "down"})
    payload["condition"] = {"lead_in": "down", "matched": 2, "of_total": 3, "month": 8,
                            "month_name": "August"}
    engine["state"]["payload"] = payload
    command = tnp.build_named_period_command("september effect after a down august", {}, "tok",
                                             find_securities=_no_securities)
    assert engine["seen"][0]["path"].startswith("/NamedPeriod/5/september/")
    assert command["spec"]["named_period"] == "september"
    assert command["spec"]["lead_in"] == "down"


def test_lead_in_view_spec_validation_and_cleaners():
    spec = {"named_period": "santa_claus_rally", "market": "5", "symbol": "SPX", "years": 12,
            "lead_in": "down"}
    assert tara_gateway._validate_view_spec(spec) == spec
    assert tara_gateway._validate_view_spec({**spec, "lead_in": "flat"}) == {}
    # A lead-in exists only on a named-period view.
    assert tara_gateway._validate_view_spec(
        {"symbol": "MSFT", "market": "2", "entry_date": "2026-03-02", "days_out": 20,
         "lead_in": "down"}) == {}
    assert chatbot._clean_signed_spec(spec) == spec
    assert chatbot._clean_signed_spec({**spec, "lead_in": "flat"}) is None
    assert chatbot._clean_signed_spec(
        {"symbol": "MSFT", "market": "2", "entry_date": "2026-03-02", "days_out": 20,
         "lead_in": "down"}) is None
    assert chatbot._clean_observed_view(spec)["lead_in"] == "down"


# 100-Year Pattern on a named security (build_hundred_year_security_command).
@pytest.fixture
def nvda_chart(monkeypatch):
    monkeypatch.setattr(tara_gateway, "_resolve_question_symbol", lambda *a, **k: {
        "status": "ok", "symbol": "NVDA", "market": "11", "label": "", "name": "NVIDIA"})
    monkeypatch.setattr(tara_gateway, "_symbol_metadata_dates", lambda *a, **k: (
        datetime.date(1999, 1, 22), datetime.date(2030, 1, 1)))
    seen = {}

    def fake_chart(market, symbol, entry_date, days_out, years_value, token, *, direction):
        seen.update(entry_date=entry_date, years_value=years_value)
        count = int(years_value.split("-")[1])
        return 200, {
            "request": {"market": market, "symbol": symbol, "entry_date": entry_date,
                        "days_out": days_out, "years": count, "pe_cycle": "pe2"},
            "stats": {"Num Winners": "6", "Num Losers": "1", "Avg Profit - All": "48.2%",
                      "Median Profit": "40.1%", "Sharpe Ratio": "1.12"},
            "ChartData4": [{"year": 2002, "pct": "-20.5,5,-30", "price": "1,2"}],
        }

    monkeypatch.setattr(tara_gateway, "_chart_data4", fake_chart)
    return seen


def _nvda(today):
    command = tara_gateway.build_hundred_year_security_command(
        "100 year pattern on NVDA", {}, "tok", today=today)
    return command, _plain(command["reply"])


def test_hundred_year_security_while_the_cycle_runs(nvda_chart):
    for today in (datetime.date(2026, 12, 10), datetime.date(2027, 3, 1)):
        command, plain = _nvda(today)
        assert command["spec"] == {"market": "11", "symbol": "NVDA", "entry_date": "2026-09-27",
                                   "days_out": 295, "years": 6, "pe_cycle": "pe2"}
        assert nvda_chart["years_value"] == "pe2-6"
        assert ("The 2026 cycle is running now. It started Sep 27, 2026 and ends Jul 18, "
                "2027. I am loading NVDA from Sep 27, 2026 through Jul 18, 2027 on PE+2") in plain
        assert "NVIDIA (NVDA) was profitable in 6 of 7 completed PE+2 observations." in plain
        assert "median" not in plain.lower()


def test_hundred_year_security_between_cycles_loads_the_past_cycles(nvda_chart):
    command, plain = _nvda(datetime.date(2027, 9, 1))
    # The 2026 cycle is now completed and counted.
    assert command["spec"] == {"market": "11", "symbol": "NVDA", "entry_date": "2026-09-27",
                               "days_out": 295, "years": 7, "pe_cycle": "pe2"}
    assert nvda_chart["years_value"] == "pe2-7"
    assert ("The 100-Year Pattern only happens in midterm years. The last cycle ended "
            "Jul 18, 2027, and the next one starts Sep 27, 2030. I am loading the past cycles "
            "of NVDA (Sep 27 through Jul 18 of the following year) on PE+2") in plain
    assert "running now" not in plain and "through Jul 18, 2027 on PE+2" not in plain


def test_bare_santa_loads_the_rally_and_keeps_the_symbol(engine):
    # Owner 2026-12-11: typing only "santa" (or "santa for NVDA") means the rally.
    calls = []

    def securities(text, token, current_view):
        calls.append(text.strip())
        return [{"symbol": "NVDA", "market": "1", "name": "NVIDIA"}] if "NVDA" in text else []

    command = tnp.build_named_period_command("santa for NVDA", {}, "tok", find_securities=securities)
    assert calls == ["for NVDA"]
    assert command["spec"]["named_period"] == "santa_claus_rally"
    assert command["spec"]["symbol"] == "NVDA"
    plain = tnp.build_named_period_command("santa", {}, "tok", find_securities=securities)
    assert plain["spec"]["symbol"] == "SPX"
