"""Tara answer format A (owner-approved 2026-12-03): the parts contract and its builders.

A format-A answer is lead / facts or rows / how / what_if, up to three buttons and a
disclaimer, all plain text. The server sends them as ``reply_parts`` next to ``reply`` =
``parts_to_html(parts)``. Every number in the text must be an engine value (an engine
stat, an engine yearly row, or a count of engine rows); these tests trace each one back.
"""
import datetime
import html
import re
import sys
import time
from pathlib import Path

import jwt
import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "appserver/appserver"))
sys.path.insert(0, str(ROOT / "tests"))

import chatbot  # noqa: E402
import tara_answer_planner as planner  # noqa: E402
import tara_gateway  # noqa: E402
import tara_research as research  # noqa: E402
from tara_reply_parts import (  # noqa: E402
    MAX_BUTTONS,
    TaraReply,
    normalize_reply_parts,
    parts_matching_reply,
    parts_to_html,
    reply_with_parts,
)
import test_tara_research_engine_answers as research_tests  # noqa: E402

TEXT_KEYS = ("lead", "facts", "how", "what_if", "disclaimer")
BANNED_WORDS = re.compile(r"\b(?:median|MFE|MAE|TWR|payoff)\b", re.I)
NUMBER = re.compile(r"\d+(?:\.\d+)?")

# CL December (Dec 1 to Dec 31), 20 completed years recorded from the dev engine on
# 2026-12-03: (year, close-to-close return, upside excursion, downside excursion).
CL_ROWS = [
    (2006, -3.75, 1.14, -5.57), (2007, 7.47, 9.64, -3.91), (2008, -9.5, 1.97, -34.25),
    (2009, 1.26, 2.08, -12.48), (2010, 5.34, 6.12, -0.55), (2011, -1.37, 2.24, -7.66),
    (2012, 3.06, 3.26, -4.36), (2013, 4.9, 7.39, -0.16), (2014, -22.8, 0.46, -24.0),
    (2015, -11.49, 0.36, -18.81), (2016, 5.21, 6.76, -2.84), (2017, 3.53, 3.68, -4.28),
    (2018, -13.96, 3.07, -19.7), (2019, 8.69, 11.14, -1.06), (2020, 8.72, 10.51, -1.41),
    (2021, 14.55, 17.88, -4.76), (2022, -0.85, 1.98, -13.35), (2023, -3.25, 2.77, -8.44),
    (2024, 5.03, 5.42, -1.67), (2025, -3.2, 1.99, -7.32),
]
CL_STATS = {"Trade Dir": "long", "Num Winners": "11", "Num Losers": "9",
            "Avg Profit": "6.16%", "Avg Loss": "-7.8%", "Avg Profit - All": "-0.12%",
            "Sharpe Ratio": "-0.05"}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(planner, "_today", lambda: datetime.date(2026, 12, 3))


def cl_view(*, start="2026-12-01", days="31", live_row=None, stats=None, direction="long"):
    rows = [{"year": year, "underlying_return_pct": close, "upside_excursion_pct": up,
             "downside_excursion_pct": down} for year, close, up, down in CL_ROWS]
    rows.append(live_row or {"year": 2026, "underlying_return_pct": 0.0,
                             "upside_excursion_pct": 0.0, "downside_excursion_pct": 0.0})
    return {"symbol": "CL", "start_date": start, "days_out": days, "years": "20",
            "pe_cycle": "cons", "direction": direction, "selection_origin": "user_defined",
            "stats": dict(CL_STATS if stats is None else stats), "yearly_results": rows}


def overview(view):
    return planner.build_pattern_analysis_reply(
        "Analyze CL's current seasonal pattern", view, {}, current_year=2026)


def part_texts(parts):
    texts = [parts[key] for key in TEXT_KEYS if parts.get(key)]
    for row in parts.get("rows") or []:
        texts += [row["avg"], row["detail"]]
    return texts


def numbers_in(text):
    # Ranges such as 2006-2025 and dates such as Dec 31 are numbers too.
    return {float(value) for value in NUMBER.findall(text)}


def engine_numbers_for_view(view):
    allowed = set()
    for row in view["yearly_results"]:
        allowed.add(float(row["year"]))
        for key in ("underlying_return_pct", "upside_excursion_pct", "downside_excursion_pct"):
            allowed.add(abs(float(row[key])))
    for value in view["stats"].values():
        allowed |= {abs(number) for number in numbers_in(str(value))}
    completed = [row for row in CL_ROWS]
    allowed |= {float(len(completed)), float(sum(1 for row in completed if row[1] > 0)),
                float(sum(1 for row in completed if row[1] < 0))}
    start = datetime.date.fromisoformat(view["start_date"])
    end = start + datetime.timedelta(days=int(view["days_out"]) - 1)
    allowed |= {float(start.day), float(end.day), float(int(view["days_out"])), 2026.0}
    return allowed


# ---------------------------------------------------------------------------
# The contract
# ---------------------------------------------------------------------------

VALID = {
    "format": "A",
    "lead": "CL gained in 11 of the last 20 Decembers (2006\u20132025). Most years were wins, but the average was not a gain.",
    "facts": "Average winning December: +6.16%.",
    "how": "Each yearly bar is one December (Dec 1 to Dec 31).",
    "what_if": "If you had held CL every December from 2006 to 2025: the worst finish was -22.80% (2014).",
    "buttons": [
        {"kind": "ask", "label": "Open Trend Chart", "prompt": "open the Trend Chart"},
        {"kind": "cycle", "label": "Only midterm years, like 2026", "cycle": "pe2"},
        {"kind": "study", "label": "After a down November",
         "text": "When CL was down in November, what did CL do in December?"},
    ],
    "disclaimer": "Past results, before costs and taxes. Not a forecast.",
}


def with_changes(**changes):
    parts = {**VALID, **changes}
    return {key: value for key, value in parts.items() if value is not None}


def test_valid_parts_round_trip():
    assert normalize_reply_parts(VALID) == VALID


@pytest.mark.parametrize("parts", [
    with_changes(format="B"),
    with_changes(lead=None),
    with_changes(lead="   "),
    with_changes(disclaimer=None),
    with_changes(facts=None),                                   # no facts and no rows
    with_changes(lead="CL gained \u2014 a lot."),               # em-dash
    with_changes(how="Use <b>this</b>."),                       # HTML is not plain text
    with_changes(facts=3),
    with_changes(buttons=VALID["buttons"] + [VALID["buttons"][0]]),   # max 3
    with_changes(buttons=[{"kind": "link", "label": "x", "prompt": "y"}]),
    with_changes(buttons=[{"kind": "cycle", "label": "x", "cycle": "pe5"}]),
    with_changes(buttons=[{"kind": "ask", "label": "x"}]),
    with_changes(buttons=[{"kind": "study", "label": "x", "text": "hello there"}]),
    with_changes(buttons=[{"kind": "popup", "label": "x", "popup": "open-anything-popup"}]),
    with_changes(rows=[], rows_shown=1),
    with_changes(rows=[{"symbol": "CIEN", "avg": "+14.3%", "detail": "47-day window"}], rows_shown=2),
    with_changes(rows=[{"symbol": "<b>", "avg": "+1%", "detail": "x"}]),
])
def test_invalid_parts_fail_closed(parts):
    assert normalize_reply_parts(parts) is None
    assert reply_with_parts(parts) is None


def test_popup_buttons_use_an_existing_client_popup_id():
    parts = with_changes(buttons=[{"kind": "popup", "label": "What is Sharpe?",
                                   "popup": "open-sharpe-popup"}])
    assert normalize_reply_parts(parts)["buttons"][0]["popup"] == "open-sharpe-popup"


def test_rows_alone_satisfy_the_facts_requirement():
    rows = [{"symbol": "CIEN", "avg": "+14.3%", "detail": "47-day window · 10 of 10 years"}]
    parts = normalize_reply_parts(with_changes(facts=None, rows=rows))
    assert parts["rows_shown"] == 1


def test_html_rendering_matches_the_parts_and_uses_allowed_tags_only():
    rows = [{"symbol": "CIEN", "avg": "+14.3%", "detail": "47-day window · 10 of 10 years"}]
    parts = normalize_reply_parts(with_changes(rows=rows, rows_shown=1, lead="S&P 500 <> test"[:7]))
    rendered = parts_to_html(parts)
    assert set(re.findall(r"</?([a-z]+)", rendered)) <= {"b", "br", "div", "span"}
    assert "\n" not in rendered
    plain = html.unescape(re.sub(r"<[^>]+>", " ", rendered))
    for text in part_texts(parts):
        assert text in plain
    assert "S&amp;P" in rendered


def test_carrier_drops_parts_when_the_reply_text_changes():
    reply = reply_with_parts(VALID)
    assert isinstance(reply, TaraReply) and reply.reply_parts == VALID
    assert parts_matching_reply(reply.reply_parts, str(reply)) == VALID
    changed = reply + "<br><br>extra"
    assert getattr(changed, "reply_parts", None) is None
    assert parts_matching_reply(reply.reply_parts, changed) is None


def test_advice_question_needs_the_full_required_disclaimer_in_the_parts():
    # The short parts disclaimer is not enough for "should I buy": the floor appends
    # the required sentence. chatbot._finalize_chat_response therefore swaps the parts
    # disclaimer for the required text first, so parts and reply still match.
    question = "Should I buy CL now?"
    assert planner.is_advice_shaped_question(question)
    short = reply_with_parts(VALID)
    assert planner.ensure_required_disclaimer(question, short) != short
    full = reply_with_parts({**VALID, "disclaimer": planner.DISCLAIMER_TEXT})
    assert planner.ensure_required_disclaimer(question, full) == full


# ---------------------------------------------------------------------------
# (a) Loaded-pattern overview
# ---------------------------------------------------------------------------

def test_cl_overview_is_format_a_with_engine_values():
    view = cl_view()
    reply = overview(view)
    parts = reply.reply_parts
    assert reply == parts_to_html(parts)
    assert parts["lead"] == ("CL gained in 11 of the last 20 Decembers (2006\u20132025). "
                             "Most years were wins, but the average was not a gain.")
    assert parts["facts"] == (
        "The losing Decembers lost more than the winning ones gained. "
        "Average winning December: +6.16%. Average losing December: -7.80%. "
        "Average of all 20 Decembers: -0.12%.")
    assert parts["how"] == ("Each yearly bar is one December (Dec 1 to Dec 31). "
                            "A green bar means CL finished higher that year.")
    assert parts["what_if"] == (
        "If you had held CL every December from 2006 to 2025: the worst finish was "
        "-22.80% (2014). The deepest drop along the way was -34.25% (2008).")
    assert parts["buttons"] == [
        {"kind": "study", "label": "After a down November",
         "text": "When CL was down in November, what did CL do in December?"},
        {"kind": "cycle", "label": "Only midterm years, like 2026", "cycle": "pe2"},
        {"kind": "ask", "label": "Open Trend Chart", "prompt": "open the Trend Chart"},
    ]
    assert parts["disclaimer"] == "Past results, before costs and taxes. Not a forecast."
    words = sum(len(text.split()) for text in part_texts(parts))
    assert words <= 100


@pytest.mark.parametrize("view", [
    cl_view(),
    cl_view(start="2026-12-02", days="47"),
    cl_view(direction="short", stats={**CL_STATS, "Trade Dir": "short"}),
    cl_view(stats={}),
])
def test_overview_text_is_plain_traceable_and_jargon_free(view):
    parts = overview(view).reply_parts
    allowed = engine_numbers_for_view(view)
    for text in part_texts(parts):
        assert "\u2014" not in text
        assert not BANNED_WORDS.search(text), text
        assert "<" not in text
        for number in numbers_in(text):
            assert number in allowed, (number, text)
    assert len(parts["buttons"]) <= MAX_BUTTONS


def test_study_button_only_for_a_full_calendar_month():
    assert any(b["kind"] == "study" for b in overview(cl_view()).reply_parts["buttons"])
    for start, days in (("2026-12-02", "30"), ("2026-12-01", "30"), ("2026-12-01", "32"),
                        ("2026-11-15", "31")):
        parts = overview(cl_view(start=start, days=days)).reply_parts
        assert all(b["kind"] != "study" for b in parts["buttons"]), (start, days)
        assert "window" in parts["lead"]


def test_partial_window_names_the_exact_window():
    parts = overview(cl_view(start="2026-12-02", days="47")).reply_parts
    assert parts["lead"].startswith(
        "CL gained in 11 of the last 20 years in its Dec 2 to Jan 17 window (2006\u20132025).")
    assert parts["how"].startswith("Each yearly bar is one year's Dec 2 to Jan 17 result.")
    assert "in its Dec 2 to Jan 17 window every year from 2006 to 2025" in parts["what_if"]


def test_short_overview_uses_fell_and_shorted_wording():
    view = cl_view(direction="short", stats={**CL_STATS, "Trade Dir": "short"})
    parts = overview(view).reply_parts
    assert parts["lead"].startswith("CL fell in 9 of the last 20 Decembers")
    assert "a win for the short" in parts["how"]
    assert parts["what_if"].startswith("If you had shorted CL every December")


@pytest.mark.parametrize("view", [
    # A running current-year row is inside ChartData4's aggregates.
    cl_view(live_row={"year": 2026, "underlying_return_pct": 1.5,
                      "upside_excursion_pct": 2.0, "downside_excursion_pct": -0.5}),
    # The engine picked the other side.
    cl_view(stats={**CL_STATS, "Trade Dir": "short"}),
    # The engine's win/loss split is not this sample's.
    cl_view(stats={**CL_STATS, "Num Winners": "12", "Num Losers": "8"}),
])
def test_engine_averages_are_left_out_when_they_do_not_describe_the_sample(view):
    parts = overview(view).reply_parts
    # No engine averages: the facts line falls back to engine row values only.
    assert parts["facts"] == ("The losing Decembers lost more than the winning ones gained. "
                              "Best December: +14.55% (2021). Latest December (2025): -3.20%.")
    assert "Average" not in parts["facts"]


def test_pe_slice_never_says_the_last_n():
    view = cl_view()
    view["years"] = "pe2-5"
    view["pe_cycle"] = "pe2"
    view["yearly_results"] = [row for row in view["yearly_results"]
                              if row["year"] % 4 == 2]
    parts = overview(view).reply_parts
    assert "the last" not in parts["lead"]
    assert "midterm-year Decembers" in parts["lead"]
    assert all(b["kind"] != "cycle" for b in parts["buttons"])


def test_overview_that_asks_about_the_ai_probability_keeps_the_detailed_brief():
    view = cl_view()
    view["ai_analysis"] = {"status": "available", "mode": "pattern",
                           "full_pattern_calendar_days": 31,
                           "horizons": [{"calendar_days": 31, "win_probability": 0.62}]}
    reply = planner.build_pattern_analysis_reply(
        "Analyze this pattern and what the AI probability means", view, {}, current_year=2026)
    assert getattr(reply, "reply_parts", None) is None
    assert "AI Win Probability 62%" in reply


def test_non_overview_analysis_branches_keep_their_labelled_sections():
    reply = planner.build_pattern_analysis_reply(
        "What is the downside of this pattern?", cl_view(), {}, current_year=2026)
    assert getattr(reply, "reply_parts", None) is None
    assert 'class="tara-analysis"' in reply


# ---------------------------------------------------------------------------
# (b) Screens
# ---------------------------------------------------------------------------

engine = research_tests.engine
SCREEN = "find s&p500 stocks entering seasonaly bearish patterns this week"


def screen_numbers(command):
    allowed = {float(command["trace"].get("candidates") or 0)}
    for row in command["rows"]:
        allowed |= {float(row["wins"]), float(row["n"]), float(row["days_out"]),
                    abs(round(row["avg"], 1)), float(row["entry"].day),
                    float(datetime.date.fromisoformat(row["date"]).day)}
    return allowed


def test_screen_parts_trace_every_number_to_the_engine(engine):
    command = research_tests.ask(SCREEN)
    parts = command["reply_parts"]
    assert command["reply"] == parts_to_html(parts)
    lead_count = int(parts["lead"].split()[0])
    assert lead_count == command["trace"]["screened"]      # the detector's own count
    tables = {call["day"].day for call in engine["opplist"]}
    allowed = screen_numbers(command) | {float(lead_count), 8.0, 10.0} | {float(d) for d in tables}
    allowed |= {17.0, 22.0}             # the screened window, Nov 17 to Nov 22
    allowed.add(float(min(3, len(command["rows"]))))   # "the top 3": a row count
    for text in part_texts(parts):
        assert "\u2014" not in text and not BANNED_WORDS.search(text)
        for number in numbers_in(text.replace("S&P 500", "")):
            assert number in allowed, (number, text)
    assert len(parts.get("buttons") or []) <= MAX_BUTTONS
    best = command["rows"][0]
    assert parts["rows"][0]["avg"] == tara_gateway._fmt_pct(best["avg"])


def test_screen_lead_says_each_only_when_the_top_three_share_a_record(engine, monkeypatch):
    command = research_tests.ask(SCREEN)
    top = command["rows"][:3]
    records = {(row["wins"], row["n"]) for row in top}
    if len(records) == 1:
        assert " each fell in " in command["reply_parts"]["lead"]
    request = {"direction": "long", "year1": 10, "first": datetime.date(2026, 12, 2),
               "last": datetime.date(2026, 12, 2)}
    rows = [dict(row, wins=wins) for row, wins in zip(command["rows"][:3], (10, 9, 10))]
    parts = research._screen_parts(request, rows, 40, 8, "S&P 500", datetime.date(2026, 12, 2))
    assert parts["lead"] == "40 bullish S&P 500 patterns start Dec 2. Here are the top 3."
    assert parts["what_if"].startswith("If you had held %s for its" % rows[0]["symbol"])
    assert parts["disclaimer"] == "Research ideas, not buy advice. Past patterns may not repeat."


def test_screen_with_plan_notes_or_other_ranking_keeps_the_labelled_list(engine):
    for message in ("Top 5 Nasdaq 100 stocks by win rate next week, 10-day holds",
                    "which S&P500 stocks have the highest seasonal win rate over the next 10 days"):
        command = research_tests.ask(message)
        assert command["reply_parts"] is None
        assert 'class="tara-analysis"' in command["reply"]


def _patch_well(monkeypatch, engine):
    section = research_tests._section("user-token")
    monkeypatch.setattr(tara_gateway, "_resolve_question_symbol", lambda symbol, *a, **k: (
        {"label": "S&P 500 STOCKS", "market": "2", "name": "Welltower", "status": "ok",
         "symbol": "WELL"} if str(symbol).upper() == "WELL"
        else {"status": "not_found", "symbol": str(symbol).upper()}))
    monkeypatch.setattr(tara_gateway, "_symbol_max_available_years", lambda *a, **k: 30)

    def chart(market, symbol, entry_date, days_out, years_value, token, **params):
        engine["chart"].append({"symbol": symbol, "entry": entry_date, "days": int(days_out),
                                "years": str(years_value), "params": params})
        hit = section["chart"].get("%s|%s|%s|%s|%s|comparison_direction=short" % (
            market, symbol, entry_date, days_out, years_value))
        return (hit["status"], hit["payload"]) if hit else (None, None)

    monkeypatch.setattr(research, "_engine_chart", chart)


def test_load_button_loads_exactly_the_top_row_window(engine, monkeypatch):
    command = research_tests.ask(SCREEN)
    best = command["rows"][0]
    button = command["reply_parts"]["buttons"][0]
    assert button["kind"] == "ask" and button["label"] == "Study %s" % best["symbol"]
    # WELL is also an English word, so the prompt marks it as a ticker.
    assert button["prompt"] == "Analyze $WELL from Nov 18 to Dec 22 over the last 10 years"
    _patch_well(monkeypatch, engine)
    loaded = research_tests.ask(button["prompt"])
    assert loaded["trace"]["event"] == "research_window_study"
    # It gives the same format-A answer as "Study <symbol>" on a loaded chart.
    assert loaded["reply_parts"]["format"] == "A"
    assert loaded["reply_parts"]["lead"].startswith("%s " % best["symbol"])
    assert loaded["actions"] == [{"type": "set_view", "spec": {
        "symbol": best["symbol"], "market": "2", "entry_date": best["date"],
        "days_out": best["days_out"], "years": 10, "pe_cycle": "cons"}}]


def test_load_prompt_is_withheld_when_it_cannot_round_trip():
    row = {"symbol": "AAPL", "date": "2027-01-01", "days_out": 20}
    assert research.screen_load_prompt(row, 10, datetime.date(2026, 12, 28)) is None


# ---------------------------------------------------------------------------
# (c) Buy & Hold and (5) the chat envelope
# ---------------------------------------------------------------------------

def test_buy_hold_parts_have_no_buttons_or_numbers():
    reply = tara_gateway.investor_guidance_response("buy_hold_study")
    parts = reply.reply_parts
    assert reply == parts_to_html(parts)
    assert "buttons" not in parts
    for text in part_texts(parts):
        assert not re.search(r"\d", text.replace("Jan 1 to Jan 1", ""))


chat_app = research_tests.chat_app


def _post(app, message, view=None, history=None):
    token = jwt.encode({"user": "research-user", "user_level": "6", "aud": "tw2-appserver",
                        "iss": "tw2-web", "exp": int(time.time()) + 300},
                       app.config["SECRET_KEY"], algorithm="HS256")
    response = app.test_client().post("/chatbot/chat", json={
        "token": token, "message": message,
        "history": (history or []) + [{"role": "user", "content": message}],
        "wave_viewer": view or {}, "opportunities": [], "opp_table_market": "2"})
    assert response.status_code == 200
    return response.get_json()


def test_chat_response_carries_parts_that_match_the_reply(chat_app):
    payload = _post(chat_app, SCREEN)
    assert payload["reply"] == parts_to_html(payload["reply_parts"])
    payload = _post(chat_app, "Show me the Buy & Hold workflow for long-term investors")
    assert payload["reply"] == parts_to_html(payload["reply_parts"])
    assert "Buy & Hold shows how a stock did" in payload["reply_parts"]["lead"]


def test_chat_overview_sends_parts(chat_app):
    payload = _post(chat_app, "Analyze CL's current seasonal pattern", view=cl_view())
    assert payload["reply_parts"]["lead"].startswith("CL gained in 11 of the last 20 Decembers")
    assert payload["reply"] == parts_to_html(payload["reply_parts"])


def test_chat_load_button_prompt_loads_the_row(chat_app, engine, monkeypatch):
    prompt = _post(chat_app, SCREEN)["reply_parts"]["buttons"][0]["prompt"]
    _patch_well(monkeypatch, engine)
    payload = _post(chat_app, prompt)
    specs = [action["spec"] for action in payload["actions"]]
    assert [(s["symbol"], s["entry_date"], s["days_out"], s["years"]) for s in specs] == [
        ("WELL", "2026-11-18", 35, 10)]


def test_finalize_drops_parts_when_post_processing_changed_the_reply(chat_app):
    reply = reply_with_parts(VALID)
    with chat_app.test_request_context():
        kept = chatbot._finalize_chat_response(
            "u1", "t1", "hello", reply, {}, protocol_trace=[]).get_json()
        changed = chatbot._finalize_chat_response(
            "u1", "t2", "hello", reply + "<br><br>A lead the model added.", {},
            reply_parts=reply.reply_parts, protocol_trace=[]).get_json()
    assert kept["reply_parts"] == VALID and kept["reply"] == str(reply)
    assert "reply_parts" not in changed


def test_every_year_a_win_reads_plainly():
    from tara_answer_planner import build_pattern_overview_parts, canonical_pattern_facts

    rets = [5.88, 9.1, 14.2, 20.3, 11.0, 16.4, 12.5, 18.9, 15.2, 17.6]
    view = {
        "symbol": "CIEN", "start_date": "2026-12-03", "days_out": "46", "years": "10",
        "pe_cycle": "cons", "direction": "long",
        "stats": {"Trade Dir": "long", "Num Winners": "10", "Num Losers": "0",
                  "Avg Profit": "14.11%", "Avg Profit - All": "14.11%", "Avg Loss": "0%"},
        "yearly_results": [{"year": 2016 + i, "underlying_return_pct": r,
                            "upside_excursion_pct": r + 3, "downside_excursion_pct": -2.0}
                           for i, r in enumerate(rets)],
    }
    import datetime
    parts = build_pattern_overview_parts(canonical_pattern_facts(view, current_year=2026), view)
    text = " ".join([parts["lead"], parts["facts"], parts.get("what_if", "")])
    assert "gained in each of the last 10 years" in parts["lead"]
    assert "Every year was a win" not in text and "10 of the last 10" not in text
    assert "Average winning year" not in text and "Average of all 10 years: +14.11%." in text
    assert "the smallest gain was +5.88% (2016)." in text and "worst finish" not in text


def test_screen_lead_never_doubles_each():
    import tara_research
    import inspect
    source = inspect.getsource(tara_research._screen_parts)
    assert '"all" if wins == n else "each"' in source


def test_short_all_years_follow_ups_are_full_history_commands():
    from tara_answer_planner import _FULL_HISTORY_COMMAND_PATTERN as pattern

    for text in ("how about all the data", "what about max years?", "all years",
                 "as far back as possible", "show me the full history"):
        assert pattern.search(text), text
    for text in ("all the data for this table looks wrong", "what is all the data based on",
                 "how did it do in all years with a loss"):
        assert not pattern.search(text), text


def test_full_history_load_answers_with_the_window_study(monkeypatch):
    import datetime
    from flask import Flask
    import chatbot

    seen = {}

    def fake_study(prompt, view, token, **kwargs):
        seen.update(prompt=prompt, securities=kwargs.get("securities"))
        return {"reply": "<div>study</div>", "reply_parts": {"format": "A"},
                "actions": [{"type": "set_view", "spec": {}}]}

    monkeypatch.setattr(chatbot, "build_window_study_command", fake_study)
    monkeypatch.setattr(chatbot, "_market_today", lambda: datetime.date(2026, 12, 3))
    with Flask(__name__).test_request_context("/"):
        study = chatbot._full_history_study(
            {"symbol": "CIEN", "market": "2", "entry_date": "2026-12-03", "days_out": 46,
             "years": 23}, "token")
    assert study["reply_parts"] == {"format": "A"}
    assert seen["prompt"] == "Analyze CIEN from Dec 3 to Jan 17 over the last 23 years"
    assert seen["securities"] == [{"symbol": "CIEN", "market": "2", "name": ""}]


def test_every_verdict_kind_has_text_in_both_answer_styles():
    import inspect
    import re
    import tara_answer_planner as planner

    kinds = set(re.findall(r'return "([a-z_]+)"', inspect.getsource(planner._analysis_verdict_kind)))
    kinds |= set(re.findall(r'"([a-z_]+)" if not', inspect.getsource(planner._analysis_verdict_kind)))
    kinds |= set(re.findall(r'else "([a-z_]+)"', inspect.getsource(planner._analysis_verdict_kind)))
    assert kinds <= set(planner._ANALYSIS_VERDICT_TEXT) and kinds <= set(planner._FORMAT_A_VERDICT_TEXT)
    assert {"no_losses_flat", "frequent_bigger_losses"} <= kinds
