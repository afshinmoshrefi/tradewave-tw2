"""The tool loop must end with the ANSWER, never with a bare view status.

Live phone turn 3480f75b17de445dab68f0daed1b2c31 (2026-12-05 05:19:36), "what's best
today?": round 1 explain_pick ok; round 2 update_view refused, then update_view queued
(bottom_slide=wave_stats); round 3 analyze_symbol ok; round 4 update_view refused. The
rounds ran out with a panel move queued, the closing answer was skipped because an action
existed, and the whole reply was the fallback "Showing Pattern Stats.".
"""

import sys
import time
from pathlib import Path

import jwt
import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "appserver/appserver"))

import chatbot  # noqa: E402
import tara_gateway as tg  # noqa: E402
import tara_phone_surface as phone  # noqa: E402
from tara_prompt_context import is_direction_flip_request  # noqa: E402

PICK = {
    "card": {
        "symbol": "LUV", "direction": "short",
        "headline": "LUV short - enter ~Dec 4, hold 20d. Won 10/10 years, avg +7.7%, Sharpe 1.1.",
        "market": {"id": "2", "name": "S&P 500 STOCKS"},
        "setup": {"entry_date": "2026-12-04", "exit_date": "2026-12-23", "hold_days": 20},
        "stats": {"avg_return_pct": 7.71, "historical_win_rate": 1.0, "sharpe_ratio": 1.15,
                  "years": 10},
    },
}
PICK_SPEC = {"symbol": "LUV", "market": "2", "entry_date": "2026-12-04", "days_out": 20}
WRONG_DATE = {**PICK_SPEC, "entry_date": "2026-12-05"}       # not what the engine returned
PANEL = {"bottom_slide": "wave_stats"}
ANSWER = ("Today's pick is LUV short, Dec 4 for 20 days. It fell in 10 of 10 years, "
          "average +7.7% for the short side.")
LOADED = {"market": "2", "symbol": "AAPL", "start_date": "2026-12-08",
          "entry_date": "2026-12-08", "days_out": 30, "years": 10, "pe_cycle": "cons",
          "direction": "long", "view_ready": True}


def _text(text):
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}


def _tools(*calls):
    return {"stop_reason": "tool_use", "content": [
        {"type": "tool_use", "id": "t%d-%s" % (index, name), "name": name, "input": tool_input}
        for index, (name, tool_input) in enumerate(calls)
    ]}


def _run(monkeypatch, responses, message="what's best today?", current_view=None):
    calls, trace = [], []
    queue = list(responses)

    def fake_send(*args, **kwargs):
        calls.append(kwargs)
        return queue.pop(0) if queue else {"stop_reason": "end_turn", "content": []}

    monkeypatch.setattr(tg, "send_claude_messages", fake_send)
    monkeypatch.setattr(tg, "run_tool", lambda name, tool_input, user_id: PICK)
    text, actions = tg.run_chat_with_tools(
        [{"role": "user", "content": message}], "system", "user-1", "model",
        current_view=dict(LOADED) if current_view is None else current_view,
        protocol_trace=trace)
    return text, actions, calls, trace


def _events(trace):
    return [(row.get("event"), row.get("tool", ""), row.get("ok")) for row in trace]


# The recorded turn, call for call.
LIVE_TRACE = [
    _tools(("explain_pick", {})),
    _tools(("update_view", {**WRONG_DATE, **PANEL}), ("update_view", dict(PANEL))),
    _tools(("analyze_symbol", {"symbol": "LUV", "market": "2"})),
    _tools(("update_view", dict(WRONG_DATE))),
]


def test_the_live_trace_shape_now_ends_with_the_answer(monkeypatch):
    text, actions, calls, trace = _run(monkeypatch, LIVE_TRACE + [_text(ANSWER)])
    # Same tool sequence as the audit row for the live turn.
    assert _events(trace)[:5] == [
        ("tool_result", "explain_pick", True),
        ("tool_result", "update_view", False),
        ("tool_result", "update_view", True),
        ("tool_result", "analyze_symbol", True),
        ("tool_result", "update_view", False),
    ]
    assert "LUV short" in text and "10 of 10 years" in text and "+7.7%" in text
    assert "Showing Pattern Stats" not in text
    # The panel move belonged to a load that was refused: it must not turn the user's
    # AAPL chart to Pattern Stats under an answer about LUV.
    assert actions == []
    assert ("orphan_panel_action_dropped", "", None) in _events(trace)
    assert ("closing_answer_in_words", "", None) in _events(trace)
    # One closing request with tools switched off, on the same cached prefix.
    assert len(calls) == tg._MAX_TOOL_ROUNDS + 1
    assert calls[-1]["tool_choice"] == {"type": "none"} and calls[-1]["tools"] is tg.TOOLS


def test_a_queued_panel_never_replaces_an_answer_when_a_read_tool_returned_data(monkeypatch):
    # No refused load here, so the panel move is the model's own choice and is kept;
    # the reply is still the answer, with the panel as an addition.
    responses = [
        _tools(("explain_pick", {})),
        _tools(("update_view", dict(PANEL))),
        _tools(("analyze_symbol", {"symbol": "LUV", "market": "2"})),
        _tools(("analyze_symbol", {"symbol": "LUV", "market": "2"})),
        _text(ANSWER),
    ]
    text, actions, calls, trace = _run(monkeypatch, responses)
    assert "LUV short" in text and "+7.7%" in text
    assert text.strip() != "Showing Pattern Stats."
    assert [action["spec"] for action in actions] == [PANEL]
    assert len(calls) == tg._MAX_TOOL_ROUNDS + 1
    assert ("closing_answer_in_words", "", None) in _events(trace)


def test_when_the_closing_answer_also_fails_the_status_line_is_still_the_floor(monkeypatch):
    responses = [
        _tools(("explain_pick", {})),
        _tools(("update_view", dict(PANEL))),
        _tools(("analyze_symbol", {"symbol": "LUV", "market": "2"})),
        _tools(("analyze_symbol", {"symbol": "LUV", "market": "2"})),
    ]                                           # the closing request returns nothing
    text, actions, calls, _trace = _run(monkeypatch, responses)
    assert text == "Showing Pattern Stats."
    assert [action["spec"] for action in actions] == [PANEL]
    assert len(calls) == tg._MAX_TOOL_ROUNDS + 1


def test_a_pure_view_command_keeps_its_one_line_status_and_costs_no_extra_call(monkeypatch):
    # No read tool ran: there is no answer to ask for, so the status line is correct.
    responses = [_tools(("update_view", {"years": 8})) for _ in range(tg._MAX_TOOL_ROUNDS)]
    text, actions, calls, trace = _run(monkeypatch, responses, message="use 8 years")
    assert [action["spec"] for action in actions] == [{"years": 8}]
    assert "8-year lookback" in text
    assert len(calls) == tg._MAX_TOOL_ROUNDS
    assert ("closing_answer_in_words", "", None) not in _events(trace)


def test_a_symbol_load_keeps_its_evidence_card_announcement(monkeypatch):
    responses = [
        _tools(("explain_pick", {})),
        _tools(("update_view", dict(PICK_SPEC))),
        _tools(("analyze_symbol", {"symbol": "LUV", "market": "2"})),
        _tools(("analyze_symbol", {"symbol": "LUV", "market": "2"})),
    ]
    text, actions, calls, trace = _run(monkeypatch, responses, message="load today's pick")
    assert [action["spec"] for action in actions] == [PICK_SPEC]
    assert "LUV" in text and "Showing Pattern Stats" not in text
    assert len(calls) == tg._MAX_TOOL_ROUNDS            # announced from the card, no extra call
    assert ("orphan_panel_action_dropped", "", None) not in _events(trace)


def test_a_panel_the_user_asked_for_is_kept_even_when_a_load_was_refused(monkeypatch):
    responses = [
        _tools(("explain_pick", {})),
        _tools(("update_view", dict(WRONG_DATE)), ("update_view", dict(PANEL))),
        _text("Pattern Stats is requested. " + ANSWER),
    ]
    _text_out, actions, _calls, trace = _run(
        monkeypatch, responses, message="switch to the pattern stats and tell me today's pick")
    assert [action["spec"] for action in actions] == [PANEL]
    assert ("orphan_panel_action_dropped", "", None) not in _events(trace)


def test_orphan_rule_only_ever_removes_panel_only_actions():
    panel = {"type": "set_view", "spec": dict(PANEL)}
    load = {"type": "set_view", "spec": dict(PICK_SPEC)}
    knob = {"type": "set_view", "spec": {"years": 8, "bottom_slide": "wave_stats"}}
    for kept in ([load], [panel, load], [knob], [{"type": "other", "spec": dict(PANEL)}], []):
        actions = list(kept)
        assert tg._drop_orphan_panel_actions(actions, None) is False and actions == kept
    for intent in ("view", "chart"):
        actions = [panel]
        assert tg._drop_orphan_panel_actions(actions, intent) is False and actions == [panel]
    actions = [panel, dict(panel)]
    assert tg._drop_orphan_panel_actions(actions, None) is True and actions == []


# ---------------------------------------------------------------------------
# Why the load was refused: the model copied "direction" from the card
# ---------------------------------------------------------------------------

def test_a_direction_that_restates_the_card_is_dropped_and_the_load_goes_through(monkeypatch):
    responses = [
        _tools(("explain_pick", {})),
        _tools(("update_view", {**PICK_SPEC, "direction": "short"})),
        _text(ANSWER),
    ]
    text, actions, _calls, trace = _run(monkeypatch, responses, message="load today's pick")
    assert [action["spec"] for action in actions] == [PICK_SPEC]     # no direction in the spec
    assert ("tool_result", "update_view", True) in _events(trace)
    assert "LUV" in text


def test_the_opposite_direction_is_refused_with_the_reason(monkeypatch):
    inp, error = tg._view_direction_field(
        {**PICK_SPEC, "direction": "long"}, [PICK["card"]], LOADED)
    assert inp["direction"] == "long"
    assert "direction is not an update_view field" in error and "without direction" in error
    # A knob-only spec is measured against the loaded pattern's determined side.
    assert tg._view_direction_field({"years": 8, "direction": "long"}, [], LOADED) == (
        {"years": 8}, None)
    assert tg._view_direction_field({"years": 8, "direction": "short"}, [], LOADED)[1]
    assert tg._view_direction_field({"years": 8}, [], LOADED) == ({"years": 8}, None)


def test_an_unknown_field_is_named_instead_of_called_ungrounded(monkeypatch):
    responses = [
        _tools(("explain_pick", {})),
        _tools(("update_view", {**PICK_SPEC, "chart_type": "bar"})),
        _text(ANSWER),
    ]
    seen = []
    real = tg._execute_tara_tool

    def spy(name, inp, *args, **kwargs):
        out = real(name, inp, *args, **kwargs)
        seen.append((name, out))
        return out

    monkeypatch.setattr(tg, "_execute_tara_tool", spy)
    _text_out, actions, _calls, _trace = _run(monkeypatch, responses)
    assert actions == []
    error = dict(seen)["update_view"]["error"]
    assert "unknown update_view field(s): chart_type" in error and "ungrounded" not in error


# ---------------------------------------------------------------------------
# The phone rules must not be the reason the model reaches for update_view
# ---------------------------------------------------------------------------

def test_phone_rules_say_answer_first_and_never_invite_a_load():
    rules = phone.PHONE_RULES
    assert "ANSWER FIRST" in rules
    assert "never a reason to call update_view" in rules
    assert "only when the user names that page" in rules
    assert "YOU STILL DRIVE" not in rules
    assert "[[TW_LIST_1:3]]" in rules
    final = phone.PHONE_FINAL_CHECK
    assert "a reply that only names a page or a chart status is never an answer" in final
    assert "Do not call update_view unless the user asked" in final
    page = phone.phone_rules({"phone_page": "trade_detail"})
    assert "For your information only (do not move it unless asked)" in page
    assert chr(0x2014) not in rules + final + page


# ---------------------------------------------------------------------------
# The same turn through the chat endpoint, on the phone surface
# ---------------------------------------------------------------------------

def test_phone_whats_best_today_returns_the_pick_text_through_the_endpoint(tmp_path, monkeypatch):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "tara-test-secret-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
    app.register_blueprint(chatbot.chatbot_bp, url_prefix="/chatbot")
    monkeypatch.setattr(chatbot, "ACTION_AUDIT_LOG", str(tmp_path / "actions.jsonl"))
    monkeypatch.setattr(chatbot, "QUESTION_LOG", str(tmp_path / "questions.jsonl"))
    monkeypatch.setattr(chatbot, "TARA_TOOLS_ENABLED", True)
    monkeypatch.setattr(chatbot, "select_tara_provider", lambda *a, **k: "anthropic")
    queue = LIVE_TRACE + [_text(ANSWER)]
    monkeypatch.setattr(tg, "send_claude_messages",
                        lambda *a, **k: queue.pop(0) if queue else _text(""))
    monkeypatch.setattr(tg, "run_tool", lambda name, tool_input, user_id: PICK)
    token = jwt.encode(
        {"user": "phone-user", "user_level": "6", "aud": "tw2-appserver", "iss": "tw2-web",
         "exp": int(time.time()) + 300}, app.config["SECRET_KEY"], algorithm="HS256")
    message = "what's best today?"
    body = app.test_client().post("/chatbot/chat", json={
        "token": token, "message": message, "surface": "phone",
        "history": [{"role": "user", "content": message}],
        "wave_viewer": dict(LOADED), "opportunities": [],
        "screen_context": {"device": "phone", "phone_page": "bar_chart"},
    }).get_json()
    assert "LUV short" in body["reply"] and "+7.7%" in body["reply"]
    assert "Showing Pattern Stats" not in body["reply"]
    assert body["actions"] == [] and "phone_page" not in body


# ---------------------------------------------------------------------------
# "change it to 45 days" is a view command, not a direction flip
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("message", [
    "change it to 45 days",
    "switch it to 60 days",
    "make this 20 years",
    "change this pattern to 30 days",
    "switch this to a 90 day window",
    "make it 45 days long",
    "change the days to 45 on this",
    "change this to 3 weeks",
])
def test_a_duration_or_lookback_change_is_not_a_direction_flip(message):
    assert is_direction_flip_request(message) is False


@pytest.mark.parametrize("message", [
    "change it to short",
    "switch this to the other side",
    "flip it",
    "reverse it",
    "invert this pattern",
    "change it to short over 20 years",
    "what if I shorted this for 45 days",
    "make it bearish",
])
def test_a_real_flip_is_still_a_flip_even_with_a_number_in_it(message):
    assert is_direction_flip_request(message) is True
