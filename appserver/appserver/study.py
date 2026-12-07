"""Study: conditional seasonal question (TW-TASK-0038).

"When SYMBOL was DOWN (or UP) in the WHEN window, what did it do in the THEN window?"
An optional second condition (the AND side, owner 2026-12-07) adds one more symbol,
window and direction: a year matches only when BOTH held ("when crude was up in
September and up in November, what did XOM do in December?"). Two conditions at most.
Each condition window is the last one that ends before the THEN window starts.

Calculation authority: every return and every statistic comes from the ChartData4
engine, called in-process. This module only:
  * picks the years whose WHEN return matched the condition (sign test on the
    engine's own per-year return, or, with ``min_move``, a comparison of that same
    return with the size the user asked for), and
  * asks ChartData4 for the THEN statistics of those years (``entry_years``).
It never computes a return, average, median or win rate itself.

Access (free belief checks, owner decision 2026-12-04). Each request gets one mode,
decided here from the markets on BOTH sides and never from a client parameter:
  * 'plan'       every market is in the plan and date-unlocked (or admin): the engine
                 runs with the caller's own token, so ChartData4's gates apply unchanged.
  * 'any_market' level in config.STUDY_ANY_MARKET_LEVELS: any market, unlimited.
  * 'free_check' any other level: any market, config.FREE_BELIEF_CHECKS_PER_WEEK per
                 ISO week, counted in Redis db0 under tw:study_free_checks:<user>:<YYYY-Www>.
For the last two the engine runs with a grant token minted per engine call (caller
claims, user_level '6', study_grant True, 60 s). It lives only inside engine(): it is
never returned or logged, and check_for_token refuses any HTTP request that carries it.

The same rules serve "Is this year normal?" (year_normal.py) through
app.extensions['tw_study_access'] (a StudyAccess): one mode per answer, one free check
per free_check answer, the same weekly counter and the same in-process grant.
"""

import datetime as dt
import inspect
import logging
import re
from urllib.parse import urlencode

import jwt
from flask import jsonify, request

from tw_events import emit

log = logging.getLogger(__name__)

CONDITIONS = ('down', 'up')
PE_VALUES = ('cons', 'pe0', 'pe1', 'pe2', 'pe3')
SMALL_SAMPLE_YEARS = 8
MMDD = re.compile(r'^(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$')
SYMBOL = re.compile(r'^[A-Z0-9.^_=-]{1,32}$')
# Size limit ("down more than 5%"): a percent magnitude, 0 < x <= 100, up to 2 decimals.
MIN_MOVE = re.compile(r'^(?:\d{1,3})(?:\.\d{1,2})?$')
MAX_MIN_MOVE = 100
FREE_CHECK_KEY = 'tw:study_free_checks:%s:%d-W%02d'
FREE_CHECK_TTL_SECONDS = 8 * 24 * 3600
GRANT_LEVEL = '6'
GRANT_SECONDS = 60
TRY_AGAIN = 'Free belief checks are not available right now. Please try again in a minute.'


class StudyError(Exception):
    def __init__(self, message, status=400, extra=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra or {}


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


def parse_min_move(value):
    """The optional size limit, strictly: None when absent, else a number 0 < x <= 100
    with at most 2 decimals (5 and 2.5, never '5%', '-5', '1e1' or '5.123')."""
    if value is None or value == '':
        return None
    text = str(value).strip()
    if not MIN_MOVE.match(text):
        raise StudyError('The size must be a percent above 0 and up to 100, like 5 or 2.5.')
    number = float(text)
    if not 0 < number <= MAX_MIN_MOVE:
        raise StudyError('The size must be a percent above 0 and up to 100, like 5 or 2.5.')
    return int(number) if number == int(number) else number


def condition_met(condition, when_return, min_move=None):
    """Selection only: compare the engine's own WHEN return with the condition. Without
    a size, any loss (below zero) or any gain (above zero); with one, a return at or
    beyond it (down 5: return <= -5; up 5: return >= +5)."""
    if min_move is None:
        return when_return < 0 if condition == 'down' else when_return > 0
    return when_return <= -min_move if condition == 'down' else when_return >= min_move


def _size_words(min_move):
    return '%g%%' % min_move


def and_offset(today, and_mmdd, and_days, then_mmdd, then_days):
    """Years from the AND window's start to the THEN window's start, for the last AND
    window that ends before THEN starts (September -> December: 0; December -> January: 1)."""
    try:
        and_start, then_start, _ = plan_windows(today, and_mmdd, and_days, then_mmdd, then_days)
    except StudyError as exc:
        raise StudyError(exc.message.replace('WHEN', 'second'), exc.status)
    return then_start.year - and_start.year


def conventions_text(condition, min_move, two_conditions=False):
    if two_conditions:
        return ('Returns and statistics are TradeWave engine values for each window. '
                'A year counts as matching only when both conditions held. A down condition '
                'means a return below zero (or at or below the size you set), and an up '
                'condition means a return above zero (or at or above the size). Each condition '
                'uses its last window that ends before the THEN window starts. '
                'In the statistics, a THEN return of zero or more counts as up. '
                'The election-cycle filter uses the year the first WHEN window starts. '
                'Years still in progress are never included. History only, not a forecast.')
    if min_move is None:
        rule = ('A year counts as down when its WHEN return was below zero and as up when it '
                'was above zero. ')
    else:
        size = _size_words(min_move)
        rule = ('A year counts as %s more than %s when its WHEN return was %s%s or %s. '
                'The other years are every other completed year, including smaller moves and '
                'moves the other way. ' % (
                    condition, size, '-' if condition == 'down' else '+', size,
                    'lower' if condition == 'down' else 'higher'))
    return ('Returns and statistics are TradeWave engine values for each window. ' + rule
            + 'In the statistics, a THEN return of zero or more counts as up. '
            'The election-cycle filter uses the year the WHEN window starts. '
            'Years still in progress are never included. History only, not a forecast.')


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


class StudyAccess:
    """The /Study access rules for other in-process features (year_normal.py).
    Built by register_study; every method is a closure over the same config and Redis."""

    def __init__(self, *, mode, spend, refund, engine_token, market_ok, note, per_week):
        self.mode = mode                  # (claims, markets) -> 'plan'|'any_market'|'free_check'
        self.spend = spend                # (user, level, source=None) -> (key, left); StudyError
        self.refund = refund              # (key) -> None, never raises
        self.engine_token = engine_token  # (token, claims, mode) -> token for ONE engine call
        self.market_ok = market_ok        # (resource_id) -> bool
        self.note = note                  # (event, user, **params) -> product event
        self.per_week = per_week          # () -> int


def free_check_key(user, today):
    iso = today.isocalendar()
    return FREE_CHECK_KEY % (user, iso[0], iso[1])


def register_study(app, *, config, check_for_token, limiter, chart_data,
                   market_today, is_date_locked, redis_db=None):

    def grant_token(claims):
        """A 60 s engine token for one in-process ChartData4 call. Same signing as the
        caller's token; Strategist scope so ChartData4 does not re-refuse the market."""
        now = dt.datetime.now(dt.timezone.utc)
        grant = dict(claims)
        grant.update({'user_level': GRANT_LEVEL, 'is_admin': False, 'study_grant': True,
                      'aud': 'tw2-appserver', 'iss': 'tw2-web',
                      'iat': now, 'exp': now + dt.timedelta(seconds=GRANT_SECONDS)})
        grant.pop('nbf', None)
        return jwt.encode(grant, app.config['SECRET_KEY'], algorithm='HS256')

    def engine_token(token, claims, mode):
        """The token for one in-process engine call: the caller's own in 'plan' mode,
        else a fresh grant. Callers must use it only inside that call."""
        return token if mode == 'plan' else grant_token(claims)

    def engine(access, resource_id, entry_date, symbol, days, years, **query):
        # access = (caller token, caller claims, mode). The grant token is minted here,
        # per call, and goes only into this in-process request context.
        token, claims, mode = access
        token = engine_token(token, claims, mode)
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

    def access_mode(level, admin, markets):
        if admin or all(m in config.level_access_hierarchy.get(level, [])
                        and not is_date_locked(level, m, admin) for m in markets):
            return 'plan'
        if level in tuple(config.STUDY_ANY_MARKET_LEVELS):
            return 'any_market'
        return 'free_check'

    def refund(key):
        try:
            redis_db.decr(key)
        except Exception:
            log.warning('study: free check refund failed', exc_info=True)

    def spend_free_check(user, level, per_week, today, source=None):
        """Take one free check atomically. Returns (key, checks left). Fails closed."""
        src = {'source': source} if source else {}
        if redis_db is None:
            raise StudyError(TRY_AGAIN, 503)
        key = free_check_key(user, today)
        try:
            used = int(redis_db.incr(key))
        except Exception:
            log.warning('study: free check counter unavailable', exc_info=True)
            emit('study_blocked_plan', user_id=user, reason='quota_unavailable', level=level,
                 **src)
            raise StudyError(TRY_AGAIN, 503)
        try:
            if used == 1:
                redis_db.expire(key, FREE_CHECK_TTL_SECONDS)
        except Exception:
            log.warning('study: free check expiry failed', exc_info=True)
            refund(key)
            emit('study_blocked_plan', user_id=user, reason='quota_unavailable', level=level,
                 **src)
            raise StudyError(TRY_AGAIN, 503)
        if used > per_week:
            refund(key)
            emit('free_checks_exhausted', user_id=user, level=level, per_week=per_week, **src)
            emit('study_blocked_plan', user_id=user, reason='free_checks_exhausted', level=level,
                 **src)
            raise StudyError(
                'You used your %d free belief checks this week. Upgrade for unlimited checks.'
                % per_week, 403,
                {'free_checks_left': 0, 'free_checks_per_week': per_week, 'upgrade': True})
        return key, per_week - used

    def mode_for(claims, markets):
        if claims.get('study_grant'):   # an engine grant never decides another grant
            raise StudyError('Please sign in again.', 401)
        return access_mode(str(claims.get('user_level', '1')), bool(claims.get('is_admin')),
                           tuple(str(m) for m in markets))

    def per_week():
        return int(config.FREE_BELIEF_CHECKS_PER_WEEK)

    app.extensions['tw_study_access'] = StudyAccess(
        mode=mode_for,
        spend=lambda user, level, source=None: spend_free_check(
            user, level, per_week(), market_today(), source),
        refund=refund,
        engine_token=engine_token,
        market_ok=lambda resource_id: str(resource_id) in config.exchange_mapping,
        note=lambda name, user, **params: emit(name, user_id=user, **params),
        per_week=per_week,
    )

    @app.route('/Study', methods=['GET'])
    @check_for_token
    @limiter.limit('20/minute')
    def run_study():
        try:
            return _run_study()
        except StudyError as exc:
            return jsonify({'error': exc.message, **exc.extra}), exc.status

    def _run_study():
        args = request.args
        token = args.get('token')
        try:
            claims = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'],
                                audience='tw2-appserver', issuer='tw2-web')
        except jwt.InvalidTokenError:
            raise StudyError('Please sign in again.', 401)
        if claims.get('study_grant'):   # an engine grant is never a caller credential
            raise StudyError('Please sign in again.', 401)
        level = str(claims.get('user_level', '1'))
        admin = bool(claims.get('is_admin'))
        user = str(claims.get('user') or '')

        def market(value):
            value = str(value)
            if value not in config.exchange_mapping:
                raise StudyError('Choose a market.')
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
        min_move = parse_min_move(args.get('min_move'))
        # The optional second condition (AND side). Present only when and_symbol is sent.
        second = None
        if args.get('and_symbol'):
            and_symbol = str(args.get('and_symbol')).upper()
            if not SYMBOL.match(and_symbol):
                raise StudyError('Enter a valid symbol.')
            and_condition = str(args.get('and_condition', '')).lower()
            if and_condition not in CONDITIONS:
                raise StudyError('Choose Down or Up for the second condition.')
            and_mmdd = args.get('and_start', '')
            if not MMDD.match(and_mmdd):
                raise StudyError('Choose the dates of the second condition.')
            try:
                and_days = int(args.get('and_days', ''))
            except ValueError:
                raise StudyError('Window lengths and years must be whole numbers.')
            if not 1 <= and_days <= 366:
                raise StudyError('Each window must be 1 to 366 days long.')
            second = {'resource_id': market(args.get('and_resourceID') or resource_id),
                      'symbol': and_symbol, 'condition': and_condition, 'mmdd': and_mmdd,
                      'days': and_days, 'min_move': parse_min_move(args.get('and_min_move'))}
        elif any(args.get(k) for k in ('and_condition', 'and_start', 'and_days')):
            raise StudyError('Name the symbol of the second condition.')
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
        if second is not None:
            second['offset'] = and_offset(today, second['mmdd'], second['days'],
                                          then_mmdd, then_days)
            # The AND window that comes right before this THEN window.
            second['start'] = _window_date(then_start.year - second['offset'], second['mmdd'])

        # Access is decided only after every input is valid, so a typo never costs a check.
        markets = (resource_id, then_resource_id) + ((second['resource_id'],) if second else ())
        mode = access_mode(level, admin, markets)
        per_week = int(config.FREE_BELIEF_CHECKS_PER_WEEK)
        key, left = None, None
        if mode == 'free_check':
            if user in ('', '0'):
                emit('study_blocked_plan', reason='signin_required', level=level)
                raise StudyError('Sign in to use your free belief checks.', 403)
            if args.get('preview') == '1':
                # Saved-study cards refresh on open; they must never spend a check.
                raise StudyError('Run this study to use a free belief check.', 403,
                                 {'preview': True})
            key, left = spend_free_check(user, level, per_week, today)
        try:
            body = answer((token, claims, mode), resource_id, symbol, then_resource_id,
                          then_symbol, condition, pe, years, since, when_start, when_days,
                          then_start, then_days, offset, min_move, second)
        except BaseException:
            if key is not None:
                refund(key)
            raise
        body['access'] = {'mode': mode, 'free_checks_left': left,
                          'free_checks_per_week': per_week}
        emit('study_run', user_id=user, mode=mode, level=level, pair_count=body['pair_count'])
        if mode == 'free_check':
            emit('free_check_used', user_id=user, left=left, per_week=per_week)
        response = jsonify(body)
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    def answer(access, resource_id, symbol, then_resource_id, then_symbol, condition, pe,
               years, since, when_start, when_days, then_start, then_days, offset,
               min_move=None, second=None):
        # A cycle count includes this year when it is a cycle year, and this year is
        # not finished; ask for one more and keep the last `years` finished ones.
        when_years_value = str(years) if pe == 'cons' else '%s-%d' % (pe, min(100, years + 1))
        when_rows, _, when_echo = engine(access, resource_id, when_start, symbol,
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
        then_rows, _, _ = engine(access, then_resource_id, then_start, then_symbol, then_days,
                                 then_span)
        then_by_year = {}
        for row in then_rows:
            values = _row_values(row)
            if values is not None:
                then_by_year[int(row['year'])] = values

        # The second condition's rows, keyed by THEN year (AND year + its offset).
        and_by_then = {}
        if second is not None:
            first_then = completed_when[0] + offset
            and_span = max(2, second['start'].year - (first_then - second['offset']))
            and_rows, _, _ = engine(access, second['resource_id'], second['start'],
                                    second['symbol'], second['days'], and_span)
            for row in and_rows:
                values = _row_values(row)
                if values is not None:
                    and_by_then[int(row['year']) + second['offset']] = values

        def and_state(values):
            if values is None or values['placeholder']:
                return 'waiting'
            return 'done' if values['completed'] else 'running'

        pairs, live = [], None
        for when_year in sorted(when_by_year):
            when_v = when_by_year[when_year]
            then_year = when_year + offset
            then_v = then_by_year.get(then_year)
            and_v = and_by_then.get(then_year) if second is not None else None
            and_ok = second is None or (and_v is not None and and_v['completed'])
            if when_v['completed'] and then_v and then_v['completed'] and and_ok:
                matched = condition_met(condition, when_v['return'], min_move)
                pair = {
                    'when_year': when_year, 'then_year': then_year,
                    'when_return': when_v['return'], 'then_return': then_v['return'],
                    'then_mfe': then_v['mfe'], 'then_mae': then_v['mae'],
                }
                if second is not None:
                    and_met = condition_met(second['condition'], and_v['return'],
                                            second['min_move'])
                    matched = matched and and_met
                    pair.update({'and_year': then_year - second['offset'],
                                 'and_return': and_v['return'], 'and_met': and_met})
                pair['matched'] = matched
                pairs.append(pair)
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
                                      condition_met(condition, when_v['return'], min_move)),
                    'then_state': then_state,
                    'then_return': (then_v['return'] if then_v and then_state == 'running'
                                    else None),
                }
                if second is not None:
                    state = and_state(and_v)
                    live.update({
                        'and_year': then_year - second['offset'], 'and_state': state,
                        'and_return': None if state == 'waiting' else and_v['return'],
                        'and_condition_met': (None if state != 'done' else condition_met(
                            second['condition'], and_v['return'], second['min_move'])),
                    })

        if since is None:
            pairs = pairs[-years:]

        def group_stats(then_years):
            if not then_years:
                return None
            _, stats, _ = engine(access, then_resource_id, then_start, then_symbol, then_days, then_span,
                                 entry_years=','.join(str(y) for y in then_years))
            return summarize(stats)

        matched_years = [p['then_year'] for p in pairs if p['matched']]
        other_years = [p['then_year'] for p in pairs if not p['matched']]
        summary = {
            'matching': group_stats(matched_years),
            'others': group_stats(other_years),
            'all': group_stats([p['then_year'] for p in pairs]),
        }
        return {
            'request': {
                'resourceID': resource_id, 'symbol': symbol, 'condition': condition,
                'then_resourceID': then_resource_id, 'then_symbol': then_symbol,
                'pe': pe, 'years': when_echo.get('years'), 'since': since,
                'when_start': when_start.isoformat(), 'when_days': when_days,
                'then_start': then_start.isoformat(), 'then_days': then_days,
                'year_offset': offset,
                # Present only with a size limit, so old answers keep their exact shape.
                **({'min_move': min_move} if min_move is not None else {}),
                # Present only with a second condition, so old answers keep their shape.
                **({'and': {
                    'resourceID': second['resource_id'], 'symbol': second['symbol'],
                    'condition': second['condition'], 'start': second['start'].isoformat(),
                    'days': second['days'], 'year_offset': second['offset'],
                    **({'min_move': second['min_move']}
                       if second['min_move'] is not None else {}),
                }} if second is not None else {}),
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
            'conventions': conventions_text(condition, min_move, second is not None),
        }
