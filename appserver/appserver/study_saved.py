"""Saved studies (TW-TASK-0038): a user's saved Study questions.

Storage (owner-approved 2026-12-02): Redis db2 key ``user_studies_{userid}``, a JSON
list of records, the same pattern as ``user_portfolios_{userid}``:

    {"id": "st_<12 hex>", "created": "<UTC ISO>", "question": "<sentence>",
     "study": {when_symbol, when_resourceID, when_label, then_symbol, then_resourceID,
               then_label, condition, when, then, years, since, pe[, min_move]},
     "alert": false}

No numbers are stored: opening a saved study always runs /Study fresh. ``id`` is
random and permanent (alerts and share links will point to it). ``alert`` is kept
off until reminders are built. At most MAX_SAVED records per user. ``min_move`` (a
size limit, "down more than 5%") is present only when set; older records never have it.
A study with a second condition (2026-12-07) also has and_symbol, and_resourceID,
and_label, and_condition, and_when[, and_min_move]; one-condition records never do.
"""

import datetime as dt
import json
import re
import secrets

import jwt
from flask import jsonify, request

from study_question import (CYCLES, MAX_SINCE, MAX_YEARS, MIN_SINCE, MIN_YEARS, SYMBOL,
                            clean_min_move, clean_window)

MAX_SAVED = 50
MAX_QUESTION_CHARS = 300
STUDY_ID = re.compile(r'st_[0-9a-f]{12}')
MARKETS = {str(i) for i in range(17) if i not in (14, 15)}
AND_KEYS = ('and_symbol', 'and_resourceID', 'and_condition', 'and_when', 'and_min_move')


def saved_key(userid):
    return f'user_studies_{userid}'


def _plain(value, limit):
    text = re.sub(r'\s+', ' ', str(value or '')).strip()
    return text[:limit]


def _whole(value, low, high):
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError('number')
    return value


def clean_saved_study(value):
    """Return the study fields that are saved, checked strictly, or raise ValueError."""
    if not isinstance(value, dict) or value.get('condition') not in ('down', 'up'):
        raise ValueError('study')
    out = {}
    for side in ('when', 'then'):
        symbol = str(value.get(side + '_symbol') or '').strip().upper()
        market = str(value.get(side + '_resourceID') or '').strip()
        if not SYMBOL.fullmatch(symbol) or market not in MARKETS:
            raise ValueError(side)
        out[side + '_symbol'] = symbol
        out[side + '_resourceID'] = market
        out[side + '_label'] = _plain(value.get(side + '_label'), 80)
    then = value.get('then')
    since = value.get('since')
    pe = value.get('pe') or 'cons'
    if pe not in CYCLES:
        raise ValueError('pe')
    out.update({
        'condition': value['condition'],
        'when': clean_window(value.get('when')),
        'then': None if then is None else clean_window(then),
        'years': str(_whole(value.get('years'), MIN_YEARS, MAX_YEARS)),
        'since': None if since in (None, '') else _whole(since, MIN_SINCE, MAX_SINCE),
        'pe': pe,
    })
    # /Study accepts sizes up to 100; absent or null keeps the old record shape.
    min_move = clean_min_move(value.get('min_move'), high=100)
    if min_move is not None:
        out['min_move'] = min_move
    if value.get('and_when') is not None:
        symbol = str(value.get('and_symbol') or '').strip().upper()
        market = str(value.get('and_resourceID') or '').strip()
        if (not SYMBOL.fullmatch(symbol) or market not in MARKETS
                or value.get('and_condition') not in ('down', 'up')):
            raise ValueError('and')
        out.update({'and_symbol': symbol, 'and_resourceID': market,
                    'and_label': _plain(value.get('and_label'), 80),
                    'and_condition': value['and_condition'],
                    'and_when': clean_window(value.get('and_when'))})
        and_min_move = clean_min_move(value.get('and_min_move'), high=100)
        if and_min_move is not None:
            out['and_min_move'] = and_min_move
    return out


def same_study(a, b):
    """Two saved studies ask the same thing (labels do not count)."""
    keys = ('when_symbol', 'when_resourceID', 'then_symbol', 'then_resourceID', 'condition',
            'when', 'then', 'years', 'since', 'pe', 'min_move') + AND_KEYS
    return all(a.get(k) == b.get(k) for k in keys)


def register_study_saved(app, *, check_for_token, limiter, redis_db, now=None):
    now = now or (lambda: dt.datetime.now(dt.timezone.utc))

    def user_id():
        data = jwt.decode(request.args.get('token'), app.config['SECRET_KEY'], algorithms=['HS256'],
                          audience='tw2-appserver', issuer='tw2-web')
        user = str(data.get('user') or '')
        return None if user in ('', '0') else user

    def load(user):
        raw = redis_db.get(saved_key(user))
        try:
            items = json.loads(raw) if raw else []
        except (TypeError, ValueError):
            items = []
        return [item for item in items if isinstance(item, dict) and STUDY_ID.fullmatch(str(item.get('id', '')))]

    def change(user, edit):
        """Read, edit and write the list in one Redis transaction (two tabs cannot lose a save)."""
        key = saved_key(user)
        result = {}

        def run(pipe):
            raw = pipe.get(key)
            try:
                items = json.loads(raw) if raw else []
            except (TypeError, ValueError):
                items = []
            items = [i for i in items if isinstance(i, dict) and STUDY_ID.fullmatch(str(i.get('id', '')))]
            new_items, value = edit(items)
            result['value'] = value
            result['items'] = new_items
            pipe.multi()
            pipe.set(key, json.dumps(new_items, separators=(',', ':')))

        redis_db.transaction(run, key)
        return result['items'], result['value']

    def refuse(message, status=400):
        return jsonify({'error': message}), status

    @app.route('/StudySaved', methods=['GET'])
    @check_for_token
    @limiter.limit('30/minute')
    def study_saved_list():
        user = user_id()
        if user is None:
            return refuse('Sign in to see your saved studies.', 401)
        response = jsonify({'studies': load(user), 'max': MAX_SAVED})
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.route('/StudySaved', methods=['POST'])
    @check_for_token
    @limiter.limit('30/minute')
    def study_saved_add():
        user = user_id()
        if user is None:
            return refuse('Sign in to save studies.', 401)
        body = request.get_json(silent=True) or {}
        try:
            study = clean_saved_study(body.get('study'))
        except ValueError:
            return refuse('This study could not be saved.')
        question = _plain(body.get('question'), MAX_QUESTION_CHARS)
        if not question:
            return refuse('This study could not be saved.')

        def add(items):
            for item in items:
                if same_study(item.get('study') or {}, study):
                    return items, ('already', item)
            if len(items) >= MAX_SAVED:
                return items, ('full', None)
            record = {'id': 'st_' + secrets.token_hex(6), 'created': now().strftime('%Y-%m-%dT%H:%M:%SZ'),
                      'question': question, 'study': study, 'alert': False}
            return items + [record], ('saved', record)

        items, (state, record) = change(user, add)
        if state == 'full':
            return refuse('You can save up to %d studies. Delete one first.' % MAX_SAVED, 409)
        return jsonify({'saved': record, 'already': state == 'already', 'studies': items})

    @app.route('/StudySaved/<study_id>', methods=['DELETE'])
    @check_for_token
    @limiter.limit('30/minute')
    def study_saved_delete(study_id):
        user = user_id()
        if user is None:
            return refuse('Sign in to change your saved studies.', 401)
        if not STUDY_ID.fullmatch(study_id):
            return refuse('Unknown saved study.', 404)

        def drop(items):
            kept = [item for item in items if item.get('id') != study_id]
            return kept, len(kept) != len(items)

        items, removed = change(user, drop)
        if not removed:
            return refuse('Unknown saved study.', 404)
        return jsonify({'studies': items})
