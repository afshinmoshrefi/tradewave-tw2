"""Named seasonal periods (TW-TASK-0043): rule-based start/end windows per year.

Pure module (no Flask, no pandas). A named period is a start anchor and an end anchor.
Each anchor resolves to one trading day per year on a trading calendar: the symbol's own
price CSV dates for history, extended past the last CSV date by a projected US exchange
calendar (weekdays minus the standard NYSE holidays).

The per-year price math (`window_metrics`) and the statistics block (`period_stats`) are
line-for-line the ChartData4 formulas (appserver.py getChartData4), so a named period and
a ChartData4 window over the same trading days produce the same numbers. The only
difference is the Sharpe time factor: ChartData4 uses daysout / 365 (one fixed calendar
length); a named period uses the mean calendar length of its completed windows / 365.
"""
import bisect
import calendar as _calendar
import datetime
import math
import statistics

from holding_returns import long_return_pct

ONE_DAY = datetime.timedelta(days=1)
WEEKDAYS = {'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3, 'fri': 4, 'sat': 5, 'sun': 6}
ANCHOR_TYPES = ('fixed', 'nth_weekday', 'last_weekday', 'nth_trading_day',
                'last_trading_day', 'holiday')
HOLIDAYS = ('thanksgiving',)


# --------------------------------------------------------------------------------------
# Period definitions
# --------------------------------------------------------------------------------------
def anchor(type, month, *, day=None, n=None, weekday=None, name=None, offset=0,
           if_closed='next', year='same'):
    """Build and validate one anchor rule."""
    spec = {'type': type, 'month': month, 'day': day, 'n': n, 'weekday': weekday,
            'name': name, 'offset': int(offset), 'if_closed': if_closed, 'year': year}
    validate_anchor(spec)
    return spec


def validate_anchor(spec):
    kind = spec.get('type')
    if kind not in ANCHOR_TYPES:
        raise ValueError(f'unknown anchor type: {kind!r}')
    if spec.get('if_closed', 'next') not in ('next', 'prev'):
        raise ValueError('if_closed must be next or prev')
    if spec.get('year', 'same') not in ('same', 'next'):
        raise ValueError('year must be same or next')
    month = spec.get('month')
    if kind == 'holiday':
        if spec.get('name') not in HOLIDAYS:
            raise ValueError(f'unknown holiday: {spec.get("name")!r}')
        return
    if not isinstance(month, int) or not 1 <= month <= 12:
        raise ValueError('month must be 1..12')
    if kind == 'fixed' and not (isinstance(spec.get('day'), int) and 1 <= spec['day'] <= 31):
        raise ValueError('fixed anchor needs day 1..31')
    if kind in ('nth_weekday', 'last_weekday') and spec.get('weekday') not in WEEKDAYS:
        raise ValueError('weekday must be one of mon..sun')
    if kind in ('nth_weekday', 'nth_trading_day') and not (
            isinstance(spec.get('n'), int) and spec['n'] >= 1):
        raise ValueError('n must be a positive integer')


ENTRY_PRICES = ('entry_close', 'prior_close')


def period(id, name, *, aliases, source, definition, start, end, market='5', symbol='SPX',
           entry_price='entry_close', match_name=True, article='the', calendar=None):
    """entry_price: 'entry_close' measures from the close of the window's first trading day
    (ChartData4's convention); 'prior_close' from the close of the trading day before it
    (Stock Trader's Almanac convention), so the first day's move counts.

    match_name: whether Tara recognises the period by its id and display name as well as by
    its aliases. False for a name that is an ordinary word ("September"), so a plain
    "what happened in september 2024" is not read as the named period.
    article: how Tara's sentences name it ('the' -> "the Santa Claus Rally"; '' ->
    "September").
    calendar: ((month, day), (month, day)) for a period that always covers the same calendar
    dates. Owner 2026-12-11: such a period is an ordinary TradeWave date range, so the
    viewer and Tara load it as one (no named mode) unless a lead-in condition is asked.
    None = a moving period (its dates follow the trading calendar each year). The viewer
    keeps the same table in web-react/src/components/namedPeriod.js CALENDAR_NAMED_PERIODS."""
    if entry_price not in ENTRY_PRICES:
        raise ValueError(f'entry_price must be one of {ENTRY_PRICES}')
    if calendar is not None:
        calendar = tuple(tuple(md) for md in calendar)
        if len(calendar) != 2 or any(len(md) != 2 for md in calendar):
            raise ValueError('calendar must be ((month, day), (month, day))')
        for month, day in calendar:
            datetime.date(2001, month, day)   # raises on an impossible date
    return {'id': id, 'name': name, 'aliases': [a.lower() for a in aliases],
            'source': source, 'definition': definition, 'market': market,
            'symbol': symbol, 'start': start, 'end': end, 'entry_price': entry_price,
            'match_name': bool(match_name), 'article': article, 'calendar': calendar}


ALMANAC = "Yale and Jeffrey Hirsch, Stock Trader's Almanac"


PERIODS = {
    'santa_claus_rally': period(
        'santa_claus_rally', 'Santa Claus Rally',
        aliases=['santa claus rally', 'santa rally', 'santa claus',
                 # A common misspelling (owner typed it 2026-12-11).
                 'santa clause rally', 'santa clause'],
        source=ALMANAC,
        definition=('The last 5 trading days of December and the first 2 trading days '
                    'of January, 7 trading days in all.'),
        # Last trading day of December, back 4 trading days = the 5th-last trading day.
        start=anchor('last_trading_day', 12, offset=-4),
        end=anchor('nth_trading_day', 1, n=2, year='next'),
        # Hirsch measures the 7 days from the close before the window.
        entry_price='prior_close',
    ),
    # Phase 4 (TW-TASK-0043): Almanac periods. All are measured from the close before the
    # window ('prior_close'), as the Almanac does.
    'first_five_days': period(
        'first_five_days', 'First Five Days',
        aliases=['first five days', 'first 5 days', 'first five days of january',
                 'first 5 days of january', 'first five days indicator',
                 'first 5 days indicator'],
        source=ALMANAC,
        definition=("The first 5 trading days of January, measured from December's last "
                    "close; an early warning for the year."),
        start=anchor('nth_trading_day', 1, n=1),
        end=anchor('nth_trading_day', 1, n=5),
        entry_price='prior_close',
    ),
    'january_barometer': period(
        'january_barometer', 'January Barometer',
        aliases=['january barometer', 'as january goes', 'as january goes so goes the year',
                 'january indicator'],
        source=ALMANAC,
        definition=("The whole of January, measured from December's last close; as "
                    "January goes, so goes the year."),
        start=anchor('nth_trading_day', 1, n=1),
        end=anchor('last_trading_day', 1),
        calendar=((1, 1), (1, 31)),
        entry_price='prior_close',
    ),
    'best_six_months': period(
        'best_six_months', 'Best Six Months',
        aliases=['best six months', 'best 6 months', 'halloween indicator',
                 'halloween effect', 'november to april', 'november through april'],
        source=ALMANAC,
        definition=("November 1 through April 30, measured from October's last close to "
                    "April's last close; the Almanac's switching strategy."),
        start=anchor('nth_trading_day', 11, n=1),
        end=anchor('last_trading_day', 4, year='next'),
        market='5', symbol='DJI',
        calendar=((11, 1), (4, 30)),
        entry_price='prior_close',
    ),
    'worst_six_months': period(
        'worst_six_months', 'Worst Six Months',
        aliases=['worst six months', 'worst 6 months', 'sell in may',
                 'sell in may and go away', 'may to october', 'may through october'],
        source=ALMANAC,
        definition=("May 1 through October 31, measured from April's last close to "
                    "October's last close; sell in May and go away."),
        start=anchor('nth_trading_day', 5, n=1),
        end=anchor('last_trading_day', 10),
        market='5', symbol='DJI',
        calendar=((5, 1), (10, 31)),
        entry_price='prior_close',
    ),
    'september': period(
        'september', 'September',
        aliases=['september effect', 'september slump'],
        source=ALMANAC,
        definition=("The whole of September, measured from August's last close; "
                    "historically the weakest month."),
        start=anchor('nth_trading_day', 9, n=1),
        end=anchor('last_trading_day', 9),
        calendar=((9, 1), (9, 30)),
        entry_price='prior_close',
        # "September" alone is an ordinary month name: only the aliases name the period.
        match_name=False, article='',
    ),
    'thanksgiving': period(
        'thanksgiving', 'Thanksgiving Trade',
        aliases=['thanksgiving trade', 'thanksgiving rally', 'thanksgiving week trade',
                 'day before and after thanksgiving', 'days before and after thanksgiving'],
        source=ALMANAC,
        definition=("The Wednesday before and the Friday after Thanksgiving combined, "
                    "measured from Tuesday's close to Friday's close."),
        start=anchor('holiday', None, name='thanksgiving', offset=-1),
        end=anchor('holiday', None, name='thanksgiving', offset=1),
        market='5', symbol='DJI',
        entry_price='prior_close',
        # The id "thanksgiving" alone ("thanksgiving recipes") is not the trade: the aliases
        # (which include the full name) name it.
        match_name=False,
    ),
}

LEAD_IN_CHOICES = ('up', 'down')
MONTH_NAMES = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
               'September', 'October', 'November', 'December')


def get_period(period_id):
    return PERIODS.get(str(period_id or '').strip().lower())


def find_period_by_alias(text):
    """Period whose id, name or alias equals `text` (case-insensitive), else None."""
    key = ' '.join(str(text or '').lower().replace('_', ' ').split())
    for spec in PERIODS.values():
        names = {spec['id'].replace('_', ' '), spec['name'].lower(), *spec['aliases']}
        if key in names:
            return spec
    return None


# --------------------------------------------------------------------------------------
# Projected US exchange calendar
# --------------------------------------------------------------------------------------
def _as_date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    return datetime.date.fromisoformat(str(value)[:10])


def _nth_weekday(year, month, weekday, n):
    first = datetime.date(year, month, 1)
    shift = (weekday - first.weekday()) % 7
    day = first + datetime.timedelta(days=shift + 7 * (n - 1))
    return day if day.month == month else None


def _last_weekday(year, month, weekday):
    last = datetime.date(year, month, _calendar.monthrange(year, month)[1])
    return last - datetime.timedelta(days=(last.weekday() - weekday) % 7)


def easter_sunday(year):
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return datetime.date(year, month, day + 1)


def _observed(day):
    """NYSE observance: Saturday -> Friday before, Sunday -> Monday after."""
    if day.weekday() == 5:
        return day - ONE_DAY
    if day.weekday() == 6:
        return day + ONE_DAY
    return day


def thanksgiving(year):
    return _nth_weekday(year, 11, 3, 4)


def nyse_holidays(year):
    """Standard full-day NYSE holidays of one calendar year (projection rules, not history:
    one-off closures such as national days of mourning are not predictable)."""
    days = set()
    new_year = datetime.date(year, 1, 1)
    # A Saturday Jan 1 is NOT observed on Friday Dec 31 (NYSE rule 7.2); Sunday -> Monday.
    if new_year.weekday() == 6:
        days.add(new_year + ONE_DAY)
    elif new_year.weekday() < 5:
        days.add(new_year)
    if year >= 1998:
        days.add(_nth_weekday(year, 1, 0, 3))      # Martin Luther King Jr. Day
    days.add(_nth_weekday(year, 2, 0, 3))          # Washington's Birthday
    days.add(easter_sunday(year) - 2 * ONE_DAY)    # Good Friday
    days.add(_last_weekday(year, 5, 0))            # Memorial Day
    if year >= 2022:
        days.add(_observed(datetime.date(year, 6, 19)))  # Juneteenth
    days.add(_observed(datetime.date(year, 7, 4)))       # Independence Day
    days.add(_nth_weekday(year, 9, 0, 1))          # Labor Day
    days.add(thanksgiving(year))                   # Thanksgiving
    days.add(_observed(datetime.date(year, 12, 25)))     # Christmas
    return {d for d in days if d.year == year and d.weekday() < 5}


def projected_trading_days(start, end):
    """Projected US exchange trading days from start to end inclusive, as 'YYYY-MM-DD'."""
    start, end = _as_date(start), _as_date(end)
    holidays = {}
    out = []
    day = start
    while day <= end:
        if day.weekday() < 5:
            if day.year not in holidays:
                holidays[day.year] = nyse_holidays(day.year)
            if day not in holidays[day.year]:
                out.append(day.isoformat())
        day += ONE_DAY
    return out


def extend_calendar(history_dates, through):
    """History dates (sorted 'YYYY-MM-DD', the symbol's CSV) followed by projected trading
    days after the last history date through `through`."""
    history = [str(d)[:10] for d in history_dates]
    if not history:
        return []
    last = _as_date(history[-1])
    through = _as_date(through)
    if through <= last:
        return history
    return history + projected_trading_days(last + ONE_DAY, through)


# --------------------------------------------------------------------------------------
# Window resolution
# --------------------------------------------------------------------------------------
def _month_covered(cal, year, month, side):
    """True when `cal` has every trading day of the month on `side` ('start' or 'end').
    A calendar that begins after the 1st still covers the start when no projected trading
    day falls between (e.g. SPX history begins Tue 1928-01-03, after the Jan 2 holiday)."""
    first = datetime.date(year, month, 1)
    last = datetime.date(year, month, _calendar.monthrange(year, month)[1])
    if side == 'start':
        begin = _as_date(cal[0])
        return begin <= first or (
            begin <= last and not projected_trading_days(first, begin - ONE_DAY))
    end = _as_date(cal[-1])
    return end >= last or (end >= first and not projected_trading_days(end + ONE_DAY, last))


def _anchor_index(spec, base_year, cal):
    """Index in `cal` of the anchor's trading day for a period entered in `base_year`."""
    year = base_year + (1 if spec.get('year', 'same') == 'next' else 0)
    kind = spec['type']
    month = spec.get('month')
    if kind in ('nth_trading_day', 'last_trading_day'):
        prefix = f'{year:04d}-{month:02d}-'
        lo = bisect.bisect_left(cal, prefix + '01')
        hi = bisect.bisect_left(cal, prefix + '99')
        if kind == 'nth_trading_day':
            if not _month_covered(cal, year, month, 'start'):
                return None
            index = lo + spec['n'] - 1
            if index >= hi:
                return None
        else:
            if not _month_covered(cal, year, month, 'end') or hi == lo:
                return None
            index = hi - 1
    else:
        if kind == 'fixed':
            day = min(spec['day'], _calendar.monthrange(year, month)[1])
            point = datetime.date(year, month, day)
        elif kind == 'nth_weekday':
            point = _nth_weekday(year, month, WEEKDAYS[spec['weekday']], spec['n'])
            if point is None:
                return None
        elif kind == 'last_weekday':
            point = _last_weekday(year, month, WEEKDAYS[spec['weekday']])
        else:  # holiday
            point = thanksgiving(year)
        text = point.isoformat()
        if text < cal[0] or text > cal[-1]:
            return None
        index = bisect.bisect_left(cal, text)
        offset = int(spec.get('offset') or 0)
        if cal[index] != text:
            # A closed calendar point. With an offset, count trading days from the point
            # itself (-1 = the last session before it, +1 = the first session after it:
            # Thanksgiving -1/+1 = Wednesday/Friday). Without one, `if_closed` picks the side.
            if offset > 0:
                index -= 1
            elif offset == 0 and spec.get('if_closed', 'next') == 'prev':
                index -= 1
            if index < 0 and offset == 0:
                return None
        index += offset
        if index < 0 or index >= len(cal):
            return None
        return index
    index += int(spec.get('offset') or 0)
    if index < 0 or index >= len(cal):
        return None
    return index


def resolve_window(period_spec, entry_year, calendar):
    """(entry_date, exit_date) 'YYYY-MM-DD' of the period entered in `entry_year`, or None
    when `calendar` (sorted trading-day strings) does not cover it."""
    cal = calendar
    if not cal:
        return None
    start = _anchor_index(period_spec['start'], int(entry_year), cal)
    end = _anchor_index(period_spec['end'], int(entry_year), cal)
    if start is None or end is None or end < start:
        return None
    return cal[start], cal[end]


def occurrence_status(period_spec, today, calendar):
    """Current-or-next occurrence of the period relative to `today`.

    The occurrence is the earliest one whose exit is on or after today: before its entry it
    is 'upcoming', from entry through exit it is 'active'. 'completed' is reserved for a
    calendar with no later occurrence (never the case with a projected calendar).
    `next_start` is the following occurrence's entry while active, else this entry.
    `last_completed` is the most recent occurrence whose exit is before today."""
    today_text = _as_date(today).isoformat()
    year = _as_date(today).year
    windows = []
    for entry_year in range(year - 2, year + 3):
        window = resolve_window(period_spec, entry_year, calendar)
        if window is not None:
            windows.append((entry_year, window[0], window[1]))
    windows.sort(key=lambda item: item[1])
    past = [w for w in windows if w[2] < today_text]
    last_completed = None
    if past:
        last_completed = {'year': past[-1][0], 'entry': past[-1][1], 'exit': past[-1][2]}
    upcoming = [w for w in windows if w[2] >= today_text]
    if not upcoming:
        if not past:
            return None
        entry_year, entry, exit_ = past[-1]
        return {'today': today_text, 'year': entry_year, 'entry': entry, 'exit': exit_,
                'status': 'completed', 'next_start': None, 'last_completed': last_completed}
    entry_year, entry, exit_ = upcoming[0]
    status = 'upcoming' if today_text < entry else 'active'
    next_start = entry
    if status == 'active':
        next_start = upcoming[1][1] if len(upcoming) > 1 else None
    return {'today': today_text, 'year': entry_year, 'entry': entry, 'exit': exit_,
            'status': status, 'next_start': next_start, 'last_completed': last_completed}


# --------------------------------------------------------------------------------------
# Per-year math (ChartData4's per-year block) and statistics (ChartData4's detailDict)
# --------------------------------------------------------------------------------------
def _is_number(value):
    return value is not None and not (isinstance(value, float) and math.isnan(value))


def window_metrics(dates, closes, highs, lows, i0, i1):
    """One year's ChartData4 values for a base row i0 and exit row i1 (positional).

    c0/c1 = base/exit close; high/low = the base close against the max high / min low of
    the rows after the base through exit (pandas max/min skip NaN, so this does too); the
    displayed MFE/MAE are rounded to 2, the statistics values keep full precision. Dates of
    the extremes: first occurrence, the base day when no later row exceeds the base close.

    The base row is the entry row for entry_price 'entry_close' (ChartData4), and the row
    before the entry for 'prior_close' (Hirsch), so the entry day's own range then counts.
    """
    c0 = closes[i0]
    c1 = closes[i1]
    high = low = c0
    high_date = low_date = dates[i0]
    if i1 > i0:
        slice_highs = [(h, k) for k, h in enumerate(highs[i0 + 1:i1 + 1], i0 + 1) if _is_number(h)]
        slice_lows = [(v, k) for k, v in enumerate(lows[i0 + 1:i1 + 1], i0 + 1) if _is_number(v)]
        if slice_highs:
            top = max(h for h, _ in slice_highs)
            top_k = next(k for h, k in slice_highs if h == top)
            high = max(c0, top)
            if high > c0:
                high_date = dates[top_k]
        if slice_lows:
            bottom = min(v for v, _ in slice_lows)
            bottom_k = next(k for v, k in slice_lows if v == bottom)
            low = min(c0, bottom)
            if low < c0:
                low_date = dates[bottom_k]
    return {
        'c0': c0, 'c1': c1, 'high': high, 'low': low,
        'p': long_return_pct(c0, c1),
        'ph': round(100 * (high - c0) / c0, 2),
        'pl': round(100 * (low - c0) / c0, 2),
        'p_full': 100 * (c1 - c0) / c0,
        'p_high': 100 * (high - c0) / c0,
        'p_low': 100 * (low - c0) / c0,
        'high_date': high_date, 'low_date': low_date,
    }


def period_stats(pctArray, pctArray_low, pctArray_high, risk_free_rate, time_factor,
                 direction_override='', force_long=False):
    """ChartData4's statistics block on completed-year arrays (full precision).

    Returns the ordered stats from 'Trade Dir' through 'Avg Profit2' with ChartData4's exact
    field names, rounding and strings, or None for an empty sample. `time_factor` is the
    Sharpe holding-period factor in years (ChartData4: daysout / 365). `force_long` is
    ChartData4's Buy & Hold rule; `direction_override` its comparison_direction arg."""
    pctArray = list(pctArray)
    pctArray_low = list(pctArray_low)
    pctArray_high = list(pctArray_high)
    if len(pctArray) == 0:
        return None

    pos = sum(x >= 0 for x in pctArray)
    neg = sum(x < 0 for x in pctArray)
    longOrShort = 'long' if pos >= neg else 'short'
    if force_long:
        longOrShort = 'long'
    if direction_override in ('long', 'short'):
        longOrShort = direction_override

    if longOrShort == 'short':
        pctArray_winners = [-1 * x for x in pctArray if x < 0]
        pctArray_losers = [x for x in pctArray if x >= 0]
        pctArray = [-1 * x for x in pctArray]

        avgProfit = statistics.mean(pctArray)
        avgProfitW = 0 if len(pctArray_winners) == 0 else round(statistics.mean(pctArray_winners), 2)
        avgLossL = 0 if len(pctArray_losers) == 0 else -1 * round(statistics.mean(pctArray_losers), 2)

        pctArray_low = [-1 * x for x in pctArray_low]
        avgProfit2 = statistics.mean(pctArray_low)
        profit_stdev2 = statistics.stdev(pctArray_low) if len(pctArray_low) > 1 else 0
    else:
        pctArray_winners = [x for x in pctArray if x >= 0]
        pctArray_losers = [x for x in pctArray if x < 0]

        avgProfit = statistics.mean(pctArray)
        avgProfitW = 0 if len(pctArray_winners) == 0 else statistics.mean(pctArray_winners)
        avgLossL = 0 if len(pctArray_losers) == 0 else statistics.mean(pctArray_losers)

        avgProfit2 = statistics.mean(pctArray_high)
        profit_stdev2 = statistics.stdev(pctArray_high) if len(pctArray_high) > 1 else 0

    pos = len(pctArray_winners)
    neg = len(pctArray_losers)
    tmp = 1
    for i in range(len(pctArray)):
        tmp *= (1 + pctArray[i] / 100)
    cumulativeReturn = (tmp - 1) * 100
    annualizedReturn = round(((tmp ** (1 / len(pctArray))) - 1) * 100, 2) if tmp >= 0 else None

    medianProfit = statistics.median(pctArray)
    profit_stdev = statistics.stdev(pctArray) if len(pctArray) > 1 else 0

    if profit_stdev > 0:
        sharpe_ratio = (avgProfit - risk_free_rate * time_factor) / profit_stdev
    else:
        sharpe_ratio = 0
    if profit_stdev2 > 0:
        sharpe_ratio2 = (avgProfit2 - risk_free_rate * time_factor) / profit_stdev2
    else:
        sharpe_ratio2 = 0

    return {
        'Trade Dir': longOrShort,
        'Num Winners': str(pos),
        'Num Losers': str(neg),
        'Percent Profitable': str(round(100 * pos / len(pctArray), 2)) + '%',
        'Avg Profit - All': str(round(avgProfit, 2)) + '%',
        'Avg Profit': str(round(avgProfitW, 2)) + '%',
        'Avg Loss': str(round(avgLossL, 2)) + '%',
        'Median Profit': str(round(medianProfit, 2)) + '%',
        'Annualized Return': str(annualizedReturn) + '%' if annualizedReturn is not None else None,
        'Cumulative Return': str(round(cumulativeReturn, 2)) + '%',
        'Std Dev': str(round(profit_stdev, 2)) + '%',
        'Sharpe Ratio': str(round(sharpe_ratio, 2)),
        'Sharpe Ratio2': str(round(sharpe_ratio2, 2)),
        'Avg Profit2': str(round(avgProfit2, 2)) + '%',
    }


def mean_calendar_days(windows):
    """Mean calendar length (exit minus entry, in days) of (entry, exit) date pairs."""
    lengths = [(_as_date(b) - _as_date(a)).days for a, b in windows]
    return statistics.mean(lengths) if lengths else 0


# --------------------------------------------------------------------------------------
# Trend paths (years lined up at trading day 1)
# --------------------------------------------------------------------------------------
def trend_paths(closes, i0, i1):
    """Rows i0..i1 (the base close through the exit) on the normal trend chart's scale.

    Owner 2026-12-11: every TradeWave trend chart reads 0..100 and never below 0. Like
    get_consolidated_seasonal_chart2, each season is rescaled against its own low (0) and
    high (100); here the range is the season's own window. A flat window is all 0.0."""
    window = closes[i0:i1 + 1]
    low, high = min(window), max(window)
    if high == low:
        return [0.0 for _ in window]
    return [100 * (close - low) / (high - low) for close in window]


def average_path(paths):
    """Per-day mean of `paths`, up to the shortest path's length. No stretching."""
    paths = [p for p in paths if p]
    if not paths:
        return []
    days = min(len(p) for p in paths)
    return [statistics.mean(p[k] for p in paths) for k in range(days)]


# --------------------------------------------------------------------------------------
# Years selection (ChartData4 `yrs` syntax, applied to the entry year)
# --------------------------------------------------------------------------------------
def parse_years(yrs):
    """('count', N, None) | ('pe', N or None, 'peX'); raises ValueError on bad input."""
    text = str(yrs or '').strip()
    if text.isdigit() and int(text) > 0:
        return 'count', int(text), None
    if '-' in text:
        pe, count = text.split('-', 1)
        if pe in ('pe0', 'pe1', 'pe2', 'pe3') and count.isdigit() and int(count) > 0:
            return 'pe', int(count), pe
        raise ValueError('invalid years')
    if text in ('pe0', 'pe1', 'pe2', 'pe3'):
        return 'pe', None, text
    raise ValueError('invalid years')


# --------------------------------------------------------------------------------------
# Lead-in condition ("if December was down, how did the Santa Claus Rally do?")
# --------------------------------------------------------------------------------------
def lead_in_month(period_spec):
    """Month number (1..12) of the period's lead-in: the calendar month that contains the
    period's base date (the close the period is measured from). Santa Claus Rally: base
    ~Dec 23 -> December; Best Six Months: base = October's last close -> October.

    Read off a projected calendar for a fixed reference season (the base month of these
    rules does not change from year to year)."""
    cal = projected_trading_days('2029-01-01', '2032-12-31')
    window = resolve_window(period_spec, 2030, cal)
    if window is None:
        return None
    index = cal.index(window[0])
    if period_spec.get('entry_price') == 'prior_close':
        index -= 1
    return int(cal[index][5:7])


def lead_in_window(dates, base_index, month=None):
    """(start_index, end_index) of a season's lead-in.

    Default (month None, or the base date's own month): from the last close of the month
    before the base date's month to the base close.

    Another month (owner 2026-12-11: "if November was down, how did the Santa Claus Rally
    do?"): that whole calendar month, the most recent one that ends before the base
    date's month (November before a December base; January before an April base). It
    runs from the last close before the month to the month's last close, the same
    close-to-close math. None when the history does not cover it."""
    base = str(dates[base_index])[:10]
    base_year, base_month = int(base[:4]), int(base[5:7])
    if month is None or int(month) == base_month:
        start = bisect.bisect_left(dates, base[:8] + '01') - 1
        if start < 0:
            return None
        return start, base_index
    month = int(month)
    year = base_year if month < base_month else base_year - 1
    first = '%04d-%02d-01' % (year, month)
    after = '%04d-%02d-01' % (year + (month == 12), 1 if month == 12 else month + 1)
    start = bisect.bisect_left(dates, first) - 1
    end = bisect.bisect_left(dates, after) - 1
    if start < 0 or end <= start or end > base_index:
        return None
    return start, end


def lead_in_matches(lead_in_return, lead_in):
    """'up' = the lead-in rose (> 0), 'down' = it fell (< 0). A flat lead-in (exactly 0) and
    a season without a lead-in match neither."""
    if lead_in_return is None:
        return False
    if lead_in == 'up':
        return lead_in_return > 0
    if lead_in == 'down':
        return lead_in_return < 0
    return False
