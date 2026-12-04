"""'Which month is best / is September really the worst?' (Tara, 2026-12-04).

Access (owner decision 2026-12-04): the same weekly free belief checks as Ask a Question
(belief_access.py). One ranking (twelve engine calls) spends ONE free check, refunded if
no answer comes back.

Calculation authority: every number comes from ChartData4, one exact-window engine call
per calendar month (the caller's own token, in-process, so plan and date rules apply).
This module only SORTS the twelve engine results and COUNTS winners the engine reports.
It computes no average, median or percentile of its own.
"""

import calendar
import datetime as dt
import inspect
from urllib.parse import urlencode

from belief_access import BeliefAccessError, acquire

SOURCE = 'month_rank'

MONTH_NAMES = [calendar.month_name[i] for i in range(1, 13)]


class MonthRankError(Exception):
    def __init__(self, code, message=None):
        super().__init__(code)
        # 'plan' | 'locked' | 'no_data' | 'engine'
        # | 'signin' | 'exhausted' | 'unavailable' (free belief checks)
        self.code = code
        self.message = message    # user-facing text for the free-check codes


def _num(text):
    try:
        return float(str(text).replace('%', '').replace(',', '').strip())
    except (TypeError, ValueError):
        return None


def month_entry_date(month, today):
    """Start of the most recent COMPLETED occurrence of `month` (1-12)."""
    last_day = calendar.monthrange(today.year, month)[1]
    year = today.year if dt.date(today.year, month, last_day) < today else today.year - 1
    return dt.date(year, month, 1)


def summarize_month(month, payload):
    """Pure function over one engine payload: the engine's own winner/loser counts and average,
    plus the worst completed year from the engine rows."""
    stats = (payload or {}).get('stats') or {}
    winners, losers = _num(stats.get('Num Winners')), _num(stats.get('Num Losers'))
    average = _num(stats.get('Avg Profit - All'))
    if winners is None or losers is None or average is None or winners + losers <= 0:
        raise MonthRankError('no_data')
    worst_year, worst = None, None
    years = []
    for row in (payload.get('ChartData4') or []):
        if not row.get('completed'):
            continue
        try:
            year = int(row.get('year'))
            ret = float(str(row.get('pct')).split(',')[0])
        except (TypeError, ValueError, IndexError):
            continue
        years.append(year)
        if worst is None or ret < worst:
            worst_year, worst = year, ret
    if worst is None:
        raise MonthRankError('no_data')
    return {'month': month, 'up': int(winners), 'count': int(winners + losers),
            'average': average, 'worst_year': worst_year, 'worst': worst,
            'first_year': min(years), 'last_year': max(years)}


def rank_months(rows):
    """Best first: most years up (as a share of years counted), tie-break by the engine average."""
    return sorted(rows, key=lambda r: (-(r['up'] / r['count']), -r['average'], r['month']))


def register_month_rank(app, *, chart_data, market_today):

    def one_month(grant, resource_id, symbol, month, years, today):
        start = month_entry_date(month, today)
        days = calendar.monthrange(start.year, month)[1]
        # A fresh token per call: a free/any-market grant lives only 60 s.
        path = '/?' + urlencode({'token': grant.engine_token(), 'exact_window': '1',
                                 'comparison_direction': 'long'})
        with app.test_request_context(path):
            result = inspect.unwrap(chart_data)(str(resource_id), start.isoformat(), symbol,
                                                str(days - 1), str(years))
            response = app.process_response(app.make_response(result))
        if response.status_code == 403:
            raise MonthRankError('plan')
        payload = response.get_json(silent=True) or {}
        if response.status_code != 200 or payload.get('error'):
            raise MonthRankError('engine')
        if (payload.get('request') or {}).get('entry_date') != start.isoformat():
            raise MonthRankError('locked')
        return summarize_month(month, payload)

    def month_rank(token, claims, resource_id, symbol, years=20):
        """`token`/`claims` = the caller's verified token and decoded claims.
        Returns {'ranked': [...], 'access': {...}}."""
        resource_id = str(resource_id)
        today = market_today()
        try:
            grant = acquire(app, token, claims, resource_id, SOURCE)
        except BeliefAccessError as exc:
            raise MonthRankError(exc.code, exc.message)
        try:
            # Sequential on purpose: ~3.6 s for SPX on dev, and the engine shares caches.
            ranked = rank_months([one_month(grant, resource_id, symbol, m, years, today)
                                  for m in range(1, 13)])
        except BaseException:
            grant.release()
            raise
        grant.note_used(SOURCE)
        return {'ranked': ranked, 'access': grant.info()}

    app.extensions['tw_month_rank'] = month_rank
    return month_rank


def _ordinal(n):
    if 10 <= n % 100 <= 20:
        return '%dth' % n
    return '%d%s' % (n, {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th'))


def _month_phrase(row):
    return 'it rose in %d of %d years (%d-%d)' % (row['up'], row['count'], row['first_year'],
                                                  row['last_year'])


def format_month_rank(ranked, label, month=None, access=None):
    """Format A style answer: verdict first, compact table, plain rule line, disclaimer."""
    if month:
        pos = next(i for i, r in enumerate(ranked, 1) if r['month'] == month)
        row = ranked[pos - 1]
        head = '<b>%s ranks %s of %d for %s: %s.</b>' % (
            MONTH_NAMES[month - 1], _ordinal(pos), len(ranked), label, _month_phrase(row))
    else:
        best, worst = ranked[0], ranked[-1]
        head = '<b>For %s, %s has been the strongest month (%s) and %s the weakest (it rose in %d of %d).</b>' % (
            label, MONTH_NAMES[best['month'] - 1],
            'rose in %d of %d years, %d-%d' % (best['up'], best['count'], best['first_year'],
                                               best['last_year']),
            MONTH_NAMES[worst['month'] - 1], worst['up'], worst['count'])
    body = ''.join(
        '<tr><td>%s</td><td>%d of %d</td><td>%+.2f%%</td><td>%s (%+.1f%%)</td></tr>' % (
            MONTH_NAMES[r['month'] - 1][:3], r['up'], r['count'], r['average'],
            r['worst_year'], r['worst'])
        for r in ranked)
    table = ('<table><thead><tr><th>Month</th><th>Rose</th><th>Average</th><th>Worst year</th>'
             '</tr></thead><tbody>%s</tbody></table>' % body)
    lines = [head, table, '<small>Ranked by years up, then by average return.</small>',
             '<small>Past results, not a forecast.</small>']
    access = access or {}
    if access.get('mode') == 'free_check' and access.get('free_checks_left') is not None:
        lines.append('<small>Free belief checks left this week: %d of %d.</small>'
                     % (access['free_checks_left'], access['free_checks_per_week']))
    return '<br>'.join(lines)
