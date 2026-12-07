"""Shared studies (TW-TASK-0038): a frozen, public, read-only copy of one answer.

Owner decisions (2026-12-02): anyone with the link can open it without signing in;
search engines are told not to list it (noindex); it stays until its owner deletes it.

Flow: the signed-in user asks to share a study -> this module runs ``/Study`` in-process
with the user's own token (so their plan rules apply and every number is the engine's),
writes the words with ``study_text`` (never words the browser sent), stores the frozen
copy, then asks the web tier to write the static page and image card:

    Redis db2 ``study_share_{id}``        -> {id, created, user, study, text, response}
    Redis db2 ``user_study_shares_{user}`` -> [{id, created, sentence, key}] (owner list)
    web  /internal/render_study_share     -> /var/www/tradewave/s/{id}/index.html + card.png

``id`` is 12 random hex characters and is the public address: ``/s/{id}/``.
"""

import datetime as dt
import inspect
import json
import re
import secrets
from urllib.parse import urlencode

import jwt
from flask import jsonify, request

from study_saved import AND_KEYS, clean_saved_study
from study_text import study_params, study_query, study_text

SHARE_ID = re.compile(r'[0-9a-f]{12}')
MAX_SHARES = 500
DAILY_SHARES = 20
SAME_KEYS = ('when_symbol', 'when_resourceID', 'then_symbol', 'then_resourceID', 'condition',
             'when', 'then', 'years', 'since', 'pe')
FROZEN_KEYS = ('request', 'pairs', 'live', 'summary', 'matched_count', 'pair_count', 'first_year',
               'last_year', 'small_sample', 'conventions')


def share_key(share_id):
    return f'study_share_{share_id}'


def user_shares_key(userid):
    return f'user_study_shares_{userid}'


def daily_key(userid):
    return f'num_study_shares_today_{userid}'


def same_key(study, day):
    # A size limit joins the key only when set, so keys of older studies do not change.
    size = [study['min_move']] if study.get('min_move') is not None else []
    # A second condition joins the key the same way.
    second = [study.get(k) for k in AND_KEYS] if study.get('and_when') else []
    return json.dumps([study.get(k) for k in SAME_KEYS] + size + second + [day],
                      separators=(',', ':'))


def register_study_share(app, *, check_for_token, limiter, redis_db, public_url, render, unrender,
                         now=None):
    """``render(record)`` / ``unrender(id)`` write and remove the static page; each returns True on success."""
    now = now or (lambda: dt.datetime.now(dt.timezone.utc))

    def claims():
        return jwt.decode(request.args.get('token'), app.config['SECRET_KEY'], algorithms=['HS256'],
                          audience='tw2-appserver', issuer='tw2-web')

    def user_of(data):
        user = str(data.get('user') or '')
        return None if user in ('', '0') else user

    def refuse(message, status=400):
        return jsonify({'error': message}), status

    def load_list(user):
        raw = redis_db.get(user_shares_key(user))
        try:
            items = json.loads(raw) if raw else []
        except (TypeError, ValueError):
            items = []
        return [i for i in items if isinstance(i, dict) and SHARE_ID.fullmatch(str(i.get('id', '')))]

    def change_list(user, edit):
        key = user_shares_key(user)
        result = {}

        def run(pipe):
            raw = pipe.get(key)
            try:
                items = json.loads(raw) if raw else []
            except (TypeError, ValueError):
                items = []
            items = [i for i in items if isinstance(i, dict) and SHARE_ID.fullmatch(str(i.get('id', '')))]
            result['items'], result['value'] = edit(items)
            pipe.multi()
            pipe.set(key, json.dumps(result['items'], separators=(',', ':')))

        redis_db.transaction(run, key)
        return result['items'], result['value']

    def run_study(token, query):
        """The answer from /Study itself, with the user's token (plan rules and numbers unchanged)."""
        view = inspect.unwrap(app.view_functions['run_study'])
        path = '/Study?' + urlencode({**study_params(query), 'token': token})
        with app.test_request_context(path):
            response = app.process_response(app.make_response(view()))  # runs after_this_request hooks
        return response.get_json(silent=True) or {}, response.status_code

    def page_url(share_id):
        return f"{public_url.rstrip('/')}/s/{share_id}/"

    def public(item):
        url = page_url(item['id'])
        return {'id': item['id'], 'created': item['created'], 'sentence': item['sentence'],
                'url': url, 'image_url': url + 'card.png'}

    @app.route('/StudyShare', methods=['GET'])
    @check_for_token
    @limiter.limit('30/minute')
    def study_share_list():
        user = user_of(claims())
        if user is None:
            return refuse('Sign in to see your shared studies.', 401)
        response = jsonify({'shares': [public(i) for i in reversed(load_list(user))]})
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.route('/StudyShare', methods=['POST'])
    @check_for_token
    @limiter.limit('10/minute')
    def study_share_add():
        data = claims()
        user = user_of(data)
        if user is None:
            return refuse('Sign in to share a study.', 401)
        body = request.get_json(silent=True) or {}
        try:
            study = clean_saved_study(body.get('study'))
        except ValueError:
            return refuse('This study could not be shared.')
        query = study_query(study)
        created = now()
        day = created.strftime('%Y-%m-%d')
        key = same_key(study, day)

        # The same study shared again on the same day: give back the same link.
        for item in load_list(user):
            if item.get('key') == key and redis_db.exists(share_key(item['id'])):
                return jsonify({'share': public(item), 'already': True})
        if len(load_list(user)) >= MAX_SHARES:
            return refuse('You can keep up to %d shared links. Delete one first.' % MAX_SHARES, 409)
        if not data.get('is_admin'):
            count = redis_db.incr(daily_key(user))
            if count == 1 or redis_db.ttl(daily_key(user)) < 0:
                redis_db.expire(daily_key(user), 86400)
            if count > DAILY_SHARES:
                return refuse('You can share up to %d studies a day.' % DAILY_SHARES, 429)

        answer, status = run_study(request.args.get('token'), query)
        if status != 200:
            return refuse(answer.get('error') or 'This study could not be run.', status)
        frozen = {k: answer.get(k) for k in FROZEN_KEYS}
        share_id = secrets.token_hex(6)
        text = study_text(frozen, query)
        record = {'id': share_id, 'created': created.strftime('%Y-%m-%dT%H:%M:%SZ'), 'user': user,
                  'study': study, 'text': text, 'response': frozen}
        redis_db.set(share_key(share_id), json.dumps(record, separators=(',', ':')))
        if not render(record):
            redis_db.delete(share_key(share_id))
            return refuse('Sharing is busy right now. Please try again in a minute.', 503)
        item = {'id': share_id, 'created': record['created'], 'sentence': text['sentence'], 'key': key}
        change_list(user, lambda items: (items + [item], None))
        return jsonify({'share': public(item), 'already': False})

    @app.route('/StudyShare/<share_id>', methods=['DELETE'])
    @check_for_token
    @limiter.limit('30/minute')
    def study_share_delete(share_id):
        user = user_of(claims())
        if user is None:
            return refuse('Sign in to change your shared studies.', 401)
        if not SHARE_ID.fullmatch(share_id) or not any(i['id'] == share_id for i in load_list(user)):
            return refuse('Unknown shared study.', 404)
        # The public page goes first: if it cannot be removed, keep the record so the
        # user can try again (never a live page with no owner record).
        if not unrender(share_id):
            return refuse('The shared page could not be removed. Please try again.', 502)
        redis_db.delete(share_key(share_id))
        items, _ = change_list(user, lambda items: ([i for i in items if i['id'] != share_id], None))
        return jsonify({'shares': [public(i) for i in reversed(items)]})
