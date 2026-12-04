"""Tara deep dive 2026-12-04: belief door, year-normal, answer-shape rules, events."""
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

APPSERVER = Path(__file__).parents[1] / 'appserver/appserver'
sys.path.insert(0, str(APPSERVER))

from study_question import is_belief_question, is_study_question  # noqa: E402
from year_normal import YearNormalError, format_year_normal, summarize_rows  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize('text', [
    'what happens to December if November is red?',
    'does exxon follow oil?',
    'when oil drops, do airline stocks go up?',
    'As January goes, so goes the year?',
    'after a down year, how does SPX do the next year?',
    'When CL was down in November, what did XOM do in December?',
])
def test_beliefs_in_own_words_reach_the_study_reader(text):
    assert is_belief_question(text)


@pytest.mark.parametrize('text', [
    'How do I read the bar chart when bars are red?',
    'What did SPX do in November?',
    'should I buy NVDA when it drops?',
    'load TSLA', 'hi', 'change years to 20', 'how much is it?',
])
def test_other_messages_stay_with_tara(text):
    assert not is_belief_question(text)


def test_strict_study_questions_are_still_beliefs():
    text = 'When SPX was down in November, what did XOM do in December?'
    assert is_study_question(text) and is_belief_question(text)


def _row(year, ret, dip, completed=True):
    return {'year': year, 'pct': '%s,1.0,%s' % (ret, dip), 'price': '100,101', 'completed': completed}


def test_year_normal_counts_engine_rows_only():
    rows = [_row(2020, -5.0, -30.0), _row(2021, 20.0, -4.0), _row(2022, -18.0, -25.0),
            _row(2023, 15.0, -8.0), _row(2026, 8.0, -7.9, completed=False)]
    info = summarize_rows(rows, 2026)
    assert info['past_count'] == 4
    assert info['deeper_dip'] == 3          # -30, -25, -8 are deeper than -7.9
    assert info['lower_return'] == 2        # -5 and -18 are below +8
    assert (info['deepest_year'], info['deepest_dip']) == (2020, -30.0)
    assert (info['first_year'], info['last_year']) == (2020, 2023)


def test_year_normal_needs_this_year_and_history():
    with pytest.raises(YearNormalError):
        summarize_rows([_row(2021, 1.0, -1.0)], 2026)
    with pytest.raises(YearNormalError):
        summarize_rows([_row(2026, 1.0, -1.0, completed=False)], 2026)


def test_year_normal_answer_is_short_plain_and_counts_years():
    info = {'year': 2026, 'return': 7.98, 'dip': -7.9, 'past_count': 97, 'first_year': 1929,
            'last_year': 2025, 'deeper_dip': 47, 'lower_return': 60, 'deepest_year': 1931,
            'deepest_dip': -35.2, 'start': dt.date(2026, 1, 1), 'end': dt.date(2026, 12, 4)}
    text = format_year_normal(info, 'the S&P 500')
    assert text.startswith('<b>So far in 2026 (Jan 1 to Dec 4), the S&P 500 is up 7.98%.</b>')
    assert 'In 47 of 97 earlier years (1929-2025), the dip by this date was deeper.' in text
    assert 'Past results, not a forecast.' in text
    assert '—' not in text
    for jargon in ('Sharpe', 'MAE', 'TWR'):
        assert jargon not in text


def test_prompt_has_belief_and_answer_shape_rules():
    source = (APPSERVER / 'chatbot.py').read_text()
    assert 'BELIEF CHECKS (OWNER RULE 2026-12-04' in source
    assert 'DATA ANSWER SHAPE (OWNER RULE 2026-12-04)' in source
    assert "NEVER say TradeWave cannot test" in source


def test_cycle_sample_is_named_not_the_last_n_years():
    import tara_gateway
    assert tara_gateway._card_year_word({'setup': {'pe_cycle': 'pe2'}}) == 'midterm years'
    assert tara_gateway._card_year_word({'years': 'pe0-12'}) == 'election years'
    assert tara_gateway._card_year_word({'setup': {'pe_cycle': 'consecutive'}}) == 'years'


def test_events_write_a_json_line_and_never_raise(tmp_path, monkeypatch):
    import tw_events
    log = tmp_path / 'events.log'
    monkeypatch.setattr(tw_events, 'EVENT_LOG', str(log))
    monkeypatch.setattr(tw_events, '_send_ga4', lambda *a: None)
    tw_events.emit('tara_question', 'u1', path='deterministic', seconds=0.2, text={'no': 'dicts'})
    tw_events.emit('not_an_event', 'u1')
    monkeypatch.setattr(tw_events, 'EVENT_LOG', str(tmp_path / 'missing' / 'x.log'))
    tw_events.emit('study_run', 'u1')      # unwritable path: still no exception
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(lines) == 1
    assert lines[0]['event'] == 'tara_question' and lines[0]['path'] == 'deterministic'
    assert 'text' not in lines[0]


@pytest.mark.parametrize('deeper,word', [(47, 'about in the middle'), (70, 'smaller than in most'),
                                         (30, 'deeper than in most'), (5, 'Few earlier years')])
def test_year_normal_reading_words(deeper, word):
    info = {'year': 2026, 'return': 1.0, 'dip': -7.9, 'past_count': 97, 'first_year': 1929,
            'last_year': 2025, 'deeper_dip': deeper, 'lower_return': 40, 'deepest_year': 2008,
            'deepest_dip': -48.79, 'start': dt.date(2026, 1, 1), 'end': dt.date(2026, 12, 4)}
    assert word in format_year_normal(info, 'SPX')


def test_test_this_line_becomes_a_safe_card():
    import chatbot
    rest = [{'label': 'A', 'prompt': 'a'}, {'label': 'B', 'prompt': 'b'}, {'label': 'C', 'prompt': 'c'}]
    reply = 'One line.<br>Test this: When CL was down in November, what did XOM do in December?'
    cards = chatbot._with_test_this_card(reply, rest)
    assert cards[0] == {'label': 'Test this belief',
                        'prompt': 'When CL was down in November, what did XOM do in December?'}
    assert len(cards) == 3
    assert chatbot._with_test_this_card('Test this: <script>alert(1)</script>?', rest) == rest
    assert chatbot._with_test_this_card('Test this: what is the best stock?', rest) == rest
    assert chatbot._with_test_this_card('No card here.', rest) == rest


def test_study_sentence_names_both_windows_without_years():
    from study_question import study_sentence
    study = {'when_symbol': 'CL', 'then_symbol': 'CVX', 'condition': 'down',
             'when': {'mode': 'month', 'month': 11}, 'then': None, 'pe': 'cons'}
    assert study_sentence(study) == 'When CL was down in November, what did CVX do in December?'
    q = {'when_symbol': 'SPX', 'then_symbol': None, 'condition': 'up',
         'when': {'mode': 'quarter', 'quarter': 4}, 'then': None, 'pe': 'pe0'}
    assert study_sentence(q) == 'When SPX was up in Q4, what did SPX do in Q1? (election years)'
    custom = {'when_symbol': 'GC', 'condition': 'down', 'then': None, 'pe': 'cons',
              'when': {'mode': 'custom', 'fromMonth': 3, 'fromDay': 1, 'toMonth': 3, 'toDay': 15}}
    assert study_sentence(custom) is None


@pytest.mark.parametrize('text,target', [
    ('what about Chevron?', 'Chevron'), ('and Apple?', 'Apple'), ('how about AAPL', 'AAPL'),
    ('ok, what about the Dow?', 'the Dow'), ('same for XOM', 'XOM'),
])
def test_follow_up_phrases_name_the_new_target(text, target):
    import chatbot
    match = chatbot._FOLLOWUP_RE.match(text)
    assert match and (match.group('x') or match.group('y')) == target


@pytest.mark.parametrize('text', ['What did SPX do in December?', 'load TSLA', 'hi'])
def test_new_questions_are_not_follow_ups(text):
    import chatbot
    assert not chatbot._FOLLOWUP_RE.match(text)


def test_handoff_reply_carries_the_question_for_follow_ups():
    import chatbot
    reply = chatbot._handoff_reply('When CL was down in November, what did XOM do in December?')
    plain = re.sub(r'<[^>]+>', ' ', reply)
    match = chatbot._QUESTION_IN_HANDOFF_RE.search(plain)
    assert match.group(1) == 'When CL was down in November, what did XOM do in December?'


def test_test_this_card_drops_years_from_months():
    import chatbot
    reply = 'Test this: When CL was down in November 2026, what did CVX do in December 2026?'
    cards = chatbot._with_test_this_card(reply, [])
    assert cards[0]['prompt'] == 'When CL was down in November, what did CVX do in December?'


def test_reader_prompt_keeps_the_other_side_in_two_symbol_follow_ups():
    from study_question import SYSTEM_PROMPT
    assert 'replaces only the side of the same kind' in SYSTEM_PROMPT
    assert 'when_symbol "CL" (kept), then_name "Chevron"' in SYSTEM_PROMPT


# ---- Size limits route to Ask a Question (2026-12-04) -----------------------------
@pytest.mark.parametrize('text', [
    'When CL dropped more than 5% in November, what did XOM do in December?',
    'If CL fell 10% in November, how did XOM do in December?',
    'When CL was down more than 5% in November, what did XOM do in December?',
    'After a big drop in CL in November, what did XOM do in December?',
    'If SPX plunged more than 8% in Q3, how did SPX do in Q4?',
    'When gold jumped 5% in March, what did silver do in April?',
])
def test_size_limit_questions_still_go_to_ask_a_question(text):
    assert is_study_question(text) and is_belief_question(text)


@pytest.mark.parametrize('text', [
    'does XOM rise after oil drops more than 5%?',
    'after a big drop in oil, do airlines go up the next month?',
    'what happens to December if November fell 10%?',
    'if crude tanked 10% last month, what happens next month?',
])
def test_size_limit_beliefs_reach_the_study_reader(text):
    assert is_belief_question(text)


def test_test_this_card_keeps_a_size_limit():
    import chatbot
    reply = 'One line.<br>Test this: When CL was down more than 5% in November, what did XOM do in December?'
    cards = chatbot._with_test_this_card(reply, [])
    assert cards[0]['prompt'] == 'When CL was down more than 5% in November, what did XOM do in December?'


def test_common_names_map_to_futures_and_crypto_not_stocks():
    import chatbot
    assert chatbot._SECURITY_ALIASES['gold'][:2] == ('GC', '7')
    assert chatbot._SECURITY_ALIASES['bitcoin'][:2] == ('BTC-USD', '16')
    assert chatbot._SECURITY_ALIASES['oil'][:2] == ('CL', '7')


def test_reader_and_tara_know_sectors_and_sizes():
    import chatbot
    from study_question import SYSTEM_PROMPT
    assert 'airlines = JETS' in SYSTEM_PROMPT and '"In a month"' in SYSTEM_PROMPT
    source = (APPSERVER / 'chatbot.py').read_text()
    assert "an optional size ('down more than 5%')" in source
