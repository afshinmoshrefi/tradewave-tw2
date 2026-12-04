"""'Is this year normal?' on the free weekly belief checks (owner decision 2026-12-04).

year_normal.py shares /Study's access rules through app.extensions['tw_study_access']:
plan users run on their own token, Navigator/Analyst get an in-process grant, everyone
else spends one free check per answer. The ChartData4 engine is a fake that honors the
same request contract (token, exact_window, request echo) and enforces the plan gate.
"""
import datetime as dt
import sys
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from flask import Flask, g, jsonify, request

sys.path.insert(0, str(Path(__file__).parents[1] / 'appserver/appserver'))

import study  # noqa: E402
from study import free_check_key, register_study  # noqa: E402
from month_rank import MonthRankError, register_month_rank  # noqa: E402
from year_normal import YearNormalError, register_year_normal  # noqa: E402

pytestmark = pytest.mark.unit

SECRET = 'test-only'
TODAY = dt.date(2026, 12, 1)
KEY = free_check_key('free1', TODAY)
LEVEL_MARKETS = {'6': ['2', '5', '7'], '4': ['2'], '2': ['2'], '1': ['2']}


def _claims(level='1', user='free1', admin=False):
    now = dt.datetime.now(dt.timezone.utc)
    return {'user': user, 'user_level': level, 'is_admin': admin, 'aud': 'tw2-appserver',
            'iss': 'tw2-web', 'iat': now, 'exp': now + dt.timedelta(minutes=5)}


def _token(claims):
    return jwt.encode(claims, SECRET, algorithm='HS256')


def _verified(level='1', user='free1', admin=False):
    """(token, claims) exactly as check_for_token leaves them on flask.g."""
    token = _token(_claims(level, user, admin))
    return token, jwt.decode(token, SECRET, algorithms=['HS256'], audience='tw2-appserver',
                             issuer='tw2-web')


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


def _engine(calls, fail=False):
    """Fake ChartData4: decodes the token it is given and applies the plan gate like the
    real engine (403 outside the plan; free level '1' is date-locked, so it echoes a
    moved entry date)."""
    def chart_data(resource_id, date, symbol, days_out, yrs):
        claims = jwt.decode(request.args['token'], SECRET, algorithms=['HS256'],
                            audience='tw2-appserver', issuer='tw2-web')
        calls.append({'rid': resource_id, 'sym': symbol, 'claims': claims,
                      'token': request.args['token']})
        level = str(claims.get('user_level'))
        if not claims.get('is_admin') and resource_id not in LEVEL_MARKETS.get(level, []):
            return jsonify({'message': 'not in plan'}), 403
        if fail:
            return jsonify({'error': 'boom'}), 500
        rows = [{'year': y, 'pct': '%s,1,%s' % (y - 2020, -y + 2015), 'price': '1,1',
                 'completed': True} for y in range(2016, 2026)]
        rows.append({'year': 2026, 'pct': '3.5,4,-6.5', 'price': '1,1', 'completed': False})
        entry = '2026-03-01' if level == '1' and not claims.get('is_admin') else date
        stats = {'Num Winners': '6', 'Num Losers': '4', 'Avg Profit - All': '1.0'}
        return jsonify({'ChartData4': rows, 'stats': stats, 'request': {'entry_date': entry}})
    return chart_data


@pytest.fixture
def events(monkeypatch):
    seen = []
    monkeypatch.setattr(study, 'emit', lambda name, user_id=None, **p: seen.append((name, p)))
    return seen


@pytest.fixture
def make(events):
    def build(redis_db=None, fail=False, per_week=3, with_study=True):
        app = Flask(__name__)
        app.config['SECRET_KEY'] = SECRET
        calls = []
        chart_data = _engine(calls, fail)
        if with_study:
            config = SimpleNamespace(
                exchange_mapping={'2': 'US', '5': 'IDX', '7': 'FUT'},
                level_access_hierarchy=LEVEL_MARKETS,
                FREE_BELIEF_CHECKS_PER_WEEK=per_week, STUDY_ANY_MARKET_LEVELS=('2', '4', '5'))
            register_study(
                app, config=config, check_for_token=lambda fn: fn,
                limiter=SimpleNamespace(limit=lambda *a, **k: (lambda fn: fn)),
                chart_data=chart_data, market_today=lambda: TODAY,
                is_date_locked=lambda level, rid, admin: not admin and level == '1',
                redis_db=redis_db)
        register_year_normal(app, chart_data=chart_data, market_today=lambda: TODAY)
        register_month_rank(app, chart_data=chart_data, market_today=lambda: TODAY)
        return app, calls
    return build


def _ask(app, level='1', user='free1', rid='5', symbol='SPX', admin=False):
    token, claims = _verified(level, user, admin)
    with app.app_context():
        return app.extensions['tw_year_normal'](token, claims, rid, symbol)


# ---- the year_normal engine call ----------------------------------------------------------

def test_free_user_gets_the_spx_answer_and_the_counter_moves(make, events):
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    lefts = []
    for _ in range(3):
        info = _ask(app)
        assert info['return'] == 3.5 and info['past_count'] == 10
        assert info['access']['mode'] == 'free_check'
        lefts.append(info['access']['free_checks_left'])
    assert lefts == [2, 1, 0]
    assert redis_db.data[KEY] == 3 and redis_db.ttl[KEY] == 8 * 24 * 3600
    grant = calls[0]['claims']
    assert grant['user_level'] == '6' and grant['study_grant'] is True
    assert grant['user'] == 'free1' and grant['is_admin'] is False
    assert grant['exp'] - grant['iat'] <= 60
    used = [p for n, p in events if n == 'free_check_used']
    assert used == [{'left': 2, 'per_week': 3, 'source': 'year_normal'},
                    {'left': 1, 'per_week': 3, 'source': 'year_normal'},
                    {'left': 0, 'per_week': 3, 'source': 'year_normal'}]


def test_free_checks_are_shared_with_ask_a_question(make):
    redis_db = FakeRedis()
    redis_db.data[KEY] = 2            # two /Study runs this week
    app, _ = make(redis_db=redis_db)
    assert _ask(app)['access']['free_checks_left'] == 0
    assert redis_db.data[KEY] == 3


def test_exhausted_quota_is_the_upgrade_message_and_no_answer(make, events):
    redis_db = FakeRedis()
    redis_db.data[KEY] = 3
    app, calls = make(redis_db=redis_db)
    with pytest.raises(YearNormalError) as err:
        _ask(app)
    assert err.value.code == 'exhausted'
    assert err.value.message == ('You used your 3 free belief checks this week. '
                                 'Upgrade for unlimited checks.')
    assert calls == [] and redis_db.data[KEY] == 3
    assert events == [
        ('free_checks_exhausted', {'level': '1', 'per_week': 3, 'source': 'year_normal'}),
        ('study_blocked_plan', {'reason': 'free_checks_exhausted', 'level': '1',
                                'source': 'year_normal'})]


def test_engine_failure_refunds_the_check(make, events):
    redis_db = FakeRedis()
    app, _ = make(redis_db=redis_db, fail=True)
    with pytest.raises(YearNormalError) as err:
        _ask(app)
    assert err.value.code == 'engine'
    assert redis_db.data[KEY] == 0
    assert not [n for n, _ in events if n == 'free_check_used']


def test_no_history_refunds_the_check(make, monkeypatch):
    import year_normal
    redis_db = FakeRedis()
    app, _ = make(redis_db=redis_db)
    monkeypatch.setattr(year_normal, 'summarize_rows',
                        lambda rows, year: (_ for _ in ()).throw(YearNormalError('no_data')))
    with pytest.raises(YearNormalError):
        _ask(app)
    assert redis_db.data[KEY] == 0


@pytest.mark.parametrize('redis_db', [None, FakeRedis(broken=True)])
def test_redis_down_is_no_grant(make, events, redis_db):
    app, calls = make(redis_db=redis_db)
    with pytest.raises(YearNormalError) as err:
        _ask(app)
    assert err.value.code == 'unavailable' and 'try again' in err.value.message
    assert calls == []


def test_signed_out_user_gets_no_free_check(make, events):
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    with pytest.raises(YearNormalError) as err:
        _ask(app, user='0')
    assert err.value.code == 'signin' and redis_db.data == {} and calls == []
    assert events == [('study_blocked_plan', {'reason': 'signin_required', 'level': '1',
                                              'source': 'year_normal'})]


def test_analyst_gets_spx_via_any_market_without_spending(make):
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    info = _ask(app, level='4', user='analyst')
    assert info['access'] == {'mode': 'any_market', 'free_checks_left': None,
                              'free_checks_per_week': 3}
    assert redis_db.data == {} and calls[0]['claims']['study_grant'] is True


def test_strategist_is_unchanged(make):
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    token, claims = _verified('6', 'strat')
    with app.app_context():
        info = app.extensions['tw_year_normal'](token, claims, '5', 'SPX')
    assert info['access']['mode'] == 'plan' and redis_db.data == {}
    assert calls[0]['token'] == token and 'study_grant' not in calls[0]['claims']


def test_free_user_on_an_in_plan_but_date_locked_market_spends_a_check(make):
    redis_db = FakeRedis()
    app, _ = make(redis_db=redis_db)
    assert _ask(app, rid='2', symbol='AAPL')['access']['mode'] == 'free_check'
    assert redis_db.data[KEY] == 1


def test_unknown_market_never_spends_a_check(make):
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    with pytest.raises(YearNormalError):
        _ask(app, rid='99')
    assert redis_db.data == {} and calls == []


def test_a_grant_token_cannot_decide_a_grant(make):
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    claims = dict(_claims('6', 'free1'), study_grant=True)
    with app.app_context(), pytest.raises(YearNormalError) as err:
        app.extensions['tw_year_normal'](_token(claims), claims, '5', 'SPX')
    assert err.value.code == 'signin' and calls == [] and redis_db.data == {}


def test_without_study_rules_it_stays_on_the_callers_own_plan(make):
    app, calls = make(with_study=False)
    with pytest.raises(YearNormalError) as err:
        _ask(app)
    assert err.value.code == 'plan'
    assert all('study_grant' not in c['claims'] for c in calls)


def test_the_grant_token_never_appears_in_the_result(make):
    app, calls = make(redis_db=FakeRedis())
    info = _ask(app)
    grants = {c['token'] for c in calls}
    assert grants and not any(t in repr(info) for t in grants)
    assert 'study_grant' not in repr(info)


# ---- the Tara chat answer -----------------------------------------------------------------

def _chat(app, message, level='1', user='free1', wave_viewer=None, history=None):
    import chatbot
    token, claims = _verified(level, user)
    with app.test_request_context('/chatbot/chat?mode=plan&study_grant=1&user_level=6'):
        g.chatbot_token, g.chatbot_jwt = token, claims
        if history is not None:
            return chatbot._followup_route(message, history, wave_viewer)
        return chatbot._year_normal_reply(message, wave_viewer)


def test_chat_answer_shows_the_checks_left_line(make):
    app, calls = make(redis_db=FakeRedis())
    reply = _chat(app, 'Is this year normal for the S&P?')
    assert reply.startswith('<b>So far in 2026')
    assert reply.endswith('<small>Free belief checks left this week: 2 of 3.</small>')
    assert not any(c['token'] in reply for c in calls) and 'study_grant' not in reply


def test_chat_exhausted_is_the_ask_a_question_upgrade_text(make):
    redis_db = FakeRedis()
    redis_db.data[KEY] = 3
    app, calls = make(redis_db=redis_db)
    reply = _chat(app, 'Is this year normal for the S&P?')
    assert reply == 'You used your 3 free belief checks this week. Upgrade for unlimited checks.'
    assert calls == []


def test_chat_redis_down_is_a_friendly_try_again(make):
    app, calls = make(redis_db=FakeRedis(broken=True))
    reply = _chat(app, 'Is this year normal for the S&P?')
    assert 'try again' in reply and calls == []


def test_chat_paid_plan_has_no_checks_line(make):
    app, _ = make(redis_db=FakeRedis())
    reply = _chat(app, 'Is this year normal for the S&P?', level='6', user='strat')
    assert reply.startswith('<b>So far in') and 'Free belief checks' not in reply


def test_chat_query_params_cannot_choose_the_mode(make):
    # The probe URL carries mode=plan, study_grant=1, user_level=6; none of it counts.
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    _chat(app, 'Is this year normal for the S&P?')
    assert redis_db.data[KEY] == 1 and calls[0]['claims']['user'] == 'free1'


def test_chat_year_normal_followup_spends_a_check(make, monkeypatch):
    import chatbot
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    monkeypatch.setattr(chatbot, '_resolve_security', lambda text: ('AAPL', '2', 'AAPL'))
    history = [{'role': 'user', 'content': 'Is this year normal?'},
               {'role': 'assistant', 'content': 'So far in 2026 (Jan 1 to Dec 1), SPX is up.'},
               {'role': 'user', 'content': 'what about Apple?'}]
    route = _chat(app, 'what about Apple?', history=history)
    assert route is not None and route[0] == 'reply'
    assert 'Free belief checks left this week: 2 of 3.' in route[1]
    assert redis_db.data[KEY] == 1 and calls[0]['rid'] == '2'


# ---- month ranking on the same free checks ------------------------------------------------

def _rank(app, level='1', user='free1', rid='5', symbol='SPX'):
    token, claims = _verified(level, user)
    with app.app_context():
        return app.extensions['tw_month_rank'](token, claims, rid, symbol)


def test_free_user_month_rank_spends_one_check_for_twelve_calls(make, events):
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    out = _rank(app)
    assert len(out['ranked']) == 12 and len(calls) == 12
    assert out['access'] == {'mode': 'free_check', 'free_checks_left': 2,
                             'free_checks_per_week': 3}
    assert redis_db.data[KEY] == 1
    assert all(c['claims']['study_grant'] is True for c in calls)
    assert [p for n, p in events if n == 'free_check_used'] == [
        {'left': 2, 'per_week': 3, 'source': 'month_rank'}]


def test_month_rank_exhausted_is_the_upgrade_message(make):
    redis_db = FakeRedis()
    redis_db.data[KEY] = 3
    app, calls = make(redis_db=redis_db)
    with pytest.raises(MonthRankError) as err:
        _rank(app)
    assert err.value.code == 'exhausted' and 'Upgrade' in err.value.message
    assert calls == []


def test_month_rank_engine_failure_refunds(make):
    redis_db = FakeRedis()
    app, _ = make(redis_db=redis_db, fail=True)
    with pytest.raises(MonthRankError):
        _rank(app)
    assert redis_db.data[KEY] == 0


def test_month_rank_plan_user_uses_own_token(make):
    redis_db = FakeRedis()
    app, calls = make(redis_db=redis_db)
    out = _rank(app, level='6', user='pro1')
    assert out['access']['mode'] == 'plan' and redis_db.data == {}
    assert not calls[0]['claims'].get('study_grant')
