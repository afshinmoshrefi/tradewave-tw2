"""Saved studies (TW-TASK-0038): Redis db2 user_studies_{userid}, no numbers stored."""
import datetime as dt
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from flask import Flask

sys.path.insert(0, str(Path(__file__).parents[1] / 'appserver/appserver'))

from study_saved import MAX_SAVED, register_study_saved, saved_key  # noqa: E402

pytestmark = pytest.mark.unit
SECRET = 'test-secret-key-for-saved-studies-0123456789'


class FakeRedis:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value

    def multi(self):
        pass

    def transaction(self, func, *keys):
        func(self)


def _token(user='42'):
    now = dt.datetime.now(dt.timezone.utc)
    return jwt.encode({'user': user, 'user_level': '6', 'aud': 'tw2-appserver', 'iss': 'tw2-web',
                       'iat': now, 'exp': now + dt.timedelta(minutes=5)}, SECRET, algorithm='HS256')


@pytest.fixture
def client():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = SECRET
    redis = FakeRedis()
    limiter = SimpleNamespace(limit=lambda *a, **k: (lambda fn: fn))
    register_study_saved(app, check_for_token=lambda fn: fn, limiter=limiter, redis_db=redis,
                         now=lambda: dt.datetime(2026, 12, 2, 16, 40, tzinfo=dt.timezone.utc))
    return app.test_client(), redis


STUDY = {'when_symbol': 'spx', 'when_resourceID': '5', 'when_label': 'S&P 500',
         'then_symbol': 'XOM', 'then_resourceID': '2', 'then_label': 'Exxon Mobil Corp',
         'condition': 'down', 'when': {'mode': 'month', 'month': 11}, 'then': {'mode': 'month', 'month': 12},
         'years': '100', 'since': None, 'pe': 'pe2',
         'when_options': [{'resourceID': '5'}], 'summary': {'pct_up': 60}}
QUESTION = 'When SPX was down in November, what did XOM do in December? (midterm years only)'


def _save(c, study=STUDY, question=QUESTION, user='42'):
    return c.post('/StudySaved', query_string={'token': _token(user)}, json={'question': question, 'study': study})


def test_save_list_and_delete(client):
    c, redis = client
    saved = _save(c).get_json()['saved']
    assert saved['id'].startswith('st_') and len(saved['id']) == 15
    assert saved == {'id': saved['id'], 'created': '2026-12-02T16:40:00Z', 'question': QUESTION, 'alert': False,
                     'study': {'when_symbol': 'SPX', 'when_resourceID': '5', 'when_label': 'S&P 500',
                               'then_symbol': 'XOM', 'then_resourceID': '2', 'then_label': 'Exxon Mobil Corp',
                               'condition': 'down', 'when': {'mode': 'month', 'month': 11},
                               'then': {'mode': 'month', 'month': 12}, 'years': '100', 'since': None, 'pe': 'pe2'}}
    # Stored in the user's own db2 key, with no numbers.
    stored = json.loads(redis.data[saved_key('42')])
    assert stored == [saved] and 'summary' not in json.dumps(stored)
    listed = c.get('/StudySaved', query_string={'token': _token()}).get_json()
    assert listed['studies'] == [saved] and listed['max'] == MAX_SAVED
    # Another user sees nothing.
    assert c.get('/StudySaved', query_string={'token': _token('7')}).get_json()['studies'] == []
    assert c.delete(f"/StudySaved/{saved['id']}", query_string={'token': _token()}).get_json()['studies'] == []
    assert c.delete(f"/StudySaved/{saved['id']}", query_string={'token': _token()}).status_code == 404


def test_the_same_study_is_saved_once(client):
    c, _ = client
    first = _save(c).get_json()
    again = _save(c, study={**STUDY, 'when_label': 'other label'}).get_json()
    assert again['already'] is True and again['saved']['id'] == first['saved']['id']
    assert len(again['studies']) == 1


def test_list_is_capped(client):
    c, _ = client
    for years in range(2, 2 + MAX_SAVED):
        assert _save(c, study={**STUDY, 'years': str(years)}).status_code == 200
    full = _save(c, study={**STUDY, 'years': '99'})
    assert full.status_code == 409 and 'up to 50' in full.get_json()['error']


@pytest.mark.parametrize('bad', [
    {**STUDY, 'when_symbol': 'bad symbol!'}, {**STUDY, 'then_resourceID': '14'}, {**STUDY, 'years': '101'},
    {**STUDY, 'pe': 'pe9'}, {**STUDY, 'since': 1800}, {**STUDY, 'condition': 'sideways'},
    {**STUDY, 'when': {'mode': 'month', 'month': 13}}, 'not a study',
])
def test_bad_studies_are_refused(client, bad):
    c, _ = client
    assert _save(c, study=bad).status_code == 400


def test_signed_out_user_and_bad_ids_are_refused(client):
    c, _ = client
    assert _save(c, user='0').status_code == 401
    assert c.delete('/StudySaved/../x', query_string={'token': _token()}).status_code in (404, 405)
    assert c.delete('/StudySaved/st_zzzz', query_string={'token': _token()}).status_code == 404


def test_a_size_limit_is_saved_and_old_studies_keep_their_shape(client):
    from study_saved import clean_saved_study, same_study
    c, _ = client
    assert _save(c, study={**STUDY, 'min_move': 5}).status_code in (200, 201)
    sized = clean_saved_study({**STUDY, 'min_move': '2.5'})
    assert sized['min_move'] == 2.5
    old = clean_saved_study(STUDY)
    assert 'min_move' not in old and 'min_move' not in clean_saved_study({**STUDY, 'min_move': None})
    assert not same_study(old, clean_saved_study({**STUDY, 'min_move': 5}))
    assert same_study(old, clean_saved_study({**STUDY, 'min_move': None}))
    for bad in (0, -1, 101, '5%', True):
        with pytest.raises(ValueError):
            clean_saved_study({**STUDY, 'min_move': bad})


def test_a_second_condition_is_saved_and_checked():
    from study_saved import clean_saved_study, same_study
    base = {'when_symbol': 'CL', 'when_resourceID': '7', 'then_symbol': 'XOM',
            'then_resourceID': '2', 'condition': 'up', 'when': {'mode': 'month', 'month': 9},
            'then': {'mode': 'month', 'month': 12}, 'years': '20', 'since': None, 'pe': 'cons'}
    two = dict(base, and_symbol='cl', and_resourceID='7', and_label='Crude Oil',
               and_condition='up', and_when={'mode': 'month', 'month': 11}, and_min_move=3)
    saved = clean_saved_study(two)
    assert (saved['and_symbol'], saved['and_condition'], saved['and_min_move']) == ('CL', 'up', 3)
    assert not any(k.startswith('and_') for k in clean_saved_study(base))
    assert not same_study(clean_saved_study(base), saved)
    for bad in ({'and_condition': 'flat'}, {'and_resourceID': '99'}, {'and_symbol': ''}):
        with pytest.raises(ValueError):
            clean_saved_study(dict(two, **bad))
