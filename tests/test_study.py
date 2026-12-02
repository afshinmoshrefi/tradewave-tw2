"""Study route (TW-TASK-0038): year matching, engine calls and errors.

The ChartData4 engine is replaced by a fake that honors the same request contract
(exact_window, comparison_direction, entry_years, request echo). The real engine's
entry_years behavior is covered in test_chartdata_evidence.py.
"""
import datetime as dt
import sys
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from flask import after_this_request, Flask, jsonify, request

sys.path.insert(0, str(Path(__file__).parents[1] / 'appserver/appserver'))

from study import StudyError, plan_windows, register_study  # noqa: E402

pytestmark = pytest.mark.unit

SECRET = 'test-only'
TODAY = dt.date(2026, 12, 1)
# WHEN (Nov) and THEN (Dec) engine returns by entry year.
NOV = {2020: -2.0, 2021: 3.0, 2022: -1.0, 2023: 0.0, 2024: -4.0, 2025: 5.0, 2026: -14.0}
DEC = {2020: 4.0, 2021: -1.0, 2022: 2.0, 2023: 1.0, 2024: -3.0, 2025: 6.0}


def _token(level='6', admin=False):
    now = dt.datetime.now(dt.timezone.utc)
    return jwt.encode({'user': 'u', 'user_level': level, 'is_admin': admin,
                       'aud': 'tw2-appserver', 'iss': 'tw2-web', 'iat': now,
                       'exp': now + dt.timedelta(minutes=5)}, SECRET, algorithm='HS256')


def _fake_engine(calls, locked_date=None):
    def chart_data(resource_id, date, symbol, days_out, yrs):
        calls.append({'date': date, 'yrs': yrs, 'rid': resource_id, 'sym': symbol, **request.args})
        series = NOV if date.endswith('-11-01') else DEC
        year = int(date[:4])
        rows = []
        for y in sorted(series):
            if y > year:
                continue
            rows.append({'year': y, 'pct': '%s,1,-1' % series[y], 'price': '1,1', 'completed': True})
        if date.endswith('-12-01'):
            rows.append({'year': year, 'pct': '0,0,0', 'price': '0,0', 'completed': False})
        entry_years = request.args.get('entry_years')
        stats = {}
        if entry_years:
            keep = {int(v) for v in entry_years.split(',')}
            values = [series[y] for y in sorted(keep) if y in series]
            if values:
                winners = sum(v >= 0 for v in values)
                stats = {'Num Winners': str(winners), 'Num Losers': str(len(values) - winners),
                         'Percent Profitable': '%s%%' % round(100 * winners / len(values), 2),
                         'Avg Profit - All': '1.0%', 'Median Profit': '2.0%'}
        echo = {'entry_date': locked_date or date, 'days_out': int(days_out) + 1,
                'years': int(yrs) if yrs.isdigit() else int(yrs.split('-')[1])}
        return jsonify({'ChartData4': rows, 'stats': stats, 'request': echo})
    return chart_data


@pytest.fixture
def client_factory():
    def make(locked=False, locked_date=None, plan=('7',)):
        app = Flask(__name__)
        app.config['SECRET_KEY'] = SECRET
        calls = []
        limiter = SimpleNamespace(limit=lambda *a, **k: (lambda fn: fn))
        register_study(
            app, config=SimpleNamespace(exchange_mapping={'7': 'FUT', '2': 'US'},
                                        level_access_hierarchy={'6': list(plan), '1': []}),
            check_for_token=lambda fn: fn, limiter=limiter,
            chart_data=_fake_engine(calls, locked_date), market_today=lambda: TODAY,
            is_date_locked=lambda level, rid, admin: locked)
        return app.test_client(), calls
    return make


def _get(client, **overrides):
    query = {'resourceID': '7', 'symbol': 'CL', 'condition': 'down', 'when_start': '11-01',
             'when_days': '30', 'then_start': '12-01', 'then_days': '31', 'years': '10',
             'token': _token()}
    query.update(overrides)
    return client.get('/Study', query_string=query)


def test_down_november_splits_years_and_uses_engine_statistics(client_factory):
    client, calls = client_factory()
    response = _get(client)
    assert response.status_code == 200
    data = response.get_json()
    matched = [p['when_year'] for p in data['pairs'] if p['matched']]
    others = [p['when_year'] for p in data['pairs'] if not p['matched']]
    assert matched == [2020, 2022, 2024]
    assert others == [2021, 2023, 2025]          # a flat WHEN year is not "down"
    assert data['summary']['matching'] == {'count': 3, 'up': 2, 'down': 1, 'pct_up': 66.67,
                                           'average': 1.0, 'median': 2.0}
    assert data['small_sample'] is True
    assert data['live'] == {'when_year': 2026, 'then_year': 2026, 'when_state': 'done',
                            'when_return': -14.0, 'condition_met': True,
                            'then_state': 'waiting', 'then_return': None}
    stat_calls = [c for c in calls if c.get('entry_years')]
    assert [c['entry_years'] for c in stat_calls] == ['2020,2022,2024', '2021,2023,2025',
                                                      '2020,2021,2022,2023,2024,2025']
    assert all(c['exact_window'] == '1' and c['comparison_direction'] == 'long' for c in calls)
    assert 'price' not in str(data['pairs'])


def test_up_condition_and_pe_years_value(client_factory):
    client, calls = client_factory()
    data = _get(client, condition='up', pe='pe2').get_json()
    assert [p['when_year'] for p in data['pairs'] if p['matched']] == [2021, 2025]
    assert calls[0]['yrs'] == 'pe2-11'


def test_date_locked_plan_is_refused(client_factory):
    client, _ = client_factory(locked=True)
    response = _get(client)
    assert response.status_code == 403
    assert 'unlocked dates' in response.get_json()['error']


def test_silently_moved_engine_date_is_refused(client_factory):
    client, _ = client_factory(locked_date='2026-12-01')
    assert _get(client).status_code == 403


def test_market_outside_plan_is_refused(client_factory):
    client, _ = client_factory(plan=())
    assert _get(client).status_code == 403


@pytest.mark.parametrize('field, value', [
    ('condition', 'sideways'), ('when_start', '13-01'), ('when_days', '0'),
    ('years', '1'), ('pe', 'pe9'), ('symbol', 'bad symbol!'),
])
def test_bad_inputs_are_rejected(client_factory, field, value):
    client, _ = client_factory()
    assert _get(client, **{field: value}).status_code == 400


def test_plan_windows_places_then_after_when():
    today = dt.date(2026, 12, 1)
    assert plan_windows(today, '11-01', 30, '12-01', 31) == (
        dt.date(2026, 11, 1), dt.date(2026, 12, 1), 0)
    assert plan_windows(today, '12-01', 31, '01-01', 31) == (
        dt.date(2026, 12, 1), dt.date(2027, 1, 1), 1)
    assert plan_windows(today, '10-01', 92, '01-01', 90)[2] == 1
    # A THEN date inside the WHEN window moves to the next year.
    assert plan_windows(today, '11-01', 30, '11-15', 10)[1:] == (dt.date(2027, 11, 15), 1)
    with pytest.raises(StudyError):
        plan_windows(today, '02-29', 10, '03-15', 10)


def test_then_window_can_study_a_different_symbol_in_another_market(client_factory):
    # Crude (futures) down in November -> what did XOM (stocks) do in December?
    client, calls = client_factory(plan=('7', '2'))
    data = _get(client, then_symbol='xom', then_resourceID='2').get_json()
    assert data['request']['then_symbol'] == 'XOM' and data['request']['then_resourceID'] == '2'
    when_calls = [c for c in calls if c['date'].endswith('-11-01')]
    then_calls = [c for c in calls if c['date'].endswith('-12-01')]
    assert {(c['rid'], c['sym']) for c in when_calls} == {('7', 'CL')}
    assert {(c['rid'], c['sym']) for c in then_calls} == {('2', 'XOM')}
    assert len(then_calls) == 4      # the year rows plus the three group statistics


def test_then_market_outside_plan_is_refused(client_factory):
    client, _ = client_factory(plan=('7',))
    response = _get(client, then_symbol='XOM', then_resourceID='2')
    assert response.status_code == 403


def test_since_keeps_only_years_from_the_first_year_on(client_factory):
    client, calls = client_factory()
    data = _get(client, since='2022').get_json()
    assert [p['when_year'] for p in data['pairs']] == [2022, 2023, 2024, 2025]
    assert data['first_year'] == 2022 and data['last_year'] == 2025
    assert data['request']['since'] == 2022
    assert data['live']['when_year'] == 2026


def test_since_with_a_cycle_asks_for_all_cycle_years(client_factory):
    client, calls = client_factory()
    _get(client, pe='pe2', since='2000')
    assert calls[0]['yrs'] == 'pe2-100'


@pytest.mark.parametrize('since', ['1899', '2100', 'abc'])
def test_bad_first_year_is_refused(client_factory, since):
    client, _ = client_factory()
    assert _get(client, since=since).status_code == 400


def test_lookback_keeps_only_the_last_finished_years(client_factory):
    client, _ = client_factory()
    data = _get(client, years='3').get_json()
    assert [p['when_year'] for p in data['pairs']] == [2023, 2024, 2025]



def test_inner_engine_requests_run_their_after_request_hooks():
    """ChartData4 releases its single-flight lock in after_this_request; the in-process
    engine call must run that hook, or the next same study waits for the lock's TTL."""
    calls, hooks = [], {'set': 0, 'ran': 0}
    engine = _fake_engine(calls)

    def chart_data(*args):
        hooks['set'] += 1

        @after_this_request
        def release(response):
            hooks['ran'] += 1
            return response
        return engine(*args)

    app = Flask(__name__)
    app.config['SECRET_KEY'] = SECRET
    register_study(
        app, config=SimpleNamespace(exchange_mapping={'7': 'FUT'}, level_access_hierarchy={'6': ['7']}),
        check_for_token=lambda fn: fn, limiter=SimpleNamespace(limit=lambda *a, **k: (lambda fn: fn)),
        chart_data=chart_data, market_today=lambda: TODAY, is_date_locked=lambda level, rid, admin: False)
    assert _get(app.test_client()).status_code == 200
    assert hooks['set'] >= 3 and hooks['ran'] == hooks['set']
