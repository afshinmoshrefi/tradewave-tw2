"""Analytics year selector: dataset registry, request contract, per-release data, caches, access.

The route tests run the real appserver Flask app against small tmp release trees that mirror
the production layout (data/<market>/..., data/2027/<market>/...). The last group reads the
real /home/flask/data trees read-only and skips when they are absent (staging/prod/CI).
"""
import datetime
import gzip
import hashlib
import json
import os
import sys
import time
import warnings
from pathlib import Path

import jwt
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'appserver' / 'appserver'))
sys.path.insert(0, str(ROOT))

import analytics_datasets as ads  # noqa: E402
from opportunity_table_target import OpportunityTableTargetError, resolve_opportunity_table_date  # noqa: E402
from shared_pattern_link import shared_chart_request_allowed, sign_shared_pattern  # noqa: E402

pytestmark = pytest.mark.unit
warnings.filterwarnings('ignore', category=Warning, module='jwt')

SECRET = 'test-share-secret'
REAL_DATA = Path('/home/flask/data')
REAL_2027 = REAL_DATA / '2027' / 'manifest.json'


# --------------------------------------------------------------------------------------------
# tmp release trees
# --------------------------------------------------------------------------------------------
def _write_gz_csv(path, frame):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, 'wt') as handle:
        frame.to_csv(handle, index=False)


def _prices(last_day, base):
    dates = pd.bdate_range('2012-01-03', last_day)
    n = len(dates)
    close = [base + (i % 40) * 0.5 for i in range(n)]
    return pd.DataFrame({'date': dates.strftime('%Y-%m-%d'), 'open': close, 'high': [c + 1 for c in close],
                         'low': [c - 1 for c in close], 'close': close, 'volume': 1000, 'adj_factor': 1.0})


def _release(root, year, pe_phase, symbols, sharpe, price_last_day, price_base):
    root.mkdir(parents=True, exist_ok=True)
    for name in ('dj30', 'nasdaq100', 'sp500', 'rus1000', 'wilshire5000'):  # the US exchange union
        pd.DataFrame({'symbols': symbols, 'name': [s + ' Inc' for s in symbols]}).to_csv(
            root / f'{name}_symbols.csv', index=False)
    meta = root / 'dj30' / 'opportunities' / 'meta'
    meta.mkdir(parents=True)
    pd.DataFrame({'date': [f'{year}-07-15'], 'meta_col': [str([[5, 5], [year - 2000, 5]])]}).to_csv(
        meta / 'opp_meta.csv', index=False)
    for suffix, value in (('', sharpe), (f'_PE{pe_phase}', sharpe + 10)):
        _write_gz_csv(root / 'dj30' / 'opp_by_symbol' / 'KO' / f'5_5{suffix}.csv.gz', pd.DataFrame({
            'LorS': ['l'], 'date': [f'{year}-07-15'], 'daysOut': [22], 'sym': ['KO'],
            'sharpe_ratio': [value], 'avg_profit': [1.0], 'median_profit': [1.0],
            'avg_profit2': [2.0], 'sharpe_ratio2': [value]}))
    prices = root / 'csv' / 'US'
    prices.mkdir(parents=True)
    _prices(price_last_day, price_base).to_csv(prices / 'KO.csv')


@pytest.fixture
def trees(tmp_path):
    live = tmp_path / 'data'
    _release(live, 2026, 2, ['KO', 'AAPL', 'OLD'], 1.5, '2026-12-04', 50)
    frozen = live / '2027'
    _release(frozen, 2027, 3, ['KO', 'AAPL', 'NEW'], 2.5, '2026-12-03', 80)
    (frozen / 'manifest.json').write_text(json.dumps({
        'base_y': 2027, 'pe_phase': 3, 'free_rate': 4.32, 'rate_date': '2026-12-03',
        'original_sha256': 'ab' * 32, 'sha256': {}}))
    (frozen / 'config.py').write_text('base_y = 2027\npe_phase = 3\nfree_return = 4.32\n'
                                      'price_cutoff = "2026-12-03"\n')
    declarations = {
        2026: {'release_id': 'tw2026-live', 'data_root': str(live) + '/', 'csv_folder': str(live / 'csv') + '/',
               'price_source': 'live', 'pe_phase': 2, 'risk_free': 4.0},
        2027: {'data_root': str(frozen) + '/', 'manifest': 'manifest.json', 'price_source': 'frozen'},
    }
    return live, frozen, declarations


def _registry(declarations):
    return ads.AnalyticsRegistry(declarations, 2026)


# --------------------------------------------------------------------------------------------
# registry + resolution
# --------------------------------------------------------------------------------------------
def test_registry_reads_frozen_release_from_its_own_manifest(trees):
    _live, frozen, declarations = trees
    registry = _registry(declarations)
    assert registry.available_years == (2026, 2027)
    release = registry.get(2027)
    assert release.release_id == 'tw2027-' + ('ab' * 32)[:12]
    assert (release.pe_phase, release.risk_free, release.price_cutoff) == (3, 4.32, '2026-12-03')
    assert release.frozen and release.csv_folder == str(frozen / 'csv') + '/'
    assert registry.get(2026).release_id == 'tw2026-live'


def test_release_id_falls_back_to_manifest_hash(trees):
    _live, frozen, declarations = trees
    manifest = json.loads((frozen / 'manifest.json').read_text())
    del manifest['original_sha256']
    (frozen / 'manifest.json').write_text(json.dumps(manifest))
    digest = hashlib.sha256((frozen / 'manifest.json').read_bytes()).hexdigest()
    assert _registry(declarations).get(2027).release_id == 'tw2027-' + digest[:12]


def test_release_without_manifest_is_not_registered(trees):
    _live, frozen, declarations = trees
    (frozen / 'manifest.json').unlink()
    registry = _registry(declarations)
    assert registry.available_years == (2026,)
    with pytest.raises(ads.AnalyticsYearUnavailable) as exc:
        registry.resolve('2027', datetime.date(2026, 12, 7))
    assert exc.value.available_years == [2026]


def test_inconsistent_release_is_skipped_not_served(trees):
    _live, frozen, declarations = trees
    (frozen / 'config.py').write_text('free_return = 4.0\nprice_cutoff = "2026-12-03"\n')
    assert _registry(declarations).available_years == (2026,)


@pytest.mark.parametrize('requested', ['2031', '27', 'abcd', '2027x', '-1'])
def test_unknown_explicit_year_is_unavailable(trees, requested):
    registry = _registry(trees[2])
    with pytest.raises(ads.AnalyticsYearUnavailable):
        registry.resolve(requested, datetime.date(2026, 12, 7))


def test_resolution_omitted_explicit_and_rollover(trees):
    registry = _registry(trees[2])
    before = registry.resolve(None, datetime.date(2026, 12, 31))
    assert (before.year, before.explicit, before.fallback, before.notice) == (2026, False, False, None)
    after = registry.resolve('', datetime.date(2027, 1, 1))
    assert (after.year, after.explicit, after.pe_phase, after.logic_year) == (2027, False, 3, 2027)
    pinned = registry.resolve('2026', datetime.date(2027, 1, 1))
    assert (pinned.year, pinned.explicit, pinned.pe_phase, pinned.logic_year) == (2026, True, 2, 2026)
    ahead = registry.resolve('2027', datetime.date(2026, 12, 7))
    assert (ahead.year, ahead.explicit, ahead.logic_year) == (2027, True, 2027)


def test_fallback_keeps_legacy_clock_semantics_and_explains(trees):
    _live, frozen, declarations = trees
    (frozen / 'manifest.json').unlink()
    res = _registry(declarations).resolve(None, datetime.date(2027, 1, 1))
    assert res.fallback and res.year == 2026 and res.logic_year == 2027 and res.pe_phase == 3
    assert 'not installed' in res.notice and '\u2014' not in res.notice
    assert res.cache_tag == 'tw2026-live@2027'  # never shares cache with explicit 2026


def test_real_config_declares_operational_live_release():
    import config
    registry = ads.AnalyticsRegistry(config.ANALYTICS_DATASETS, config.ANALYTICS_OPERATIONAL_YEAR)
    live = registry.operational
    assert (live.year, live.release_id, live.price_source, live.pe_phase) == (2026, 'tw2026-live', 'live', 2)
    assert live.risk_free == config.free_return and live.csv_folder == config.csv_folder
    assert live.symbols_path('0', config.available_resources_path) == config.available_resources_path['0']
    assert not hasattr(config, 'free_return_by_entry_year')


# --------------------------------------------------------------------------------------------
# table date + shared links (pure)
# --------------------------------------------------------------------------------------------
def test_table_date_uses_the_analytics_year():
    assert resolve_opportunity_table_date(month='July', day='15', requested_target_date=None,
                                          is_service_account=False, year=2027) == datetime.date(2027, 7, 15)


def test_feb_29_is_rejected_when_the_release_year_has_none():
    with pytest.raises(OpportunityTableTargetError) as exc:
        resolve_opportunity_table_date(month='February', day='29', requested_target_date=None,
                                       is_service_account=False, year=2027)
    assert exc.value.code == 'invalid_table_date'


def test_explicit_year_rejects_a_target_date_in_another_year():
    now = datetime.datetime(2026, 12, 31, 23, 59, tzinfo=datetime.timezone(datetime.timedelta(hours=-5)))
    assert resolve_opportunity_table_date(month='January', day='1', requested_target_date='2027-01-01',
                                          is_service_account=True, now=now, year=2026) == datetime.date(2027, 1, 1)
    with pytest.raises(OpportunityTableTargetError) as exc:
        resolve_opportunity_table_date(month='January', day='1', requested_target_date='2027-01-01',
                                       is_service_account=True, now=now, year=2026, require_year=2026)
    assert exc.value.code == 'target_date_outside_analytics_year'


def _share_args(sig, date='2027-07-15', days='23'):
    return {'share': sig, 'share_date': date, 'share_days': days}


def test_unversioned_share_link_still_verifies_for_the_default_release():
    sig = sign_shared_pattern(SECRET, '0', 'KO', '2027-07-15', 23, '5')
    args = _share_args(sig)
    assert shared_chart_request_allowed(SECRET, args, '0', 'KO', '2027-07-15', 22, '5',
                                        analytics_year=2026, accept_unversioned=True)
    assert not shared_chart_request_allowed(SECRET, args, '0', 'KO', '2027-07-15', 22, '5',
                                            analytics_year=2027, accept_unversioned=False)
    # the original six-field message is unchanged byte for byte
    assert sig == sign_shared_pattern(SECRET, '0', 'KO', '2027-07-15', 23, '5', analytics_year=None)


def test_year_signed_share_link_opens_only_its_year():
    sig = sign_shared_pattern(SECRET, '0', 'KO', '2027-07-15', 23, '5', analytics_year=2027)
    assert sig != sign_shared_pattern(SECRET, '0', 'KO', '2027-07-15', 23, '5')
    args = _share_args(sig)
    assert shared_chart_request_allowed(SECRET, args, '0', 'KO', '2027-07-15', 22, '5',
                                        analytics_year=2027, accept_unversioned=False)
    for year, legacy in ((2026, True), (2026, False)):
        assert not shared_chart_request_allowed(SECRET, args, '0', 'KO', '2027-07-15', 22, '5',
                                                analytics_year=year, accept_unversioned=legacy)


# --------------------------------------------------------------------------------------------
# routes (real Flask app, tmp trees, fake redis)
# --------------------------------------------------------------------------------------------
class FakeRedis:
    def __init__(self):
        self.values = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value.encode() if isinstance(value, str) else value

    def expire(self, *args):
        return True

    def exists(self, key):
        return key in self.values


@pytest.fixture(scope='module')
def api():
    import appserver
    return appserver


@pytest.fixture
def clock():
    return {'today': datetime.date(2026, 12, 7)}


@pytest.fixture
def server(api, monkeypatch, clock):
    fake = FakeRedis()
    monkeypatch.setattr(api, 'redis_client', fake)
    monkeypatch.setattr(api, '_singleflight_cache_values', lambda keys, wait_seconds=10: [fake.get(k) for k in keys])
    monkeypatch.setattr(api, 'update_activity_log', lambda *a, **k: None)
    monkeypatch.setattr(api, 'get_geo_from_token', lambda token: (0, '0', '0', 'US', '0'))
    monkeypatch.setattr(api, 'stockscore_with_availability', lambda *a: (0, 0, 0, 0, False))
    monkeypatch.setattr(api, 'get_realtime_prices_cached', lambda symbols: {})
    monkeypatch.setattr(api, '_market_today', lambda: clock['today'])
    monkeypatch.setattr(api.limiter, 'enabled', False)
    yield api, fake
    ads.set_registry(None)


@pytest.fixture
def tmp_server(server, trees, monkeypatch):
    api, fake = server
    live, frozen, declarations = trees
    ads.set_registry(_registry(declarations))
    downloads = []

    def live_download(symbol, exchange):
        downloads.append((symbol, exchange))
        return pd.read_csv(live / 'csv' / exchange / f'{symbol}.csv', index_col=0)

    monkeypatch.setattr(api, 'get_symbol_csv', live_download)
    return api, fake, downloads


def _token(api, level='6', admin=True, service=False, user='7'):
    claims = {'user': user, 'user_level': level, 'is_admin': admin, 'aud': 'tw2-appserver',
              'iss': 'tw2-web', 'exp': int(time.time()) + 600}
    if service:
        claims['is_service_account'] = True
    return jwt.encode(claims, api.app.config['SECRET_KEY'], algorithm='HS256')


def _get(api, path, token, **params):
    query = '&'.join(f'{k}={v}' for k, v in params.items())
    response = api.app.test_client().get(f'{path}?token={token}' + ('&' + query if query else ''))
    return response, response.get_json()


def test_unavailable_year_is_400_with_route_empty_payload(tmp_server):
    api = tmp_server[0]
    response, body = _get(api, '/OppList4/0/July/15/5/5/-/0/0', _token(api), analytics_year='2031')
    assert response.status_code == 400
    assert body == {'OppList': [], 'OppActiveList': [], 'error': 'analytics_year_unavailable',
                    'requested': '2031', 'available_years': [2026, 2027]}
    response, body = _get(api, '/ChartData4/0/2027-07-15/KO/22/5', _token(api), analytics_year='1999')
    assert response.status_code == 400 and body['ChartData4'] == [] and body['stats'] == {}


def test_years_metadata_reads_each_release(tmp_server):
    api = tmp_server[0]
    token = _token(api)
    r26, b26 = _get(api, '/YearsMetaData2/0/2026/7/15', token, analytics_year='2026')
    r27, b27 = _get(api, '/YearsMetaData2/0/2027/7/15', token, analytics_year='2027')
    assert b26['YearsMetaData'] == [['5', '5'], ['26', '5']] and b26['analytics_year'] == 2026
    assert b27['YearsMetaData'] == [['5', '5'], ['27', '5']] and b27['release_id'].startswith('tw2027-')
    assert r27.headers['X-TW-Analytics-Year'] == '2027' and r26.headers['X-TW-Release-Id'] == 'tw2026-live'
    assert 'X-TW-Analytics-Year' in r27.headers['Access-Control-Expose-Headers']


def test_omitted_year_follows_new_york_rollover_and_keeps_body_shape(tmp_server, clock):
    api = tmp_server[0]
    token = _token(api)
    clock['today'] = datetime.date(2026, 12, 31)   # 23:59 ET is still Dec 31 in New York
    response, body = _get(api, '/YearsMetaData2/0/2026/7/15', token)
    assert response.headers['X-TW-Analytics-Year'] == '2026'
    assert set(body) == {'YearsMetaData', 'YearsMetaDataPE'}      # no echo keys for omitted callers
    clock['today'] = datetime.date(2027, 1, 1)    # 00:01 ET
    response, body = _get(api, '/YearsMetaData2/0/2027/7/15', token)
    assert response.headers['X-TW-Analytics-Year'] == '2027' and body['YearsMetaData'][1] == ['27', '5']
    response, body = _get(api, '/YearsMetaData2/0/2026/7/15', token, analytics_year='2026')
    assert body['analytics_year'] == 2026 and body['YearsMetaData'][1] == ['26', '5']


@pytest.mark.parametrize('mode, expected26, expected27', [('consecutive', 1.5, 2.5), ('pe', 11.5, 12.5)])
def test_opp_by_symbol_reads_release_folder_and_pe_suffix(tmp_server, mode, expected26, expected27):
    api, fake, _ = tmp_server
    token = _token(api)
    _, b26 = _get(api, '/OppBySymbol/0/KO/5/5/-/100', token, analytics_year='2026', mode=mode)
    _, b27 = _get(api, '/OppBySymbol/0/KO/5/5/-/100', token, analytics_year='2027', mode=mode)
    assert b26['OppBySymbol'][0][0] == '2026-07-15' and b26['OppBySymbol'][0][4] == expected26
    assert b27['OppBySymbol'][0][0] == '2027-07-15' and b27['OppBySymbol'][0][4] == expected27
    suffix = '_PE2' if mode == 'pe' else '_CON'
    assert any(k.endswith(f'{suffix}__rtw2026-live') for k in fake.values)


def test_same_route_path_never_shares_cache_between_releases(tmp_server):
    api, fake, downloads = tmp_server
    token = _token(api)
    path = '/ChartHistorical2/0/KO/2026-11-02/2026-11-30'
    _, live = _get(api, path, token, analytics_year='2026')
    _, frozen = _get(api, path, token, analytics_year='2027')
    _, live_again = _get(api, path, token, analytics_year='2026')
    assert live['ChartHistorical2'] and frozen['ChartHistorical2']
    assert live['ChartHistorical2'] == live_again['ChartHistorical2'] != frozen['ChartHistorical2']
    history_keys = sorted(k for k in fake.values if k.startswith('history_v2_'))
    assert len(history_keys) == 2 and history_keys[0] != history_keys[1]
    assert downloads == [('KO', 'US')]   # only the live release may touch the downloader


def test_frozen_release_never_downloads_and_uses_its_rate(tmp_server, monkeypatch):
    api, _fake, downloads = tmp_server
    token = _token(api)
    _, frozen = _get(api, '/ChartData4/0/2027-07-15/KO/22/5', token, analytics_year='2027', exact_window='1')
    assert downloads == [] and frozen['stats']['Risk Free Rate'] == 4.32
    _, meta = _get(api, '/StockMetaData/0/KO', token, analytics_year='2027')
    assert meta['StockMetaData'][-1] == '2026-12-03' and downloads == []
    _, trend = _get(api, '/consolidated_seasonal_chart2/0/KO/5/2027-07-15/2027-07-15', token, analytics_year='2027')
    assert trend['cons_seas_chart'] and downloads == []
    _, live = _get(api, '/ChartData4/0/2026-07-15/KO/22/5', token, analytics_year='2026', exact_window='1')
    assert downloads and live['stats']['Risk Free Rate'] == 4.0


def test_omitted_callers_keep_the_entry_year_rate(tmp_server):
    api = tmp_server[0]
    token = _token(api)
    # gateway-style call (no analytics_year) in Dec 2026 for a 2027 entry: 2027's rate,
    # exactly as the pre-registry entry-year lookup gave it
    _, omitted = _get(api, '/ChartData4/0/2027-07-15/KO/22/5', token, exact_window='1')
    assert omitted['stats']['Risk Free Rate'] == 4.32
    _, omitted26 = _get(api, '/ChartData4/0/2026-07-15/KO/22/5', token, exact_window='1')
    assert omitted26['stats']['Risk Free Rate'] == 4.0
    # an explicit release always uses its own rate
    _, explicit = _get(api, '/ChartData4/0/2026-07-15/KO/22/5', token, analytics_year='2027', exact_window='1')
    assert explicit['stats']['Risk Free Rate'] == 4.32


def test_frozen_price_reader_refuses_paths_outside_the_release(tmp_server):
    api = tmp_server[0]
    with api.app.test_request_context('/'):
        api.request.environ[api._ANALYTICS_ENV_KEY] = api._resolve_analytics('2027')
        assert api._load_dataset_prices('../../../csv/US/KO', 'US').empty  # the live data/csv/US/KO.csv
        assert api._load_dataset_prices('MISSING', 'US').empty
        assert not api._load_dataset_prices('KO', 'US').empty


def test_future_release_date_is_not_clamped_into_the_clock_year(tmp_server):
    api = tmp_server[0]
    token = _token(api)
    _, explicit = _get(api, '/ChartData4/0/2027-12-03/KO/40/5', token, analytics_year='2027')
    assert explicit['request']['entry_date'] == '2027-12-03'           # December -> January window
    _, jan1 = _get(api, '/ChartData4/0/2027-01-01/KO/20/5', token, analytics_year='2027')
    assert jan1['request']['entry_date'] == '2027-01-02'               # Jan 1 rule unchanged
    _, omitted = _get(api, '/ChartData4/0/2027-12-20/KO/20/5', token)
    assert omitted['request']['entry_date'] == '2026-12-20'            # pre-rollover default: as before


def test_symbol_membership_is_per_release(tmp_server):
    api = tmp_server[0]
    token = _token(api)
    _, s26 = _get(api, '/GetListSymbols/0', token, analytics_year='2026')
    _, s27 = _get(api, '/GetListSymbols/0', token, analytics_year='2027')
    assert 'OLD' in s26['AllowedSymbols'] and 'OLD' not in s27['AllowedSymbols']
    assert 'NEW' in s27['AllowedSymbols'] and 'NEW' not in s26['AllowedSymbols']
    _, r27 = _get(api, '/ResolveSymbol/NEW', token, analytics_year='2027')
    _, r26 = _get(api, '/ResolveSymbol/NEW', token, analytics_year='2026')
    assert [m['resourceID'] for m in r27['matches']] == ['2'] and r26['matches'] == []


def test_analytics_years_endpoint_reports_installed_releases(tmp_server, clock):
    api = tmp_server[0]
    _, body = _get(api, '/AnalyticsYears', _token(api, admin=False, level='1'))
    assert body['available_years'] == [2026, 2027] and body['default_year'] == 2026
    assert body['current_year'] == 2026 and body['notice'] is None
    assert [r['price_source'] for r in body['releases']] == ['live', 'frozen']


# --------------------------------------------------------------------------------------------
# access control is identical for every year
# --------------------------------------------------------------------------------------------
@pytest.mark.parametrize('year', ['2026', '2027'])
def test_market_scope_is_enforced_in_every_release(tmp_server, year):
    api = tmp_server[0]
    explorer = _token(api, level='1', admin=False)
    for path in ('/OppList4/2/July/15/5/5/-/0/0', '/OppBySymbol/2/KO/5/5/-/100', '/GetListSymbols/2',
                 f'/ChartData4/2/{year}-07-15/KO/22/5'):
        response, body = _get(api, path, explorer, analytics_year=year)
        assert response.status_code == 403 and body['error'] == 'market_not_in_plan', path


@pytest.mark.parametrize('year', ['2026', '2027'])
def test_date_lock_and_years_cap_apply_identically(tmp_server, clock, year):
    api = tmp_server[0]
    clock['today'] = datetime.date(2026, 11, 18)   # a Wednesday inside the 2027 release limit
    explorer = _token(api, level='1', admin=False)
    _, body = _get(api, f'/ChartData4/0/{year}-03-02/KO/22/25', explorer, analytics_year=year)
    assert body['request']['entry_date'] == f'{year}-11-18'     # locked to today's window in that year
    assert str(body['request']['years']) == '10'                 # Explorer cap, same in every year
    _, admin = _get(api, f'/ChartData4/0/{year}-03-02/KO/22/25', _token(api), analytics_year=year)
    assert admin['request']['entry_date'] == f'{year}-03-02' and str(admin['request']['years']) == '25'


def test_lock_today_handles_feb_29(tmp_server, clock):
    api = tmp_server[0]
    clock['today'] = datetime.date(2028, 2, 29)
    with api.app.test_request_context('/'):
        api.request.environ[api._ANALYTICS_ENV_KEY] = api._resolve_analytics('2027')
        assert api._analytics_lock_today() == datetime.date(2027, 2, 28)


@pytest.mark.parametrize('year', ['2026', '2027'])
def test_target_date_stays_service_only_in_every_release(tmp_server, year):
    api = tmp_server[0]
    response, body = _get(api, '/OppList4/0/July/15/5/5/-/0/0', _token(api, level='6', admin=False),
                          analytics_year=year, target_date=f'{year}-07-15')
    assert response.status_code == 403 and body['error'] == 'target_date_requires_service_account'


def test_feb_29_route_is_rejected_for_a_non_leap_release(tmp_server):
    api = tmp_server[0]
    response, body = _get(api, '/OppList4/0/February/29/5/5/-/0/0', _token(api), analytics_year='2027')
    assert response.status_code == 400 and body['error'] == 'invalid_table_date'
    assert body['OppList'] == [] and body['analytics_year'] == 2027


def test_shared_link_bypass_respects_the_release(tmp_server, monkeypatch):
    api = tmp_server[0]
    monkeypatch.setattr(api.config, 'APPSERVER_JWT_SECRET', SECRET)
    explorer = _token(api, level='1', admin=False)
    legacy = sign_shared_pattern(SECRET, '2', 'KO', '2027-07-15', 23, '5')
    versioned = sign_shared_pattern(SECRET, '2', 'KO', '2027-07-15', 23, '5', analytics_year=2027)
    share = {'share_date': '2027-07-15', 'share_days': '23', 'exact_window': '1'}
    path = '/ChartData4/2/2027-07-15/KO/22/5'
    assert _get(api, path, explorer, analytics_year='2027', share=versioned, **share)[0].status_code == 200
    # a legacy link opens in the default release only; another explicit year cannot reuse it
    assert _get(api, path, explorer, share=legacy, **share)[0].status_code == 200
    assert _get(api, path, explorer, analytics_year='2027', share=legacy, **share)[0].status_code == 403
    assert _get(api, path, explorer, analytics_year='2026', share=versioned, **share)[0].status_code == 403


# --------------------------------------------------------------------------------------------
# real data (read-only; skipped where the trees are not installed)
# --------------------------------------------------------------------------------------------
needs_real = pytest.mark.skipif(not (REAL_2027.exists() and (REAL_DATA / 'dj30').exists()),
                                reason='real 2026/2027 dataset trees are not installed here')


@pytest.fixture
def real_server(server):
    ads.set_registry(None)
    return server[0]


@needs_real
def test_real_trees_have_release_specific_pe_folders():
    assert (REAL_DATA / 'dj30/opportunities/Monthly_Opp_July_5_5_PE2').is_dir()
    assert (REAL_DATA / '2027/dj30/opportunities/Monthly_Opp_July_5_5_PE3').is_dir()
    assert (REAL_DATA / '2027/dj30/opportunities/Monthly_Opp_July_5_5/2027-07-15.csv.gz').is_file()


@needs_real
@pytest.mark.parametrize('year, mode', [('2026', 'consecutive'), ('2027', 'consecutive'), ('2026', 'pe'), ('2027', 'pe')])
def test_real_opp_list_july_15_reads_each_release(real_server, monkeypatch, year, mode):
    api = real_server
    monkeypatch.setattr(api, 'get_symbol_csv', lambda *a: pytest.fail('downloader called'))
    _, body = _get(api, '/OppList4/0/July/15/5/5/-/0/0', _token(api), analytics_year=year, mode=mode)
    assert body['OppList'] and {row[0] for row in body['OppList']} == {f'{year}-07-15'}
    assert body['analytics_year'] == int(year)


@needs_real
def test_real_date_without_opportunities_is_an_empty_list(real_server, monkeypatch):
    api = real_server
    missing = REAL_DATA / '2027/dj30/opportunities/Monthly_Opp_July_50_44'
    if not missing.is_dir() or (REAL_DATA / 'dj30/opportunities/Monthly_Opp_July_50_44').is_dir():
        pytest.skip('lookback folder difference not present')
    _, b27 = _get(api, '/OppList4/0/July/15/50/44/-/0/0', _token(api), analytics_year='2027')
    _, b26 = _get(api, '/OppList4/0/July/15/50/44/-/0/0', _token(api), analytics_year='2026')
    assert isinstance(b27['OppList'], list)
    assert str(b26['OppList']).startswith('-1:')   # the 2026 release has no such lookback


@needs_real
def test_real_membership_differs_between_releases(real_server):
    api = real_server
    live = set(pd.read_csv(REAL_DATA / 'nasdaq100_symbols.csv', dtype=str)['symbols'])
    frozen = set(pd.read_csv(REAL_DATA / '2027/nasdaq100_symbols.csv', dtype=str)['symbols'])
    if live == frozen:
        pytest.skip('nasdaq100 membership is identical in both releases')
    with api.app.test_request_context('/'):
        api.request.environ[api._ANALYTICS_ENV_KEY] = api._resolve_analytics('2027')
        assert api._analytics_symbols_path('1') == str(REAL_DATA / '2027/nasdaq100_symbols.csv')


@needs_real
def test_real_ko_2027_chart_uses_frozen_prices_and_release_rate(real_server, monkeypatch):
    api = real_server
    monkeypatch.setattr(api, 'get_symbol_csv', lambda *a: pytest.fail('frozen release must not download'))
    _, body = _get(api, '/ChartData4/0/2027-07-15/KO/22/5', _token(api), analytics_year='2027', exact_window='1')
    stats = body['stats']
    assert stats['Risk Free Rate'] == 4.32
    assert stats['Sharpe Ratio'] == '0.79'       # table row: sharpe 0.79, avg 2.85, median 0.75
    assert stats['Avg Profit'] == '2.85%'


@needs_real
def test_real_ko_2027_sharpe2_matches_table(real_server):
    """Engine excursion window (analytics.py:485-523): max high over calendar offsets
    +5..+22 from the nominal entry, Feb 29 removed, no entry-close floor. Table row
    dj30 Monthly_Opp_July_5_5/2027-07-15 KO 22: sharpe 0.79, sharpe2 1.51, avg_profit2 6.01.
    Only 2025 differs from the day+1 window (2025-07-18 high is offset +3)."""
    api = real_server
    _, body = _get(api, '/ChartData4/0/2027-07-15/KO/22/5', _token(api), analytics_year='2027', exact_window='1')
    stats = body['stats']
    assert (stats['Sharpe Ratio'], stats['Sharpe Ratio2'], stats['Avg Profit2']) == ('0.79', '1.51', '6.01%')
    # The displayed per-year MFE is unchanged: 2025 still shows the Jul 18 high (1.93%).
    assert next(r for r in body['ChartData4'] if r['year'] == 2025)['pct'].split(',')[1] == '1.93'


@needs_real
def test_real_ko_2027_300d_sharpe2_matches_table(real_server):
    api = real_server
    _, body = _get(api, '/ChartData4/0/2027-07-15/KO/300/5', _token(api), analytics_year='2027', exact_window='1')
    assert (body['stats']['Sharpe Ratio'], body['stats']['Sharpe Ratio2']) == ('1.44', '1.49')


@needs_real
def test_live_release_sharpe2_window_is_unchanged(real_server):
    api = real_server
    _, body = _get(api, '/ChartData4/0/2026-07-15/KO/300/5', _token(api), analytics_year='2026', exact_window='1')
    assert body['stats']['Sharpe Ratio2'] == '1.54'   # 2026 table row; live window unchanged


def test_engine_excursion_rows_skip_feb29_and_clamp_to_the_last_row():
    import importlib
    api = importlib.import_module('appserver')
    assert api._add_days_without_feb29('2028-02-25', 5) == '2028-03-02'   # Feb 29 skipped
    assert api._add_days_without_feb29('2027-07-15', 22) == '2027-08-06'
    dates = ['2025-07-15', '2025-07-16', '2025-07-17', '2025-07-18', '2025-07-21', '2025-08-06']
    assert api._engine_excursion_rows(dates, '2025-07-15', 22) == (4, 5)    # +5 = Sun Jul 20 -> Mon Jul 21
    assert api._engine_excursion_rows(dates[:5], '2025-07-15', 300) == (4, 4)  # past the data -> last row


@needs_real
@pytest.mark.parametrize('days_out, sharpe, avg, median', [('300', '1.44', '11.16%', '12.06%')])
def test_real_frozen_release_counts_the_window_open_at_the_cutoff(real_server, days_out, sharpe, avg, median):
    """2027 table row KO 2027-07-15 300d 5/5: sharpe 1.44, avg 11.16, median 12.06 = 2022..2026
    with the 2026 window (open on 2026-12-03) counted at the cutoff close."""
    api = real_server
    _, body = _get(api, f'/ChartData4/0/2027-07-15/KO/{days_out}/5', _token(api),
                   analytics_year='2027', exact_window='1')
    stats = body['stats']
    assert (stats['Sharpe Ratio'], stats['Avg Profit - All'], stats['Median Profit']) == (sharpe, avg, median)
    rows = {row['year']: row for row in body['ChartData4']}
    assert rows[2026]['completed'] is True
    assert rows[2026]['truncated_at_cutoff'] == '2026-12-03'
    assert rows[2027]['completed'] is False


@needs_real
def test_real_live_release_still_excludes_the_open_window(real_server):
    api = real_server
    _, body = _get(api, '/ChartData4/0/2026-07-15/KO/300/5', _token(api),
                   analytics_year='2026', exact_window='1')
    assert body['stats']['Sharpe Ratio'] == '1.48'   # 2026 table row: 1.48 (2021..2025)
    assert all('truncated_at_cutoff' not in row for row in body['ChartData4'])


# --------------------------------------------------------------------------------------------
# frozen release entry-date limit (owner rule 2026-12-07): last valid entry date =
# price_cutoff + 1 year, the same in consecutive and PE mode; live releases unchanged
# --------------------------------------------------------------------------------------------
def _limit_rows(folder, dates, sharpe=1.0):
    for day in dates:
        _write_gz_csv(folder / f'{day}.csv.gz', pd.DataFrame({
            'LorS': ['l'], 'date': [day], 'daysOut': [10], 'sym': ['KO'], 'sharpe_ratio': [sharpe],
            'avg_profit': [1.0], 'median_profit': [1.0], 'sharpe_ratio2': [sharpe], 'avg_profit2': [2.0]}))


@pytest.fixture
def limit_server(tmp_server, trees):
    """December folders shaped like the real 2027 tree: N_N ends 2027-12-02, N_(N-1) and the
    PE3 folders carry the leaked Dec 3..31 rows."""
    _live, frozen, _decl = trees
    opp = frozen / 'dj30' / 'opportunities'
    _limit_rows(opp / 'Monthly_Opp_December_10_10', ['2027-12-01', '2027-12-02'])
    for name in ('Monthly_Opp_December_10_9', 'Monthly_Opp_December_10_9_PE3', 'Monthly_Opp_December_5_4'):
        _limit_rows(opp / name, ['2027-12-02', '2027-12-03', '2027-12-04', '2027-12-05', '2027-12-06',
                                 '2027-12-07', '2027-12-20'])
    live_opp = _live / 'dj30' / 'opportunities'
    _limit_rows(live_opp / 'Monthly_Opp_December_10_9', ['2026-12-07', '2026-12-20'])
    _limit_rows(live_opp / 'Monthly_Opp_December_10_9_PE2', ['2026-12-20'])
    for suffix in ('', '_PE3'):
        _write_gz_csv(frozen / 'dj30' / 'opp_by_symbol' / 'KO' / f'10_9{suffix}.csv.gz', pd.DataFrame({
            'LorS': ['l', 'l', 'l'], 'date': ['2027-11-30', '2027-12-03', '2027-12-07'], 'daysOut': [10, 10, 10],
            'sym': ['KO'] * 3, 'sharpe_ratio': [1.0, 2.0, 3.0], 'avg_profit': [1.0] * 3, 'median_profit': [1.0] * 3,
            'avg_profit2': [2.0] * 3, 'sharpe_ratio2': [1.0] * 3}))
    _write_gz_csv(_live / 'dj30' / 'opp_by_symbol' / 'KO' / '10_9.csv.gz', pd.DataFrame({
        'LorS': ['l', 'l'], 'date': ['2026-12-02', '2026-12-20'], 'daysOut': [10, 10], 'sym': ['KO'] * 2,
        'sharpe_ratio': [1.0, 3.0], 'avg_profit': [1.0] * 2, 'median_profit': [1.0] * 2,
        'avg_profit2': [2.0] * 2, 'sharpe_ratio2': [1.0] * 2}))
    return tmp_server


def test_registry_derives_the_last_entry_date_from_the_cutoff(trees):
    registry = _registry(trees[2])
    frozen = registry.get(2027)
    assert frozen.last_entry_date() == datetime.date(2027, 12, 3)
    assert frozen.last_entry_date('consecutive') == frozen.last_entry_date('pe') == datetime.date(2027, 12, 3)
    assert frozen.public()['last_entry_date'] == '2027-12-03'
    assert frozen.entry_date_valid('2027-12-03') and not frozen.entry_date_valid('2027-12-04')
    assert registry.get(2026).last_entry_date() is None and registry.get(2026).public()['last_entry_date'] is None
    assert registry.resolve('2027', datetime.date(2026, 12, 7)).last_entry_date == datetime.date(2027, 12, 3)
    leap = ads.AnalyticsDataset(2029, 'x', '/a/', '/a/csv/', ads.FROZEN, '2028-02-29', 1, 4.0)
    assert leap.last_entry_date() == datetime.date(2029, 2, 28)


def test_analytics_years_reports_each_release_limit(limit_server):
    api = limit_server[0]
    _, body = _get(api, '/AnalyticsYears', _token(api))
    assert {r['year']: r['last_entry_date'] for r in body['releases']} == {2026: None, 2027: '2027-12-03'}


@pytest.mark.parametrize('mode', ['consecutive', 'pe'])
@pytest.mark.parametrize('lookback', ['10/9', '5/4'])
def test_opp_list_past_the_limit_is_a_clear_error(limit_server, mode, lookback):
    api, fake, _ = limit_server
    keys_before = set(fake.values)
    response, body = _get(api, f'/OppList4/0/December/7/{lookback}/-/0/0', _token(api),
                          analytics_year='2027', mode=mode)
    assert response.status_code == 400
    assert body['error'] == 'date_not_available_in_release' and body['last_valid_date'] == '2027-12-03'
    assert body['OppList'] == [] and body['OppActiveList'] == [] and body['requested_date'] == '2027-12-07'
    assert set(fake.values) == keys_before                       # nothing cached


def test_opp_list_on_the_last_valid_date_still_works(limit_server):
    api = limit_server[0]
    response, body = _get(api, '/OppList4/0/December/2/10/9/-/0/0', _token(api), analytics_year='2027')
    assert response.status_code == 200 and [r[0] for r in body['OppList']] == ['2027-12-02']


def test_opp_list_window_never_returns_rows_past_the_limit(limit_server, monkeypatch):
    """Belt and braces: a window that reaches past the limit (or a value cached before the
    limit existed) is filtered row by row."""
    api, fake, _ = limit_server
    with api.app.test_request_context('/'):
        api.request.environ[api._ANALYTICS_ENV_KEY] = api._resolve_analytics('2027')
        frame = pd.DataFrame({'date': ['2027-12-03', '2027-12-04'], 'sym': ['KO', 'KO']})
        assert list(api._filter_rows_past_limit(frame)['date']) == ['2027-12-03']
        api.request.environ[api._ANALYTICS_ENV_KEY] = api._resolve_analytics('2026')
        frame = pd.DataFrame({'date': ['2026-12-20'], 'sym': ['KO']})
        assert list(api._filter_rows_past_limit(frame)['date']) == ['2026-12-20']


@pytest.mark.parametrize('mode, folder', [('consecutive', ''), ('pe', '_PE2')])
def test_live_release_december_20_is_unchanged(limit_server, mode, folder):
    api = limit_server[0]
    for extra in ({'analytics_year': '2026'}, {}):
        response, body = _get(api, '/OppList4/0/December/20/10/9/-/0/0', _token(api), mode=mode, **extra)
        assert response.status_code == 200 and [r[0] for r in body['OppList']] == ['2026-12-20'], extra


def test_omitted_year_after_rollover_follows_the_frozen_limit(limit_server, clock):
    api = limit_server[0]
    clock['today'] = datetime.date(2027, 1, 5)
    response, body = _get(api, '/OppList4/0/December/7/10/9/-/0/0', _token(api))
    assert response.status_code == 400 and body['last_valid_date'] == '2027-12-03'
    assert 'analytics_year' not in body                         # omitted callers: no echo keys


@pytest.mark.parametrize('mode', ['consecutive', 'pe'])
def test_opp_by_symbol_drops_rows_past_the_limit(limit_server, mode):
    api = limit_server[0]
    _, b27 = _get(api, '/OppBySymbol/0/KO/10/9/-/100', _token(api), analytics_year='2027', mode=mode)
    assert sorted(r[0] for r in b27['OppBySymbol']) == ['2027-11-30', '2027-12-03']
    _, b26 = _get(api, '/OppBySymbol/0/KO/10/9/-/100', _token(api), analytics_year='2026')
    assert sorted(r[0] for r in b26['OppBySymbol']) == ['2026-12-02', '2026-12-20']


def test_opp_by_symbol_filters_a_stale_cached_value(limit_server):
    api, fake, _ = limit_server
    _get(api, '/OppBySymbol/0/KO/10/9/-/100', _token(api), analytics_year='2027')
    key = next(k for k in fake.values if k.startswith('opp_by_sym_0_KO_10_9'))
    fake.values[key] = json.dumps([{'LorS': 'l', 'date': '2027-12-07', 'daysOut': 10, 'sym': 'KO',
                                    'sharpe_ratio': 3.0, 'avg_profit': 1, 'median_profit': 1,
                                    'avg_profit2': 2, 'sharpe_ratio2': 1}]).encode()
    _, body = _get(api, '/OppBySymbol/0/KO/10/9/-/100', _token(api), analytics_year='2027')
    assert body['OppBySymbol'] == []


def test_years_metadata_offers_nothing_past_the_limit(limit_server):
    api = limit_server[0]
    response, body = _get(api, '/YearsMetaData2/0/2027/12/7', _token(api), analytics_year='2027')
    assert response.status_code == 200
    assert body['YearsMetaData'] == [] and body['YearsMetaDataPE'] == []
    assert body['error'] == 'date_not_available_in_release' and body['last_valid_date'] == '2027-12-03'
    _, ok = _get(api, '/YearsMetaData2/0/2027/7/15', _token(api), analytics_year='2027')
    assert ok['YearsMetaData'] == [['5', '5'], ['27', '5']]


@pytest.mark.parametrize('yrs', ['5', 'pe3-5'])
def test_chart_past_the_limit_is_400_with_last_valid_date(limit_server, yrs):
    api, fake, _ = limit_server
    keys_before = set(fake.values)
    response, body = _get(api, f'/ChartData4/0/2027-12-20/KO/20/{yrs}', _token(api), analytics_year='2027')
    assert response.status_code == 400
    assert body['ChartData4'] == [] and body['stats'] == {}
    assert body['error'] == 'date_not_available_in_release' and body['last_valid_date'] == '2027-12-03'
    assert set(fake.values) == keys_before
    ok, okb = _get(api, '/ChartData4/0/2027-12-03/KO/20/5', _token(api), analytics_year='2027')
    assert ok.status_code == 200 and okb['request']['entry_date'] == '2027-12-03'


def test_chart_live_release_december_20_is_unchanged(limit_server):
    api = limit_server[0]
    for extra in ({'analytics_year': '2026'}, {}):
        response, body = _get(api, '/ChartData4/0/2026-12-20/KO/20/5', _token(api), **extra)
        assert response.status_code == 200 and body['request']['entry_date'] == '2026-12-20'


def test_date_locked_user_past_the_limit_is_pinned_to_the_last_valid_date(limit_server, clock):
    api = limit_server[0]
    clock['today'] = datetime.date(2026, 12, 7)               # today in 2027 = 2027-12-07, past the limit
    explorer = _token(api, level='1', admin=False)
    response, body = _get(api, '/ChartData4/0/2027-07-15/KO/22/5', explorer, analytics_year='2027')
    assert response.status_code == 200
    assert body['request']['entry_date'] == '2027-12-03'      # same last valid window the viewer shows
    _, live = _get(api, '/ChartData4/0/2026-07-15/KO/22/5', explorer, analytics_year='2026')
    assert live['request']['entry_date'] == '2026-12-07'      # the live release keeps its lock


def test_consolidated_chart_past_the_limit_is_rejected(limit_server):
    api = limit_server[0]
    response, body = _get(api, '/consolidated_seasonal_chart2/0/KO/5/2027-01-02/2027-12-20', _token(api),
                          analytics_year='2027')
    assert response.status_code == 400 and body['cons_seas_chart'] == []
    assert body['last_valid_date'] == '2027-12-03'


def test_report_publish_past_the_limit_is_rejected(limit_server):
    api = limit_server[0]
    response = api.app.test_client().post(
        f'/dr_report_publish/0/KO/2027-12-20/20/5/l/1.0/Default?token={_token(api)}&analytics_year=2027')
    body = response.get_json()
    assert response.status_code == 400
    assert body['publish_dr_report'] == 'date_not_available_in_release'
    assert body['last_valid_date'] == '2027-12-03'


@needs_real
@pytest.mark.parametrize('mode', ['consecutive', 'pe'])
@pytest.mark.parametrize('lookback', ['10/9', '5/4', '10/8'])
def test_real_2027_december_7_is_rejected_and_december_2_works(real_server, mode, lookback):
    api = real_server
    folder = REAL_DATA / f'2027/dj30/opportunities/Monthly_Opp_December_{lookback.replace("/", "_")}'
    if not folder.is_dir():
        pytest.skip(f'{folder} not installed')
    response, body = _get(api, f'/OppList4/0/December/7/{lookback}/-/0/0', _token(api),
                          analytics_year='2027', mode=mode)
    assert response.status_code == 400 and body['last_valid_date'] == '2027-12-03'
    response, body = _get(api, f'/OppList4/0/December/2/{lookback}/-/0/0', _token(api),
                          analytics_year='2027', mode=mode)
    assert response.status_code == 200
    assert all(row[0] <= '2027-12-03' for row in body['OppList'] + body['OppActiveList'])


@needs_real
def test_real_2027_december_20_pe_is_rejected_and_2026_pe_still_works(real_server):
    api = real_server
    if not (REAL_DATA / '2027/dj30/opportunities/Monthly_Opp_December_10_10_PE3/2027-12-20.csv.gz').is_file():
        pytest.skip('2027 PE3 December rows not installed')
    response, body = _get(api, '/OppList4/0/December/20/10/10/-/0/0', _token(api), analytics_year='2027', mode='pe')
    assert response.status_code == 400 and body['OppList'] == []
    response, body = _get(api, '/OppList4/0/December/20/10/10/-/0/0', _token(api), analytics_year='2026', mode='pe')
    assert response.status_code == 200


@needs_real
def test_real_2027_opp_by_symbol_has_no_rows_past_the_limit(real_server):
    api = real_server
    for mode in ('consecutive', 'pe'):
        _, body = _get(api, '/OppBySymbol/0/KO/10/9/-/100', _token(api), analytics_year='2027', mode=mode)
        assert body['OppBySymbol'] and max(r[0] for r in body['OppBySymbol']) <= '2027-12-03', mode


def test_cutoff_anniversary_is_the_last_valid_day(limit_server):
    """Engine review 2026-12-07: the cutoff day (2026-12-03) has a real close, so 2027-12-03 is
    still valid and 2027-12-04 is the first invalid day (owner rule: the prior-year date must
    have happened)."""
    api = limit_server[0]
    ok, body = _get(api, '/OppList4/0/December/3/10/9/-/0/0', _token(api), analytics_year='2027')
    assert ok.status_code == 200 and '2027-12-03' in {r[0] for r in body['OppList']}
    assert all(r[0] <= '2027-12-03' for r in body['OppList'])
    bad, body = _get(api, '/OppList4/0/December/4/10/9/-/0/0', _token(api), analytics_year='2027')
    assert bad.status_code == 400 and body['last_valid_date'] == '2027-12-03'


def test_trend_window_past_the_frozen_price_cutoff_is_skipped_not_a_500(tmp_server):
    """2026-12-09 staging: a 2027 trend chart starting after the release's price cutoff
    (2026-12-03) built a newest year window with no prices; max() of it raised and the
    route returned 500, so the bar chart drew but the trend chart stayed empty. The
    January landing of a year switch (2027-01-04, trend start 2026-12-21) always hit it."""
    api = tmp_server[0]
    token = _token(api)
    response, trend = _get(api, '/consolidated_seasonal_chart2/0/KO/5/2026-12-21/2027-01-04', token,
                           analytics_year='2027')
    assert response.status_code == 200
    assert trend['cons_seas_chart']
    assert all(row[1] == row[1] for row in trend['cons_seas_chart'])   # no NaN means
