"""Server-side study sentences (TW-TASK-0038 share) match the React dialog word for word."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'appserver/appserver'))

from study_text import (auto_then_window, resolve_window, study_params, study_query,  # noqa: E402
                        study_text, whole_percent)

pytestmark = pytest.mark.unit

STUDY = {'when_symbol': 'CL', 'when_resourceID': '7', 'then_symbol': 'CL', 'then_resourceID': '7',
         'condition': 'down', 'when': {'mode': 'month', 'month': 11}, 'then': None,
         'years': '20', 'since': None, 'pe': 'cons'}
# The live dev answer shown in the owner's screenshots on 2026-12-02.
RESPONSE = {
    'matched_count': 13, 'pair_count': 20, 'first_year': 2006, 'last_year': 2025,
    'summary': {'matching': {'count': 13, 'up': 6, 'down': 7, 'pct_up': 46.15, 'average': -1.78, 'median': -0.85},
                'others': {'count': 7, 'up': 5, 'down': 2, 'pct_up': 71.43, 'average': 2.96, 'median': 3.53}},
    'live': {'when_year': 2026, 'then_year': 2026, 'when_state': 'done', 'when_return': -14.28,
             'condition_met': True, 'then_state': 'running', 'then_return': 0.0},
}


def test_the_text_is_the_same_as_the_screen():
    text = study_text(RESPONSE, study_query(STUDY))
    assert text == {
        'sentence': 'When CL was down in November, what did CL do in December?',
        'years_label': '20 years since 2006',
        'verdict': ['CL November was down in 13 of 20 years. In those 13 years, CL December rose 6 times (46%), average -1.78%.',
                    'In the other 7 years, CL December rose 5 times (71%).'],
        'meaning': 'When CL November was down, CL December was weaker than usual: it rose 46% of the time, '
                   'against 71% in the other years. One group has only 7 years, so this is a weak signal.',
        'live': '2026: CL November was down (-14.28%). CL December is under way (0.00% so far).',
        'when_subject': 'CL November', 'then_subject': 'CL December',
    }


def test_cycle_and_since_labels_and_two_symbols():
    study = {**STUDY, 'when_symbol': 'SPX', 'when_resourceID': '5', 'then_symbol': 'XOM', 'then_resourceID': '2',
             'when': {'mode': 'quarter', 'quarter': 3}, 'years': '100', 'since': 2000, 'pe': 'pe2'}
    query = study_query(study)
    text = study_text({**RESPONSE, 'pair_count': 6, 'first_year': 2002}, query)
    assert text['sentence'] == 'When SPX was down in Q3, what did XOM do in Q4? (midterm years only, since 2000)'
    assert text['years_label'] == '6 midterm years since 2002'
    assert study_params(query) == {
        'resourceID': '5', 'symbol': 'SPX', 'then_resourceID': '2', 'then_symbol': 'XOM', 'condition': 'down',
        'when_start': '07-01', 'when_days': '92', 'then_start': '10-01', 'then_days': '92', 'years': '100',
        'pe': 'pe2', 'since': '2000'}
    short = study_text({**RESPONSE, 'pair_count': 15, 'first_year': 1966}, study_query({**study, 'since': None}))
    assert short['years_label'] == '15 midterm years since 1966 (all the history there is)'


def test_custom_windows_wrap_like_the_dialog():
    when = {'mode': 'custom', 'fromMonth': 12, 'fromDay': 20, 'toMonth': 1, 'toDay': 10}
    assert resolve_window(when) == {'start': '12-20', 'days': 22, 'name': 'Dec 20 to Jan 10', 'phrase': 'from Dec 20 to Jan 10'}
    assert auto_then_window(when) == {'mode': 'custom', 'fromMonth': 1, 'fromDay': 11, 'toMonth': 2, 'toDay': 1}
    assert auto_then_window({'mode': 'month', 'month': 12}) == {'mode': 'month', 'month': 1}


def test_rounding_is_javascript_math_round():
    assert whole_percent(46.5) == '47%' and whole_percent(45.5) == '46%' and whole_percent(None) == '-'


def test_never_and_single_year_wording():
    never = study_text({**RESPONSE, 'summary': {'matching': None, 'others': RESPONSE['summary']['others']}}, study_query(STUDY))
    assert never['verdict'] == ['CL November was never down in these years.'] and never['meaning'] == ''
    one = {'count': 1, 'up': 1, 'pct_up': 100.0, 'average': 2.5}
    text = study_text({**RESPONSE, 'matched_count': 1, 'summary': {'matching': one, 'others': None}}, study_query(STUDY))
    assert text['verdict'] == ['CL November was down in 1 of 20 years. In that 1 year, CL December rose 1 time (100%), average +2.50%.']


def test_size_limit_wording_and_params():
    query = study_query({**STUDY, 'then_symbol': 'XOM', 'then_resourceID': '2', 'min_move': 5})
    text = study_text(RESPONSE, query)
    assert text['sentence'] == 'When CL was down more than 5% in November, what did XOM do in December?'
    assert text['verdict'][0].startswith('CL November was down more than 5% in 13 of 20 years.')
    assert text['meaning'].startswith('When CL November was down more than 5%, XOM December')
    assert text['live'].startswith('2026: CL November was down more than 5% (-14.28%).')
    assert text['condition_text'] == 'down more than 5%'
    assert study_params(query)['min_move'] == '5'
    assert 'min_move' not in study_params(study_query(STUDY))
    never = study_text({**RESPONSE, 'summary': {'matching': None, 'others': None}}, query)
    assert never['verdict'] == ['CL November was never down more than 5% in these years.']
    assert study_params(study_query({**STUDY, 'min_move': 2.5}))['min_move'] == '2.5'


# ---- Two conditions (owner 2026-12-07) ----
TWO = dict(STUDY, condition='up', when={'mode': 'month', 'month': 9},
           then={'mode': 'month', 'month': 12}, then_symbol='XOM', then_resourceID='2',
           and_symbol='CL', and_resourceID='7', and_condition='up',
           and_when={'mode': 'month', 'month': 11})


def test_two_condition_text_and_params():
    query = study_query(TWO)
    params = study_params(query)
    assert (params['and_symbol'], params['and_resourceID'], params['and_condition'],
            params['and_start'], params['and_days']) == ('CL', '7', 'up', '11-01', '30')
    assert 'and_min_move' not in params
    live = {'when_year': 2026, 'then_year': 2026, 'when_state': 'done', 'when_return': 2.5,
            'condition_met': True, 'then_state': 'running', 'then_return': 1.0,
            'and_year': 2026, 'and_state': 'done', 'and_return': -1.25, 'and_condition_met': False}
    text = study_text(dict(RESPONSE, live=live), query)
    assert text['sentence'] == 'When CL was up in September and up in November, what did XOM do in December?'
    assert text['verdict'][0].startswith('CL September and CL November were both up in 13 of 20 years.')
    assert text['meaning'].startswith('When CL September and CL November were both up, XOM December')
    assert text['live'] == ('2026: CL September was up (+2.50%). CL November was not up (-1.25%). '
                            'XOM December is under way (+1.00% so far).')
    assert text['when_clause'] == 'CL September and CL November were both up'
    assert text['and_subject'] == 'CL November'


def test_two_conditions_with_different_directions_and_none_matching():
    query = study_query(dict(TWO, and_symbol='XOM', and_resourceID='2', and_condition='down',
                             and_min_move=2))
    assert study_params(query)['and_min_move'] == '2'
    empty = dict(RESPONSE, summary={'matching': None, 'others': None}, live=None)
    assert study_text(empty, query)['verdict'] == [
        'CL September was up and XOM November was down more than 2% in none of these years.']
