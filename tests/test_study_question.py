"""Typed Study question (TW-TASK-0038): model reply validation and the route.

The model is replaced by a fake that returns fixed JSON; these tests pin the
validation, the follow-up merge, the unsupported path and the route contract.
"""
import datetime as dt
import json
import sys
from functools import wraps
from pathlib import Path

import pytest
from flask import Flask

sys.path.insert(0, str(Path(__file__).parents[1] / 'appserver/appserver'))

from study_question import (  # noqa: E402
    QuestionError, clean_window, parse_study_question, register_study_question, remembered_markets,
    resolve_symbols,
)

pytestmark = pytest.mark.unit


def _model(reply, seen=None):
    def call(system, prompt):
        if seen is not None:
            seen.append(prompt)
        return reply if isinstance(reply, str) else json.dumps(reply)
    return call


def _parse(reply, previous=None, text='if November was bad, how does December do?', seen=None):
    return parse_study_question(text, 'CL', previous, _model(reply, seen), 11, 4)


def test_supported_question_is_returned_in_dialog_shape():
    result = _parse('```json\n{"supported": true, "study": {"condition": "down", '
                    '"when": {"mode": "month", "month": 11}, "then": null, "years": null, "pe": null}}\n```')
    assert result == {'ok': True, 'study': {
        'when_symbol': None, 'when_name': None, 'when_kind': None,
        'then_symbol': None, 'then_name': None, 'then_kind': None,
        'condition': 'down', 'when': {'mode': 'month', 'month': 11}, 'then': None,
        'years': '20', 'since': None, 'pe': 'cons'}}


def test_follow_up_keeps_previous_lookback_and_cycle_and_sends_context():
    seen = []
    previous = {'condition': 'down', 'when': {'mode': 'month', 'month': 11}, 'then': None,
                'years': '30', 'pe': 'pe2'}
    result = _parse({'supported': True, 'study': {
        'condition': 'up', 'when': {'mode': 'quarter', 'quarter': 3},
        'then': {'mode': 'quarter', 'quarter': 4}, 'years': None, 'pe': None}},
        previous=previous, text='what if Q3 was up?', seen=seen)
    assert result['study']['years'] == '30' and result['study']['pe'] == 'pe2'
    assert result['study']['then'] == {'mode': 'quarter', 'quarter': 4}
    context = json.loads(seen[0].split('\n')[0][len('CONTEXT: '):])
    assert context['PREVIOUS_STUDY']['pe'] == 'pe2' and context['SYMBOL'] == 'CL'
    assert context['LAST_MONTH'] == 11 and context['LAST_QUARTER'] == 4


def test_unsupported_question_returns_message_and_validated_suggestion():
    result = _parse({'supported': False, 'message': 'Size limits are coming later.',
                     'suggestion': {'text': 'When CL was down in November, what did it do in December?',
                                    'study': {'condition': 'down', 'when': {'mode': 'month', 'month': 11},
                                              'then': None, 'years': 20, 'pe': None}}})
    assert result['ok'] is False and result['message'] == 'Size limits are coming later.'
    assert result['suggestion']['study']['when'] == {'mode': 'month', 'month': 11}


def test_bad_study_from_model_becomes_unsupported_not_an_answer():
    result = _parse({'supported': True, 'study': {'condition': 'sideways',
                                                  'when': {'mode': 'month', 'month': 11}}})
    assert result['ok'] is False and 'CL' in result['message'] and result['suggestion'] is None
    bad_suggestion = _parse({'supported': False, 'message': 'No.',
                             'suggestion': {'text': 'x', 'study': {'condition': 'down',
                                                                   'when': {'mode': 'month', 'month': 13}}}})
    assert bad_suggestion['suggestion'] is None


@pytest.mark.parametrize('window', [
    {'mode': 'month', 'month': 0}, {'mode': 'quarter', 'quarter': 5}, {'mode': 'week'},
    {'mode': 'custom', 'fromMonth': 2, 'fromDay': 29, 'toMonth': 3, 'toDay': 10},
    {'mode': 'custom', 'fromMonth': 3, 'fromDay': 1, 'toMonth': 3, 'toDay': 1},
    {'mode': 'month', 'month': True}, 'November',
])
def test_clean_window_rejects_bad_windows(window):
    with pytest.raises(ValueError):
        clean_window(window)


def test_any_lookback_from_2_to_100_years_is_allowed():
    def years(value):
        return _parse({'supported': True, 'study': {'condition': 'down', 'years': value,
                                                    'when': {'mode': 'month', 'month': 11}}})
    assert years(35)['study']['years'] == '35' and years('50')['study']['years'] == '50'
    assert years(1)['ok'] is False and years(101)['ok'] is False and years(True)['ok'] is False


def test_unreadable_model_reply_and_bad_text():
    with pytest.raises(QuestionError) as err:
        _parse('I think December is usually fine.')
    assert err.value.status == 502
    with pytest.raises(QuestionError):
        _parse({}, text='   ')
    with pytest.raises(QuestionError):
        _parse({}, text='x' * 301)


def _client(reply):
    app = Flask(__name__)

    class Limiter:
        def limit(self, _):
            return lambda f: f

    def check_for_token(func):
        @wraps(func)
        def inner(*a, **k):
            return func(*a, **k)
        return inner

    register_study_question(app, check_for_token=check_for_token, limiter=Limiter(),
                            market_today=lambda: dt.date(2026, 1, 5), call_model=_model(reply),
                            lookup=lambda sym, rid, pref: {'resourceID': rid, 'name': 'Crude Oil',
                                                           'options': [{'resourceID': rid}]},
                            find_name=lambda *a: None)
    return app.test_client()


def test_route_returns_study_and_no_store():
    client = _client({'supported': True, 'study': {'condition': 'down', 'when': {'mode': 'month', 'month': 12},
                                                   'then': None, 'years': 100, 'pe': 'pe0'}})
    response = client.post('/StudyQuestion', json={'text': 'last month down?', 'symbol': 'cl', 'resourceID': '7'})
    assert response.status_code == 200
    study = response.get_json()['study']
    assert study['years'] == '100'
    assert (study['when_symbol'], study['when_resourceID'], study['then_resourceID']) == ('CL', '7', '7')
    assert response.headers['Cache-Control'] == 'private, no-store'


def test_route_rejects_a_bad_symbol():
    response = _client({}).post('/StudyQuestion', json={'text': 'hi', 'symbol': '<x>', 'resourceID': '7'})
    assert response.status_code == 400


def test_route_works_with_no_chart_loaded():
    # Owner 2026-12-04: "if CL was down in July how did Exxon do in December" with no chart
    # said "Load a symbol first". SPY only fills a side the question leaves out.
    client = _client({'supported': True, 'study': {'when_symbol': 'CL', 'then_symbol': 'XOM',
                                                   'condition': 'down', 'when': {'mode': 'month', 'month': 7},
                                                   'then': {'mode': 'month', 'month': 12}}})
    response = client.post('/StudyQuestion', json={'text': 'if CL was down in July how did Exxon do in December'})
    assert response.status_code == 200
    study = response.get_json()['study']
    assert (study['when_symbol'], study['then_symbol']) == ('CL', 'XOM')


def _study(**extra):
    base = {'condition': 'down', 'when': {'mode': 'month', 'month': 11}, 'then': None,
            'years': '20', 'pe': 'cons'}
    for side in ('when', 'then'):
        base.update({side + '_symbol': None, side + '_name': None, side + '_kind': None})
    return {**base, **extra}


SECURITIES = {('CL', '7'): 'Crude Oil', ('CL', '2'): 'Colgate-Palmolive Company',
              ('XOM', '2'): 'Exxon Mobil Corp', ('AAPL', '2'): 'Apple Inc.',
              ('AAPL', '13'): 'Apple CDR (CAD Hedged)'}
LABELS = {'7': 'Futures', '2': 'US stocks', '13': 'Toronto stocks'}


def _lookup(asked):
    def lookup(sym, rid, preferred):
        asked.append((sym, rid, preferred))
        listed = [m for (t, m) in SECURITIES if t == sym]
        options = [{'resourceID': m, 'label': LABELS[m], 'name': SECURITIES[(sym, m)]} for m in listed]
        for market in (preferred or [rid] + listed):
            if (sym, market) in SECURITIES:
                return {'resourceID': market, 'name': SECURITIES[(sym, market)], 'options': options}
        return None
    return lookup


def _find_name(text, preferred, rid):
    return {'exxon': 'XOM', 'colgate': 'CL', 'crude': 'CL'}.get(text.lower())


def test_crude_then_xom_uses_futures_for_crude_while_xom_is_open():
    asked = []
    result = resolve_symbols({'ok': True, 'study': _study(when_symbol='CL', when_kind='future',
                                                          then_symbol='XOM')},
                             'XOM', '2', _lookup(asked), _find_name)
    study = result['study']
    assert (study['when_symbol'], study['when_resourceID'], study['when_label']) == ('CL', '7', 'Crude Oil')
    assert (study['then_symbol'], study['then_resourceID']) == ('XOM', '2')
    assert asked[0] == ('CL', '2', ('7',)) and asked[1] == ('XOM', '2', ('2',))
    assert not any(key.endswith(('_kind', '_name')) for key in study)
    assert len(study['when_options']) == 2       # the user can still switch to the stock


def test_names_resolve_and_open_chart_wins_for_its_own_ticker():
    result = resolve_symbols({'ok': True, 'study': _study(when_name='Colgate', when_kind='us_stock',
                                                          then_name='Exxon')},
                             'CL', '7', _lookup([]), _find_name)
    study = result['study']
    assert (study['when_symbol'], study['when_resourceID']) == ('CL', '2')
    assert study['when_label'] == 'Colgate-Palmolive Company'
    assert (study['then_symbol'], study['then_resourceID']) == ('XOM', '2')
    # A bare "CL" while the CL future is open means the open chart: no question asked.
    open_chart = resolve_symbols({'ok': True, 'study': _study(when_symbol='CL')}, 'CL', '7',
                                 _lookup([]), _find_name)
    assert open_chart['ok'] is True and open_chart['study']['when_resourceID'] == '7'


def test_bare_ticker_that_is_two_securities_asks_which_one():
    result = resolve_symbols({'ok': True, 'study': _study(when_symbol='CL', then_symbol='XOM')},
                             'XOM', '2', _lookup([]), _find_name)
    assert result['ok'] is False and result['message'].startswith('CL is more than one security')
    texts = [choice['text'] for choice in result['choices']]
    assert sorted(texts) == ['Colgate-Palmolive Company (US stocks)', 'Crude Oil (Futures)']
    crude = next(c['study'] for c in result['choices'] if c['text'].startswith('Crude'))
    assert (crude['when_resourceID'], crude['then_symbol'], crude['then_resourceID']) == ('7', 'XOM', '2')


def test_unknown_name_or_ticker_is_a_message():
    missing = resolve_symbols({'ok': True, 'study': _study(then_name='Acme Rockets')}, 'CL', '7',
                              _lookup([]), _find_name)
    assert missing['ok'] is False and 'Acme Rockets' in missing['message']
    missing = resolve_symbols({'ok': True, 'study': _study(then_symbol='ZZZZ')}, 'CL', '7',
                              _lookup([]), _find_name)
    assert 'ZZZZ' in missing['message']


def test_model_symbols_are_validated():
    bad = _parse({'supported': True, 'study': {'condition': 'down', 'when_symbol': 'not a ticker!',
                                               'when': {'mode': 'month', 'month': 11}}})
    assert bad['ok'] is False
    good = _parse({'supported': True, 'study': {'condition': 'down', 'when_symbol': 'msft',
                                                'when_kind': 'weird', 'then_name': 'Intel',
                                                'then_kind': 'us_stock', 'when': {'mode': 'month', 'month': 11}}})
    assert good['study']['when_symbol'] == 'MSFT' and good['study']['when_kind'] is None
    assert good['study']['then_name'] == 'Intel' and good['study']['then_kind'] == 'us_stock'


def test_unnamed_then_follows_the_when_security_not_the_open_chart():
    result = resolve_symbols({'ok': True, 'study': _study(when_name='Colgate', when_kind='us_stock')},
                             'CL', '7', _lookup([]), _find_name)
    study = result['study']
    assert (study['when_symbol'], study['when_resourceID']) == ('CL', '2')
    assert (study['then_symbol'], study['then_resourceID'], study['then_label']) == ('CL', '2', 'Colgate-Palmolive Company')


def test_same_company_listed_twice_does_not_ask():
    result = resolve_symbols({'ok': True, 'study': _study(when_symbol='AAPL')}, 'CL', '7',
                             _lookup([]), _find_name)
    assert result['ok'] is True and result['study']['when_resourceID'] == '2'
    assert len(result['study']['when_options']) == 2      # Toronto stays available to pick


def test_follow_up_keeps_the_market_the_user_already_picked():
    # CL is two securities; the user picked the future earlier while a stock chart is open.
    remembered = remembered_markets({'when_symbol': 'cl', 'when_resourceID': '7',
                                     'then_symbol': 'XOM', 'then_resourceID': 'x'})
    assert remembered == {'CL': '7'}
    result = resolve_symbols({'ok': True, 'study': _study(when_symbol='CL', then_name='Exxon')},
                             'AAPL', '2', _lookup([]), _find_name, remembered)
    assert result['ok'] is True
    assert (result['study']['when_resourceID'], result['study']['then_symbol']) == ('7', 'XOM')
    asked = resolve_symbols({'ok': True, 'study': _study(when_symbol='CL', then_name='Exxon')},
                            'AAPL', '2', _lookup([]), _find_name)
    assert asked['ok'] is False and asked['message'].startswith('CL is more than one security')


def _study(**fields):
    return {'condition': 'down', 'when': {'mode': 'month', 'month': 11}, **fields}


def test_a_new_cycle_uses_all_the_history_there_is():
    fresh = _parse({'supported': True, 'study': _study(pe='pe2')})['study']
    assert fresh['years'] == '100' and fresh['since'] is None
    previous = {**_study(), 'years': '20', 'pe': 'cons'}
    follow = _parse({'supported': True, 'study': _study(pe='pe2')}, previous)['study']
    assert follow['years'] == '100'
    back = _parse({'supported': True, 'study': _study(pe='cons')}, {**previous, 'years': '100', 'pe': 'pe2'})['study']
    assert back['years'] == '20'


def test_user_can_shorten_a_cycle_by_count_or_first_year():
    six = _parse({'supported': True, 'study': _study(pe='pe2', years=6)})['study']
    assert six['years'] == '6' and six['since'] is None
    since = _parse({'supported': True, 'study': _study(pe='pe2', since=2000)})['study']
    assert since['years'] == '100' and since['since'] == 2000
    # A later follow-up keeps the first year until the user changes the lookback.
    kept = _parse({'supported': True, 'study': _study(condition='up')}, since)['study']
    assert kept['since'] == 2000
    counted = _parse({'supported': True, 'study': _study(years=8)}, since)['study']
    assert counted['years'] == '8' and counted['since'] is None
    assert _parse({'supported': True, 'study': _study(since=1800)})['ok'] is False


def test_a_cycle_follow_up_ignores_the_copied_old_count():
    previous = {**_study(), 'years': '20', 'pe': 'cons'}
    follow = _parse({'supported': True, 'study': _study(pe='pe2', years=20)}, previous)['study']
    assert follow['years'] == '100'


@pytest.mark.parametrize('text', [
    'When SPX was down in November, what did XOM do in December?',
    'if crude was weak in Q3 how did Exxon perform in Q4',
    'After a bad May, how does June usually go for GC?',
    'when CL was up last month what did it do the following month',
    'what is december draw down in december MAE if November is negative',
    'if November was bad what was the worst dip in December',
])
def test_study_shaped_chat_questions_go_to_ask_a_question(text):
    from study_question import is_study_question
    assert is_study_question(text)


@pytest.mark.parametrize('text', [
    'What is the best seasonal trade right now?',
    'load TSLA',
    'What did SPX do in November?',
    'what is the December drawdown for SPX?',
    'How do I read the bar chart when bars are red?',
    'It may be down, what do you think about XOM?',
    '',
])
def test_other_chat_questions_stay_with_tara(text):
    from study_question import is_study_question
    assert not is_study_question(text)


def test_a_drawdown_question_is_a_study_with_the_mae_focus():
    study = _study()
    result = _parse({'supported': True, 'study': {**study, 'focus': 'mae'}},
                    text='what is december draw down in december MAE if November is negative')
    assert result['ok'] and result['study']['focus'] == 'mae'
    assert result['study']['condition'] == 'down'
    plain = _parse({'supported': True, 'study': {**study, 'focus': 'nonsense'}})
    assert 'focus' not in plain['study']


def test_the_prompt_says_drawdown_questions_are_supported():
    from study_question import SYSTEM_PROMPT
    assert 'PATH QUESTIONS ARE SUPPORTED' in SYSTEM_PROMPT
    assert '"focus": "mae"' in SYSTEM_PROMPT


# ---- Size limits ("down more than 5%"), owner-approved 2026-12-04 ------------------

def _study(**extra):
    return {'condition': 'down', 'when': {'mode': 'month', 'month': 11}, 'then': None,
            'years': None, 'pe': None, **extra}


def test_a_size_limit_is_a_supported_study_and_old_shape_is_kept_without_it():
    result = _parse({'supported': True, 'study': _study(when_symbol='CL', then_symbol='XOM',
                                                        min_move=5)})
    assert result['ok'] and result['study']['min_move'] == 5
    plain = _parse({'supported': True, 'study': _study(min_move=None)})
    assert 'min_move' not in plain['study']


@pytest.mark.parametrize('value, expected', [(5, 5), (5.0, 5), ('5', 5), ('2.5', 2.5), (2.5, 2.5),
                                             (50, 50), (0.01, 0.01)])
def test_min_move_accepts_numbers_and_numeric_strings(value, expected):
    from study_question import clean_study
    assert clean_study(_study(min_move=value))['min_move'] == expected


@pytest.mark.parametrize('value', [0, -5, 50.5, 51, 100, '5%', 'big', True, 5.123, '5.123',
                                   float('nan'), [5], {'v': 5}])
def test_bad_min_move_from_the_model_is_unsupported(value):
    result = _parse({'supported': True, 'study': _study(min_move=value)})
    assert result['ok'] is False and result['suggestion'] is None


def test_size_follow_up_changes_only_the_size_and_previous_size_goes_to_the_model():
    seen = []
    previous = {'when_symbol': 'CL', 'then_symbol': 'XOM', 'condition': 'down',
                'when': {'mode': 'month', 'month': 11}, 'then': {'mode': 'month', 'month': 12},
                'years': '20', 'pe': 'cons', 'min_move': 5}
    result = _parse({'supported': True, 'study': {**previous, 'min_move': 10}},
                    previous=previous, text='what about more than 10%?', seen=seen)
    assert result['study']['min_move'] == 10
    assert {k: result['study'][k] for k in ('when_symbol', 'then_symbol', 'condition', 'when',
                                             'then', 'years', 'pe')} == {
        k: previous[k] for k in ('when_symbol', 'then_symbol', 'condition', 'when', 'then',
                                 'years', 'pe')}
    context = json.loads(seen[0].split('\n')[0][len('CONTEXT: '):])
    assert context['PREVIOUS_STUDY']['min_move'] == 5
    # "any drop at all": the reader sends null and the size is gone.
    cleared = _parse({'supported': True, 'study': {**previous, 'min_move': None}},
                     previous=previous, text='what about any drop?')
    assert 'min_move' not in cleared['study']


def test_vague_size_gets_a_suggestion_with_a_number():
    result = _parse({'supported': False, 'message': 'A Study needs a size in percent.',
                     'suggestion': {'text': 'When CL was down more than 5% in November, what did CL do in December?',
                                    'study': _study(when_symbol='CL', min_move=5)}},
                    text='if CL had a big drop in November, what did December do?')
    assert result['ok'] is False and result['suggestion']['study']['min_move'] == 5


def test_study_sentence_names_the_size():
    from study_question import study_sentence
    study = {'when_symbol': 'CL', 'then_symbol': 'XOM', 'condition': 'down', 'min_move': 5,
             'when': {'mode': 'month', 'month': 11}, 'then': {'mode': 'month', 'month': 12}}
    assert study_sentence(study) == 'When CL was down more than 5% in November, what did XOM do in December?'
    assert study_sentence({**study, 'condition': 'up', 'min_move': 2.5}) == (
        'When CL was up more than 2.5% in November, what did XOM do in December?')
    no_size = {k: v for k, v in study.items() if k != 'min_move'}
    assert study_sentence(no_size) == 'When CL was down in November, what did XOM do in December?'


def test_the_prompt_supports_size_limits_now():
    from study_question import SYSTEM_PROMPT
    assert 'SIZE LIMITS ARE SUPPORTED' in SYSTEM_PROMPT and '"min_move": number|null' in SYSTEM_PROMPT
    assert 'size limits are coming later' not in SYSTEM_PROMPT
    assert 'suggest the same\nstudy with min_move 5' in SYSTEM_PROMPT
    assert 'changes only min_move' in SYSTEM_PROMPT


# ---- Two conditions (owner 2026-12-07) -------------------------------------------

CRUDE_TWO_MONTHS = {'supported': True, 'study': {
    'when_symbol': 'CL', 'when_kind': 'future', 'condition': 'up',
    'when': {'mode': 'month', 'month': 9},
    'and_symbol': None, 'and_name': None, 'and_kind': None,
    'and_condition': 'up', 'and_when': {'mode': 'month', 'month': 11},
    'then_name': 'Exxon', 'then': {'mode': 'month', 'month': 12},
    'years': None, 'pe': None}}


def test_two_conditions_are_a_supported_study():
    result = _parse(CRUDE_TWO_MONTHS,
                    text='if curde went up in september and november how did exxon do in december?')
    study = result['study']
    assert result['ok'] is True
    assert study['and_condition'] == 'up' and study['and_when'] == {'mode': 'month', 'month': 11}
    assert study['and_symbol'] is None and study['then'] == {'mode': 'month', 'month': 12}
    assert 'and_min_move' not in study


def test_one_condition_study_keeps_its_old_shape():
    result = _parse({'supported': True, 'study': {
        'condition': 'down', 'when': {'mode': 'month', 'month': 11}, 'then': None,
        'and_condition': None, 'and_when': None}})
    assert not any(key.startswith('and_') for key in result['study'])


def test_second_condition_needs_a_direction_and_an_unnamed_then_follows_it():
    bad = dict(CRUDE_TWO_MONTHS['study'], and_condition=None)
    assert _parse({'supported': True, 'study': bad})['ok'] is False
    no_then = dict(CRUDE_TWO_MONTHS['study'], then=None, and_min_move='2')
    study = _parse({'supported': True, 'study': no_then})['study']
    assert study['then'] == {'mode': 'month', 'month': 12} and study['and_min_move'] == 2


def test_unnamed_second_condition_is_the_when_security():
    study = _parse(CRUDE_TWO_MONTHS)['study']
    result = resolve_symbols({'ok': True, 'study': study}, 'AAPL', '2', _lookup([]), _find_name)
    study = result['study']
    assert result['ok'] is True
    assert (study['when_symbol'], study['when_resourceID']) == ('CL', '7')
    assert (study['and_symbol'], study['and_resourceID']) == ('CL', '7')
    assert (study['then_symbol'], study['then_resourceID']) == ('XOM', '2')
    assert not any(key.endswith(('_kind', '_name')) for key in study)


def test_named_second_condition_resolves_on_its_own():
    raw = dict(CRUDE_TWO_MONTHS['study'], and_name='Exxon', and_condition='down')
    study = resolve_symbols(_parse({'supported': True, 'study': raw}), 'AAPL', '2',
                            _lookup([]), _find_name)['study']
    assert (study['and_symbol'], study['and_resourceID'], study['and_condition']) == ('XOM', '2', 'down')


def test_more_than_two_conditions_is_refused_with_the_first_two_suggested():
    import study_question
    assert 'at most 2 conditions' in study_question.SYSTEM_PROMPT
    assert 'two conditions at once' not in study_question.SYSTEM_PROMPT
    result = _parse({'supported': False,
                     'message': 'A Study can use at most 2 conditions. Pick the 2 that matter most.',
                     'suggestion': {'text': 'When CL was up in September and up in November, '
                                            'what did XOM do in December?',
                                    'study': CRUDE_TWO_MONTHS['study']}},
                    text='if crude rose in sept, oct and nov how did exxon do in december?')
    assert result['ok'] is False and 'at most 2 conditions' in result['message']
    assert result['suggestion']['study']['and_when'] == {'mode': 'month', 'month': 11}


def test_study_sentence_names_both_conditions():
    from study_question import is_study_question, study_sentence
    same = dict(_parse(CRUDE_TWO_MONTHS)['study'], then_symbol='XOM')
    text = study_sentence(same)
    assert text == 'When CL was up in September and up in November, what did XOM do in December?'
    assert is_study_question(text)      # Tara hands it to Ask a Question
    other = dict(same, and_symbol='XOM', and_condition='down', and_min_move=2)
    assert study_sentence(other) == ('When CL was up in September and XOM was down more than 2% '
                                     'in November, what did XOM do in December?')


def test_remembered_markets_include_the_second_condition():
    assert remembered_markets({'and_symbol': 'CL', 'and_resourceID': '7'}) == {'CL': '7'}


def test_a_named_period_question_uses_the_period_symbol_not_the_open_chart():
    # Owner 2026-12-11: with NYA open, "if november was down, how did santa claus rally
    # do" answered for NYA. The Santa Claus Rally is an S&P 500 (SPX, Indices) study.
    from study_question import named_period_default
    assert named_period_default('if november was down, how did santa claus rally do',
                                'NYA', '5') == ('SPX', '5')
    # A calendar period is an ordinary date range: the open chart stays.
    assert named_period_default('how did AAPL do may to october', 'AAPL', '0') == ('AAPL', '0')
    # No period named: the open chart stays.
    assert named_period_default('if November was down, how did December do', 'NYA', '5') == \
        ('NYA', '5')
