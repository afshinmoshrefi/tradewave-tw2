"""Tara month ranking (2026-12-04): pure ranking/format, detection regex, follow-up."""
import datetime as dt
import re
import sys
from pathlib import Path

import pytest

APPSERVER = Path(__file__).parents[1] / 'appserver/appserver'
sys.path.insert(0, str(APPSERVER))

from month_rank import (MonthRankError, format_month_rank, month_entry_date,  # noqa: E402
                        rank_months, summarize_month)

pytestmark = pytest.mark.unit


def _payload(winners, losers, average, rets, last=2025):
    rows = [{'year': last - len(rets) + 1 + i, 'pct': '%s,1.0,-1.0' % r, 'completed': True}
            for i, r in enumerate(rets)]
    return {'stats': {'Num Winners': str(winners), 'Num Losers': str(losers),
                      'Avg Profit - All': '%.2f%%' % average}, 'ChartData4': rows}


def test_summarize_reads_engine_values_only():
    row = summarize_month(9, _payload(11, 9, -0.7, [1.0, -4.5, 2.0] ))
    assert (row['up'], row['count'], row['average']) == (11, 20, -0.7)
    assert (row['worst_year'], row['worst']) == (2024, -4.5)
    assert (row['first_year'], row['last_year']) == (2023, 2025)


def test_summarize_rejects_missing_stats():
    with pytest.raises(MonthRankError):
        summarize_month(1, {'stats': {}, 'ChartData4': []})


def test_incomplete_rows_are_ignored():
    p = _payload(2, 1, 1.0, [1.0, 2.0, -9.0])
    p['ChartData4'][-1]['completed'] = False
    assert summarize_month(1, p)['worst'] == 1.0


def _rows():
    ups = {1: 14, 2: 11, 3: 13, 4: 16, 5: 12, 6: 11, 7: 15, 8: 12, 9: 10, 10: 13, 11: 15, 12: 16}
    return [summarize_month(m, _payload(u, 20 - u, 0.1 * m, [1.0, -2.0])) for m, u in ups.items()]


def test_rank_sorts_by_up_then_average():
    ranked = rank_months(_rows())
    assert [r['month'] for r in ranked][:2] == [12, 4]          # 16 up: higher average first
    assert ranked[-1]['month'] == 9
    ups = [r['up'] for r in ranked]
    assert ups == sorted(ups, reverse=True)


def test_answer_names_rank_and_has_twelve_rows():
    text = format_month_rank(rank_months(_rows()), 'the S&P 500', 9)
    assert text.startswith('<b>September ranks 12th of 12 for the S&P 500: it rose in 10 of 20 years')
    assert text.count('<tr>') == 13 and 'Worst year' in text
    assert 'Past results, not a forecast.' in text and '—' not in text


def test_answer_without_month_leads_with_best_and_worst():
    text = format_month_rank(rank_months(_rows()), 'gold')
    assert 'December has been the strongest month' in text and 'September the weakest' in text


def test_entry_date_is_last_completed_occurrence():
    today = dt.date(2026, 12, 4)
    assert month_entry_date(9, today) == dt.date(2026, 9, 1)
    assert month_entry_date(12, today) == dt.date(2025, 12, 1)
    assert month_entry_date(2, dt.date(2028, 3, 1)) == dt.date(2028, 2, 1)   # leap month done


# Detection regex lives in chatbot, which needs the whole app to import; read it from source.
def _load_regexes():
    src = (APPSERVER / 'chatbot.py').read_text()
    start = src.index('_MONTH_WORD = ')
    end = src.index('_SYMBOL_PHRASE_RE')
    ns = {'re': re}
    exec(src[start:end], ns)
    return ns


@pytest.mark.parametrize('text', [
    'Is September really the worst month?', "what's the best month for SPX?",
    'rank the months for gold', 'which month is strongest for oil', 'weakest month for AAPL',
    'is march really the best?',
])
def test_detects_month_ranking_questions(text):
    assert _load_regexes()['_MONTH_RANK_RE'].search(text)


@pytest.mark.parametrize('text', [
    'how did SPX do in September?', 'what did gold do in March?', 'load TSLA',
    'is this year normal?', 'what happens to December if November is red?',
])
def test_single_window_questions_are_not_caught(text):
    assert not _load_regexes()['_MONTH_RANK_RE'].search(text)


def test_followup_detects_previous_month_answer():
    ns = _load_regexes()
    src = (APPSERVER / 'chatbot.py').read_text()
    assert '_MONTH_RANK_FIRST_LINE_RE.match(last_answer)' in src
    text = format_month_rank(rank_months(_rows()), 'the S&P 500', 9)
    assert ns['_MONTH_RANK_FIRST_LINE_RE'].match(text)
    assert ns['_MONTH_RANK_FIRST_LINE_RE'].match(format_month_rank(rank_months(_rows()), 'gold'))
    assert ns['_MONTH_IN_TEXT_RE'].search('is September really the worst?').group(1) == 'September'
