"""'Is this year normal?' (Tara deep dive 2026-12-04, change 3).

Compares this year so far with every earlier year over the SAME calendar window
(Jan 1 to today, or another start). Calculation authority: every return and every
worst dip comes from one ChartData4 call (exact window, in-process, the caller's own
token so plan and date rules apply unchanged). This module only reads the engine's
per-year rows and COUNTS how many earlier years were deeper or lower. It computes no
average, median or percentile.

Access (owner decision 2026-12-04): the same weekly free belief checks as Ask a
Question, through app.extensions['tw_study_access'] (study.py). The mode is decided
here from the caller's verified claims and the one market, never from a client value:
  * 'plan'       the caller's own token, so ChartData4's plan and date gates apply.
  * 'any_market' (Navigator/Analyst) an in-process grant, no counter.
  * 'free_check' one free check is spent BEFORE the engine call and refunded if no
                 answer comes back; then an in-process grant.
The grant token exists only inside the one engine call below.
"""

import datetime as dt
import inspect
from urllib.parse import urlencode

from study import StudyError


class YearNormalError(Exception):
    def __init__(self, code, message=None):
        super().__init__(code)
        # 'plan' | 'locked' | 'no_data' | 'engine'
        # | 'signin' | 'exhausted' | 'unavailable' (free belief checks)
        self.code = code
        self.message = message    # user-facing text for the free-check codes


def _values(row):
    parts = str(row.get('pct') or '').split(',')
    try:
        return float(parts[0]), float(parts[2])
    except (IndexError, ValueError):
        return None


def summarize_rows(rows, this_year):
    """Pure function over engine rows: this year's row plus counts over earlier years."""
    current, past = None, []
    for row in rows or []:
        try:
            year = int(row.get('year'))
        except (TypeError, ValueError):
            continue
        values = _values(row)
        if values is None:
            continue
        placeholder = str(row.get('price') or '') in ('0,0', '')
        if year == this_year:
            if not placeholder:
                current = {'year': year, 'return': values[0], 'dip': values[1]}
        elif year < this_year and row.get('completed'):
            past.append({'year': year, 'return': values[0], 'dip': values[1]})
    if current is None or not past:
        raise YearNormalError('no_data')
    deepest = min(past, key=lambda p: p['dip'])
    return {
        'year': this_year,
        'return': current['return'],
        'dip': current['dip'],
        'past_count': len(past),
        'first_year': min(p['year'] for p in past),
        'last_year': max(p['year'] for p in past),
        'deeper_dip': sum(1 for p in past if p['dip'] < current['dip']),
        'lower_return': sum(1 for p in past if p['return'] < current['return']),
        'deepest_year': deepest['year'],
        'deepest_dip': deepest['dip'],
    }


SOURCE = 'year_normal'


def register_year_normal(app, *, chart_data, market_today):

    def _access(claims, resource_id):
        """(access object or None, mode, key, left). Spends a check for 'free_check'."""
        access = app.extensions.get('tw_study_access')
        if access is None:          # no /Study rules registered: the caller's own plan only
            return None, 'plan', None, None
        if not access.market_ok(resource_id):
            raise YearNormalError('no_data')
        try:
            mode = access.mode(claims, (resource_id,))
        except StudyError as exc:
            raise YearNormalError('signin', exc.message)
        if mode != 'free_check':
            return access, mode, None, None
        level = str(claims.get('user_level', '1'))
        user = str(claims.get('user') or '')
        if user in ('', '0'):
            access.note('study_blocked_plan', None, reason='signin_required', level=level,
                        source=SOURCE)
            raise YearNormalError('signin', 'Sign in to use your free belief checks.')
        try:
            key, left = access.spend(user, level, source=SOURCE)
        except StudyError as exc:
            code = 'exhausted' if exc.extra.get('upgrade') else 'unavailable'
            raise YearNormalError(code, exc.message)
        return access, mode, key, left

    def year_normal(token, claims, resource_id, symbol, start=None, years=100):
        """`token` and `claims` must be the caller's verified token and its decoded claims."""
        claims = dict(claims or {})
        resource_id = str(resource_id)
        today = market_today()
        start = start or dt.date(today.year, 1, 1)
        days = (today - start).days + 1
        if days < 2:
            raise YearNormalError('no_data')
        access, mode, key, left = _access(claims, resource_id)
        try:
            out = _run(access, mode, token, claims, resource_id, symbol, start, today,
                       days, years)
        except BaseException:
            if key is not None:
                access.refund(key)
            raise
        per_week = access.per_week() if access is not None else None
        out['access'] = {'mode': mode, 'free_checks_left': left,
                         'free_checks_per_week': per_week}
        if mode == 'free_check':
            access.note('free_check_used', str(claims.get('user') or ''), left=left,
                        per_week=per_week, source=SOURCE)
        return out

    def _run(access, mode, token, claims, resource_id, symbol, start, today, days, years):
        engine_token = token if access is None else access.engine_token(token, claims, mode)
        path = '/?' + urlencode({'token': engine_token, 'exact_window': '1',
                                 'comparison_direction': 'long'})
        with app.test_request_context(path):
            result = inspect.unwrap(chart_data)(resource_id, start.isoformat(), symbol,
                                                str(days - 1), str(years))
            response = app.process_response(app.make_response(result))
        if response.status_code == 403:
            raise YearNormalError('plan')
        payload = response.get_json(silent=True) or {}
        if response.status_code != 200 or payload.get('error'):
            raise YearNormalError('engine')
        echo = payload.get('request') or {}
        if echo.get('entry_date') != start.isoformat():
            raise YearNormalError('locked')
        out = summarize_rows(payload.get('ChartData4'), today.year)
        out.update({'symbol': symbol, 'start': start, 'end': today})
        return out

    app.extensions['tw_year_normal'] = year_normal
    return year_normal


def _pct(value):
    return '%+.2f%%' % value


def format_year_normal(info, label):
    """Format A style answer: verdict first, counts with the years, plain words."""
    n = info['past_count']
    span = '%d-%d' % (info['first_year'], info['last_year'])
    window = '%s to %s' % (info['start'].strftime('%b %-d'), info['end'].strftime('%b %-d'))
    direction = 'up' if info['return'] >= 0 else 'down'
    lines = ['<b>So far in %d (%s), %s is %s %.2f%%.</b>'
             % (info['year'], window, label, direction, abs(info['return']))]
    if info['dip'] < 0:
        lines.append('Its lowest point this year was %.2f%% below the %s level.'
                     % (abs(info['dip']), info['start'].strftime('%b %-d')))
        deeper = info['deeper_dip']
        lines.append('In %d of %d earlier years (%s), the dip by this date was deeper.'
                     % (deeper, n, span))
        # Plain-word reading of the two counts only (deeper vs not deeper).
        if deeper * 10 <= n:
            lines.append('Few earlier years had a deeper dip by this date.')
        elif deeper * 5 <= n * 2:
            lines.append('So this year\'s dip is deeper than in most years, but not rare.')
        elif deeper * 5 >= n * 3:
            lines.append('So this year\'s dip is smaller than in most years.')
        else:
            lines.append('So this year\'s dip is about in the middle of past years.')
    else:
        lines.append('It has not traded below the %s level this year.'
                     % info['start'].strftime('%b %-d'))
    lines.append('In %d of %d earlier years, the return by this date was lower.'
                 % (info['lower_return'], n))
    lines.append('Deepest dip by this date: %s in %d.' % (_pct(info['deepest_dip']),
                                                          info['deepest_year']))
    lines.append('<small>Past results, not a forecast.</small>')
    access = info.get('access') or {}
    if access.get('mode') == 'free_check' and access.get('free_checks_left') is not None:
        lines.append('<small>Free belief checks left this week: %d of %d.</small>'
                     % (access['free_checks_left'], access['free_checks_per_week']))
    return '<br>'.join(lines)
