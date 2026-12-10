"""Named periods (TW-TASK-0043): rule resolution, projected NYSE calendar, ChartData4 math
parity, and the /NamedPeriod route gates."""
import datetime
import random
import statistics
from pathlib import Path

import pandas as pd
import pytest

import named_periods as np_
from tests.test_analytics_year import FakeRedis, _get, _token  # noqa: F401
from tests.test_chartdata_evidence import engine  # noqa: F401  (fixture: the real getChartData4)

SANTA = np_.PERIODS['santa_claus_rally']
OWNER_RULE = np_.period(
    'owner_june_july', 'Owner June-July example', aliases=[], source='test', definition='test',
    start=np_.anchor('nth_weekday', 6, n=2, weekday='mon', if_closed='next'),
    end=np_.anchor('nth_weekday', 7, n=3, weekday='fri', if_closed='prev'),
)
PROJECTED = np_.projected_trading_days('2010-01-01', '2029-12-31')
SPX_CSV = Path('/home/flask/data/csv/INDX/SPX.csv')


# --------------------------------------------------------------------------------------------
# rule resolution
# --------------------------------------------------------------------------------------------
@pytest.mark.unit
@pytest.mark.parametrize('year, expected', [
    (2023, ('2023-12-22', '2024-01-03')),
    (2024, ('2024-12-24', '2025-01-03')),
    (2025, ('2025-12-24', '2026-01-05')),
    (2026, ('2026-12-24', '2027-01-05')),
])
def test_santa_windows_on_the_us_calendar(year, expected):
    assert np_.resolve_window(SANTA, year, PROJECTED) == expected
    entry, exit_ = expected
    assert len([d for d in PROJECTED if entry <= d <= exit_]) == 7


# Read off the real SPX CSV on this box (2026-12-10): every window is 7 trading days.
SPX_SANTA = {
    2014: ('2014-12-24', '2015-01-05'), 2015: ('2015-12-24', '2016-01-05'),
    2016: ('2016-12-23', '2017-01-04'), 2017: ('2017-12-22', '2018-01-03'),
    2018: ('2018-12-24', '2019-01-03'), 2019: ('2019-12-24', '2020-01-03'),
    2020: ('2020-12-24', '2021-01-05'), 2021: ('2021-12-27', '2022-01-04'),
    2022: ('2022-12-23', '2023-01-04'), 2023: ('2023-12-22', '2024-01-03'),
    2024: ('2024-12-24', '2025-01-03'), 2025: ('2025-12-24', '2026-01-05'),
}


@pytest.mark.unit
@pytest.mark.skipif(not SPX_CSV.exists(), reason='SPX price CSV not on this box')
def test_santa_windows_match_the_spx_csv_history():
    dates = list(pd.read_csv(SPX_CSV, index_col=0)['date'].astype(str))
    calendar = np_.extend_calendar(dates, '2028-12-31')
    for year, expected in SPX_SANTA.items():
        window = np_.resolve_window(SANTA, year, calendar)
        assert window == expected, year
        assert len([d for d in dates if window[0] <= d <= window[1]]) == 7
        # The CSV and the projected calendar agree on these seasons.
        assert np_.resolve_window(SANTA, year, PROJECTED) == expected
    assert np_.resolve_window(SANTA, 2026, calendar) == ('2026-12-24', '2027-01-05')
    # History before the first quote is not covered.
    assert np_.resolve_window(SANTA, int(dates[0][:4]) - 1, calendar) is None


@pytest.mark.unit
def test_owner_example_rule():
    assert np_.resolve_window(OWNER_RULE, 2026, PROJECTED) == ('2026-06-08', '2026-07-17')
    assert np_.resolve_window(OWNER_RULE, 2027, PROJECTED) == ('2027-06-14', '2027-07-16')


@pytest.mark.unit
def test_if_closed_and_offset_rules():
    # Jul 4 2026 is a Saturday (observed Fri Jul 3): next -> Mon Jul 6, prev -> Thu Jul 2.
    nxt = np_.anchor('fixed', 7, day=4)
    prv = np_.anchor('fixed', 7, day=4, if_closed='prev')
    rule = np_.period('t', 't', aliases=[], source='', definition='', start=prv, end=nxt)
    assert np_.resolve_window(rule, 2026, PROJECTED) == ('2026-07-02', '2026-07-06')
    thanks = np_.period('tg', 'tg', aliases=[], source='', definition='',
                        start=np_.anchor('holiday', 11, name='thanksgiving', offset=-1),
                        end=np_.anchor('holiday', 11, name='thanksgiving', offset=1))
    # Thanksgiving 2026 = Thu Nov 26 (closed): the day before and the Friday after.
    assert np_.resolve_window(thanks, 2026, PROJECTED) == ('2026-11-25', '2026-11-27')
    last_fri = np_.period('lf', 'lf', aliases=[], source='', definition='',
                          start=np_.anchor('last_weekday', 12, weekday='fri', if_closed='prev'),
                          end=np_.anchor('last_trading_day', 12))
    # Last Friday of Dec 2027 = Dec 31 (open: the Saturday Jan 1 2028 is not observed).
    assert np_.resolve_window(last_fri, 2027, PROJECTED) == ('2027-12-31', '2027-12-31')
    with pytest.raises(ValueError):
        np_.anchor('nth_weekday', 6, n=2, weekday='monday')


@pytest.mark.unit
def test_calendar_that_does_not_cover_the_window_returns_none():
    short = np_.projected_trading_days('2025-12-29', '2026-01-02')
    assert np_.resolve_window(SANTA, 2025, short) is None          # start month not covered
    assert np_.resolve_window(SANTA, 2025, PROJECTED[:10]) is None
    assert np_.resolve_window(SANTA, 2025, []) is None


@pytest.mark.unit
def test_alias_lookup():
    for text in ('Santa Claus Rally', 'santa rally', 'SANTA CLAUS', 'santa_claus_rally'):
        assert np_.find_period_by_alias(text) is SANTA
    assert np_.find_period_by_alias('january effect') is None
    assert np_.get_period('SANTA_CLAUS_RALLY') is SANTA


# --------------------------------------------------------------------------------------------
# projected NYSE calendar
# --------------------------------------------------------------------------------------------
@pytest.mark.unit
def test_projected_nyse_holidays():
    cal = set(np_.projected_trading_days('2020-01-01', '2028-12-31'))
    assert '2027-03-26' not in cal and '2027-03-25' in cal and '2027-03-29' in cal  # Good Friday
    assert '2022-06-20' not in cal         # Juneteenth 2022 (Sun) observed Monday
    assert '2027-06-18' not in cal         # Juneteenth 2027 (Sat) observed Friday
    assert '2021-06-18' in cal             # not a holiday before 2022
    assert '2021-12-31' in cal             # Sat Jan 1 2022 is not observed on Fri Dec 31
    assert '2022-01-03' in cal
    assert '2023-01-02' not in cal         # Sun Jan 1 2023 observed Monday
    assert '2026-07-03' not in cal         # Jul 4 2026 (Sat) observed Friday
    assert '2027-12-24' not in cal         # Christmas 2027 (Sat) observed Friday
    assert '2026-01-19' not in cal and '2026-02-16' not in cal  # MLK, Presidents Day
    assert '2026-05-25' not in cal and '2026-09-07' not in cal  # Memorial, Labor Day
    assert '2026-11-26' not in cal and '2026-12-25' not in cal  # Thanksgiving, Christmas
    assert not any(datetime.date.fromisoformat(d).weekday() >= 5 for d in cal)


@pytest.mark.unit
@pytest.mark.skipif(not SPX_CSV.exists(), reason='SPX price CSV not on this box')
def test_projection_matches_spx_history_except_one_off_closures():
    dates = set(pd.read_csv(SPX_CSV, index_col=0)['date'].astype(str))
    projected = set(np_.projected_trading_days('2015-01-01', '2026-12-04'))
    history = {d for d in dates if '2015-01-01' <= d <= '2026-12-04'}
    # National days of mourning are not projectable: Bush (2018-12-05), Carter (2025-01-09).
    assert projected - history == {'2018-12-05', '2025-01-09'}
    assert history - projected == set()


# --------------------------------------------------------------------------------------------
# occurrence status
# --------------------------------------------------------------------------------------------
@pytest.mark.unit
def test_occurrence_status_upcoming_active_and_rollover():
    upcoming = np_.occurrence_status(SANTA, datetime.date(2026, 12, 10), PROJECTED)
    assert upcoming['status'] == 'upcoming'
    assert (upcoming['entry'], upcoming['exit'], upcoming['next_start']) == \
        ('2026-12-24', '2027-01-05', '2026-12-24')
    assert upcoming['last_completed'] == {'year': 2025, 'entry': '2025-12-24', 'exit': '2026-01-05'}
    active = np_.occurrence_status(SANTA, '2027-01-05', PROJECTED)
    assert active['status'] == 'active' and active['entry'] == '2026-12-24'
    assert active['next_start'] == '2027-12-27'
    after = np_.occurrence_status(SANTA, '2027-01-06', PROJECTED)
    assert after['status'] == 'upcoming' and after['entry'] == '2027-12-27'
    assert after['last_completed']['exit'] == '2027-01-05'


# --------------------------------------------------------------------------------------------
# trend paths
# --------------------------------------------------------------------------------------------
@pytest.mark.unit
def test_average_path_stops_at_the_shortest_year():
    lengths = {}
    for year in range(2020, 2027):
        entry, exit_ = np_.resolve_window(OWNER_RULE, year, PROJECTED)
        lengths[year] = len([d for d in PROJECTED if entry <= d <= exit_])
    assert len(set(lengths.values())) > 1           # the rule really has unequal years
    paths = [[float(k) * (i + 1) for k in range(n)] for i, n in enumerate(lengths.values())]
    average = np_.average_path(paths)
    assert len(average) == min(lengths.values())
    assert average[1] == pytest.approx(statistics.mean(p[1] for p in paths))
    assert np_.trend_paths([100.0, 101.0, 99.0, 103.0], 1, 3) == \
        pytest.approx([0.0, 100 * (99 - 101) / 101, 100 * (103 - 101) / 101])


# --------------------------------------------------------------------------------------------
# ChartData4 parity: per-year values and the stats block
# --------------------------------------------------------------------------------------------
def _randomize(df, seed=7):
    rng = random.Random(seed)
    price = 100.0
    closes, highs, lows = [], [], []
    for _ in range(len(df)):
        price *= 1 + rng.uniform(-0.03, 0.031)
        closes.append(round(price, 2))
        highs.append(round(price * (1 + rng.uniform(0, 0.02)), 2))
        lows.append(round(price * (1 - rng.uniform(0, 0.02)), 2))
    df['close'], df['high'], df['low'] = closes, highs, lows


@pytest.mark.unit
@pytest.mark.parametrize('direction', ['', 'long', 'short'])
@pytest.mark.parametrize('date, days', [('2026-03-10', 23), ('2026-07-15', 60), ('2026-01-02', 7)])
def test_helpers_reproduce_chartdata4_rows_and_stats(engine, direction, date, days):
    df, run = engine
    _randomize(df)
    data = run(date=date, days=days, years='6', direction=direction, extra='&excursion_dates=1')
    dates = list(df['date'])
    closes, highs, lows = df['close'].tolist(), df['high'].tolist(), df['low'].tolist()
    completed = [row for row in data['ChartData4'] if row['completed']]
    assert len(completed) >= 5
    p_full, p_low, p_high = [], [], []
    for row in completed:
        i0, i1 = dates.index(row['entry_trade_date']), dates.index(row['exit_trade_date'])
        m = np_.window_metrics(dates, closes, highs, lows, i0, i1)
        assert str(m['p']) + ',' + str(m['ph']) + ',' + str(m['pl']) == row['pct']
        assert str(m['c0']) + ',' + str(m['c1']) == row['price']
        assert (m['high_date'], m['low_date']) == (row['high_date'], row['low_date'])
        p_full.append(m['p_full'])
        p_low.append(m['p_low'])
        p_high.append(m['p_high'])
    daysout = days - 1
    stats = np_.period_stats(p_full, p_low, p_high, run.analytics.dataset.risk_free, daysout / 365,
                             direction_override=direction)
    for key, value in stats.items():
        assert data['stats'][key] == value, key


@pytest.mark.unit
def test_stats_helper_buy_and_hold_and_empty_cases():
    assert np_.period_stats([], [], [], 4, 0.1) is None
    losing = [-1.0, -2.0, 3.0]
    assert np_.period_stats(losing, losing, losing, 4, 0.1)['Trade Dir'] == 'short'
    assert np_.period_stats(losing, losing, losing, 4, 0.1, force_long=True)['Trade Dir'] == 'long'
    single = np_.period_stats([2.0], [1.0], [3.0], 4, 0.1)
    assert single['Sharpe Ratio'] == '0' and single['Std Dev'] == '0%'


# --------------------------------------------------------------------------------------------
# /NamedPeriod route (real Flask app, fake redis, synthetic price CSVs)
# --------------------------------------------------------------------------------------------
@pytest.fixture(scope='module')
def api():
    import appserver
    return appserver


@pytest.fixture
def clock():
    return {'today': datetime.date(2026, 12, 7)}


@pytest.fixture
def route(api, monkeypatch, clock, tmp_path):
    import analytics_datasets as ads
    fake = FakeRedis()
    monkeypatch.setattr(api, 'redis_client', fake)
    monkeypatch.setattr(api, '_singleflight_cache_values',
                        lambda keys, wait_seconds=10: [fake.get(k) for k in keys])
    monkeypatch.setattr(api, 'update_activity_log', lambda *a, **k: None)
    monkeypatch.setattr(api, 'get_geo_from_token', lambda token: (0, '0', '0', 'US', '0'))
    monkeypatch.setattr(api, 'stockscore_with_availability', lambda *a: (0, 0, 0, 0, False))
    monkeypatch.setattr(api, 'get_earnings_dates', lambda *a: None)
    monkeypatch.setattr(api, '_market_today', lambda: clock['today'])
    monkeypatch.setattr(api.limiter, 'enabled', False)
    dates = np_.projected_trading_days('2005-01-03', '2026-12-04')
    rng = random.Random(3)
    price, closes = 1000.0, []
    for _ in dates:
        price *= 1 + rng.uniform(-0.02, 0.021)
        closes.append(round(price, 2))
    frame = pd.DataFrame({'date': dates, 'open': closes, 'high': [c * 1.01 for c in closes],
                          'low': [c * 0.99 for c in closes], 'close': closes,
                          'volume': 1000, 'adj_factor': 1.0})
    live = tmp_path / 'data'
    (live / 'csv').mkdir(parents=True)
    ads.set_registry(ads.AnalyticsRegistry({
        2026: {'release_id': 'tw2026-live', 'data_root': str(live) + '/',
               'csv_folder': str(live / 'csv') + '/', 'price_source': 'live',
               'pe_phase': 2, 'risk_free': 4.0},
    }, 2026))
    loads = []

    def load(symbol, exchange):
        loads.append((symbol, exchange))
        return frame.copy()

    monkeypatch.setattr(api, 'get_symbol_csv', load)
    yield api, frame, loads
    ads.set_registry(None)


SANTA_PATH = '/NamedPeriod/5/santa_claus_rally/SPX/'


@pytest.mark.unit
def test_unknown_period_is_404(route):
    api = route[0]
    response, body = _get(api, '/NamedPeriod/5/january_effect/SPX/10', _token(api))
    assert response.status_code == 404 and body['error'] == 'unknown_period'
    assert body['NamedPeriod'] == [] and body['stats'] == {}


@pytest.mark.unit
def test_missing_token_and_bad_inputs_are_rejected(route):
    api = route[0]
    assert api.app.test_client().get(SANTA_PATH + '10').status_code == 403
    response, body = _get(api, SANTA_PATH + 'ten', _token(api))
    assert response.status_code == 400 and body['error'] == 'invalid years'
    response, body = _get(api, '/NamedPeriod/99/santa_claus_rally/SPX/10', _token(api))
    assert response.status_code == 400 and body['error'] == 'invalid_resource_id'
    response, body = _get(api, '/NamedPeriod/5/santa_claus_rally/S%20PX/10', _token(api))
    assert response.status_code == 400 and body['error'] == 'invalid_symbol'


@pytest.mark.unit
@pytest.mark.parametrize('level', ['1', '2', '4', '5'])
def test_market_scope_is_enforced_like_chartdata4(route, level):
    api, _, loads = route
    response, body = _get(api, SANTA_PATH + '10', _token(api, level=level, admin=False))
    chart, chart_body = _get(api, '/ChartData4/5/2026-12-24/SPX/12/10',
                             _token(api, level=level, admin=False))
    assert response.status_code == chart.status_code == 403
    assert body['error'] == chart_body['error'] == 'market_not_in_plan'
    assert loads == []


@pytest.mark.unit
def test_date_locked_market_cannot_open_a_named_period(route, clock):
    api, _, loads = route
    explorer = _token(api, level='1', admin=False)       # DJ30 is in plan but date-locked
    response, body = _get(api, '/NamedPeriod/0/santa_claus_rally/KO/10', explorer)
    assert response.status_code == 403 and body['error'] == 'date_locked'
    assert loads == []
    clock['today'] = datetime.date(2026, 12, 24)          # the period's own entry day
    response, body = _get(api, '/NamedPeriod/0/santa_claus_rally/KO/25', explorer)
    assert response.status_code == 200
    assert body['request']['years'] == 10                 # Explorer years cap


@pytest.mark.unit
def test_years_cap_applies_like_chartdata4(route):
    api = route[0]
    navigator = _token(api, level='2', admin=False)       # S&P 500 stocks: in plan, not locked
    _, body = _get(api, '/NamedPeriod/2/santa_claus_rally/SPY/25', navigator)
    assert body['request']['years'] == 15
    assert len([row for row in body['NamedPeriod'] if row['completed']]) == 15
    _, body = _get(api, '/NamedPeriod/2/santa_claus_rally/SPY/pe2', navigator)
    assert body['request'] == {**body['request'], 'years': 15, 'pe_cycle': 'pe2'}


@pytest.mark.unit
def test_strategist_gets_rows_stats_trend_and_period(route):
    api, frame, _ = route
    _, body = _get(api, SANTA_PATH + '10', _token(api, level='6', admin=False))
    rows = body['NamedPeriod']
    completed = [row for row in rows if row['completed']]
    assert [row['year'] for row in completed] == list(range(2016, 2026))
    assert completed[-1]['entry_trade_date'] == '2025-12-24'
    assert completed[-1]['exit_trade_date'] == '2026-01-05'
    assert all(row['trading_days'] == 7 for row in completed)
    # The upcoming season is a placeholder, as ChartData4 adds for the current year.
    assert rows[-1]['year'] == 2026 and rows[-1]['completed'] is False
    assert rows[-1]['pct'] == '0,0,0' and rows[-1]['entry_trade_date'] == '2026-12-24'
    # Santa = prior_close (Hirsch): base = the trading day before entry, and the entry day's
    # own range counts toward MFE/MAE. Computed here independently of window_metrics.
    dates = list(frame['date'])
    close, high, low = frame['close'].tolist(), frame['high'].tolist(), frame['low'].tolist()
    p_full, p_high, p_low = [], [], []
    for row in completed:
        i0, i1 = dates.index(row['entry_trade_date']), dates.index(row['exit_trade_date'])
        c0, c1 = close[i0 - 1], close[i1]
        top, bottom = max([c0] + high[i0:i1 + 1]), min([c0] + low[i0:i1 + 1])
        assert row['base_date'] == dates[i0 - 1] and row['base_price'] == c0
        assert row['price'] == f'{c0},{c1}'
        assert row['pct'] == f'{round(100 * (c1 - c0) / c0, 2)},' \
            f'{round(100 * (top - c0) / c0, 2)},{round(100 * (bottom - c0) / c0, 2)}'
        p_full.append(100 * (c1 - c0) / c0)
        p_high.append(100 * (top - c0) / c0)
        p_low.append(100 * (bottom - c0) / c0)
    days = statistics.mean((datetime.date.fromisoformat(r['exit_trade_date'])
                            - datetime.date.fromisoformat(r['base_date'])).days for r in completed)
    expected = np_.period_stats(p_full, p_low, p_high, 4.0, days / 365)
    assert {k: body['stats'][k] for k in expected} == expected
    assert body['stats']['Risk Free Rate'] == 4.0
    # Day 0 (prior close) + 7 window days = 8 points per year.
    assert body['trend']['base'] == 'prior_close'
    assert body['trend']['days'] == 8 and len(body['trend']['average']) == 8
    assert all(len(path) == 8 and path[0] == 0.0 for path in body['trend']['years'].values())
    assert len(body['trend']['years']) == 10
    i0 = dates.index('2025-12-24')
    assert body['trend']['years']['2025'][1] == \
        round(100 * (close[i0] - close[i0 - 1]) / close[i0 - 1], 4)
    assert body['period']['entry_price'] == 'prior_close'
    period = body['period']
    assert (period['id'], period['status'], period['entry'], period['exit']) == \
        ('santa_claus_rally', 'upcoming', '2026-12-24', '2027-01-05')
    assert body['request'] == {'market': '5', 'symbol': 'SPX', 'period_id': 'santa_claus_rally',
                               'years': 10, 'pe_cycle': 'cons', 'entry_price': 'prior_close',
                               'analytics_year': 2026, 'release_id': 'tw2026-live'}


@pytest.mark.unit
def test_season_in_progress_is_shown_but_not_counted(route, clock, monkeypatch):
    api, frame, _ = route
    trimmed = frame[frame['date'] <= '2025-12-30']
    monkeypatch.setattr(api, 'get_symbol_csv', lambda *a: trimmed.copy())
    clock['today'] = datetime.date(2025, 12, 30)
    _, body = _get(api, SANTA_PATH + '5', _token(api))
    last = body['NamedPeriod'][-1]
    assert last['year'] == 2025 and last['completed'] is False
    assert last['exit_trade_date'] == '2025-12-30' and last['period_exit_date'] == '2026-01-05'
    assert body['stats']['Num Winners'] != '' and \
        int(body['stats']['Num Winners']) + int(body['stats']['Num Losers']) == 5
    assert body['period']['status'] == 'active'
    assert len(body['trend']['years']['2025']) == 5      # Dec 23 base, then 24, 26, 29, 30


@pytest.mark.unit
def test_pe_years_filter_the_entry_year(route):
    api = route[0]
    _, body = _get(api, SANTA_PATH + 'pe2-3', _token(api))
    assert [row['year'] for row in body['NamedPeriod'] if row['completed']] == [2014, 2018, 2022]
    assert body['NamedPeriod'][-1]['year'] == 2026          # 2026 is a pe2 year: placeholder
    assert body['request']['pe_cycle'] == 'pe2' and body['request']['years'] == 3


@pytest.mark.unit
def test_unequal_window_lengths_average_to_the_shortest(route, monkeypatch):
    api = route[0]
    monkeypatch.setitem(np_.PERIODS, OWNER_RULE['id'], OWNER_RULE)
    _, body = _get(api, '/NamedPeriod/5/owner_june_july/SPX/8', _token(api))
    completed = [row for row in body['NamedPeriod'] if row['completed']]
    lengths = [row['trading_days'] for row in completed]
    assert len(set(lengths)) > 1
    assert body['trend']['days'] == min(lengths) == len(body['trend']['average'])
    for row in completed:
        assert len(body['trend']['years'][str(row['year'])]) == row['trading_days']
    # entry_close (the default): base = the entry day itself, as ChartData4.
    assert body['trend']['base'] == 'entry_close' and body['request']['entry_price'] == 'entry_close'
    assert all(row['base_date'] == row['entry_trade_date'] for row in completed)


@pytest.mark.unit
def test_prior_close_year_without_a_prior_csv_day_is_skipped(route, monkeypatch):
    api, frame, _ = route
    # History starting on the 2014 season's entry day: no prior close for 2014.
    monkeypatch.setattr(api, 'get_symbol_csv',
                        lambda *a: frame[frame['date'] >= '2014-12-24'].reset_index(drop=True))
    _, body = _get(api, SANTA_PATH + '20', _token(api))
    assert [row['year'] for row in body['NamedPeriod'] if row['completed']] == list(range(2015, 2026))


# Closes copied from /home/flask/data/csv/INDX/SPX.csv (used when that file is absent).
SANTA_2024 = pd.DataFrame({
    'date': ['2024-12-20', '2024-12-23', '2024-12-24', '2024-12-26', '2024-12-27', '2024-12-30',
             '2024-12-31', '2025-01-02', '2025-01-03', '2025-01-06'],
    'close': [5930.8501, 5974.0698, 6040.04, 6037.5898, 5970.8398, 5906.9399, 5881.6299,
              5868.5498, 5942.4702, 5975.3799],
})


@pytest.mark.unit
def test_santa_2024_matches_the_almanac_prior_close_return():
    frame = SANTA_2024
    if SPX_CSV.exists():
        real = pd.read_csv(SPX_CSV, index_col=0)
        frame = real[(real['date'] >= '2024-12-20') & (real['date'] <= '2025-01-06')]
    dates = list(frame['date'].astype(str))
    closes = frame['close'].tolist()
    highs = frame['high'].tolist() if 'high' in frame else closes
    lows = frame['low'].tolist() if 'low' in frame else closes
    calendar = np_.extend_calendar(np_.projected_trading_days('2024-11-01', '2024-12-19') + dates,
                                   '2025-02-28')
    entry, exit_ = np_.resolve_window(SANTA, 2024, calendar)
    assert (entry, exit_) == ('2024-12-24', '2025-01-03')
    i0, i1 = dates.index(entry), dates.index(exit_)
    m = np_.window_metrics(dates, closes, highs, lows, i0 - 1, i1)
    assert dates[i0 - 1] == '2024-12-23'
    assert (m['c0'], m['c1']) == (5974.0698, 5942.4702)
    assert m['p'] == -0.53
    assert len(np_.trend_paths(closes, i0 - 1, i1)) == 8
