"""Shared studies (TW-TASK-0038): frozen copy in Redis db2, static page via the web tier."""
import datetime as dt
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from flask import Flask, jsonify, request

sys.path.insert(0, str(Path(__file__).parents[1] / 'appserver/appserver'))

from study_share import (DAILY_SHARES, register_study_share, share_key,  # noqa: E402
                         user_shares_key)

pytestmark = pytest.mark.unit
SECRET = 'test-secret-key-for-shared-studies-0123456789'


class FakeRedis:
    def __init__(self):
        self.data, self.ttls = {}, {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value

    def exists(self, key):
        return key in self.data

    def delete(self, key):
        self.data.pop(key, None)

    def incr(self, key):
        self.data[key] = int(self.data.get(key, 0)) + 1
        return self.data[key]

    def ttl(self, key):
        return self.ttls.get(key, -1)

    def expire(self, key, seconds):
        self.ttls[key] = seconds

    def multi(self):
        pass

    def transaction(self, func, *keys):
        func(self)


def _token(user='42', admin=False):
    now = dt.datetime.now(dt.timezone.utc)
    return jwt.encode({'user': user, 'user_level': '6', 'is_admin': admin, 'aud': 'tw2-appserver',
                       'iss': 'tw2-web', 'iat': now, 'exp': now + dt.timedelta(minutes=5)}, SECRET, algorithm='HS256')


ANSWER = {
    'request': {'condition': 'down', 'symbol': 'CL'}, 'pairs': [
        {'when_year': 2024, 'then_year': 2024, 'when_return': -3.1, 'then_return': 2.2, 'matched': True},
        {'when_year': 2025, 'then_year': 2025, 'when_return': 1.0, 'then_return': -1.5, 'matched': False}],
    'live': None, 'matched_count': 1, 'pair_count': 2, 'first_year': 2024, 'last_year': 2025,
    'summary': {'matching': {'count': 1, 'up': 1, 'pct_up': 100.0, 'average': 2.2},
                'others': {'count': 1, 'up': 0, 'pct_up': 0.0, 'average': -1.5}, 'all': None},
    'small_sample': True, 'conventions': 'History only, not a forecast.', 'not_kept': 'x',
}
STUDY = {'when_symbol': 'cl', 'when_resourceID': '7', 'when_label': '<b>fake</b>', 'then_symbol': 'CL',
         'then_resourceID': '7', 'then_label': '', 'condition': 'down', 'when': {'mode': 'month', 'month': 11},
         'then': None, 'years': '20', 'since': None, 'pe': 'cons'}


@pytest.fixture
def setup():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = SECRET
    calls = {'study': [], 'render': [], 'unrender': [], 'render_ok': True, 'unrender_ok': True,
             'status': 200}

    @app.route('/Study')
    def run_study():
        calls['study'].append(dict(request.args))
        if calls['status'] != 200:
            return jsonify({'error': 'This market is not included in your plan.'}), calls['status']
        return jsonify(ANSWER)

    redis = FakeRedis()
    limiter = SimpleNamespace(limit=lambda *a, **k: (lambda fn: fn))

    def render(record):
        calls['render'].append(record)
        return calls['render_ok']

    def unrender(share_id):
        calls['unrender'].append(share_id)
        return calls['unrender_ok']

    register_study_share(app, check_for_token=lambda fn: fn, limiter=limiter, redis_db=redis,
                         public_url='https://tw2-dev.trxstat.com/', render=render, unrender=unrender,
                         now=lambda: dt.datetime(2026, 12, 2, 18, 5, tzinfo=dt.timezone.utc))
    return app.test_client(), redis, calls


def _share(c, user='42', study=STUDY, **kw):
    return c.post('/StudyShare', query_string={'token': _token(user, **kw)}, json={'study': study,
                                                                                  'text': 'FORGED WORDS'})


def test_share_freezes_engine_numbers_and_server_words(setup):
    c, redis, calls = setup
    body = _share(c).get_json()
    share = body['share']
    assert body['already'] is False and len(share['id']) == 12
    assert share['url'] == f"https://tw2-dev.trxstat.com/s/{share['id']}/"
    assert share['image_url'] == share['url'] + 'card.png'
    assert share['sentence'] == 'When CL was down in November, what did CL do in December?'
    # /Study ran with the user's own token and the dialog's query.
    args = calls['study'][0]
    assert args['symbol'] == 'CL' and args['when_start'] == '11-01' and args['then_start'] == '12-01'
    assert args['when_days'] == '30' and args['then_days'] == '31' and args['years'] == '20' and args['token']
    record = json.loads(redis.data[share_key(share['id'])])
    assert calls['render'] == [record]
    assert record['user'] == '42' and record['created'] == '2026-12-02T18:05:00Z'
    assert record['response']['pairs'] == ANSWER['pairs'] and 'not_kept' not in record['response']
    assert record['text']['verdict'][0].startswith('CL November was down in 1 of 2 years.')
    assert 'FORGED' not in json.dumps(record) and record['study']['when_label'] == '<b>fake</b>'
    owner = json.loads(redis.data[user_shares_key('42')])
    assert [i['id'] for i in owner] == [share['id']]


def test_same_study_same_day_gives_the_same_link(setup):
    c, _, calls = setup
    first = _share(c).get_json()['share']
    again = _share(c).get_json()
    assert again['already'] is True and again['share']['id'] == first['id'] and len(calls['render']) == 1


def test_list_delete_and_owner_only(setup):
    c, redis, calls = setup
    share = _share(c).get_json()['share']
    assert c.get('/StudyShare', query_string={'token': _token()}).get_json()['shares'] == [share]
    # Another user can neither see nor delete it.
    assert c.get('/StudyShare', query_string={'token': _token('7')}).get_json()['shares'] == []
    assert c.delete(f"/StudyShare/{share['id']}", query_string={'token': _token('7')}).status_code == 404
    # A failed page delete keeps the record, so the owner can try again.
    calls['unrender_ok'] = False
    assert c.delete(f"/StudyShare/{share['id']}", query_string={'token': _token()}).status_code == 502
    assert share_key(share['id']) in redis.data
    calls['unrender_ok'] = True
    assert c.delete(f"/StudyShare/{share['id']}", query_string={'token': _token()}).get_json()['shares'] == []
    assert share_key(share['id']) not in redis.data and calls['unrender'] == [share['id'], share['id']]


def test_failed_render_leaves_nothing(setup):
    c, redis, calls = setup
    calls['render_ok'] = False
    response = _share(c)
    assert response.status_code == 503
    assert not any(k.startswith('study_share_') for k in redis.data)
    assert user_shares_key('42') not in redis.data


def test_plan_errors_pass_through_and_signed_out_is_refused(setup):
    c, _, calls = setup
    calls['status'] = 403
    response = _share(c)
    assert response.status_code == 403 and 'not included' in response.get_json()['error']
    assert _share(c, user='0').status_code == 401
    assert c.post('/StudyShare', query_string={'token': _token()}, json={'study': {'condition': 'x'}}).status_code == 400


def test_daily_limit(setup):
    c, _, _ = setup
    for month in range(1, DAILY_SHARES + 1):
        study = {**STUDY, 'when': {'mode': 'month', 'month': (month - 1) % 12 + 1}, 'years': str(10 + month)}
        assert _share(c, study=study).status_code == 200
    assert _share(c, study={**STUDY, 'years': '99'}).status_code == 429
    assert _share(c, study={**STUDY, 'years': '98'}, admin=True).status_code == 200


def test_a_size_limited_study_shares_with_its_size(setup):
    c, redis, calls = setup
    plain = _share(c).get_json()['share']
    sized = _share(c, study={**STUDY, 'min_move': 5}).get_json()
    assert sized['already'] is False and sized['share']['id'] != plain['id']
    assert calls['study'][-1]['min_move'] == '5' and 'min_move' not in calls['study'][0]
    assert sized['share']['sentence'] == 'When CL was down more than 5% in November, what did CL do in December?'
    record = json.loads(redis.data[share_key(sized['share']['id'])])
    assert record['study']['min_move'] == 5 and record['text']['condition_text'] == 'down more than 5%'
