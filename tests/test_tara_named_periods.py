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
])
def test_recognises_period_names_and_aliases(message):
    spec, match = tnp.match_named_period(message)
    assert spec is not None and spec["id"] == "santa_claus_rally"
    assert match is not None


@pytest.mark.parametrize("message", [
    "christmas gift ideas",
    "santa",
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
        "SPX rose in 7 of the last 12 seasons and fell in 5. Average -0.04%, median +0.21%. "
        "Last season (Dec 24, 2025 – Jan 5, 2026): +0.7%."
    )
    assert parts["how"] == (
        "The last 5 trading days of December and the first 2 trading days of January, "
        "7 trading days in all (Yale and Jeffrey Hirsch, Stock Trader's Almanac). "
        "Each bar is one season, measured on its own trading days."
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
    assert parts["facts"].endswith("This season so far: +0.31% through Dec 28, 2026.")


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
    assert tara_gateway._VS_MODEL_FIELDS | {"named_period"} == tara_gateway._VS_FIELDS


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
