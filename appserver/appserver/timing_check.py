"""Timing Check (owner 2026-12-08; panel pick of Fable, Astra and Carbon).

"I already plan to buy or sell SYMBOL within the next N weeks. In past years, did
waiting until a later week turn out better than acting today?"

For each candidate week k, the window runs from today to today + 7k days. Waiting
helped a SELL when the price rose over that window (more money from the sale) and a BUY
when it fell (a lower price paid).

Calculation authority: every return, median and average comes from the ChartData4 engine
(exact window, in-process, one call per candidate week). This module only:
  * counts the completed years in which waiting helped (a sign test on the engine's own
    per-year return), overall and in the older and newer half of the years;
  * picks the engine's worst year for waiting (a selection, no arithmetic);
  * flips the sign for a BUY, so "effect" is always "good for you when positive".
It computes no average, median or percentile itself.

Guards from the panel: weeks, not days; counts, the middle result and the worst year are
always shown; a week is "consistent" only when waiting helped in at least 2 of 3 years,
in both halves of history, and the engine's middle result also helped; with no such week
the answer says that timing has not mattered. It never names one "best" week.

Access: the same rules as Tara's belief answers (belief_access.acquire): plan users run
on their own token; Navigator/Analyst get an in-process grant; everyone else spends one
free belief check per Timing Check (refunded when no answer comes back).
"""

import datetime as dt
import inspect
import re
from urllib.parse import urlencode

import jwt
from flask import jsonify, request

from belief_access import BeliefAccessError, acquire

SOURCE = 'timing_check'
ACTIONS = ('buy', 'sell')
HORIZONS = (4, 8, 13, 26)       # weeks; 26 is checked every 2 weeks
YEARS = (10, 15, 20, 25, 30, 40, 50, 'all')   # quick choices; any whole number 8-100 works
MAX_YEARS = 100                 # 'all' = every year TradeWave has (plan caps apply)
CYCLES = ('all', 'pe0', 'pe1', 'pe2', 'pe3')    # PE = year of the US presidential cycle
ALL_YEARS = 200                 # engine lookback for 'all'; years before listing are skipped
MIN_YEARS = 8                   # fewer completed years: "too few years to judge"
SYMBOL = re.compile(r'^[A-Z0-9.^_=-]{1,32}$')


class TimingCheckError(Exception):
    def __init__(self, message, status=400, extra=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra or {}


BELIEF_ERRORS = {
    'no_data': ('TradeWave does not have this market.', 400),
    'signin': (None, 403),
    'exhausted': (None, 403),
    'unavailable': (None, 503),
}


def parse_years(value):
    text = str(value if value is not None else '20').strip().lower()
    if text == 'all':
        return 'all'
    try:
        years = int(text)
    except ValueError:
        raise TimingCheckError('Choose 8 to 100 years, or all years.')
    if not MIN_YEARS <= years <= MAX_YEARS:
        raise TimingCheckError('Choose 8 to 100 years, or all years.')
    return years


def parse_cycle(value):
    text = str(value or 'all').strip().lower().replace('+', '').replace(' ', '')
    if text not in CYCLES:
        raise TimingCheckError('Choose all years or one PE cycle year: pe0, pe1, pe2 or pe3.')
    return text


def engine_years(years, cycle):
    """ChartData4 `yrs` for a history choice. A PE cycle keeps one year in four from the
    same span of history: 20 years -> the 5 most recent PE years ("pe2-5")."""
    span = ALL_YEARS if years == 'all' else int(years)
    if cycle == 'all':
        return str(span)
    return '%s-%d' % (cycle, -(-span // 4))


def candidate_weeks(horizon):
    step = 1 if horizon <= 13 else 2
    return list(range(step, horizon + 1, step))


def _pct(value):
    try:
        return float(str(value).rstrip('%'))
    except (TypeError, ValueError):
        return None


def week_result(rows, stats, action):
    """Pure function over ONE engine answer (window today -> week k): the counts and the
    engine's own figures, seen from the user's side (effect > 0 = waiting helped)."""
    years = []
    for row in rows or []:
        if not row.get('completed') or str(row.get('price') or '') in ('0,0', ''):
            continue
        try:
            year = int(row.get('year'))
            change = float(str(row.get('pct') or '').split(',')[0])
        except (TypeError, ValueError):
            continue
        years.append((year, change))
    years.sort()
    count = len(years)
    winners, losers = _pct(stats.get('Num Winners')), _pct(stats.get('Num Losers'))
    # The engine's statistics must describe exactly these years, or nothing is shown.
    if winners is None or losers is None or int(winners) + int(losers) != count:
        raise TimingCheckError('TradeWave could not load this symbol right now.', 502)
    sign = 1 if action == 'sell' else -1
    helped = lambda pairs: sum(1 for _, change in pairs if sign * change > 0)
    half = count // 2
    older, newer = years[:half], years[half:]
    median, average = _pct(stats.get('Median Profit')), _pct(stats.get('Avg Profit - All'))
    worst_year, worst_change = (min(years, key=lambda p: sign * p[1]) if years else (None, None))
    out = {
        'count': count,
        'helped': helped(years),
        'older': {'count': len(older), 'helped': helped(older),
                  'first': older[0][0] if older else None, 'last': older[-1][0] if older else None},
        'newer': {'count': len(newer), 'helped': helped(newer),
                  'first': newer[0][0] if newer else None, 'last': newer[-1][0] if newer else None},
        'median_change': median,
        'average_change': average,
        'median_effect': None if median is None else sign * median,
        'average_effect': None if average is None else sign * average,
        'worst_year': worst_year,
        'worst_change': worst_change,
        'worst_effect': None if worst_change is None else sign * worst_change,
    }
    out['consistent'] = is_consistent(out)
    return out


def is_consistent(week):
    if week['count'] < MIN_YEARS or week['median_effect'] is None:
        return False
    older, newer = week['older'], week['newer']
    return (week['helped'] * 3 >= week['count'] * 2
            and older['helped'] * 2 > older['count']
            and newer['helped'] * 2 > newer['count']
            and week['median_effect'] > 0)


def verdict(weeks):
    if not weeks or min(w['count'] for w in weeks) < MIN_YEARS:
        return 'few_years'
    return 'consistent' if any(w['consistent'] for w in weeks) else 'none'


def register_timing_check(app, *, check_for_token, limiter, chart_data, market_today):

    def engine(grant, resource_id, symbol, start, days_out, years):
        path = '/?' + urlencode({'token': grant.engine_token(), 'exact_window': '1',
                                 'comparison_direction': 'long'})
        with app.test_request_context(path):
            result = inspect.unwrap(chart_data)(resource_id, start.isoformat(), symbol,
                                                str(days_out), str(years))
            # Finish the inner request so ChartData4's after_this_request hooks run.
            response = app.process_response(app.make_response(result))
        if response.status_code == 403:
            raise TimingCheckError('This market is not included in your plan.', 403)
        payload = response.get_json(silent=True) or {}
        if response.status_code != 200 or payload.get('error'):
            raise TimingCheckError('TradeWave could not load this symbol right now.', 502)
        rows = payload.get('ChartData4')
        if not isinstance(rows, list):
            raise TimingCheckError('TradeWave does not have enough history for this symbol.', 422)
        echo = payload.get('request') or {}
        if echo.get('entry_date') != start.isoformat() or echo.get('days_out') != days_out + 1:
            raise TimingCheckError('Timing Check needs a plan with unlocked dates for this market.', 403)
        return rows, payload.get('stats') or {}

    def timing_check(token, claims, resource_id, symbol, action, horizon, years, cycle='all'):
        """`token`/`claims` must be the caller's verified token and its decoded claims."""
        today = market_today()
        yrs = engine_years(years, cycle)
        try:
            grant = acquire(app, token, claims, str(resource_id), SOURCE)
        except BeliefAccessError as exc:
            message, status = BELIEF_ERRORS.get(exc.code, ('Please try again.', 400))
            raise TimingCheckError(exc.message or message, status,
                                   {'upgrade': exc.code == 'exhausted'} if exc.code == 'exhausted' else None)
        try:
            weeks = []
            for k in candidate_weeks(horizon):
                rows, stats = engine(grant, str(resource_id), symbol, today, 7 * k, yrs)
                week = week_result(rows, stats, action)
                week.update({'week': k, 'date': (today + dt.timedelta(days=7 * k)).isoformat()})
                weeks.append(week)
        except BaseException:
            grant.release()
            raise
        grant.note_used(SOURCE)
        sample = [w['count'] for w in weeks]
        last = weeks[-1] if weeks else {}
        return {
            'symbol': symbol, 'resource_id': str(resource_id), 'action': action,
            'start': today.isoformat(), 'horizon_weeks': horizon, 'years': years,
            'cycle': cycle,
            'sample_years': min(sample) if sample else 0,
            'first_year': (last.get('older') or {}).get('first'),
            'last_year': (last.get('newer') or {}).get('last'),
            'weeks': weeks,
            'verdict': verdict(weeks),
            'consistent_weeks': [w['week'] for w in weeks if w['consistent']],
            'rule': {'min_years': MIN_YEARS, 'share': '2 of 3', 'halves': True,
                     'median_must_help': True},
            'access': grant.info(),
        }

    app.extensions['tw_timing_check'] = timing_check

    def _service_caller():
        # The API gateway (MCP / developer API) calls with one shared service login and
        # rate-limits each customer itself; one shared 10/minute bucket would starve them.
        try:
            claims = jwt.decode(request.args.get('token') or '', app.config['SECRET_KEY'],
                                algorithms=['HS256'], audience='tw2-appserver', issuer='tw2-web')
        except jwt.InvalidTokenError:
            return False
        return bool(claims.get('is_service_account')) and not claims.get('study_grant')

    @app.route('/TimingCheck', methods=['GET'])
    @check_for_token
    @limiter.limit('10/minute', exempt_when=_service_caller)
    def run_timing_check():
        try:
            args = request.args
            token = args.get('token')
            try:
                claims = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'],
                                    audience='tw2-appserver', issuer='tw2-web')
            except jwt.InvalidTokenError:
                raise TimingCheckError('Please sign in again.', 401)
            if claims.get('study_grant'):   # an engine grant is never a caller credential
                raise TimingCheckError('Please sign in again.', 401)
            symbol = str(args.get('symbol', '')).upper()
            if not SYMBOL.match(symbol):
                raise TimingCheckError('Enter a valid symbol.')
            action = str(args.get('action', '')).lower()
            if action not in ACTIONS:
                raise TimingCheckError('Choose Buy or Sell.')
            try:
                horizon = int(args.get('weeks', '13'))
            except ValueError:
                raise TimingCheckError('Weeks must be a whole number.')
            if horizon not in HORIZONS:
                raise TimingCheckError('Choose 4, 8, 13 or 26 weeks.')
            years = parse_years(args.get('years', '20'))
            cycle = parse_cycle(args.get('cycle', 'all'))
            body = timing_check(token, claims, str(args.get('resourceID', '')), symbol,
                                action, horizon, years, cycle)
        except TimingCheckError as exc:
            return jsonify({'error': exc.message, **exc.extra}), exc.status
        response = jsonify(body)
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    return timing_check


# ---- Tara (chat) ---------------------------------------------------------------------------

_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
FIRST_LINE_RE = re.compile(r'\s*<b>(?:Selling|Buying) [^:<]{1,40}: ')


def _short_date(iso):
    try:
        day = dt.date.fromisoformat(str(iso))
    except ValueError:
        return str(iso)
    return '%s %d' % (_MONTHS[day.month - 1], day.day)


def _signed(value):
    return 'n/a' if value is None else '%s%.2f%%' % ('+' if value > 0 else '', value)


def cycle_label(cycle):
    return 'PE+%s' % cycle[2] if cycle in CYCLES[1:] else ''


def _words(items):
    return items[0] if len(items) == 1 else '%s and %s' % (', '.join(items[:-1]), items[-1])


def format_timing_check(body, label=None):
    """Tara's short chat answer for one Timing Check body. Every number is the
    endpoint's own (engine figures and counts); this only chooses the words."""
    name = label or body['symbol']
    doing = 'Buying' if body['action'] == 'buy' else 'Selling'
    acting = 'buying' if body['action'] == 'buy' else 'selling'
    weeks = body.get('weeks') or []
    steady = [w for w in weeks if w['consistent']]
    horizon = body['horizon_weeks']
    lines = []
    if body['verdict'] == 'few_years':
        lines.append('<b>%s %s: too few years to judge timing.</b>' % (doing, name))
        lines.append('TradeWave has only %d completed years for these weeks.' % body['sample_years'])
        lines.append('A PE cycle year keeps 1 year in 4. Pick more history or all years.'
                     if body.get('cycle', 'all') != 'all' else
                     'Pick more history if TradeWave has it.')
    elif body['verdict'] == 'none':
        lines.append('<b>%s %s: timing has not mattered much in the next %d weeks.</b>'
                     % (doing, name, horizon))
        lines.append('In %d %syears (%s to %s), no week beat %s today in a steady way.'
                     % (body['sample_years'], (cycle_label(body.get('cycle')) + ' ').lstrip(),
                        body['first_year'], body['last_year'], acting))
    else:
        lines.append('<b>%s %s: waiting helped in a steady way for %d of %d weeks.</b>'
                     % (doing, name, len(steady), len(weeks)))
        lines.append('Steady weeks: %s.' % _words(
            ['%s (helped in %d of %d years)' % (_short_date(w['date']), w['helped'], w['count'])
             for w in steady]))
        worst = min(steady, key=lambda w: w['worst_effect'] if w['worst_effect'] is not None else 0)
        lines.append('Even a steady week had bad years: waiting until %s cost %s in %s.'
                     % (_short_date(worst['date']), _signed(worst['worst_effect']).lstrip('-'),
                        worst['worst_year'])
                     if (worst['worst_effect'] or 0) < 0 else
                     'Check the worst year for each week before you decide.')
    lines.append('I opened <b>Timing Check</b> with the week-by-week table. '
                 'You can change Buy or Sell, the weeks, the years, the PE cycle year, '
                 'or add an amount there.')
    access = body.get('access') or {}
    if access.get('mode') == 'free_check' and access.get('free_checks_left') is not None:
        lines.append('Free belief checks left this week: %s of %s.'
                     % (access['free_checks_left'], access.get('free_checks_per_week')))
    lines.append('<i>History only, not a forecast or a recommendation.</i>')
    return '<br>'.join(lines)
