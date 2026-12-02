"""Study: conditional seasonal question (TW-TASK-0038).

"When SYMBOL was DOWN (or UP) in the WHEN window, what did it do in the THEN window?"

Calculation authority: every return and every statistic comes from the ChartData4
engine, called in-process with the caller's own token so plan, market and year
limits apply unchanged. This module only:
  * picks the years whose WHEN return matched the condition (sign test on the
    engine's own per-year return), and
  * asks ChartData4 for the THEN statistics of those years (``entry_years``).
It never computes a return, average, median or win rate itself.
"""

import datetime as dt
import inspect
import re
from urllib.parse import urlencode

import jwt
from flask import jsonify, request

CONDITIONS = ('down', 'up')
PE_VALUES = ('cons', 'pe0', 'pe1', 'pe2', 'pe3')
SMALL_SAMPLE_YEARS = 8
MMDD = re.compile(r'^(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$')
SYMBOL = re.compile(r'^[A-Z0-9.^_=-]{1,32}$')


class StudyError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _window_date(year, mmdd):
    try:
        return dt.date(year, int(mmdd[:2]), int(mmdd[3:]))
    except ValueError:
        raise StudyError('That date does not exist. Pick another start date.')


def plan_windows(today, when_mmdd, when_days, then_mmdd, then_days):
    """Place both windows in the reference year: the WHEN window that starts in the
    current market year, and the first THEN start after the WHEN window ends."""
    if when_mmdd == '02-29' or then_mmdd == '02-29':
        raise StudyError('February 29 cannot start a window. Use February 28 or March 1.')
    year = today.year
    when_start = _window_date(year, when_mmdd)
    when_end = when_start + dt.timedelta(days=when_days - 1)
    then_start = _window_date(year, then_mmdd)
    offset = 0
    if then_start <= when_end:
        then_start = _window_date(year + 1, then_mmdd)
        offset = 1
    if then_start <= when_end:
        raise StudyError('The THEN window must start after the WHEN window ends.')
    if offset == 0 and then_start.year != when_start.year:
        offset = then_start.year - when_start.year
    return when_start, then_start, offset


def _pct(stats, key):
    value = stats.get(key)
    if value is None:
        return None
    try:
        return float(str(value).rstrip('%'))
    except ValueError:
        return None


def summarize(stats):
    """Read the engine's own statistics for one group of years."""
    if not stats:
        return None
    winners = int(stats.get('Num Winners') or 0)
    losers = int(stats.get('Num Losers') or 0)
    return {
        'count': winners + losers,
        'up': winners,
        'down': losers,
        'pct_up': _pct(stats, 'Percent Profitable'),
        'average': _pct(stats, 'Avg Profit - All'),
        'median': _pct(stats, 'Median Profit'),
    }


def _row_values(row):
    parts = str(row.get('pct') or '').split(',')
    try:
        ret, mfe, mae = (float(parts[0]), float(parts[1]), float(parts[2]))
    except (IndexError, ValueError):
        return None
    placeholder = str(row.get('price') or '') in ('0,0', '')
    return {'return': ret, 'mfe': mfe, 'mae': mae,
            'completed': bool(row.get('completed')), 'placeholder': placeholder}


def register_study(app, *, config, check_for_token, limiter, chart_data,
                   market_today, is_date_locked):

    def engine(token, resource_id, entry_date, symbol, days, years, **query):
        path = '/?' + urlencode({'token': token, 'exact_window': '1',
                                 'comparison_direction': 'long', **query})
        with app.test_request_context(path):
            result = inspect.unwrap(chart_data)(resource_id, entry_date.isoformat(), symbol,
                                                str(days - 1), str(years))
            # Finish the inner request like Flask would: its after_this_request hooks
            # (ChartData4's single-flight lock release) only run here. Without this the
            # lock stayed until its TTL and the next same study waited 10 s per call.
            response = app.process_response(app.make_response(result))
        status = response.status_code
        payload = response.get_json(silent=True) or {}
        if status == 403:
            raise StudyError('This market is not included in your plan.', 403)
        if status != 200 or payload.get('error'):
            raise StudyError('TradeWave could not load this symbol right now.', 502)
        rows = payload.get('ChartData4')
        if not isinstance(rows, list):
            raise StudyError('TradeWave does not have enough history for this symbol.', 422)
        echo = payload.get('request') or {}
        if echo.get('entry_date') != entry_date.isoformat() or echo.get('days_out') != days:
            raise StudyError('Studies need a plan with unlocked dates for this market.', 403)
        return rows, payload.get('stats') or {}, echo

    @app.route('/Study', methods=['GET'])
    @check_for_token
    @limiter.limit('20/minute')
    def run_study():
        try:
            return _run_study()
        except StudyError as exc:
            return jsonify({'error': exc.message}), exc.status

    def _run_study():
        args = request.args
        token = args.get('token')
        try:
            claims = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'],
                                audience='tw2-appserver', issuer='tw2-web')
        except jwt.InvalidTokenError:
            raise StudyError('Please sign in again.', 401)
        level = str(claims.get('user_level', '1'))
        admin = bool(claims.get('is_admin'))

        def market(value):
            value = str(value)
            if value not in config.exchange_mapping:
                raise StudyError('Choose a market.')
            if not admin and value not in config.level_access_hierarchy.get(level, []):
                raise StudyError('This market is not included in your plan.', 403)
            if is_date_locked(level, value, admin):
                raise StudyError('Studies need a plan with unlocked dates for this market.', 403)
            return value

        resource_id = market(args.get('resourceID', ''))
        symbol = str(args.get('symbol', '')).upper()
        if not SYMBOL.match(symbol):
            raise StudyError('Enter a valid symbol.')
        # THEN may study a different symbol (MSFT down in November -> INTC in December).
        then_resource_id = market(args.get('then_resourceID') or resource_id)
        then_symbol = str(args.get('then_symbol') or symbol).upper()
        if not SYMBOL.match(then_symbol):
            raise StudyError('Enter a valid symbol.')
        condition = str(args.get('condition', 'down')).lower()
        if condition not in CONDITIONS:
            raise StudyError('Choose Down or Up.')
        pe = str(args.get('pe', 'cons')).lower()
        if pe not in PE_VALUES:
            raise StudyError('Choose an election-cycle filter.')
        when_mmdd, then_mmdd = args.get('when_start', ''), args.get('then_start', '')
        if not MMDD.match(when_mmdd) or not MMDD.match(then_mmdd):
            raise StudyError('Choose the WHEN and THEN dates.')
        try:
            when_days = int(args.get('when_days', ''))
            then_days = int(args.get('then_days', ''))
            years = int(args.get('years', '20'))
        except ValueError:
            raise StudyError('Window lengths and years must be whole numbers.')
        if not (1 <= when_days <= 366 and 1 <= then_days <= 366):
            raise StudyError('Each window must be 1 to 366 days long.')
        if not 2 <= years <= 100:
            raise StudyError('Choose 2 to 100 years.')
        today = market_today()
        # "since": the first WHEN year to use. The lookback then covers every year
        # from it on, and the years before it are dropped.
        since = None
        if args.get('since'):
            try:
                since = int(args.get('since'))
            except ValueError:
                raise StudyError('The first year must be a whole number.')
            if not 1900 <= since <= today.year:
                raise StudyError('Choose a first year from 1900 to %d.' % today.year)
            years = 100 if pe != 'cons' else max(2, min(100, today.year - since + 1))

        when_start, then_start, offset = plan_windows(today, when_mmdd, when_days,
                                                      then_mmdd, then_days)

        # A cycle count includes this year when it is a cycle year, and this year is
        # not finished; ask for one more and keep the last `years` finished ones.
        when_years_value = str(years) if pe == 'cons' else '%s-%d' % (pe, min(100, years + 1))
        when_rows, _, when_echo = engine(token, resource_id, when_start, symbol,
                                         when_days, when_years_value)
        when_by_year = {}
        for row in when_rows:
            values = _row_values(row)
            if values is not None and (since is None or int(row['year']) >= since):
                when_by_year[int(row['year'])] = values
        completed_when = sorted(y for y, v in when_by_year.items() if v['completed'])
        if not completed_when:
            raise StudyError('TradeWave does not have enough history for this symbol.', 422)

        # THEN rows cover every completed WHEN year (shifted by the offset).
        then_span = max(2, then_start.year - (completed_when[0] + offset))
        then_rows, _, _ = engine(token, then_resource_id, then_start, then_symbol, then_days,
                                 then_span)
        then_by_year = {}
        for row in then_rows:
            values = _row_values(row)
            if values is not None:
                then_by_year[int(row['year'])] = values

        pairs, live = [], None
        for when_year in sorted(when_by_year):
            when_v = when_by_year[when_year]
            then_v = then_by_year.get(when_year + offset)
            if when_v['completed'] and then_v and then_v['completed']:
                matched = (when_v['return'] < 0) if condition == 'down' else (when_v['return'] > 0)
                pairs.append({
                    'when_year': when_year, 'then_year': when_year + offset,
                    'when_return': when_v['return'], 'then_return': then_v['return'],
                    'then_mfe': then_v['mfe'], 'then_mae': then_v['mae'], 'matched': matched,
                })
            elif when_year == max(when_by_year):
                when_state = ('done' if when_v['completed'] else
                              'waiting' if when_v['placeholder'] else 'running')
                then_state = 'waiting'
                if then_v and not then_v['placeholder']:
                    then_state = 'done' if then_v['completed'] else 'running'
                live = {
                    'when_year': when_year, 'then_year': when_year + offset,
                    'when_state': when_state,
                    'when_return': None if when_state == 'waiting' else when_v['return'],
                    'condition_met': (None if when_state != 'done' else
                                      (when_v['return'] < 0 if condition == 'down'
                                       else when_v['return'] > 0)),
                    'then_state': then_state,
                    'then_return': (then_v['return'] if then_v and then_state == 'running'
                                    else None),
                }

        if since is None:
            pairs = pairs[-years:]

        def group_stats(then_years):
            if not then_years:
                return None
            _, stats, _ = engine(token, then_resource_id, then_start, then_symbol, then_days, then_span,
                                 entry_years=','.join(str(y) for y in then_years))
            return summarize(stats)

        matched_years = [p['then_year'] for p in pairs if p['matched']]
        other_years = [p['then_year'] for p in pairs if not p['matched']]
        summary = {
            'matching': group_stats(matched_years),
            'others': group_stats(other_years),
            'all': group_stats([p['then_year'] for p in pairs]),
        }
        response = jsonify({
            'request': {
                'resourceID': resource_id, 'symbol': symbol, 'condition': condition,
                'then_resourceID': then_resource_id, 'then_symbol': then_symbol,
                'pe': pe, 'years': when_echo.get('years'), 'since': since,
                'when_start': when_start.isoformat(), 'when_days': when_days,
                'then_start': then_start.isoformat(), 'then_days': then_days,
                'year_offset': offset,
            },
            'pairs': pairs,
            'live': live,
            'summary': summary,
            'matched_count': len(matched_years),
            'pair_count': len(pairs),
            'first_year': pairs[0]['when_year'] if pairs else None,
            'last_year': pairs[-1]['when_year'] if pairs else None,
            'small_sample': len(matched_years) < SMALL_SAMPLE_YEARS,
            'small_sample_years': SMALL_SAMPLE_YEARS,
            'conventions': (
                'Returns and statistics are TradeWave engine values for each window. '
                'A year counts as down when its WHEN return was below zero and as up when it '
                'was above zero. In the statistics, a THEN return of zero or more counts as up. '
                'The election-cycle filter uses the year the WHEN window starts. '
                'Years still in progress are never included. History only, not a forecast.'
            ),
        })
        response.headers['Cache-Control'] = 'private, no-store'
        return response
