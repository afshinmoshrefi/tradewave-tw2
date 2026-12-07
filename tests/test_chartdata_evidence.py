"""Execute the real ChartData4 calculation with synthetic EOD history.

Load only this function to avoid the monolithic server's process-wide service
startup. Authentication, CSV IO and Redis are fakes; the year loop and statistical
calculations under test are the production function, not a copied implementation.
"""
import ast
import sys
import calendar
import datetime
import json
import statistics
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from flask import Flask, jsonify, request

sys.path.insert(0, str(Path(__file__).parents[1] / 'appserver/appserver'))

pytestmark = pytest.mark.unit


@pytest.fixture
def engine():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = 'test-only'
    dates = pd.bdate_range('2020-01-02', '2026-09-04')
    df = pd.DataFrame({'date': dates.strftime('%Y-%m-%d'), 'close': 100.0,
                       'high': 102.0, 'low': 98.0, 'volume': 1000, 'adj_factor': 1.0})
    def inc_day(value, n):
        return (datetime.date.fromisoformat(value) + datetime.timedelta(days=n)).isoformat()
    def inc_year(value, n):
        date = datetime.date.fromisoformat(value)
        year = date.year + n
        return date.replace(year=year, day=min(date.day, calendar.monthrange(year, date.month)[1])).isoformat()
    # The analytics release backing the request (analytics_datasets.py). Its risk-free rate
    # is the one the release's opportunity tables were built with.
    analytics = SimpleNamespace(logic_year=2026, year=2026, release_id='tw2026-live', explicit=True,
                                dataset=SimpleNamespace(risk_free=4, frozen=False))
    namespace = {
        'app': app, 'request': request, 'jsonify': jsonify, 'datetime': datetime,
        'long_return_pct': __import__('holding_returns').long_return_pct,
        'calendar': calendar, 'statistics': statistics, 'json': json,
        'config': SimpleNamespace(exchange_mapping={'2':'test'}, csv_folder='/unused/',
                                  min_required_years=1, free_return=4, chart_data_expire_time=60),
        'jwt': SimpleNamespace(decode=lambda *a, **k: {'is_admin':True}),
        '_market_today': lambda: datetime.date(2026,9,7),
        'is_hundred_year_chart_request': lambda *a, **k: False,
        'get_geo_from_token': lambda *a: (None,)*5,
        'get_remote_address': lambda: '127.0.0.1',
        'update_activity_log': lambda *a: None,
        '_singleflight_cache_values': lambda keys: [None]*len(keys),
        'stockscore_with_availability': lambda *a: (0,0,0,0,False),
        'get_symbol_csv': lambda *a: df.copy(),
        '_load_dataset_prices': lambda *a: df.copy(),
        '_analytics': lambda: analytics,
        '_analytics_dataset': lambda: analytics.dataset,
        '_analytics_key': lambda key: key,
        '_analytics_registry': lambda: SimpleNamespace(get=lambda year: None),
        '_analytics_lock_today': lambda: datetime.date(2026,9,7),
        # Frozen-release entry-date limit: the live release in this harness has none.
        '_analytics_date_past_limit': lambda *a, **k: False,
        '_date_not_available_response': lambda *a, **k: pytest.fail('no limit in the live release'),
        'num_years_in_df': lambda data: data.date.str[:4].nunique(),
        'inc_date_day': inc_day, 'inc_date_year': inc_year,
        'custom_year_filter': lambda year, pe, *args: year % 4 == int(pe[-1]),
        'get_earnings_dates': lambda *a: None,
        'redis_client': SimpleNamespace(set=lambda *a: None, expire=lambda *a: None),
    }
    path = Path(__file__).parents[1] / 'appserver/appserver/appserver.py'
    tree = ast.parse(path.read_text())
    fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'getChartData4')
    fn.decorator_list = []
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), 'exec'), namespace)
    def run(date='2026-09-01', days=30, years='10', direction='long', extra=''):
        with app.test_request_context('/?token=fake&exact_window=1&comparison_direction=' + direction + extra):
            response = namespace['getChartData4']('2', date, 'TEST', str(days-1), years)
            if isinstance(response, tuple):
                return {**response[0].get_json(), '_status': response[1]}
            return response.get_json()
    run.config = namespace['config']
    run.analytics = analytics
    return df, run


@pytest.mark.parametrize('direction, winners, losers', [('long', '6', '0'), ('short', '0', '6')])
def test_flat_completed_years_follow_direction_and_partial_is_excluded(engine, direction, winners, losers):
    _, run = engine
    data = run(direction=direction)
    complete = [row for row in data['ChartData4'] if row['completed']]
    assert [row['year'] for row in complete] == list(range(2020,2026))
    assert data['ChartData4'][-1]['completed'] is False
    assert data['stats']['Num Winners'] == winners
    assert data['stats']['Num Losers'] == losers
    assert data['stats']['Percent Profitable'] == ('100.0%' if direction == 'long' else '0.0%')
    assert data['stats']['Avg Profit - All'] == '0.0%'


@pytest.mark.parametrize('direction, winners, losers', [('long', '5', '1'), ('short', '1', '5')])
def test_positive_negative_and_flat_years_keep_the_same_sample(engine, direction, winners, losers):
    df, run = engine
    df.loc[df.date == '2023-10-02', ['close', 'low']] = [90, 88]
    df.loc[df.date == '2024-09-30', ['close', 'high']] = [110, 112]
    data = run(direction=direction)
    complete = [row for row in data['ChartData4'] if row['completed']]
    assert len(complete) == 6
    assert next(row for row in complete if row['year'] == 2023)['pct'].split(',')[0] == '-10.0'
    assert next(row for row in complete if row['year'] == 2024)['pct'].split(',')[0] == '10.0'
    assert data['stats']['Num Winners'] == winners
    assert data['stats']['Num Losers'] == losers
    assert int(winners) + int(losers) == len(complete)


def test_future_placeholder_is_not_a_completed_long_tie(engine):
    _, run = engine
    data = run(date='2026-10-11', days=20)
    assert data['ChartData4'][-1] == {'year': 2026, 'pct': '0,0,0', 'price': '0,0', 'completed': False}
    assert data['stats']['Num Winners'] == '6'
    assert data['stats']['Num Losers'] == '0'


def test_lookback_beyond_listing_does_not_fabricate_prior_years(engine):
    _, run = engine
    data = run(years='99')
    assert data['ChartData4'][0]['year'] == 2020
    assert len(data['ChartData4']) == 7


def test_exact_january_window_is_not_silently_shifted(engine):
    _, run = engine
    data = run(date='2026-01-01', days=31)
    assert data['request']['entry_date'] == '2026-01-01'
    assert data['request']['days_out'] == 31


def test_single_interval_excursions_include_the_actual_move_and_entry_zero(engine):
    df, run = engine
    df.loc[df.date == '2025-09-02', ['close','high','low']] = [105,106,101]
    data = run(date='2026-09-01', days=2)
    row = next(row for row in data['ChartData4'] if row['year'] == 2025)
    assert row['pct'] == '5.0,6.0,0.0'


def test_average_and_cumulative_keep_fractional_percentage_points(engine):
    df, run = engine
    df.loc[df.date == '2025-09-30', ['close','high']] = [101.23,103]
    data = run()
    # 1.23 / 6 = 0.205 at full precision (1.2300000000000013 from the float prices),
    # which now rounds to 0.21 instead of the old per-year-rounded 0.2.
    assert data['stats']['Avg Profit - All'] == '0.21%'
    assert data['stats']['Cumulative Return'] == '1.23%'


def test_entry_years_keeps_only_listed_completed_years_for_statistics(engine):
    df, run = engine
    df.loc[df.date == '2023-10-02', ['close', 'low']] = [90, 88]
    df.loc[df.date == '2024-09-30', ['close', 'high']] = [110, 112]
    data = run(extra='&entry_years=2023,2024,2026')
    assert [row['year'] for row in data['ChartData4']] == [2023, 2024]
    assert all(row['completed'] for row in data['ChartData4'])
    assert data['stats']['Num Winners'] == '1'
    assert data['stats']['Num Losers'] == '1'
    assert data['stats']['Avg Profit - All'] == '0.0%'
    assert data['request']['entry_years'] == [2023, 2024, 2026]


def test_entry_years_rejects_malformed_values(engine):
    _, run = engine
    data = run(extra='&entry_years=2023,abc')
    assert data['_status'] == 400
    assert data['error'] == 'invalid entry_years'


def test_entry_years_with_no_completed_match_returns_empty_statistics(engine):
    _, run = engine
    data = run(extra='&entry_years=1999')
    assert data['ChartData4'] == []
    assert data['stats'] == {}


def test_first_year_snaps_over_a_holiday_gap_before_the_first_quote(engine):
    # Data begins Thu 2020-01-02; a Jan 1 window must keep 2020 (like SPX 1928-01-03).
    _, run = engine
    data = run(date='2026-01-01', days=365, years='99')
    years = [row['year'] for row in data['ChartData4'] if row['completed']]
    assert years[0] == 2020 and years == sorted(set(years))
    assert len(years) == 6


def test_start_far_before_the_first_quote_is_still_skipped(engine):
    _, run = engine
    data = run(date='2026-12-20', days=10, years='99')
    assert data['ChartData4'][0]['year'] == 2020   # 2019-12-20 is 13 days early: skipped


# KO long, 2027-07-15, 22-day hold, five consecutive years: annual returns from the
# frozen prices. Rounding each year to 0.01 before the statistics moved the chart's
# Sharpe from 0.7949 (table: 0.79) to 0.80.
KO_RETURNS = [5.336518288957426, 0.2162590189159097, 7.317596167970408,
              0.6250488319399894, 0.7520344078502772]
KO_YEARS = [2021, 2022, 2023, 2024, 2025]


def _expected_sharpe(values, rate, daysout):
    return (statistics.mean(values) - rate * daysout / 365) / statistics.stdev(values)


def _set_ko_path(df, column_returns):
    """Hold entry at 100 on Jul 15; every later session in the window carries each column's return."""
    for year, returns in zip(KO_YEARS, column_returns):
        entry = df.date[df.date >= f'{year}-07-15'].iloc[0]  # weekend starts snap forward
        window = (df.date > entry) & (df.date <= f'{year}-08-31')
        for column, value in returns.items():
            df.loc[window, column] = 100 * (1 + value / 100)


def test_sharpe_uses_full_precision_close_returns_ko_case(engine):
    df, run = engine
    run.analytics.dataset.risk_free = 4.32  # the 2027-style release rate
    _set_ko_path(df, [{'close': r, 'high': r, 'low': r} for r in KO_RETURNS])
    data = run(date='2026-07-15', days=23, years='5', extra='&entry_years=' + ','.join(map(str, KO_YEARS)))
    full = _expected_sharpe(KO_RETURNS, 4.32, 22)
    rounded = _expected_sharpe([round(r, 2) for r in KO_RETURNS], 4.32, 22)
    assert full == pytest.approx(0.7949508941, abs=1e-9)
    assert round(rounded, 2) == 0.80  # the old per-year rounding bug
    assert data['stats']['Sharpe Ratio'] == '0.79'
    # Displayed per-year returns keep two decimals.
    assert [row['pct'].split(',')[0] for row in data['ChartData4']] == \
        [str(round(r, 2)) for r in KO_RETURNS]


def test_sharpe2_uses_full_precision_high_returns(engine):
    df, run = engine
    run.analytics.dataset.risk_free = 4.32  # the 2027-style release rate
    # Closes stay flat; the excursion highs carry the KO returns.
    _set_ko_path(df, [{'high': r} for r in KO_RETURNS])
    data = run(date='2026-07-15', days=23, years='5', extra='&entry_years=' + ','.join(map(str, KO_YEARS)))
    assert data['stats']['Trade Dir'] == 'long'
    assert data['stats']['Sharpe Ratio2'] == '0.79'
    assert [row['pct'].split(',')[1] for row in data['ChartData4']] == \
        [str(round(r, 2)) for r in KO_RETURNS]


def test_sharpe2_uses_full_precision_low_returns_on_short(engine):
    df, run = engine
    run.analytics.dataset.risk_free = 4.32  # the 2027-style release rate
    # Short side: Sharpe2 reads the negated lows. Lows fall by the KO returns.
    _set_ko_path(df, [{'low': -r} for r in KO_RETURNS])
    data = run(date='2026-07-15', days=23, years='5', direction='short',
               extra='&entry_years=' + ','.join(map(str, KO_YEARS)))
    assert data['stats']['Trade Dir'] == 'short'
    assert data['stats']['Sharpe Ratio2'] == '0.79'
    assert [row['pct'].split(',')[2] for row in data['ChartData4']] == \
        [str(round(-r, 2)) for r in KO_RETURNS]


def test_risk_free_rate_follows_the_analytics_release(engine):
    df, run = engine
    _set_ko_path(df, [{'close': r, 'high': r, 'low': r} for r in KO_RETURNS])
    query = dict(date='2026-07-15', days=23, years='5', extra='&entry_years=' + ','.join(map(str, KO_YEARS)))
    data = run(**query)  # the live release rate (config.free_return)
    assert data['stats']['Risk Free Rate'] == 4
    assert data['stats']['Sharpe Ratio'] == str(round(_expected_sharpe(KO_RETURNS, 4, 22), 2))
    run.analytics.dataset.risk_free = 4.32  # a release built with 4.32 (2027: manifest free_rate)
    data = run(**query)
    assert data['stats']['Risk Free Rate'] == 4.32
    assert data['stats']['Sharpe Ratio'] == '0.79'
