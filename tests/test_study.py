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

import study  # noqa: E402
from study import StudyError, free_check_key, plan_windows, register_study  # noqa: E402

pytestmark = pytest.mark.unit

SECRET = 'test-only'
TODAY = dt.date(2026, 12, 1)
# WHEN (Nov) and THEN (Dec) engine returns by entry year.
NOV = {2020: -2.0, 2021: 3.0, 2022: -1.0, 2023: 0.0, 2024: -4.0, 2025: 5.0, 2026: -14.0}
DEC = {2020: 4.0, 2021: -1.0, 2022: 2.0, 2023: 1.0, 2024: -3.0, 2025: 6.0}


def _token(level='6', admin=False, user='u'):
    now = dt.datetime.now(dt.timezone.utc)
    return jwt.encode({'user': user, 'user_level': level, 'is_admin': admin,
                       'aud': 'tw2-appserver', 'iss': 'tw2-web', 'iat': now,
                       'exp': now + dt.timedelta(minutes=5)}, SECRET, algorithm='HS256')


class FakeRedis:
    def __init__(self, broken=False):
        self.data, self.ttl, self.broken = {}, {}, broken

    def incr(self, key):
        if self.broken:
            raise ConnectionError('redis down')
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    def decr(self, key):
        self.data[key] = self.data.get(key, 0) - 1
        return self.data[key]

    def expire(self, key, seconds):
        self.ttl[key] = seconds


def _fake_engine(calls, locked_date=None, fail=False):
    def chart_data(resource_id, date, symbol, days_out, yrs):
        claims = jwt.decode(request.args['token'], SECRET, algorithms=['HS256'],
                            audience='tw2-appserver', issuer='tw2-web')
        calls.append({'date': date, 'yrs': yrs, 'rid': resource_id, 'sym': symbol,
                      'claims': claims, **request.args})
        if fail:
            return jsonify({'error': 'boom'}), 500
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


def _config(plan=('7',), per_week=3, **extra):
    return SimpleNamespace(exchange_mapping={'7': 'FUT', '2': 'US', '5': 'IDX'},
                           level_access_hierarchy={'6': list(plan), '1': ['2'],
                                                   '4': ['2']},
                           FREE_BELIEF_CHECKS_PER_WEEK=per_week,
                           STUDY_ANY_MARKET_LEVELS=('2', '4', '5'), **extra)


@pytest.fixture
def events(monkeypatch):
    seen = []
    monkeypatch.setattr(study, 'emit', lambda name, user_id=None, **p: seen.append((name, p)))
    return seen


@pytest.fixture
def client_factory(events):
    def make(locked=False, locked_date=None, plan=('7',), redis_db=None, per_week=3, fail=False):
        app = Flask(__name__)
        app.config['SECRET_KEY'] = SECRET
        calls = []
        limiter = SimpleNamespace(limit=lambda *a, **k: (lambda fn: fn))
        register_study(
            app, config=_config(plan, per_week),
            check_for_token=lambda fn: fn, limiter=limiter,
            chart_data=_fake_engine(calls, locked_date, fail), market_today=lambda: TODAY,
            is_date_locked=(lambda level, rid, admin: locked if level == '6' else
                            (not admin and level == '1')),
            redis_db=redis_db)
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


def test_plan_path_uses_the_caller_token_and_reports_plan_mode(client_factory):
    client, calls = client_factory(redis_db=FakeRedis())
    token = _token()
    data = _get(client, token=token).get_json()
    assert data['access'] == {'mode': 'plan', 'free_checks_left': None,
                              'free_checks_per_week': 3}
    assert all(c['token'] == token and 'study_grant' not in c['claims'] for c in calls)


def test_silently_moved_engine_date_is_refused(client_factory):
    client, _ = client_factory(locked_date='2026-12-01')
    assert _get(client).status_code == 403


def test_market_outside_plan_without_counter_fails_closed(client_factory):
    # A level outside STUDY_ANY_MARKET_LEVELS is a free check; no Redis -> 503, not a grant.
    client, calls = client_factory(plan=(), redis_db=None)
    response = _get(client)
    assert response.status_code == 503 and 'try again' in response.get_json()['error']
    assert calls == []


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


def test_then_market_outside_plan_counts_as_a_free_check(client_factory):
    redis_db = FakeRedis()
    client, _ = client_factory(plan=('7',), redis_db=redis_db)
    response = _get(client, then_symbol='XOM', then_resourceID='2')
    assert response.status_code == 200
    assert response.get_json()['access']['mode'] == 'free_check'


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
        app, config=_config(),
        check_for_token=lambda fn: fn, limiter=SimpleNamespace(limit=lambda *a, **k: (lambda fn: fn)),
        chart_data=chart_data, market_today=lambda: TODAY, is_date_locked=lambda level, rid, admin: False)
    assert _get(app.test_client()).status_code == 200
    assert hooks['set'] >= 3 and hooks['ran'] == hooks['set']


# ---- Free belief checks and any-market levels (owner decision 2026-12-04) ----------

KEY = free_check_key('free1', TODAY)


def _free(client, **overrides):
    return _get(client, token=_token('1', user='free1'), **overrides)


def test_free_check_key_uses_the_iso_week():
    assert KEY == 'tw:study_free_checks:free1:2026-W49'
    assert free_check_key('u', dt.date(2027, 1, 1)) == 'tw:study_free_checks:u:2026-W53'


def test_free_user_gets_crude_then_exxon_and_the_counter_counts_down(client_factory, events):
    redis_db = FakeRedis()
    client, calls = client_factory(redis_db=redis_db)
    lefts = []
    for _ in range(3):
        response = _free(client, then_symbol='XOM', then_resourceID='2')
        assert response.status_code == 200
        access = response.get_json()['access']
        assert access['mode'] == 'free_check' and access['free_checks_per_week'] == 3
        lefts.append(access['free_checks_left'])
    assert lefts == [2, 1, 0]
    assert redis_db.data[KEY] == 3 and redis_db.ttl[KEY] == 8 * 24 * 3600
    # The engine ran with a short grant, not the free caller's level.
    grant = calls[0]['claims']
    assert grant['user_level'] == '6' and grant['study_grant'] is True
    assert grant['is_admin'] is False and grant['user'] == 'free1'
    assert grant['exp'] - grant['iat'] <= 60
    names = [name for name, _ in events]
    assert names.count('study_run') == 3 and names.count('free_check_used') == 3
    assert ('free_check_used', {'left': 0, 'per_week': 3}) in events
    assert all('text' not in params and 'question' not in params for _, params in events)


def test_free_user_spx_study_is_a_free_check(client_factory):
    client, calls = client_factory(redis_db=FakeRedis())
    data = _free(client, resourceID='5', symbol='SPX').get_json()
    assert data['access']['mode'] == 'free_check'
    assert {c['rid'] for c in calls} == {'5'}


def test_exhausted_quota_is_a_403_with_the_upgrade_payload(client_factory, events):
    redis_db = FakeRedis()
    redis_db.data[KEY] = 3
    client, calls = client_factory(redis_db=redis_db)
    response = _free(client)
    assert response.status_code == 403
    assert response.get_json() == {
        'error': 'You used your 3 free belief checks this week. Upgrade for unlimited checks.',
        'free_checks_left': 0, 'free_checks_per_week': 3, 'upgrade': True}
    assert redis_db.data[KEY] == 3 and calls == []
    assert [n for n, _ in events] == ['free_checks_exhausted', 'study_blocked_plan']


def test_config_value_is_honored(client_factory):
    redis_db = FakeRedis()
    redis_db.data[KEY] = 3
    client, _ = client_factory(redis_db=redis_db, per_week=5)
    access = _free(client).get_json()['access']
    assert access == {'mode': 'free_check', 'free_checks_left': 1, 'free_checks_per_week': 5}


def test_a_failed_study_refunds_the_check(client_factory):
    redis_db = FakeRedis()
    client, _ = client_factory(redis_db=redis_db, fail=True)
    assert _free(client).status_code == 502
    assert redis_db.data[KEY] == 0


def test_bad_input_never_spends_a_check(client_factory):
    redis_db = FakeRedis()
    client, _ = client_factory(redis_db=redis_db)
    assert _free(client, condition='sideways').status_code == 400
    assert KEY not in redis_db.data


def test_redis_error_is_a_503_not_a_grant(client_factory, events):
    client, calls = client_factory(redis_db=FakeRedis(broken=True))
    response = _free(client)
    assert response.status_code == 503
    assert 'try again' in response.get_json()['error']
    assert calls == []
    assert ('study_blocked_plan', {'reason': 'quota_unavailable', 'level': '1'}) in events


def test_analyst_gets_spx_with_any_market_and_no_counter(client_factory):
    redis_db = FakeRedis()
    client, calls = client_factory(redis_db=redis_db)
    response = _get(client, token=_token('4', user='analyst'), resourceID='5', symbol='SPX')
    assert response.status_code == 200
    assert response.get_json()['access'] == {'mode': 'any_market', 'free_checks_left': None,
                                             'free_checks_per_week': 3}
    assert redis_db.data == {}
    assert all(c['claims']['study_grant'] is True for c in calls)


def test_the_grant_token_never_appears_in_the_response(client_factory):
    client, calls = client_factory(redis_db=FakeRedis())
    response = _free(client)
    body = response.get_data(as_text=True)
    grants = {c['token'] for c in calls}
    assert grants and not any(g in body for g in grants)
    assert 'study_grant' not in body and not any(g in str(response.headers) for g in grants)


@pytest.mark.parametrize('param', [{'mode': 'any_market'}, {'mode': 'plan'},
                                   {'access': 'any_market'}, {'study_grant': '1'},
                                   {'free_check': '0'}, {'user_level': '6'}])
def test_a_query_param_cannot_force_a_mode(client_factory, param):
    redis_db = FakeRedis()
    redis_db.data[KEY] = 3
    client, calls = client_factory(redis_db=redis_db)
    assert _free(client, **param).status_code == 403
    assert calls == []


def test_a_grant_token_is_refused_as_a_caller_credential(client_factory):
    now = dt.datetime.now(dt.timezone.utc)
    grant = jwt.encode({'user': 'free1', 'user_level': '6', 'study_grant': True,
                        'aud': 'tw2-appserver', 'iss': 'tw2-web', 'iat': now,
                        'exp': now + dt.timedelta(seconds=60)}, SECRET, algorithm='HS256')
    client, calls = client_factory(redis_db=FakeRedis())
    assert _get(client, token=grant).status_code == 401
    assert calls == []


def test_preview_never_spends_a_check(client_factory):
    redis_db = FakeRedis()
    client, calls = client_factory(redis_db=redis_db)
    response = _free(client, preview='1')
    assert response.status_code == 403 and response.get_json()['preview'] is True
    assert redis_db.data == {} and calls == []
    # preview does not change a paid plan run
    assert _get(client, preview='1').status_code == 200


def test_signed_out_user_gets_no_free_checks(client_factory):
    redis_db = FakeRedis()
    client, calls = client_factory(redis_db=redis_db)
    response = _get(client, token=_token('1', user='0'))
    assert response.status_code == 403 and redis_db.data == {}


def test_admin_is_unchanged(client_factory):
    client, calls = client_factory(plan=(), redis_db=FakeRedis())
    data = _get(client, token=_token('1', admin=True), resourceID='5', symbol='SPX').get_json()
    assert data['access']['mode'] == 'plan'
    assert all('study_grant' not in c['claims'] for c in calls)


def test_chatbot_check_for_token_refuses_a_grant_token():
    import chatbot  # appserver/appserver is on sys.path above
    app = Flask(__name__)
    app.config['SECRET_KEY'] = SECRET

    @app.route('/probe')
    @chatbot.check_for_token
    def probe():
        return 'ok'

    now = dt.datetime.now(dt.timezone.utc)
    claims = {'user': 'free1', 'user_level': '6', 'aud': 'tw2-appserver', 'iss': 'tw2-web',
              'iat': now, 'exp': now + dt.timedelta(seconds=60)}
    client = app.test_client()
    assert client.get('/probe', query_string={
        'token': jwt.encode(claims, SECRET, algorithm='HS256')}).status_code == 200
    assert client.get('/probe', query_string={
        'token': jwt.encode({**claims, 'study_grant': True}, SECRET, algorithm='HS256')}
    ).status_code == 401


# ---- Size limits ("down more than 5%"), owner-approved 2026-12-04 ------------------

def test_min_move_down_matches_at_the_boundary_and_echoes(client_factory):
    client, calls = client_factory()
    data = _get(client, min_move='2').get_json()
    # NOV: 2020 -2.0 (exactly at the size: matches), 2022 -1.0 (too small), 2024 -4.0.
    assert [p['when_year'] for p in data['pairs'] if p['matched']] == [2020, 2024]
    assert [p['when_year'] for p in data['pairs'] if not p['matched']] == [2021, 2022, 2023, 2025]
    assert data['request']['min_move'] == 2 and data['matched_count'] == 2
    assert data['live']['condition_met'] is True            # 2026: -14.0
    assert 'more than 2% when its WHEN return was -2% or lower' in data['conventions']
    assert 'every other completed year' in data['conventions']
    stat_calls = [c['entry_years'] for c in calls if c.get('entry_years')]
    assert stat_calls[:2] == ['2020,2024', '2021,2022,2023,2025']


def test_min_move_up_and_decimals(client_factory):
    client, _ = client_factory()
    data = _get(client, condition='up', min_move='3').get_json()
    assert [p['when_year'] for p in data['pairs'] if p['matched']] == [2021, 2025]   # 3.0 counts
    data = _get(client, condition='up', min_move='4.5').get_json()
    assert [p['when_year'] for p in data['pairs'] if p['matched']] == [2025]
    assert data['request']['min_move'] == 4.5
    assert 'up more than 4.5% when its WHEN return was +4.5% or higher' in data['conventions']


def test_min_move_live_year_not_big_enough(client_factory):
    client, _ = client_factory()
    data = _get(client, min_move='20').get_json()
    assert data['live']['condition_met'] is False and data['matched_count'] == 0


def test_without_min_move_the_answer_is_unchanged(client_factory):
    client, _ = client_factory()
    data = _get(client).get_json()
    assert 'min_move' not in data['request']
    assert data['conventions'].startswith(
        'Returns and statistics are TradeWave engine values for each window. A year counts as '
        'down when its WHEN return was below zero and as up when it was above zero. In the '
        'statistics,')
    assert _get(client, min_move='').get_json()['request'] == data['request']


@pytest.mark.parametrize('value', ['0', '0.00', '-5', '100.01', '101', '5%', '5.123', '1e1',
                                   'abc', ' ', '5.', '.5', 'nan', 'inf', '1000'])
def test_bad_min_move_is_rejected_before_any_engine_call(client_factory, value):
    client, calls = client_factory()
    response = _get(client, min_move=value)
    assert response.status_code == 400 and calls == []


@pytest.mark.parametrize('value, expected', [('5', 5), ('2.5', 2.5), ('100', 100), ('0.01', 0.01),
                                             ('12.25', 12.25)])
def test_parse_min_move_accepts_percent_values(value, expected):
    assert study.parse_min_move(value) == expected


def test_bad_min_move_never_spends_a_free_check(client_factory):
    redis_db = FakeRedis()
    client, _ = client_factory(plan=(), redis_db=redis_db)
    assert _get(client, token=_token(level='1'), resourceID='7', min_move='0').status_code == 400
    assert redis_db.data == {}
