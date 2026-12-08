"""Timing Check (timing_check.py, owner 2026-12-08).

The ChartData4 engine is a fake that honors the real request contract (token,
exact_window, request echo with days_out = path days + 1) and the plan gate. Per-year
returns are chosen so the counting, halves rule and sign flip are checked exactly.
"""
import datetime as dt
import sys
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from flask import Flask, jsonify, request

sys.path.insert(0, str(Path(__file__).parents[1] / 'appserver/appserver'))

import study  # noqa: E402
from study import free_check_key, register_study  # noqa: E402
from timing_check import (TimingCheckError, candidate_weeks, register_timing_check,  # noqa: E402
                          verdict, week_result)

pytestmark = pytest.mark.unit

SECRET = 'test-only'
TODAY = dt.date(2026, 12, 8)
KEY = free_check_key('free1', TODAY)
LEVEL_MARKETS = {'6': ['0', '2'], '4': ['0'], '1': ['0']}


def _rows(changes, current=True):
    rows = [{'year': y, 'pct': '%s,1,-1' % c, 'price': '1,1', 'completed': True}
            for y, c in changes]
    if current:
        rows.append({'year': 2026, 'pct': '0,0,0', 'price': '0,0', 'completed': False})
    return rows


def _stats(changes, median):
    win = sum(1 for _, c in changes if c >= 0)
    return {'Num Winners': str(win), 'Num Losers': str(len(changes) - win),
            'Median Profit': '%s%%' % median, 'Avg Profit - All': '%s%%' % median}


# 20 years, 2006-2025. Price rose in 15 of 20 (in 7 of the older 10, 8 of the newer 10).
UP15 = [(2006 + i, c) for i, c in enumerate(
    [2, 3, -1, 4, 1, -2, 2, 5, -6, 1,
     3, 2, -1, 4, 2, 6, -3, 1, 2, 3])]


def _token(level='1', user='free1'):
    now = dt.datetime.now(dt.timezone.utc)
    claims = {'user': user, 'user_level': level, 'is_admin': False, 'aud': 'tw2-appserver',
              'iss': 'tw2-web', 'iat': now, 'exp': now + dt.timedelta(minutes=5)}
    token = jwt.encode(claims, SECRET, algorithm='HS256')
    return token, jwt.decode(token, SECRET, algorithms=['HS256'], audience='tw2-appserver',
                             issuer='tw2-web')


class FakeRedis:
    def __init__(self):
        self.data = {}

    def incr(self, key):
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    def decr(self, key):
        self.data[key] = self.data.get(key, 0) - 1
        return self.data[key]

    def expire(self, key, seconds):
        pass


def _engine(calls, changes=UP15, median=2, fail_at=None, locked=False):
    def chart_data(resource_id, date, symbol, days_out, yrs):
        claims = jwt.decode(request.args['token'], SECRET, algorithms=['HS256'],
                            audience='tw2-appserver', issuer='tw2-web')
        calls.append({'rid': resource_id, 'date': date, 'days': days_out, 'yrs': yrs,
                      'exact': request.args.get('exact_window'), 'level': claims['user_level']})
        if resource_id not in LEVEL_MARKETS.get(str(claims['user_level']), []):
            return jsonify({'message': 'not in plan'}), 403
        if fail_at is not None and len(calls) == fail_at:
            return jsonify({'error': 'boom'}), 500
        entry = '2026-03-01' if locked else date
        return jsonify({'ChartData4': _rows(changes), 'stats': _stats(changes, median),
                        'request': {'entry_date': entry, 'days_out': int(days_out) + 1}})
    return chart_data


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(study, 'emit', lambda *a, **k: None)


def _app(chart_data, redis_db=None):
    app = Flask(__name__)
    app.config['SECRET_KEY'] = SECRET
    limiter = SimpleNamespace(limit=lambda *a, **k: (lambda fn: fn))
    config = SimpleNamespace(exchange_mapping={'0': 'DJ30', '2': 'SP500'},
                             level_access_hierarchy=LEVEL_MARKETS,
                             FREE_BELIEF_CHECKS_PER_WEEK=3, STUDY_ANY_MARKET_LEVELS=('4',))
    register_study(app, config=config, check_for_token=lambda fn: fn, limiter=limiter,
                   chart_data=chart_data, market_today=lambda: TODAY,
                   is_date_locked=lambda level, rid, admin: False, redis_db=redis_db)
    register_timing_check(app, check_for_token=lambda fn: fn, limiter=limiter,
                          chart_data=chart_data, market_today=lambda: TODAY)
    return app


def _get(app, **q):
    token, _ = _token(q.pop('level', '6'))
    params = {'token': token, 'resourceID': '0', 'symbol': 'KO', 'action': 'sell',
              'weeks': '4', **q}
    return app.test_client().get('/TimingCheck', query_string=params)


# ---- pure rules ---------------------------------------------------------------------------

def test_candidate_weeks():
    assert candidate_weeks(4) == [1, 2, 3, 4]
    assert candidate_weeks(13) == list(range(1, 14))
    assert candidate_weeks(26) == list(range(2, 27, 2))


def test_sell_counts_years_the_price_rose_and_keeps_engine_figures():
    week = week_result(_rows(UP15), _stats(UP15, 2), 'sell')
    assert (week['count'], week['helped']) == (20, 15)
    assert week['older'] == {'count': 10, 'helped': 7, 'first': 2006, 'last': 2015}
    assert week['newer'] == {'count': 10, 'helped': 8, 'first': 2016, 'last': 2025}
    assert week['median_change'] == 2.0 and week['median_effect'] == 2.0
    assert (week['worst_year'], week['worst_change'], week['worst_effect']) == (2014, -6.0, -6.0)
    assert week['consistent'] is True


def test_buy_is_the_mirror_image():
    week = week_result(_rows(UP15), _stats(UP15, 2), 'buy')
    assert week['helped'] == 5                       # waiting helped a buyer when price fell
    assert week['median_effect'] == -2.0             # the middle year cost a buyer 2%
    assert (week['worst_year'], week['worst_effect']) == (2021, -6.0)
    assert week['consistent'] is False


def test_a_strong_count_from_one_half_only_is_not_consistent():
    # 14 of 20, but the older 10 helped only 4 times.
    changes = [(2006 + i, c) for i, c in enumerate([1, -1, -1, 1, -1, 1, -1, 1, -1, -1] + [1] * 10)]
    changes[0] = (2006, 1)
    week = week_result(_rows(changes), _stats(changes, 1), 'sell')
    assert week['helped'] == 14 and week['older']['helped'] == 4
    assert week['consistent'] is False


def test_median_must_help_too():
    assert week_result(_rows(UP15), _stats(UP15, -0.5), 'sell')['consistent'] is False


def test_zero_change_is_not_help_for_either_side():
    changes = [(2006 + i, 0) for i in range(10)]
    for action in ('buy', 'sell'):
        assert week_result(_rows(changes), _stats(changes, 0), action)['helped'] == 0


def test_engine_counts_must_match_the_rows():
    with pytest.raises(TimingCheckError):
        week_result(_rows(UP15), {**_stats(UP15, 2), 'Num Losers': '9'}, 'sell')


def test_verdicts():
    good = week_result(_rows(UP15), _stats(UP15, 2), 'sell')
    flat = week_result(_rows(UP15), _stats(UP15, -1), 'sell')
    few = week_result(_rows(UP15[:6]), _stats(UP15[:6], 2), 'sell')
    assert verdict([flat, good]) == 'consistent'
    assert verdict([flat, flat]) == 'none'
    assert verdict([good, few]) == 'few_years'


# ---- the endpoint -------------------------------------------------------------------------

def test_endpoint_runs_one_exact_window_per_week_from_today():
    calls = []
    res = _get(_app(_engine(calls)), weeks='4', years='20')
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert [c['days'] for c in calls] == ['7', '14', '21', '28']
    assert {c['date'] for c in calls} == {'2026-12-08'} and {c['exact'] for c in calls} == {'1'}
    assert {c['yrs'] for c in calls} == {'20'}
    assert [w['date'] for w in body['weeks']] == ['2026-12-15', '2026-12-22', '2026-12-29', '2027-01-05']
    assert body['verdict'] == 'consistent' and body['consistent_weeks'] == [1, 2, 3, 4]
    assert (body['sample_years'], body['first_year'], body['last_year']) == (20, 2006, 2025)
    assert body['access']['mode'] == 'plan'
    assert res.headers['Cache-Control'] == 'private, no-store'


@pytest.mark.parametrize('query, message', [
    ({'action': 'hold'}, 'Choose Buy or Sell.'),
    ({'weeks': '5'}, 'Choose 4, 8, 13 or 26 weeks.'),
    ({'years': '30'}, 'Choose 10, 15 or 20 years.'),
    ({'symbol': 'K O'}, 'Enter a valid symbol.'),
])
def test_bad_input_is_refused_before_any_engine_call(query, message):
    calls = []
    res = _get(_app(_engine(calls)), **query)
    assert res.status_code == 400 and res.get_json()['error'] == message
    assert calls == []


def test_free_user_spends_one_check_for_the_whole_answer():
    redis_db, calls = FakeRedis(), []
    res = _get(_app(_engine(calls), redis_db), level='1', resourceID='2')
    assert res.status_code == 200, res.get_json()
    assert redis_db.data[KEY] == 1 and len(calls) == 4
    assert {c['level'] for c in calls} == {'6'}           # the in-process grant
    assert res.get_json()['access'] == {'mode': 'free_check', 'free_checks_left': 2,
                                        'free_checks_per_week': 3}


def test_engine_failure_mid_way_refunds_the_check():
    redis_db, calls = FakeRedis(), []
    res = _get(_app(_engine(calls, fail_at=3), redis_db), level='1', resourceID='2')
    assert res.status_code == 502
    assert redis_db.data[KEY] == 0


def test_moved_entry_date_is_refused():
    res = _get(_app(_engine([], locked=True)))
    assert res.status_code == 403 and 'unlocked dates' in res.get_json()['error']


def test_engine_grant_is_never_a_caller_credential():
    app = _app(_engine([]))
    token, claims = _token('6')
    grant = jwt.encode({**claims, 'study_grant': True}, SECRET, algorithm='HS256')
    res = app.test_client().get('/TimingCheck', query_string={
        'token': grant, 'resourceID': '0', 'symbol': 'KO', 'action': 'sell', 'weeks': '4'})
    assert res.status_code == 401
