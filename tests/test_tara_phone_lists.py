"""Phone lists: short rows that load their exact pattern with one tap, and fitting cards.

Owner (2026-12-05): a list answer on a phone ended "Want me to pull one up? Tap the
chart above once it loads." (nothing was loading), its rows wrapped to three lines, and
the cards under it were about the chart behind the sheet. A tap must load the exact
pattern through the validated set_view path, never straight from the browser.
"""

import datetime
import json
import re
import sys
import time
from pathlib import Path

import jwt
import pytest
from flask import Flask, g

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "appserver/appserver"))

import chatbot  # noqa: E402
import tara_gateway as tg  # noqa: E402
import tara_phone_surface as phone  # noqa: E402
import tara_research as research  # noqa: E402
from tara_reply_parts import normalize_reply_parts  # noqa: E402

TODAY = datetime.date(2026, 12, 5)
EM_DASH = chr(0x2014)


def _card(symbol="BRF-PA", market="13", direction="long", entry="2026-12-06", days=44,
          wins=10, n=10, avg=7.0, sharpe=4.31, years=10):
    return {
        "symbol": symbol, "direction": direction,
        "headline": "%s %s - enter ~Dec 6, hold %dd. Won %d/%d years, avg %+.1f%%, Sharpe %.1f."
                    % (symbol, direction, days, wins, n, avg, sharpe),
        "market": {"id": market, "name": "M"},
        "setup": {"entry_date": entry, "hold_days": days},
        "stats": {"avg_return_pct": avg, "historical_win_rate": wins / n,
                  "sharpe_ratio": sharpe, "years": years},
    }


CARDS = [
    _card(),
    _card("FTS-PK", "13", "long", "2026-12-05", 50, 10, 10, 5.3, 4.20),
    _card("TRYPLN", "8", "short", "2026-12-07", 173, 10, 10, 12.1, 3.67),
]


def _prompt_for(row):
    return research.exact_setup_prompt(
        row["symbol"], row["entry_date"], row["days_out"], row.get("years"), TODAY,
        pe_cycle=row.get("pe_cycle") or "cons")


def _registered(cards=CARDS, lookback=10):
    """Run the gateway's own list renderer inside a request and return (lines, rows)."""
    app = Flask(__name__)
    with app.test_request_context("/"):
        out = {"cards": [dict(card) for card in cards], "lookback": {"years": lookback}}
        rendered = []
        tg._register_rendered_list(out, rendered)
        return rendered[0], dict(g.tara_setup_rows["rows"])


# ---------------------------------------------------------------------------
# The exact setup behind an engine row
# ---------------------------------------------------------------------------

def test_every_engine_row_keeps_its_exact_setup_for_the_request():
    lines, rows = _registered()
    assert len(lines) == 3 and set(rows) == set(lines)
    first = rows[lines[0]]
    assert lines[0] == ("1. <b>BRF-PA</b> long - Dec 6 to Jan 18 (44 days); profitable in "
                        "10 of 10 years; avg return +7.0%; Sharpe 4.31 [Toronto Stocks]")
    assert {key: first[key] for key in ("rank", "symbol", "market", "direction", "entry_date",
                                        "days_out", "end_date", "wins", "n", "avg", "sharpe",
                                        "years", "pe_cycle")} == {
        "rank": 1, "symbol": "BRF-PA", "market": "13", "direction": "long",
        "entry_date": "2026-12-06", "days_out": 44, "end_date": "2027-01-18", "wins": 10,
        "n": 10, "avg": 7.0, "sharpe": "4.31", "years": 10, "pe_cycle": "cons"}
    assert rows[lines[2]]["direction"] == "short" and rows[lines[2]]["market"] == "8"


def test_a_card_without_an_exact_setup_is_not_loadable():
    assert tg.setup_row_data({"symbol": "AAPL", "market": {"id": "2"}}) is None
    assert tg.setup_row_data(_card(market="14")) is None            # a removed market id
    assert tg.setup_row_data(_card(symbol="")) is None
    assert tg.setup_row_data(_card(symbol="<i>x</i>"))["symbol"] == "IXI"   # markup never survives
    assert tg.setup_row_data(None) is None
    pick = dict(_card("LUV", "2", "short", "2026-12-04", 20), stats={"years": "pe2-10"})
    data = tg.setup_row_data(pick)
    assert data["pe_cycle"] == "pe2" and data["years"] == 10


def test_a_table_scan_row_with_no_stated_lookback_uses_its_own_completed_years():
    card = _card("MPWR", "2", "long", "2026-12-06", 246, 12, 12, 32.2, 1.60, years=None)
    del card["stats"]["years"]
    lines, rows = _registered([card, _card("PGR", "2", years=None)], lookback=None)
    assert rows[lines[0]]["years"] == 12 and rows[lines[1]]["years"] == 10
    assert research.exact_setup_prompt("MPWR", "2026-12-06", 246, 12, TODAY) == (
        "Analyze MPWR from Dec 6 to Aug 8 over the last 12 years")


def test_the_compare_report_pointer_is_marked_desktop_only_on_a_phone():
    reply = ("I am loading AAPL in the Wave Viewer; open Analysis, then Compare Symbols, "
             "for the full report.")
    # Reworded in the sentence itself: no instruction to open a menu the phone does not have.
    assert phone.phone_surface_reply(reply)[0] == (
        "I am loading AAPL on the chart above. The full Compare Symbols report is on the "
        "desktop app.")


def test_nothing_is_recorded_outside_a_request():
    rendered = []
    tg._register_rendered_list({"cards": [dict(card) for card in CARDS]}, rendered)   # no crash
    assert len(rendered[0]) == 3


# ---------------------------------------------------------------------------
# The phone row
# ---------------------------------------------------------------------------

def test_phone_rows_are_two_short_lines_with_the_engine_numbers():
    lines, rows = _registered()
    reply = "Top 3 setups entering now.<br><br>" + "<br>".join(lines) + "<br><br>Want me to pull one up?"
    out, used = phone.phone_list_reply(reply, rows, _prompt_for)
    assert [row["symbol"] for row in used] == ["BRF-PA", "FTS-PK", "TRYPLN"]
    assert out.count('class="tara-row tara-row-tap"') == 3
    assert ('<span class="tara-row-top"><b>1. BRF-PA</b> long · Dec 6 – Jan 18 (44 days)</span>'
            '<span class="tara-row-stats">10/10 yrs · avg +7.0% · Sharpe 4.31</span>'
            '<span class="tara-row-market">Toronto Stocks</span>') in out
    # A short row keeps the engine's meaning: the stock fell, the figure is the short side.
    assert "fell 10/10 yrs · short avg +12.1% · Sharpe 3.67" in out
    # No line of a row is long enough to wrap twice on a 390px sheet.
    for text in re.findall(r'<span class="tara-row-(?:top|stats)">(.*?)</span>', out):
        assert len(re.sub(r"<[^>]*>", "", text)) <= 48, text
    assert EM_DASH not in out and "; " not in out.split("tara-row-hint")[0].split("now.")[1]


def test_no_engine_number_is_lost_or_changed_on_the_phone():
    lines, rows = _registered()
    for line in lines:
        out, _used = phone.phone_list_reply(line, rows, _prompt_for)
        visible = re.sub(r"<[^>]*>", " ", out.split('<div class="tara-row-hint">')[0])
        numbers = lambda text: sorted(re.findall(r"[+-]?\d+(?:\.\d+)?", text))
        assert numbers(visible) == numbers(re.sub(r"<[^>]*>", " ", line))


def test_each_row_carries_exactly_its_own_setup_and_a_prompt_that_reads_back():
    lines, rows = _registered()
    out, used = phone.phone_list_reply("<br>".join(lines), rows, _prompt_for)
    for row in used:
        tag = re.search(r'<div class="tara-row tara-row-tap" data-tara-row="%d"[^>]*>' % row["rank"], out).group(0)
        assert 'data-symbol="%s"' % row["symbol"] in tag and 'data-market="%s"' % row["market"] in tag
        assert 'data-entry="%s"' % row["entry_date"] in tag and 'data-days="%d"' % row["days_out"] in tag
        assert 'data-years="10"' in tag and 'data-pe="cons"' in tag
        assert 'data-prompt="%s"' % row["prompt"] in tag
        assert phone.row_load_payload(row) == {
            "symbol": row["symbol"], "market": row["market"], "entry_date": row["entry_date"],
            "days_out": row["days_out"], "pe_cycle": "cons", "years": 10}
    assert used[0]["prompt"] == "Analyze BRF-PA from Dec 6 to Jan 18 over the last 10 years"


def test_the_load_offer_becomes_a_tap_hint_and_the_false_chart_line_goes():
    lines, rows = _registered()
    reply = ("Top 3.<br><br>" + "<br>".join(lines)
             + "<br><br>Want me to pull one up? Tap the chart above once it loads.")
    out, _used = phone.phone_list_reply(reply, rows, _prompt_for)
    out = phone.phone_no_action_cleanup(out)
    assert out.endswith('<div class="tara-row-hint">%s</div>' % phone.LIST_TAP_HINT)
    assert "pull one up" not in out and "once it loads" not in out and "Tap the chart" not in out


@pytest.mark.parametrize("reply, kept", [
    ("AAPL rose in 8 of 10 years.<br>Tap the chart above once it loads.", "AAPL rose in 8 of 10 years."),
    ("LUV fell in 10 of 10 years. It will show when the chart loads.", "LUV fell in 10 of 10 years."),
    ("LUV fell in 10 of 10 years, average +7.7%.", "LUV fell in 10 of 10 years, average +7.7%."),
    ("Tap the X to see the table.", "Tap the X to see the table."),
])
def test_only_a_sentence_about_a_chart_that_is_not_loading_is_removed(reply, kept):
    assert phone.phone_no_action_cleanup(reply) == kept


def test_a_row_the_model_typed_or_changed_is_left_alone():
    lines, rows = _registered()
    typed = lines[0].replace("+7.0%", "+9.9%")
    out, used = phone.phone_list_reply("List:<br>" + typed + "<br>" + lines[1], rows, _prompt_for)
    assert [row["symbol"] for row in used] == ["FTS-PK"]
    assert typed in out
    assert phone.phone_list_reply("No list here.", rows, _prompt_for) == ("No list here.", [])
    assert phone.phone_list_reply("x", None, _prompt_for) == ("x", [])


def test_a_row_that_cannot_round_trip_is_shown_but_not_tappable():
    lines, rows = _registered([_card(entry="2026-01-01", days=30), _card("FTS-PK", entry="2026-12-05")])
    out, used = phone.phone_list_reply("<br>".join(lines), rows, _prompt_for)
    assert used[0]["prompt"] is None and used[1]["prompt"]
    assert out.count("data-tara-row=") == 1
    assert out.count('<div class="tara-row') == 2 + 1          # two rows and the hint


# ---------------------------------------------------------------------------
# Cards that fit the answer
# ---------------------------------------------------------------------------

def test_list_cards_load_the_first_row_compare_the_top_and_offer_the_other_side():
    lines, rows = _registered()
    _out, used = phone.phone_list_reply("<br>".join(lines), rows, _prompt_for)
    chips = phone.phone_list_suggestions(used)
    assert [chip["label"] for chip in chips] == ["Load #1", "Compare top 3", "Only long setups"]
    assert chips[0]["row"] == phone.row_load_payload(used[0]) and chips[0]["prompt"] == used[0]["prompt"]
    assert chips[1]["prompt"] == "Compare BRF-PA, FTS-PK and TRYPLN" and "row" not in chips[1]
    assert all(len(chip["label"]) <= 18 for chip in chips)
    all_long = phone.phone_list_suggestions(used[:2])
    assert [chip["label"] for chip in all_long] == ["Load #1", "Compare top 2", "Short setups"]


def test_pick_and_compare_answers_get_load_cards_for_the_setups_they_name():
    cards = {"LUV": tg.setup_row_data(_card("LUV", "2", "short", "2026-12-04", 20)),
             "MSFT": tg.setup_row_data(_card("MSFT", "2", "long", "2026-12-08", 30)),
             "AAPL": tg.setup_row_data(_card("AAPL", "2", "long", "2026-12-08", 30))}
    view = {"symbol": "AAPL", "start_date": "2026-12-08", "days_out": 30}
    chips = phone.phone_card_suggestions(
        cards, "<b>AAPL</b>: won 4 of 10. MSFT: won 4 of 10. LUVX is another ticker.", view, _prompt_for)
    # AAPL is already on the chart; LUV is not named as a whole word.
    assert [chip["label"] for chip in chips] == ["Load MSFT"]
    assert chips[0]["row"]["symbol"] == "MSFT" and chips[0]["row"]["market"] == "2"
    assert phone.phone_card_suggestions(cards, "Today's pick is LUV short.", view, _prompt_for)[0]["label"] == "Load LUV"
    assert phone.phone_card_suggestions(None, "LUV", view, _prompt_for) == []


# ---------------------------------------------------------------------------
# The prompt that reads back as the exact setup
# ---------------------------------------------------------------------------

def test_exact_setup_prompt_round_trips_for_tickers_the_wording_cannot_name():
    assert research.exact_setup_prompt("BRF-PA", "2026-12-06", 44, 10, TODAY) == (
        "Analyze BRF-PA from Dec 6 to Jan 18 over the last 10 years")
    midterm = research.exact_setup_prompt("LUV", "2026-12-04", 20, None, TODAY, pe_cycle="pe2")
    assert midterm == "Analyze LUV from Dec 4 to Dec 23 in midterm years"
    assert research._pe_cycle(midterm) == "pe2"
    for bad in (("AAPL", "2026-01-01", 30, 10), ("AAPL", "2026-12-06", 44, None),
                ("AAPL", "not-a-date", 44, 10), ("AAPL", "2026-12-06", 44, 0)):
        assert research.exact_setup_prompt(*bad, TODAY) is None
    assert research.exact_setup_prompt("AAPL", "2026-12-06", 44, 10, TODAY, pe_cycle="pe9") is None


# ---------------------------------------------------------------------------
# A tapped row is validated, then loaded by the engine study
# ---------------------------------------------------------------------------

ROW = {"symbol": "BRF-PA", "market": "13", "entry_date": "2026-12-06", "days_out": 44,
       "years": 10, "pe_cycle": "cons"}


def test_row_load_accepts_only_an_exact_well_formed_setup():
    assert chatbot._clean_row_load(dict(ROW)) == ROW
    assert chatbot._clean_row_load({**ROW, "pe_cycle": "consecutive"}) == ROW
    midterm = {key: value for key, value in ROW.items() if key != "years"}
    assert chatbot._clean_row_load({**midterm, "pe_cycle": "pe2"})["pe_cycle"] == "pe2"
    for bad in (
        None, "BRF-PA", [], {},
        {**ROW, "bottom_slide": "wave_stats"},          # not a setup field
        {**ROW, "direction": "long"},
        {**ROW, "market": "14"}, {**ROW, "market": "99"},
        {**ROW, "symbol": "A B"}, {**ROW, "symbol": "<script>"},
        {**ROW, "entry_date": "2026-13-40"}, {**ROW, "days_out": 0}, {**ROW, "days_out": "44"},
        {**ROW, "years": 0}, {**ROW, "pe_cycle": "pe9"},
        {key: value for key, value in ROW.items() if key != "years"},   # cons needs a lookback
        {key: value for key, value in ROW.items() if key != "market"},
        {key: value for key, value in ROW.items() if key != "entry_date"},
    ):
        assert chatbot._clean_row_load(bad) is None, bad


@pytest.fixture
def app(tmp_path, monkeypatch):
    flask_app = Flask(__name__)
    flask_app.config["SECRET_KEY"] = "tara-test-secret-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
    flask_app.register_blueprint(chatbot.chatbot_bp, url_prefix="/chatbot")
    monkeypatch.setattr(chatbot, "ACTION_AUDIT_LOG", str(tmp_path / "actions.jsonl"))
    monkeypatch.setattr(chatbot, "QUESTION_LOG", str(tmp_path / "questions.jsonl"))
    monkeypatch.setattr(chatbot, "TARA_TOOLS_ENABLED", True)
    monkeypatch.setattr(chatbot, "select_tara_provider", lambda *a, **k: "anthropic")
    monkeypatch.setattr(chatbot, "_market_today", lambda: TODAY)

    def no_model(*args, **kwargs):
        pytest.fail("a row load reached the model")

    monkeypatch.setattr(chatbot, "run_chat_with_tools", no_model)
    monkeypatch.setattr(chatbot, "run_chat_with_openai_tools", no_model)
    return flask_app


def _post(flask_app, message, *, level="6", surface="phone", **extra):
    token = jwt.encode(
        {"user": "phone-user", "user_level": level, "aud": "tw2-appserver", "iss": "tw2-web",
         "exp": int(time.time()) + 300}, flask_app.config["SECRET_KEY"], algorithm="HS256")
    body = {"token": token, "message": message,
            "history": [{"role": "user", "content": message}],
            "wave_viewer": {"market": "2", "symbol": "AAPL", "start_date": "2026-12-08",
                            "entry_date": "2026-12-08", "days_out": 30, "years": 10,
                            "pe_cycle": "cons", "direction": "long", "view_ready": True},
            "opportunities": [], "screen_context": {}, **extra}
    if surface:
        body["surface"] = surface
        body["screen_context"] = {"device": "phone", "phone_page": "bar_chart"}
    response = flask_app.test_client().post("/chatbot/chat", json=body)
    assert response.status_code == 200
    return response.get_json()


def _study(spec, reply="<b>BRF-PA</b> was profitable in 10 of 10 completed years."):
    seen = []

    def build(prompt, current_view, user_token, **kwargs):
        seen.append({"prompt": prompt, **kwargs})
        return {"reply": reply, "actions": [{"type": "set_view", "spec": spec}],
                "trace": {}, "reply_parts": None}

    return build, seen


LOADED_SPEC = {"symbol": "BRF-PA", "market": "13", "entry_date": "2026-12-06", "days_out": 44,
               "years": 10, "pe_cycle": "cons"}
PROMPT = "Analyze BRF-PA from Dec 6 to Jan 18 over the last 10 years"


@pytest.mark.parametrize("surface", ["phone", None])
def test_a_tapped_row_loads_its_exact_setup_through_the_signed_action(app, monkeypatch, surface):
    build, seen = _study(dict(LOADED_SPEC))
    monkeypatch.setattr(chatbot, "build_window_study_command", build)
    body = _post(app, PROMPT, surface=surface, row_load=dict(ROW))
    # The security is pinned to the row's symbol AND market; the wording carries the window.
    assert seen == [{"prompt": PROMPT, "today": TODAY, "years_cap": seen[0]["years_cap"],
                     "securities": [{"symbol": "BRF-PA", "market": "13", "name": ""}]}]
    assert [action["spec"] for action in body["actions"]] == [LOADED_SPEC]
    action = body["actions"][0]
    assert action["type"] == "set_view" and action["status"] == "validated"
    assert len(action["receipt"]) == 64 and len(action["action_manifest"]) == 64
    assert "10 of 10 completed years" in body["reply"]
    row = json.loads(open(chatbot.QUESTION_LOG, encoding="utf-8").readlines()[-1])
    assert row["protocol_trace"][0] == {"event": "row_load", "symbol": "BRF-PA", "market": "13",
                                        "action_queued": True}


def test_a_study_that_returns_another_setup_is_never_loaded_for_the_tap(app, monkeypatch):
    # The engine study is the authority. If it answers for a different window or market,
    # the tap is answered as the typed question instead (here: the model path).
    for wrong in ({**LOADED_SPEC, "market": "2"}, {**LOADED_SPEC, "days_out": 45},
                  {**LOADED_SPEC, "entry_date": "2026-12-07"}, {**LOADED_SPEC, "symbol": "FTS-PK"}):
        build, _seen = _study(wrong)
        monkeypatch.setattr(chatbot, "build_window_study_command", build)
        assert chatbot._exact_setup_study(dict(ROW), "token") is None


def test_a_row_outside_the_plan_is_refused_before_the_engine_is_asked(app, monkeypatch):
    def never(*args, **kwargs):
        pytest.fail("the engine was asked for a market outside the plan")

    monkeypatch.setattr(chatbot, "build_window_study_command", never)
    body = _post(app, PROMPT, level="1", row_load=dict(ROW))       # Explorer: DOW 30 only
    assert body["actions"] == []
    assert "is not included in your plan" in body["reply"] and "tradewave.ai/pricing" in body["reply"]
    row = json.loads(open(chatbot.QUESTION_LOG, encoding="utf-8").readlines()[-1])
    assert row["protocol_trace"][0]["boundary"] == "market_not_in_plan"


def test_a_malformed_row_is_ignored_and_the_message_is_answered_as_typed(app, monkeypatch):
    monkeypatch.setattr(chatbot, "build_window_study_command",
                        lambda *a, **k: pytest.fail("a malformed row reached the row loader"))
    monkeypatch.setattr(chatbot, "run_chat_with_tools",
                        lambda *a, **k: ("AAPL rose in 8 of 10 years.", []))
    body = _post(app, "how strong is this?", row_load={**ROW, "market": "99"})
    assert body["reply"].startswith("AAPL rose in 8 of 10 years.") and body["actions"] == []


# ---------------------------------------------------------------------------
# The whole answer through the endpoint
# ---------------------------------------------------------------------------

def _scan_turn(monkeypatch, closing):
    lines = []

    def model(*args, **kwargs):
        rendered = []
        tg._register_rendered_list(
            {"cards": [dict(card) for card in CARDS], "lookback": {"years": 10}}, rendered)
        lines.extend(rendered[0])
        return ("Top 3 setups entering now, ranked by Sharpe.<br><br>"
                + "<br>".join(rendered[0]) + "<br><br>" + closing, [])

    monkeypatch.setattr(chatbot, "run_chat_with_tools", model)
    return lines


def test_phone_list_answer_has_tappable_rows_a_true_last_line_and_fitting_cards(app, monkeypatch):
    _scan_turn(monkeypatch, "Want me to pull one up? Tap the chart above once it loads.")
    body = _post(app, "what's best today?")
    reply = body["reply"]
    assert reply.count("data-tara-row=") == 3
    assert "10/10 yrs · avg +7.0% · Sharpe 4.31" in reply
    assert "profitable in 10 of 10 years" not in reply           # the desktop wording is gone
    assert reply.endswith('<div class="tara-row-hint">%s</div>' % phone.LIST_TAP_HINT)
    assert "once it loads" not in reply and "pull one up" not in reply
    assert body["suggestions_exact"] is True
    assert [chip["label"] for chip in body["suggestions"]] == [
        "Load #1", "Compare top 3", "Only long setups"]
    assert body["suggestions"][0]["row"] == ROW
    assert body["actions"] == []


def test_desktop_list_answer_is_the_engine_text_exactly_as_before(app, monkeypatch):
    lines = _scan_turn(monkeypatch, "Want me to pull one up?")
    body = _post(app, "what's best today?", surface=None)
    for line in lines:
        assert line in body["reply"]
    assert "tara-row" not in body["reply"] and "Tap a row" not in body["reply"]
    assert body["reply"].rstrip().endswith("Want me to pull one up?")
    assert "suggestions_exact" not in body
    assert all("row" not in chip for chip in body["suggestions"])


def test_phone_rules_forbid_the_false_chart_line():
    rules = phone.PHONE_RULES + phone.PHONE_FINAL_CHECK
    assert "ONLY in a turn where you called update_view" in rules
    assert "never say 'once it loads'" in rules
    assert "do not offer to pull one up" in rules
    assert "Never say 'tap the chart' or 'once it loads' unless you called update_view" in rules
    assert EM_DASH not in rules


# ---------------------------------------------------------------------------
# Format-A screen rows carry their own load prompt (both surfaces)
# ---------------------------------------------------------------------------

def test_a_format_a_row_may_carry_a_plain_text_load_prompt():
    parts = {"format": "A", "lead": "12 bullish patterns start this week.",
             "rows": [{"symbol": "CIEN", "avg": "+13.40%", "detail": "40-day window",
                       "prompt": "Analyze CIEN from Dec 6 to Jan 14 over the last 10 years"},
                      {"symbol": "RGLD", "avg": "+13.80%", "detail": "165-day window"}],
             "disclaimer": "Research ideas, not advice."}
    clean = normalize_reply_parts(parts)
    assert clean["rows"][0]["prompt"].startswith("Analyze CIEN") and "prompt" not in clean["rows"][1]
    parts["rows"][0]["prompt"] = "<img src=x onerror=alert(1)>"
    assert normalize_reply_parts(parts) is None


# ---------------------------------------------------------------------------
# A date-locked plan may load every date today's opportunity table shows
# ---------------------------------------------------------------------------

SATURDAY = datetime.date(2026, 12, 5)
WEDNESDAY = datetime.date(2026, 12, 9)


def _locked_market(flask_app):
    with flask_app.test_request_context("/"):
        g.chatbot_jwt = {"user": "free-user", "user_level": "1"}
        return sorted(tg._plan_scope()["date_locked"], key=int)[0]


def _lock_verdict(flask_app, monkeypatch, today, entry, market, level="1"):
    monkeypatch.setattr(tg, "_market_today", lambda: today)
    with flask_app.test_request_context("/"):
        g.chatbot_jwt = {"user": "free-user", "user_level": level}
        return tg._date_lock_rejects_view(
            {"symbol": "AAPL", "market": market, "entry_date": entry, "days_out": 30},
            None, market, None)


def test_weekend_rows_are_not_a_paywall_for_a_date_locked_plan(app, monkeypatch):
    market = _locked_market(app)
    # Saturday's table shows Sat, Sun and Mon; the engine loads all three for a free user.
    for entry in ("2026-12-05", "2026-12-06", "2026-12-07"):
        assert _lock_verdict(app, monkeypatch, SATURDAY, entry, market) is None, entry
    for entry in ("2026-12-04", "2026-12-08", "2027-12-05"):
        assert "locked to today" in _lock_verdict(app, monkeypatch, SATURDAY, entry, market)
    # A weekday table shows only that day.
    assert _lock_verdict(app, monkeypatch, WEDNESDAY, "2026-12-09", market) is None
    assert _lock_verdict(app, monkeypatch, WEDNESDAY, "2026-12-10", market)
    # A paid plan has no lock at all.
    assert _lock_verdict(app, monkeypatch, WEDNESDAY, "2026-03-01", market, level="6") is None


def test_the_chat_lock_and_the_engine_lock_are_the_same_rule(app, monkeypatch):
    from opportunity_table_target import locked_chart_start_date, opportunity_window_dates

    market = _locked_market(app)
    for today in (SATURDAY, datetime.date(2026, 12, 6), datetime.date(2026, 12, 7), WEDNESDAY,
                  datetime.date(2026, 12, 25), datetime.date(2027, 1, 1)):
        for offset in range(-4, 6):
            entry = (today + datetime.timedelta(days=offset)).isoformat()
            engine_allows = locked_chart_start_date(entry, today) == entry
            assert (_lock_verdict(app, monkeypatch, today, entry, market) is None) == engine_allows
            assert engine_allows == (entry in opportunity_window_dates(today))


def _locked_scan(monkeypatch, market, entries):
    def model(*args, **kwargs):
        rendered = []
        tg._register_rendered_list({"lookback": {"years": 10}, "market": market, "cards": [
            _card("AA%s" % chr(65 + index), market, "long", entry, 30)
            for index, entry in enumerate(entries)]}, rendered)
        return ("Top setups.<br><br>" + "<br>".join(rendered[0]), [])

    monkeypatch.setattr(chatbot, "run_chat_with_tools", model)


def test_a_free_user_can_tap_every_weekend_row_and_no_row_the_lock_would_refuse(app, monkeypatch):
    market = _locked_market(app)
    monkeypatch.setattr(tg, "_market_today", lambda: SATURDAY)
    monkeypatch.setattr(chatbot, "_market_today", lambda: SATURDAY)
    _locked_scan(monkeypatch, market, ["2026-12-08", "2026-12-05", "2026-12-06", "2026-12-07"])
    body = _post(app, "what's best today?", level="1")
    reply = body["reply"]
    assert reply.count('<div class="tara-row') == 4 + 1                 # four rows and the hint
    tappable = re.findall(r'data-tara-row="\d+" data-symbol="(\w+)"[^>]*data-entry="([\d-]+)"', reply)
    assert tappable == [("AAB", "2026-12-05"), ("AAC", "2026-12-06"), ("AAD", "2026-12-07")]
    # The Tuesday row is still shown, as plain text.
    assert "<b>1. AAA</b> long" in reply
    # "Load #N" is the first row that can actually be loaded.
    assert body["suggestions"][0]["label"] == "Load #2"
    assert body["suggestions"][0]["row"]["entry_date"] == "2026-12-05"


def test_a_free_user_row_load_follows_the_same_window(app, monkeypatch):
    market = _locked_market(app)
    monkeypatch.setattr(tg, "_market_today", lambda: SATURDAY)
    monkeypatch.setattr(chatbot, "_market_today", lambda: SATURDAY)
    monday = {"symbol": "AAPL", "market": market, "entry_date": "2026-12-07", "days_out": 30,
              "years": 10, "pe_cycle": "cons"}
    build, seen = _study({key: value for key, value in monday.items()})
    monkeypatch.setattr(chatbot, "build_window_study_command", build)
    body = _post(app, "Analyze AAPL from Dec 7 to Jan 5 over the last 10 years", level="1",
                 row_load=dict(monday))
    assert [action["spec"]["entry_date"] for action in body["actions"]] == ["2026-12-07"]
    assert "locked to today" not in body["reply"] and len(seen) == 1
    tuesday = dict(monday, entry_date="2026-12-08")
    refused = _post(app, "Analyze AAPL from Dec 8 to Jan 6 over the last 10 years", level="1",
                    row_load=tuesday)
    assert refused["actions"] == [] and "locked to today" in refused["reply"]
    assert len(seen) == 1                                               # the engine was not asked
