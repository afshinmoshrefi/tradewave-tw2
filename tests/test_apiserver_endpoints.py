"""Gateway endpoint wiring (apiserver routes) - the integration layer over the unit-tested
functions. Auth + redis + the appserver are mocked, so these exercise ONLY the route plumbing:
the educational-only disclaimer on every pattern-bearing response, the per-market band 400, the
~90% default, and the view param. Runs under /home/flask/venv (has flask+pytest+apiserver).
"""
import copy
import datetime

import pytest

from apiserver import tiers

pytestmark = pytest.mark.unit  # no real external state - auth, redis, and the appserver are all mocked

_ENT = tiers.tier_for("dev")
_CUSTOMER = {"user_id": "test-user", "email": "t@example.com", "tier": "dev", "entitlements": _ENT}


@pytest.fixture(autouse=True)
def _fixed_market_day(monkeypatch):
    from apiserver import cards
    monkeypatch.setattr(cards, 'market_today', lambda: datetime.date(2026, 7, 1))


@pytest.fixture(autouse=True)
def _bypass_shared_scan_cache(monkeypatch):
    """Route tests stay hermetic; scan-cache coordination has dedicated tests."""
    from apiserver import scan_cache

    def bypass(_key, builder):
        built = builder()
        value = built.value if isinstance(built, scan_cache.BuildResult) else built
        return scan_cache.CacheResult(value, "BYPASS")

    monkeypatch.setattr(scan_cache, "get_or_build", bypass)


@pytest.fixture
def app():
    from apiserver import app as appmod
    a = appmod.app if hasattr(appmod, "app") else appmod.create_app()
    a.config.update(TESTING=True)
    return a


@pytest.fixture
def client(app, monkeypatch):
    """Authenticated test client: auth + rate-limit + usage + ml metering mocked away."""
    from apiserver import auth, ml_quota
    monkeypatch.setattr(auth, "resolve_customer", lambda key: dict(_CUSTOMER))
    monkeypatch.setattr(auth, "check_rate_limit", lambda cust: (True, {}))
    monkeypatch.setattr(auth, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(ml_quota, "remaining", lambda cust: None)
    monkeypatch.setattr(ml_quota, "consume", lambda cust, n=1: 0)
    monkeypatch.setattr(ml_quota, "refund", lambda cust, n=1: None)
    return app.test_client()


def _patch_appsrv(monkeypatch, **fns):
    from apiserver import appserver_client
    monkeypatch.setattr(appserver_client, "market_name_map",
                        lambda: {"2": "S&P 500 STOCKS", "4": "WILSHIRE 5000", "11": "ETFs"})
    for name, fn in fns.items():
        monkeypatch.setattr(appserver_client, name, fn)


def _hdr():
    return {"Authorization": "Bearer tw_live_test"}


@pytest.mark.parametrize('ranking', ['invalid_qa_rank', '', '   '])
def test_scan_rejects_unsupported_ranking_before_discovery(client, monkeypatch, ranking):
    _patch_appsrv(monkeypatch, opportunities_multi=lambda *a, **kw: pytest.fail('invalid rank reached discovery'))
    response = client.get('/v1/scan', query_string={'markets': '2', 'rank_by': ranking}, headers=_hdr())
    assert response.status_code == 400
    assert response.json['error']['code'] == 'invalid_request'
    assert 'rank_by' in response.json['error']['message']
    assert 'sharpe' in response.json['error']['message']


@pytest.mark.parametrize("path", [
    "/v1/opportunities?market=2&from=2027-09-01",
    "/v1/scan?markets=2&window=2027-09-01..2027-09-30",
])
def test_discovery_cannot_silently_substitute_a_different_year(client, monkeypatch, path):
    import datetime
    from apiserver import appserver_client as ac, cards
    monkeypatch.setattr(cards, "market_today", lambda: datetime.date(2026, 9, 7))
    def unexpected(*a, **k):
        pytest.fail("unsupported date reached the discovery engine")
    _patch_appsrv(monkeypatch, opportunities=unexpected, opportunities_multi=unexpected)
    response = client.get(path, headers=_hdr())
    assert response.status_code == 400
    assert 'year' in response.json['error']['message']


def test_upstream_failure_returns_retryable_api_error(client, monkeypatch):
    import requests
    from apiserver import appserver_client as ac
    def fail():
        raise requests.ConnectionError("http://private/?token=must-not-appear")
    monkeypatch.setattr(ac, "list_markets", fail)
    response = client.get('/v1/markets', headers=_hdr())
    assert response.status_code == 503
    assert response.json['error']['code'] == 'upstream_unavailable'
    assert 'must-not-appear' not in response.get_data(as_text=True)


def test_catalog_outage_does_not_turn_market_names_into_upgrade_errors(client, monkeypatch):
    import requests
    from apiserver import appserver_client as ac
    def fail():
        raise requests.ConnectionError('catalog unavailable')
    monkeypatch.setattr(ac, 'market_name_map', fail)
    response = client.get('/v1/opportunities?market=S%26P%20500%20STOCKS', headers=_hdr())
    assert response.status_code == 503
    assert response.json['error']['code'] == 'upstream_unavailable'


def test_unsupported_window_cannot_starve_scoreable_rows_of_remaining_quota(client, monkeypatch):
    from apiserver import appserver_client as ac, cards, ml_quota
    monkeypatch.setattr(cards, 'market_today', lambda: datetime.date(2026, 9, 1))
    _patch_appsrv(monkeypatch)
    requests_seen = []
    grants = []
    monkeypatch.setattr(ml_quota, 'consume', lambda cust, n: grants.append(n) or min(n, 1))
    def score(market, items):
        requests_seen.extend(items)
        return [{'ml_score': 80, 'win_prob': .8, 'pred_return': 5, 'pred_mfe': 7}
                if 10 <= item['days_out'] <= 90 else None for item in items]
    monkeypatch.setattr(ac, 'ml_scores', score)
    body = {'market': '2', 'opportunities': [
        {'symbol': 'AAPL', 'date': '2026-09-01', 'days_out': days, 'direction': 'long'}
        for days in (1, 30)]}
    response = client.post('/v1/score', json=body, headers=_hdr())
    assert response.status_code == 200
    assert response.json['granted'] == 1
    assert response.json['scores'][0]['ml_score'] is None
    assert response.json['scores'][1]['ml_score'] == 80
    assert grants == [1] and [row['days_out'] for row in requests_seen] == [30]


@pytest.mark.parametrize('ineligible_date', ['2026-06-30', '2026-07-07'])
def test_ineligible_scoring_date_cannot_starve_valid_rows(client, monkeypatch, ineligible_date):
    from apiserver import appserver_client as ac, ml_quota
    _patch_appsrv(monkeypatch)
    requested = []
    monkeypatch.setattr(ml_quota, 'consume', lambda customer, n: requested.append(n) or min(n, 1))
    monkeypatch.setattr(ac, 'ml_scores', lambda market, items: [
        {'ml_score': 80, 'win_prob': .8, 'pred_return': 5, 'pred_mfe': 7}
        if item['date'] == '2026-07-06' else None for item in items])
    response = client.post('/v1/score', headers=_hdr(), json={'market': '2', 'opportunities': [
        {'symbol': 'AAPL', 'date': date, 'days_out': 30, 'direction': 'long'}
        for date in [ineligible_date, '2026-07-06']]})
    assert response.status_code == 200
    assert response.json['granted'] == 1 and requested == [1]
    assert response.json['scores'][1]['ml_score'] == 80
    note = response.json['scores'][0]['note']
    assert 'temporarily' not in note and 'daily ML limit' not in note


@pytest.mark.parametrize('offset,expected_grant', [(-1, 0), (0, 1), (5, 1), (6, 0)])
def test_scoring_date_eligibility_matches_engine_calendar_window(client, monkeypatch, offset, expected_grant):
    from apiserver import appserver_client as ac, ml_quota
    _patch_appsrv(monkeypatch)
    requested = []
    monkeypatch.setattr(ml_quota, 'consume', lambda customer, n: requested.append(n) or n)
    monkeypatch.setattr(ac, 'ml_scores', lambda market, items: [
        {'ml_score': 80, 'win_prob': .8, 'pred_return': 5, 'pred_mfe': 7} for item in items])
    date = (datetime.date(2026, 7, 1) + datetime.timedelta(days=offset)).isoformat()
    response = client.post('/v1/score', headers=_hdr(), json={'market': '2', 'opportunities': [
        {'symbol': 'AAPL', 'date': date, 'days_out': 30, 'direction': 'long'}]})
    assert response.status_code == 200 and 'requires' not in response.json
    assert response.json['granted'] == expected_grant
    assert requested == ([1] if expected_grant else [])


def test_all_unsupported_score_windows_do_not_reserve_or_claim_exhausted_quota(client, monkeypatch):
    from apiserver import ml_quota
    _patch_appsrv(monkeypatch)
    def unexpected(*args):
        pytest.fail('unsupported windows must not reserve quota')
    monkeypatch.setattr(ml_quota, 'consume', unexpected)
    response = client.post('/v1/score', headers=_hdr(), json={
        'market': '2', 'opportunities': [{'symbol': 'AAPL', 'date': '2026-09-01',
                                        'days_out': 1, 'direction': 'long'}]})
    assert response.status_code == 200
    assert response.json['granted'] == 0 and 'requires' not in response.json
    assert '10-90' in response.json['scores'][0]['note']


@pytest.mark.parametrize('path', ['/v1/opportunities?market=2', '/v1/opportunities/AAPL?market=2'])
def test_discovery_reserves_ml_only_for_supported_windows(client, monkeypatch, path):
    from apiserver import appserver_client as ac, ml_quota
    rows = [{**_opp(symbol='LONGHOLD'), 'days_out': 150, 'ml': None},
            {**_opp(symbol='SCOREABLE'), 'ml': None}]
    _patch_appsrv(monkeypatch, opportunities=lambda *a, **k: copy.deepcopy(rows),
                  opportunities_by_symbol=lambda *a, **k: copy.deepcopy(rows))
    monkeypatch.setattr(ac, '_win_rate_for_opp', lambda obj: .8)
    requested = []
    monkeypatch.setattr(ml_quota, 'consume', lambda cust, n: requested.append(n) or min(n, 1))
    monkeypatch.setattr(ac, 'ml_scores', lambda market, items: [
        {'ml_score': 80, 'win_prob': .8, 'pred_return': 5, 'pred_mfe': 7} for item in items])
    response = client.get(path, headers=_hdr())
    assert response.status_code == 200
    scores = {row['symbol']: row['ml'] for row in response.json['opportunities']}
    assert scores['LONGHOLD'] is None and scores['SCOREABLE']['ml_score'] == 80
    assert requested == [1]


@pytest.mark.parametrize("query", ['min_avg_return=1', 'min_median_return=1', 'min_sharpe=1', 'min_years=5'])
def test_unverified_scan_row_cannot_satisfy_an_evidence_filter(client, monkeypatch, query):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch, multi=[_opp()])
    monkeypatch.setattr(ac, "chart_stats_and_years", lambda *a, **k: (None, None))
    response = client.get(f'/v1/scan?{_WIN}&markets=2&{query}', headers=_hdr())
    assert response.status_code == 200
    assert response.json['count'] == 0
    assert response.json['evidence_failures'] == 1
    assert 'unavailable' in response.json['summary']


def test_browser_preflight_allows_supported_api_key_and_exposes_limits(app, monkeypatch):
    from apiserver import app as appmod
    monkeypatch.setattr(appmod, "CORS_ORIGINS", ["https://test.example"])
    response = app.test_client().options("/v1/scan", headers={
        "Origin": "https://test.example", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "X-API-Key"})
    assert response.status_code == 200
    assert "X-API-Key" in response.headers["Access-Control-Allow-Headers"]
    assert "Retry-After" in response.headers["Access-Control-Expose-Headers"]
    assert "X-RateLimit-Reset" in response.headers["Access-Control-Expose-Headers"]
    for origin in (None, "https://denied.example"):
        response = app.test_client().get("/healthz", headers={"Origin": origin} if origin else {})
        assert "Origin" in response.vary
        assert "Access-Control-Allow-Origin" not in response.headers


def test_authenticated_error_keeps_rate_headers(client, monkeypatch):
    from apiserver import auth
    monkeypatch.setattr(auth, "check_rate_limit", lambda cust: (True, {"X-RateLimit-Remaining": "17"}))
    response = client.get("/v1/scan?limit=invalid", headers=_hdr())
    assert response.status_code == 400
    assert response.headers.get("X-RateLimit-Remaining") == "17"


def test_primitive_return_filters_use_completed_evidence(client, monkeypatch):
    from apiserver import appserver_client as ac
    rows = [{**_opp(symbol="NEGATIVE"), "avg_profit_pct": 20, "win_rate": None},
            {**_opp(symbol="POSITIVE"), "avg_profit_pct": -20, "win_rate": None}]
    _patch_appsrv(monkeypatch, opportunities=lambda *a, **k: copy.deepcopy(rows))
    def enrich(obj):
        obj["avg_profit_pct"] = -3 if obj["symbol"] == "NEGATIVE" else 3
        return .5
    monkeypatch.setattr(ac, "_win_rate_for_opp", enrich)
    response = client.get("/v1/opportunities?market=2&min_avg_return=0", headers=_hdr())
    assert response.status_code == 200
    assert [row["symbol"] for row in response.json["opportunities"]] == ["POSITIVE"]


def test_primitive_capped_rows_do_not_publish_unverified_detector_statistics(client, monkeypatch):
    from apiserver import appserver_client as ac
    rows = [_opp(symbol="FIRST"), _opp(symbol="CAPPED")]
    _patch_appsrv(monkeypatch, opportunities=lambda *a, **k: copy.deepcopy(rows))
    monkeypatch.setattr(ac, "MAX_WIN_RATE_ENRICH", 1)
    monkeypatch.setattr(ac, "_win_rate_for_opp", lambda obj: .5)
    response = client.get("/v1/opportunities?market=2&limit=2", headers=_hdr())
    assert response.json["enrichment_capped"] is True
    tail = response.json["opportunities"][1]
    assert tail["symbol"] == "CAPPED" and tail["evidence_status"] == "not_evaluated"
    assert all(tail[field] is None for field in (
        "win_rate", "sharpe_ratio", "avg_profit_pct", "median_profit_pct", "years_tested"))


@pytest.mark.parametrize("field,value", [
    ("symbol", ["AAPL"]), ("symbol", "AAPL/other"), ("symbol", 12),
    ("date", "2026-02-30"), ("date", "2026-9-1"), ("date", {"day": 1}),
    ("days_out", 20.9), ("days_out", True), ("days_out", float("inf")),
    ("days_out", 0), ("days_out", -1), ("days_out", 368), ("direction", " "),
])
def test_score_invalid_identity_never_reserves_quota(client, monkeypatch, field, value):
    from apiserver import ml_quota
    _patch_appsrv(monkeypatch)
    def forbidden(*args):
        pytest.fail("invalid scoring request reserved quota")
    monkeypatch.setattr(ml_quota, "consume", forbidden)
    item = {"symbol": "AAPL", "date": "2026-09-01", "days_out": 30, "direction": "long"}
    item[field] = value
    response = client.post("/v1/score", json={"opportunities": [item]}, headers=_hdr())
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_request"


def test_score_refuses_an_item_from_a_different_market(client, monkeypatch):
    _patch_appsrv(monkeypatch)
    response = client.post("/v1/score", headers=_hdr(), json={"market": "2", "opportunities": [
        {"symbol": "GLD", "date": "2026-09-01", "days_out": 30, "direction": "long", "market": "11"}]})
    assert response.status_code == 400
    assert "batch market" in response.get_json()["error"]["message"]


def test_score_accepts_numeric_zero_market_without_replacing_it(client, monkeypatch):
    from apiserver import appserver_client as ac, cards, ml_quota
    monkeypatch.setattr(cards, 'market_today', lambda: datetime.date(2026, 9, 1))
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ml_quota, "consume", lambda customer, n: n)
    called = []
    monkeypatch.setattr(ac, "ml_scores", lambda market, items: called.append((market, items)) or [])
    response = client.post("/v1/score", headers=_hdr(), json={"market": 0, "opportunities": [
        {"symbol": "aapl", "date": "2026-09-01", "days_out": 30, "direction": "long"}]})
    assert response.status_code == 200
    assert called[0][0] == "0"
    assert called[0][1][0]["symbol"] == "AAPL"


@pytest.mark.parametrize("query", [
    "min_win_rate=nan", "min_win_rate=-0.1", "min_win_rate=oops",
    "min_avg_return=nan", "min_sharpe=inf", "min_median_return=oops",
    "min_days=2.5", "min_days=-1", "max_days=0", "min_days=30&max_days=10",
    "min_years=oops", "min_years=-1", "limit=oops", "limit=-1",
])
def test_invalid_scan_filters_do_not_silently_change_the_question(client, monkeypatch, query):
    _patch_appsrv(monkeypatch, opportunities_multi=lambda *a, **k: [])
    response = client.get(f"/v1/scan?markets=2&{query}", headers=_hdr())
    assert response.status_code == 400


def test_all_market_calendar_helpers_share_the_market_day(monkeypatch):
    import datetime
    from apiserver import cards, routes
    monkeypatch.setattr(cards, "market_today", lambda: datetime.date(2024, 12, 31))
    assert routes._today() == "2024-12-31"
    assert routes._resolve_window("now")[0] == datetime.date(2024, 12, 31)
    assert routes._chart_years("pe", 5) == "pe0-5"
    assert routes._last_trading_day() == datetime.date(2024, 12, 31)
    assert routes._resolve_period("year_end", False, "2024-12-31", 30) == ("2024-12-31", 1)


def test_february_preset_and_reverse_cover_leap_day(monkeypatch):
    import datetime
    from apiserver import cards, routes
    monkeypatch.setattr(cards, "market_today", lambda: datetime.date(2028, 2, 20))
    assert routes._resolve_period("feb", False, "2028-02-20", 30) == ("2028-02-01", 29)
    assert routes._resolve_period("mar", True, "2028-02-20", 30) == ("2028-04-01", 334)


def test_cross_year_reverse_is_the_remaining_part_of_the_annual_cycle(monkeypatch):
    import datetime
    from apiserver import cards, routes
    monkeypatch.setattr(cards, "market_today", lambda: datetime.date(2026, 9, 7))
    assert routes._resolve_period("winter", True, "2026-09-07", 30) == ("2027-03-21", 276)


def test_scan_return_filters_use_the_same_evidence_as_the_card(client, monkeypatch):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch, multi=[_opp()])
    entries = [{"year": y, "pct": "-4,1,-6", "completed": True} for y in range(2016, 2026)]
    monkeypatch.setattr(ac, "chart_stats_and_years", lambda *a, **k: (
        {"Avg Profit - All": -4, "Median Profit": -4, "Sharpe Ratio": -1,
         "Trade Dir": "long", "Percent Profitable": 0}, entries))
    response = client.get(f"/v1/scan?{_WIN}&markets=2&min_avg_return=2", headers=_hdr())
    assert response.status_code == 200
    assert response.get_json()["opportunities"] == []


def test_scan_reranks_verified_candidates_before_applying_return_limit(client, monkeypatch):
    from apiserver import appserver_client as ac
    first, second = _opp(symbol="OLD"), _opp(symbol="BEST")
    first["sharpe_ratio"], second["sharpe_ratio"] = 5, 1
    _mock_card_chain(monkeypatch, multi=[first, second])
    def receipts(market, symbol, *args, **kwargs):
        return ({"Trade Dir": "long", "Sharpe Ratio": -1 if symbol == "OLD" else 2}, list(_ENTRIES))
    monkeypatch.setattr(ac, "chart_stats_and_years", receipts)
    response = client.get(f"/v1/scan?{_WIN}&markets=2&limit=1", headers=_hdr())
    assert response.status_code == 200
    assert response.get_json()["opportunities"][0]["symbol"] == "BEST"


@pytest.mark.parametrize("ranking", ["sharpe", "edge", "ml"])
def test_scan_only_charges_ml_scores_returned_to_the_customer(client, monkeypatch, ranking):
    from apiserver import appserver_client as ac, ml_quota
    _mock_card_chain(monkeypatch, multi=[_opp(symbol="AAPL"), _opp(symbol="MSFT")])
    budget = {"used": 0}
    def consume(customer, n):
        budget["used"] += n
        return n
    def refund(customer, n):
        budget["used"] -= n
    monkeypatch.setattr(ml_quota, "consume", consume)
    monkeypatch.setattr(ml_quota, "refund", refund)
    monkeypatch.setattr(ac, "ml_scores", lambda market, items: [
        {"ml_score": 80, "win_prob": .8, "pred_return": 5, "pred_mfe": 7} for _ in items])
    response = client.get(f"/v1/scan?{_WIN}&markets=2&limit=1&rank_by={ranking}", headers=_hdr())
    assert response.status_code == 200
    assert response.get_json()["count"] == 1
    assert budget["used"] == 1


def test_one_day_card_has_no_full_year_trend_summary(client, monkeypatch):
    curve = [{"date": f"2026-09-{d:02}", "index": d * 3} for d in range(1, 31)]
    _mock_card_chain(monkeypatch, curve=curve)
    response = client.get("/v1/analyze/AAPL?market=2&entry_date=2026-09-01&days_out=1", headers=_hdr())
    assert response.status_code == 200
    assert response.get_json()["card"]["receipts"]["curve_summary"] is None


@pytest.mark.parametrize("window", ["period=sep", "entry_date=2026-09-01&days_out=13"])
@pytest.mark.parametrize("years", [1, 3, 99])
def test_pinned_analysis_bypasses_detection_and_preserves_exact_window(client, monkeypatch, window, years):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch, by_symbol=[_opp()])
    def unexpected(*args, **kwargs):
        raise AssertionError("exact research must not query the detection grid")
    monkeypatch.setattr(ac, "opportunities_by_symbol", unexpected)
    response = client.get(f"/v1/analyze/aapl?market=2&{window}&years={years}&direction=short", headers=_hdr())
    assert response.status_code == 200
    body = response.get_json()
    assert body["card"]["symbol"] == "AAPL"
    assert body["card"]["setup"]["hold_days"] == (30 if window.startswith("period") else 13)
    assert body["card"]["stats"]["years"] == str(years)
    assert body["card"]["direction"] == "short"
    assert body["other_setups"] == []


@pytest.mark.parametrize("query", [
    "period=sep&days_out=oops", "period=sep&years=oops", "entry_date=2026-09-01&days_out=0",
    "entry_date=2026-9-1", "entry_date=2026-02-30", "days_out=30",
])
def test_invalid_analysis_window_is_rejected_instead_of_silently_defaulting(client, monkeypatch, query):
    _mock_card_chain(monkeypatch, by_symbol=[_opp()])
    response = client.get(f"/v1/analyze/AAPL?market=2&{query}", headers=_hdr())
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_request"


def test_daily_pick_source_failure_returns_503_json(client, monkeypatch):
    from apiserver import appserver_client

    def unavailable():
        raise appserver_client.FeaturedHistoryUnavailable("missing")

    monkeypatch.setattr(appserver_client, "daily_pick_raw", unavailable)
    response = client.get("/v1/daily-pick", headers=_hdr())
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "daily_pick_unavailable"


# --- auth ------------------------------------------------------------------------

def test_missing_key_is_401(app, monkeypatch):
    from apiserver import auth, scan_cache
    cache_calls = {"count": 0}

    def cache_spy(*_args, **_kwargs):
        cache_calls["count"] += 1
        raise AssertionError("unauthenticated request reached shared scan cache")

    monkeypatch.setattr(auth, "resolve_customer", lambda key: None)
    monkeypatch.setattr(scan_cache, "get_or_build", cache_spy)
    r = app.test_client().get("/v1/scan")
    assert r.status_code == 401
    assert cache_calls["count"] == 0


# --- the band, at the HTTP layer -------------------------------------------------

def test_out_of_band_combo_is_400_with_valid_range(client, monkeypatch):
    _patch_appsrv(monkeypatch)
    r = client.get("/v1/opportunities?market=2&years=20&min_winning_years=9", headers=_hdr())
    assert r.status_code == 400
    body = r.get_json()
    msg = body["error"]["message"]
    assert "17" in msg and "20" in msg            # the valid range for S&P @20y


def test_default_min_winning_years_scales_and_passes(client, monkeypatch):
    # bare years=20 (no min_winning_years) must NOT 400 - it defaults to ~90% (20-18, in band).
    _patch_appsrv(monkeypatch, opportunities=lambda *a, **k: [])
    r = client.get("/v1/opportunities?market=2&years=20", headers=_hdr())
    assert r.status_code == 200
    assert r.get_json()["disclaimer"]             # pattern-bearing -> carries the disclaimer


def test_symbol_path_unsupported_market_is_400(client, monkeypatch):
    _patch_appsrv(monkeypatch)
    r = client.get("/v1/opportunities/AAPL?market=11", headers=_hdr())   # ETFs: no per-symbol grid
    assert r.status_code == 400
    assert "find_best_opportunities" in r.get_json()["error"]["message"]


# --- educational-only: the disclaimer on every pattern-bearing response ------------

def test_scan_carries_disclaimer_and_echoes_view(client, monkeypatch):
    _patch_appsrv(monkeypatch, opportunities_multi=lambda *a, **k: [])
    r = client.get("/v1/scan?view=table", headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    assert body["disclaimer"]
    assert body["view"] == "table"                # the view param plumbs through


def test_opportunities_carries_disclaimer(client, monkeypatch):
    _patch_appsrv(monkeypatch, opportunities=lambda *a, **k: [])
    r = client.get("/v1/opportunities?market=2", headers=_hdr())
    assert r.get_json()["disclaimer"]


def test_patterns_carries_disclaimer(client, monkeypatch):
    _patch_appsrv(monkeypatch,
                  pattern_stats=lambda *a, **k: {"symbol": "AAPL", "market": "2",
                                                 "win_rate": 0.8, "stats": {}})
    r = client.get("/v1/patterns/2/AAPL", headers=_hdr())
    assert r.status_code == 200
    assert r.get_json()["disclaimer"]


def test_seasonal_chart_carries_disclaimer(client, monkeypatch):
    _patch_appsrv(monkeypatch,
                  seasonal_chart=lambda *a, **k: {"symbol": "AAPL", "market": "2",
                                                  "seasonal_curve": [], "per_year_bars": [], "stats": {}})
    r = client.get("/v1/seasonal-chart?market=2&symbol=AAPL", headers=_hdr())
    assert r.status_code == 200
    assert r.get_json()["disclaimer"]


def test_track_record_carries_disclaimer(client, monkeypatch):
    _patch_appsrv(monkeypatch, track_record=lambda *a, **k: {"summary": {"count": 5}, "picks": []})
    r = client.get("/v1/daily-pick/track-record", headers=_hdr())
    assert r.status_code == 200
    assert r.get_json()["disclaimer"]


def test_health_exposes_storm_breaker_canary(client, monkeypatch):
    monkeypatch.setattr("apiserver.app.storm_breaker_active", lambda: False)
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json()["storm_breaker_active"] is False
    assert "Server-Timing" in response.headers


def test_health_fails_while_storm_breaker_is_active(client, monkeypatch):
    monkeypatch.setattr("apiserver.app.storm_breaker_active", lambda: True)
    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.get_json()["storm_breaker_active"] is True


def test_markets_has_no_disclaimer_but_has_pattern_detection(client, monkeypatch):
    _patch_appsrv(monkeypatch,
                  list_markets=lambda: [{"id": "2", "name": "S&P 500 STOCKS"},
                                        {"id": "4", "name": "WILSHIRE 5000"}])
    r = client.get("/v1/markets", headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    assert "disclaimer" not in body               # catalog endpoint - no signal, no disclaimer
    m2 = next(m for m in body["markets"] if m["id"] == "2")
    assert m2["pattern_detection"]["by_symbol_detection"] is True


# ============================ card-building endpoint tests ============================
# These mock the appserver card-build chain so a real PatternCard flows through the route.

_STATS = {"Percent Profitable": "90%", "Sharpe Ratio": "1.5", "Avg Profit - All": "5%",
          "Median Profit": "3%", "Std Dev": "3.40%", "Annualized Return": "4%",
          "Cumulative Return": "50%", "Sharpe Ratio2": "1.80"}
_ENTRIES = ([{"year": 2015 + i, "pct": "4.00,6.00,-1.00"} for i in range(9)]
            + [{"year": 2024, "pct": "-3.00,2.00,-5.00"}])


def _opp(win_rate=0.9, symbol="AAPL", market="2", direction="long", entry="2026-07-01"):
    return {"symbol": symbol, "market": market, "direction": direction, "entry_date": entry,
            "days_out": 21, "sharpe_ratio": 1.5, "avg_profit_pct": 5.0,
            "median_profit_pct": 3.0, "win_rate": win_rate, "years": "10"}


def _mock_card_chain(monkeypatch, multi=None, by_symbol=None, curve=None, entries=None):
    from apiserver import appserver_client as ac
    monkeypatch.setattr(ac, "market_name_map",
                        lambda: {"2": "S&P 500 STOCKS", "4": "WILSHIRE 5000", "0": "DOW 30 STOCKS",
                                 "7": "FUTURES & COMMODITIES", "11": "ETFs"})
    receipt_rows = _ENTRIES if entries is None else entries
    monkeypatch.setattr(ac, "chart_stats_and_years", lambda *a, **k: (dict(_STATS), list(receipt_rows)))
    monkeypatch.setattr(ac, "_seasonal_curve", lambda *a, **k: list(curve or []))
    monkeypatch.setattr(ac, "_win_rate_for_opp", lambda o: 0.9)
    if multi is not None:
        monkeypatch.setattr(ac, "opportunities_multi", lambda *a, **k: list(multi))
    if by_symbol is not None:
        monkeypatch.setattr(ac, "opportunities_by_symbol", lambda *a, **k: list(by_symbol))


_WIN = "window=2026-06-01..2026-12-31"   # an explicit range that contains the opp entry_date


def test_scan_card_carries_extend_research_and_timing(client, monkeypatch):
    _mock_card_chain(monkeypatch, multi=[_opp()])
    r = client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    assert r.status_code == 200
    card = r.get_json()["opportunities"][0]
    assert "extend_research" in card and card["setup"]["timing"] is not None
    assert card["bias"] == "bullish"
    assert r.headers["X-TW-Scan-Cache"] == "BYPASS"
    assert "scan-cache" in r.headers["Server-Timing"]


def test_scan_evidence_view_enriches_only_winner_with_chart(client, monkeypatch):
    curve = [
        {"date": "2026-07-01", "index": 40.0},
        {"date": "2026-07-02", "index": 41.0},
    ]
    _mock_card_chain(
        monkeypatch,
        multi=[_opp(symbol="WIN"), _opp(symbol="RUN", win_rate=0.8)],
        curve=curve,
    )
    r = client.get(
        f"/v1/scan?{_WIN}&markets=2&limit=2&view=evidence&include=chart",
        headers=_hdr(),
    )
    assert r.status_code == 200
    cards = r.get_json()["opportunities"]
    assert "chart" in cards[0]
    assert cards[0]["chart"]["trend_chart"] == curve
    assert "per_year" in cards[0]["receipts"]
    assert "chart" not in cards[1]
    assert "per_year" not in cards[1]["receipts"]
    assert cards[0]["wave_viewer"]["pattern"]["symbol"] == "WIN"


def test_default_scan_verifies_candidate_pool_before_return_limit(client, monkeypatch):
    from apiserver import appserver_client as ac
    rows = [_opp(symbol=f"SYM{i}") for i in range(10)]
    chart_calls = {"count": 0}
    _mock_card_chain(monkeypatch, multi=rows)

    def receipts(*_args, **_kwargs):
        chart_calls["count"] += 1
        return dict(_STATS), list(_ENTRIES)

    monkeypatch.setattr(ac, "chart_stats_and_years", receipts)
    response = client.get(
        f"/v1/scan?{_WIN}&markets=2&limit=5&view=decision", headers=_hdr()
    )
    assert response.status_code == 200
    assert response.get_json()["count"] == 5
    assert chart_calls["count"] == 10


def test_shared_core_reused_across_users_but_ml_is_metered_per_request(app, monkeypatch):
    from apiserver import appserver_client as ac, auth, ml_quota, scan_cache
    rows = [_opp(symbol=f"SYM{i}") for i in range(5)]
    counts = {"opp": 0, "chart": 0}
    metered_users = []
    stored = {}

    monkeypatch.setattr(auth, "resolve_customer", lambda key: {
        **_CUSTOMER, "user_id": key,
    })
    monkeypatch.setattr(auth, "check_rate_limit", lambda cust: (True, {}))
    monkeypatch.setattr(auth, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(ml_quota, "remaining", lambda cust: None)
    monkeypatch.setattr(ml_quota, "refund", lambda cust, n=1: None)

    def consume(customer, n=1):
        metered_users.append(customer["user_id"])
        return n

    monkeypatch.setattr(ml_quota, "consume", consume)

    def opportunities(*_args, **_kwargs):
        counts["opp"] += 1
        return list(rows)

    def receipts(*_args, **_kwargs):
        counts["chart"] += 1
        return dict(_STATS), list(_ENTRIES)

    def memory_cache(key, builder):
        if key not in stored:
            built = builder()
            stored[key] = copy.deepcopy(built.value)
            status = "MISS"
        else:
            status = "HIT"
        return scan_cache.CacheResult(copy.deepcopy(stored[key]), status)

    monkeypatch.setattr(ac, "market_name_map", lambda: {"2": "S&P 500 STOCKS"})
    monkeypatch.setattr(ac, "opportunities_multi", opportunities)
    monkeypatch.setattr(ac, "chart_stats_and_years", receipts)
    monkeypatch.setattr(ac, "_seasonal_curve", lambda *_a, **_k: [])
    monkeypatch.setattr(ac, "ml_scores", lambda _market, items: [
        {"ml_score": 80, "win_prob": 0.8, "pred_return": 5.0, "pred_mfe": 7.0}
        for _ in items
    ])
    monkeypatch.setattr(scan_cache, "get_or_build", memory_cache)

    test_client = app.test_client()
    one = test_client.get(
        f"/v1/scan?{_WIN}&markets=2&limit=5",
        headers={"Authorization": "Bearer user-one"},
    )
    two = test_client.get(
        f"/v1/scan?{_WIN}&markets=2&limit=5",
        headers={"Authorization": "Bearer user-two"},
    )
    assert (one.status_code, two.status_code) == (200, 200)
    assert (one.headers["X-TW-Scan-Cache"], two.headers["X-TW-Scan-Cache"]) == (
        "MISS", "HIT"
    )
    assert counts == {"opp": 1, "chart": 5}
    assert metered_users == ["user-one", "user-two"]


def test_scan_cache_boundary_drops_prices_private_fields_and_ml(client, monkeypatch):
    from apiserver import appserver_client as ac, scan_cache
    unsafe = _opp()
    unsafe.update(price=123.45, _private="internal", ml={"win_prob": 0.99})
    captured = {}

    monkeypatch.setattr(ac, "market_name_map", lambda: {"2": "S&P 500 STOCKS"})
    monkeypatch.setattr(ac, "opportunities_multi", lambda *_a, **_k: [unsafe])
    monkeypatch.setattr(ac, "chart_stats_and_years", lambda *_a, **_k: (
        {**_STATS, "52W High": 999.0},
        [{"year": 2025, "pct": "5.0,6.0,-1.0", "price": 456.78}],
    ))
    monkeypatch.setattr(ac, "_seasonal_curve", lambda *_a, **_k: [])

    def inspect(_key, builder):
        built = builder()
        captured.update(copy.deepcopy(built.value))
        return scan_cache.CacheResult(built.value, "MISS")

    monkeypatch.setattr(scan_cache, "get_or_build", inspect)
    response = client.get(
        f"/v1/scan?{_WIN}&markets=2&limit=1", headers=_hdr()
    )
    assert response.status_code == 200
    record = captured["candidates"][0]
    assert "price" not in record["opp"] and "_private" not in record["opp"]
    assert record["opp"]["ml"] is None
    assert "52W High" not in record["stats"]
    assert set(record["chart_entries"][0]) == {"year", "pct"}


def test_partial_receipt_failure_is_never_published(client, monkeypatch):
    from apiserver import appserver_client as ac, scan_cache
    _mock_card_chain(monkeypatch, multi=[_opp()])
    monkeypatch.setattr(ac, "chart_stats_and_years", lambda *_a, **_k: (None, None))
    captured = {}

    def inspect(_key, builder):
        built = builder()
        captured["cacheable"] = built.cacheable
        return scan_cache.CacheResult(built.value, "BYPASS")

    monkeypatch.setattr(scan_cache, "get_or_build", inspect)
    response = client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    assert response.status_code == 200
    assert captured["cacheable"] is False


def test_partial_market_failure_is_explicit_and_never_published(client, monkeypatch):
    from apiserver import appserver_client as ac, scan_cache
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(
        ac, "opportunities_multi", lambda *_a, **_k: ([_opp()], ["4"])
    )
    captured = {}

    def inspect(_key, builder):
        built = builder()
        captured["cacheable"] = built.cacheable
        return scan_cache.CacheResult(built.value, "BYPASS")

    monkeypatch.setattr(scan_cache, "get_or_build", inspect)
    response = client.get(f"/v1/scan?{_WIN}&markets=2,4", headers=_hdr())
    assert response.status_code == 200
    body = response.get_json()
    assert body["market_failures"] == ["4"]
    assert "omitted" in body["summary"].lower()
    assert captured["cacheable"] is False


def test_scan_busy_is_retryable_json_503(client, monkeypatch):
    from apiserver import appserver_client as ac, scan_cache
    monkeypatch.setattr(ac, "market_name_map", lambda: {"2": "S&P 500 STOCKS"})
    monkeypatch.setattr(
        scan_cache, "get_or_build",
        lambda *_a, **_k: (_ for _ in ()).throw(scan_cache.ScanBuildBusy()),
    )
    response = client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "scan_busy"
    assert response.headers["Retry-After"] == "1"


def test_scan_no_signal_card_omits_order_ticket(client, monkeypatch):
    weak = ([{"year": 2015 + i, "pct": "4.00,6.00,-1.00"} for i in range(3)]
            + [{"year": 2018 + i, "pct": "-3.00,2.00,-5.00"} for i in range(7)])
    _mock_card_chain(monkeypatch, multi=[_opp(win_rate=0.30)], entries=weak)
    r = client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    card = r.get_json()["opportunities"][0]
    assert card["bias"] == "neutral"
    assert "order_ticket" not in card["next_step"]


def test_scan_lookback_note_for_out_of_band_markets(client, monkeypatch):
    # years=20, min_winning_years=16: out of band for S&P(floor 17) AND Wilshire(floor 18).
    _mock_card_chain(monkeypatch, multi=[])
    r = client.get(f"/v1/scan?markets=2,4&years=20&min_winning_years=16&{_WIN}", headers=_hdr())
    assert r.status_code == 200
    note = r.get_json().get("lookback_note")
    assert note and "S&P 500 STOCKS" in note and "WILSHIRE 5000" in note


def test_scan_pe_position_mode_rejected(client, monkeypatch):
    _mock_card_chain(monkeypatch, multi=[])
    r = client.get("/v1/scan?pe_cycle=pe2", headers=_hdr())
    assert r.status_code == 400


def test_analyze_carries_disclaimer_and_extend_research(client, monkeypatch):
    _mock_card_chain(monkeypatch, by_symbol=[_opp()])
    r = client.get("/v1/analyze/AAPL?market=2", headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    assert body["disclaimer"] and body["view"] == "full"
    assert "extend_research" in body["card"]


def test_analyze_custom_lookback_uses_matching_symbol_detection_band(client, monkeypatch):
    from apiserver import appserver_client as ac

    seen = {}
    _mock_card_chain(monkeypatch, by_symbol=[_opp()])

    def by_symbol(market, symbol, **kwargs):
        seen.update(market=market, symbol=symbol, **kwargs)
        return [_opp()]

    monkeypatch.setattr(ac, "opportunities_by_symbol", by_symbol)

    response = client.get("/v1/analyze/AAPL?market=2&years=16", headers=_hdr())

    assert response.status_code == 200
    assert seen["year1"] == "16"
    assert seen["year2"] == "14"
    assert response.get_json()["card"]["stats"]["years"] == "16"


def test_analyze_etf_uses_market_scan_instead_of_rejecting_symbol(client, monkeypatch):
    """TW-TASK-0014 item 1: ETFs have no per-symbol grid; analyze must answer from the scan."""
    from apiserver import appserver_client as ac

    seen = {}
    _mock_card_chain(monkeypatch)

    def by_symbol(*a, **k):
        raise AssertionError("ETF analysis must not call the per-symbol grid")

    def scan(market, entry_date, **kwargs):
        seen.update(market=market, **kwargs)
        return [_opp(symbol="SPY", market="11"), _opp(symbol="QQQ", market="11")]

    monkeypatch.setattr(ac, "opportunities_by_symbol", by_symbol)
    monkeypatch.setattr(ac, "opportunities", scan)

    response = client.get("/v1/analyze/SPY?market=11", headers=_hdr())

    assert response.status_code == 200, response.get_json()
    assert seen["market"] == "11"
    assert response.get_json()["card"]["symbol"] == "SPY"


def test_analyze_etf_without_setup_today_explains_how_to_pin_a_window(client, monkeypatch):
    from apiserver import appserver_client as ac

    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "opportunities", lambda *a, **k: [_opp(symbol="QQQ", market="11")])

    response = client.get("/v1/analyze/GLD?market=11", headers=_hdr())

    assert response.status_code == 404
    message = response.get_json()["error"]["message"]
    assert "entry_date" in message and "period" in message


def test_analyze_stock_still_uses_per_symbol_grid(client, monkeypatch):
    from apiserver import appserver_client as ac

    _mock_card_chain(monkeypatch, by_symbol=[_opp()])
    monkeypatch.setattr(ac, "opportunities",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("scan not expected")))

    response = client.get("/v1/analyze/AAPL?market=2", headers=_hdr())

    assert response.status_code == 200


def test_analyze_adds_buy_hold_benchmark_over_same_years(client, monkeypatch):
    """TW-TASK-0014 item 2."""
    from apiserver import appserver_client as ac

    calls = []
    _mock_card_chain(monkeypatch, by_symbol=[_opp()])

    def chart(market, symbol, entry, days, years, direction=None):
        calls.append((entry, days, years, direction))
        if entry == "2026-01-01":
            return {}, [{"year": 2015 + i, "pct": "10.00,12.00,-3.00"} for i in range(10)]
        return dict(_STATS), list(_ENTRIES)

    monkeypatch.setattr(ac, "chart_stats_and_years", chart)

    response = client.get("/v1/analyze/AAPL?market=2", headers=_hdr())

    assert response.status_code == 200
    benchmark = response.get_json()["card"]["benchmark"]
    assert ("2026-01-01", 366, "10", "long") in calls
    assert benchmark["years_compared"] == 10
    assert benchmark["beats_buy_hold"] is False
    table = client.get("/v1/analyze/AAPL?market=2&view=table", headers=_hdr()).get_json()["card"]
    assert table["beats_buy_hold"] is False


def test_analyze_without_buy_hold_history_keeps_card(client, monkeypatch):
    from apiserver import appserver_client as ac

    _mock_card_chain(monkeypatch, by_symbol=[_opp()])

    def chart(market, symbol, entry, days, years, direction=None):
        if entry == "2026-01-01":
            return None, None
        return dict(_STATS), list(_ENTRIES)

    monkeypatch.setattr(ac, "chart_stats_and_years", chart)

    response = client.get("/v1/analyze/AAPL?market=2", headers=_hdr())

    assert response.status_code == 200
    assert "benchmark" not in response.get_json()["card"]


def test_compare_measures_symbols_on_one_shared_window(client, monkeypatch):
    """TW-TASK-0014 item 3."""
    from apiserver import appserver_client as ac

    calls = []
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "resolve_market_for_symbol", lambda sym, scope: ["2"])

    def chart(market, symbol, entry, days, years, direction=None):
        calls.append((symbol, entry, days, years, direction))
        first = 2019 if symbol == "NVDA" else 2011
        return {}, [{"year": y, "pct": "4.00,6.00,-2.00", "price": "1,1"} for y in range(first, 2026)]

    monkeypatch.setattr(ac, "chart_stats_and_years", chart)

    response = client.get("/v1/compare?symbols=NVDA,PG&entry_date=2026-09-28&days_out=294"
                          "&years=10&direction=long", headers=_hdr())

    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body["setup"] == {"entry_date": "2026-09-28", "days_out": 294, "years": "10",
                             "direction": "long"}
    assert body["years_used"] == 7 and body["common_years"][0] == 2019
    assert ("PG", "2026-09-28", 294, "10", "long") in calls
    assert ("PG", "2026-01-01", 366, "10", "long") in calls        # same-years buy-and-hold
    assert all(r["metrics"]["sample_years"] == 7 for r in body["rows"])
    assert body["disclaimer"]


@pytest.mark.parametrize("query", [
    "symbols=AAPL&entry_date=2026-09-28&days_out=30",
    "symbols=AAPL,AAPL&entry_date=2026-09-28&days_out=30",
    "symbols=AAPL,MSFT",
])
def test_compare_rejects_ambiguous_requests(client, monkeypatch, query):
    _mock_card_chain(monkeypatch)
    response = client.get("/v1/compare?" + query, headers=_hdr())
    assert response.status_code == 400


def test_compare_upstream_failure_is_retryable_not_a_wrong_answer(client, monkeypatch):
    from apiserver import appserver_client as ac

    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "resolve_market_for_symbol", lambda sym, scope: ["2"])
    monkeypatch.setattr(ac, "chart_stats_and_years", lambda *a, **k: (None, None))
    response = client.get("/v1/compare?symbols=AAPL,MSFT&period=q4", headers=_hdr())
    assert response.status_code == 503


def test_basket_scenarios_measure_weights_on_one_start_date(client, monkeypatch):
    """TW-TASK-0014 item 4."""
    from apiserver import appserver_client as ac

    calls = []
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "resolve_market_for_symbol",
                        lambda sym, scope: ["11"] if sym == "SPY" else ["2"])

    def chart(market, symbol, entry, days, years, direction=None, completed_years=None):
        calls.append((symbol, market, entry, days, years, direction, completed_years))
        return {}, [{"year": y, "pct": "10.00,12.00,-2.00", "price": "1,1"} for y in range(2016, 2026)]

    monkeypatch.setattr(ac, "chart_stats_and_years", chart)

    response = client.post("/v1/basket-scenarios", headers=_hdr(), json={
        "basket": [{"symbol": "PG", "weight_pct": 3}, {"symbol": "NVDA", "weight_pct": 1}],
        "start_date": "2026-09-28", "end_date": "2027-07-18", "years": 10, "pe_cycle": "pe",
        "benchmark": "SPY"})

    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body["settings"]["weights_normalized_to_100"] is True
    assert [b["weight_pct"] for b in body["basket"]] == [75.0, 25.0]
    assert ("PG", "2", "2026-09-28", 294, "pe2-10", "long", 10) in calls
    assert ("SPY", "11", "2026-09-28", 294, "pe2-10", "long", 10) in calls
    horizon = body["horizons"][0]
    assert horizon["key"] == "custom" and horizon["mean_change_pct"] == 10.0
    assert horizon["benchmark"]["symbol"] == "SPY" and horizon["summary"]


@pytest.mark.parametrize("entry", [
    {"symbol": "PG", "amount": 25000},
    {"symbol": "PG", "shares": 10, "weight_pct": 50},
    {"symbol": "PG", "weight_pct": 50, "cost_basis": 100},
])
def test_basket_scenarios_refuse_holdings_and_money(client, monkeypatch, entry):
    """Educational-only policy 2026-06-08: never ingest holdings, share counts or dollars."""
    _mock_card_chain(monkeypatch)
    response = client.post("/v1/basket-scenarios", headers=_hdr(), json={"basket": [entry]})
    assert response.status_code == 400


def test_basket_scenarios_reject_long_custom_horizon(client, monkeypatch):
    _mock_card_chain(monkeypatch)
    response = client.post("/v1/basket-scenarios", headers=_hdr(), json={
        "basket": [{"symbol": "PG", "weight_pct": 100}], "start_date": "2026-01-01",
        "end_date": "2027-06-01"})
    assert response.status_code == 400


def test_analyze_defaults_to_the_best_setup_not_yet_passed(client, monkeypatch):
    """TW-TASK-0014 item 6: every Big 7 best window had already passed ('from today' mode)."""
    passed = dict(_opp(entry="2026-05-13"), sharpe_ratio=3.0)          # market day 2026-07-01
    upcoming = dict(_opp(entry="2026-09-28"), sharpe_ratio=1.0)
    _mock_card_chain(monkeypatch, by_symbol=[passed, upcoming])

    body = client.get("/v1/analyze/AAPL?market=2", headers=_hdr()).get_json()
    assert body["card"]["setup"]["entry_date"] == "2026-09-28"
    assert body["card"]["timing_mode"] == "next" and "next_occurrence" not in body["card"]

    best = client.get("/v1/analyze/AAPL?market=2&timing=best", headers=_hdr()).get_json()
    assert best["card"]["setup"]["entry_date"] == "2026-05-13"


def test_analyze_keeps_a_setup_inside_its_entry_window():
    from apiserver import routes

    ranked = [_opp(entry="2026-06-28"), _opp(entry="2026-09-01")]       # 3 days before 07-01
    best, nxt = routes._pick_by_timing(ranked, "next")
    assert best["entry_date"] == "2026-06-28" and nxt is None


def test_analyze_names_the_next_occurrence_when_all_passed(client, monkeypatch):
    _mock_card_chain(monkeypatch, by_symbol=[_opp(entry="2026-05-13"), _opp(entry="2026-06-20")])
    card = client.get("/v1/analyze/AAPL?market=2", headers=_hdr()).get_json()["card"]
    assert card["next_occurrence"]["entry_date"] == "2027-05-13"
    assert card["next_occurrence"]["exit_date"] == "2027-06-02"          # 21-day hold
    assert card["next_occurrence"]["days_to_entry"] == 316
    row = client.get("/v1/analyze/AAPL?market=2&view=table", headers=_hdr()).get_json()["card"]
    assert row["next_entry_date"] == "2027-05-13"


def test_analyze_searches_the_full_list_when_the_top_slice_has_passed(client, monkeypatch):
    """Live 2026-09-28: AAPL's top-10% patterns were all May-July; later ones were deeper."""
    from apiserver import appserver_client as ac

    calls = []
    _mock_card_chain(monkeypatch)

    def by_symbol(market, symbol, **kw):
        calls.append(kw)
        if kw.get("top_pct") == 100:
            assert kw.get("enrich_win_rate") is False          # never enrich hundreds of rows
            return [dict(_opp(entry="2026-11-03"), sharpe_ratio=1.4),
                    dict(_opp(entry="2026-06-01"), sharpe_ratio=2.9)]
        return [dict(_opp(entry="2026-05-13"), sharpe_ratio=3.0)]

    monkeypatch.setattr(ac, "opportunities_by_symbol", by_symbol)
    card = client.get("/v1/analyze/AAPL?market=2", headers=_hdr()).get_json()["card"]
    assert card["setup"]["entry_date"] == "2026-11-03"
    assert "next_occurrence" not in card
    assert len(calls) == 2


def test_analyze_rejects_unknown_timing(client, monkeypatch):
    _mock_card_chain(monkeypatch, by_symbol=[_opp()])
    assert client.get("/v1/analyze/AAPL?market=2&timing=soon", headers=_hdr()).status_code == 400


def test_analyze_include_chart_attaches_inline(client, monkeypatch):
    _mock_card_chain(monkeypatch, by_symbol=[_opp()],
                     curve=[{"date": "2026-07-01", "index": 40.0}, {"date": "2026-07-02", "index": 41.0}])
    r = client.get("/v1/analyze/AAPL?market=2&include=chart", headers=_hdr())
    card = r.get_json()["card"]
    assert "chart" in card
    assert card["chart"]["trend_chart"] and card["chart"]["per_year_bars"]


def test_analyze_bare_ticker_resolves_to_primary_listing(client, monkeypatch):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch, by_symbol=[_opp(symbol="IBM")])
    monkeypatch.setattr(ac, "resolve_market_for_symbol", lambda sym, scope: ["0", "2"])
    r = client.get("/v1/analyze/IBM", headers=_hdr())          # no ?market
    assert r.status_code == 200
    note = r.get_json()["card"]["note"]
    assert "also trades in" in note and "DOW 30" in note


def test_analyze_strict_ambiguous_is_400(client, monkeypatch):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "resolve_market_for_symbol", lambda sym, scope: ["0", "2"])
    r = client.get("/v1/analyze/IBM?strict=1", headers=_hdr())
    assert r.status_code == 400


def test_score_requires_json_body(client):
    r = client.post("/v1/score", headers=_hdr())
    assert r.status_code == 400


def test_score_rejects_non_ml_market(client, monkeypatch):
    _mock_card_chain(monkeypatch)
    r = client.post("/v1/score", json={"market": "7",
                    "opportunities": [{"symbol": "CL", "date": "2026-07-01", "days_out": 21, "direction": "long"}]},
                    headers=_hdr())
    assert r.status_code == 403


def test_score_success_carries_disclaimer(client, monkeypatch):
    from apiserver import appserver_client as ac, ml_quota
    monkeypatch.setattr(ml_quota, "consume", lambda cust, n=1: n)     # grant the batch
    monkeypatch.setattr(ac, "ml_scores",
                        lambda market, items: [{"ml_score": 80, "win_prob": 0.8,
                                                "pred_return": 5.0, "pred_mfe": 7.0} for _ in items])
    r = client.post("/v1/score", json={"market": "2",
                    "opportunities": [{"symbol": "AAPL", "date": "2026-07-01", "days_out": 21, "direction": "long"}]},
                    headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    assert body["disclaimer"] and body["granted"] == 1


def test_daily_pick_carries_disclaimer(client, monkeypatch):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "daily_pick_raw",
                        lambda: {"opp": _opp(), "featured_date": "2026-06-08"})
    monkeypatch.setattr(ac, "track_record",
                        lambda: {"summary": {"count": 10, "win_count": 7, "win_rate": 0.7, "avg_return_pct": 3.0}})
    r = client.get("/v1/daily-pick", headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    assert body["disclaimer"] and body["card"]["extend_research"]


# ==================== honesty + robustness (2026-06-12 prod-429 review) ====================

import requests as _requests


def _http_error(status):
    resp = _requests.Response()
    resp.status_code = status
    return _requests.HTTPError("%d error" % status, response=resp)


# --- receipts_unavailable flows through the scan route -----------------------------

def test_scan_failed_receipts_never_render_false_no_signal(client, monkeypatch):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch, multi=[_opp()])
    monkeypatch.setattr(ac, "chart_stats_and_years", lambda *a, **k: (None, None))  # fetch FAILED
    r = client.get(f"/v1/scan?{_WIN}&markets=2&view=full", headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    card = body["opportunities"][0]
    assert card["receipts"]["receipts_unavailable"] is True
    assert card["bias"] == "bullish"                  # the OppList-stats signal is KEPT
    assert "unavailable" in card["verdict"].lower()
    assert "unavailable" in body["summary"].lower() # degraded enrichment named in the lead


# --- structured 503 on the chart endpoints ------------------------------------------

def test_patterns_upstream_429_is_structured_503(client, monkeypatch):
    def _boom(*a, **k):
        raise _http_error(429)
    _patch_appsrv(monkeypatch, pattern_stats=_boom)
    r = client.get("/v1/patterns/2/AAPL", headers=_hdr())
    assert r.status_code == 503
    msg = r.get_json()["error"]["message"]
    assert "chart data temporarily unavailable - retry shortly" in msg


def test_seasonal_chart_upstream_timeout_is_structured_503(client, monkeypatch):
    def _boom(*a, **k):
        raise _requests.ConnectTimeout("timed out")
    _patch_appsrv(monkeypatch, seasonal_chart=_boom)
    r = client.get("/v1/seasonal-chart?market=2&symbol=AAPL", headers=_hdr())
    assert r.status_code == 503
    assert r.get_json()["error"]["code"] == "upstream_unavailable"


# --- market forgiveness + unknown-vs-out-of-scope distinction -----------------------

def test_opportunities_accepts_exact_name_case_insensitive(client, monkeypatch):
    _patch_appsrv(monkeypatch, opportunities=lambda *a, **k: [])
    r = client.get("/v1/opportunities?market=s%26p+500+stocks", headers=_hdr())
    assert r.status_code == 200


def test_analyze_market_alias_resolves(client, monkeypatch):
    _mock_card_chain(monkeypatch, by_symbol=[_opp()])
    r = client.get("/v1/analyze/AAPL?market=sp500", headers=_hdr())
    assert r.status_code == 200
    assert r.get_json()["card"]["market"]["id"] == "2"


def test_analyze_unknown_market_is_400_not_upsell(client, monkeypatch):
    _mock_card_chain(monkeypatch)
    r = client.get("/v1/analyze/AAPL?market=narnia", headers=_hdr())
    assert r.status_code == 400
    msg = r.get_json()["error"]["message"]
    assert "unknown market" in msg and "upgrade" not in msg.lower()


def test_scan_unknown_market_is_400_not_upsell(client, monkeypatch):
    _mock_card_chain(monkeypatch, multi=[])
    r = client.get("/v1/scan?markets=atlantis", headers=_hdr())
    assert r.status_code == 400
    msg = r.get_json()["error"]["message"]
    assert "unknown market" in msg and "upgrade" not in msg.lower()


def test_scan_out_of_scope_catalog_market_is_honest_403(client, monkeypatch):
    from apiserver import auth
    free = dict(_CUSTOMER, tier="free", entitlements=tiers.tier_for("free"))
    monkeypatch.setattr(auth, "resolve_customer", lambda key: dict(free))
    _mock_card_chain(monkeypatch, multi=[])
    r = client.get("/v1/scan?markets=ETFs", headers=_hdr())   # real market, free scope is ['2']
    assert r.status_code == 403
    body = r.get_json()["error"]
    assert "scope" in body["message"] and body["upgrade_url"]


# --- scan honesty trio ---------------------------------------------------------------

def test_scan_min_win_rate_percent_autonormalizes_with_note(client, monkeypatch):
    _mock_card_chain(monkeypatch, multi=[_opp()])
    r = client.get(f"/v1/scan?{_WIN}&markets=2&min_win_rate=90", headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    assert body["count"] == 1                       # 0.9 passes the normalized 0.90
    assert "normalized" in body["min_win_rate_note"]
    assert "normalized" in body["summary"]


def test_scan_min_win_rate_over_100_is_400_with_guidance(client, monkeypatch):
    _mock_card_chain(monkeypatch, multi=[])
    r = client.get("/v1/scan?min_win_rate=150", headers=_hdr())
    assert r.status_code == 400
    assert "0.9" in r.get_json()["error"]["message"]


def test_scan_all_no_signal_lead_is_honest(client, monkeypatch):
    weak = ([{"year": 2015 + i, "pct": "4.00,6.00,-1.00"} for i in range(3)]
            + [{"year": 2018 + i, "pct": "-3.00,2.00,-5.00"} for i in range(7)])
    _mock_card_chain(monkeypatch, multi=[_opp(win_rate=0.30)], entries=weak)
    r = client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    body = r.get_json()
    assert body["summary"].startswith("Evaluated 1 candidate - 0 have a high-conviction edge")
    assert "Found" not in body["summary"]


# --- scan dedupe ----------------------------------------------------------------------

def test_scan_dedupes_cross_market_duplicates(client, monkeypatch):
    # the same (symbol, direction, entry_date, hold_days) listed by 3 markets (the live
    # MSFT x3 case) must collapse to ONE ranked row, preferring the primary listing.
    rows = [_opp(market="0"), _opp(market="1"), _opp(market="2")]
    _mock_card_chain(monkeypatch, multi=rows)
    r = client.get(f"/v1/scan?{_WIN}&markets=0,1,2", headers=_hdr())
    body = r.get_json()
    assert body["evaluated_count"] == 1 and body["count"] == 1
    assert body["opportunities"][0]["market"]["id"] == "2"


def test_scan_keeps_distinct_setups(client, monkeypatch):
    rows = [_opp(market="2"), _opp(market="2", direction="short")]
    _mock_card_chain(monkeypatch, multi=rows)
    r = client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    assert r.get_json()["evaluated_count"] == 2


# --- free-tier wall visible ------------------------------------------------------------

def test_scan_plan_cap_is_visible_with_upgrade_url(client, monkeypatch):
    from apiserver import auth
    free = dict(_CUSTOMER, tier="free", entitlements=tiers.tier_for("free"))
    monkeypatch.setattr(auth, "resolve_customer", lambda key: dict(free))
    rows = [_opp(symbol="S%02d" % i) for i in range(6)]
    _mock_card_chain(monkeypatch, multi=rows)
    r = client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    body = r.get_json()
    assert body["capped_by_plan"] is True
    assert body["shown_of_evaluated"] == "3 of 6"   # free opp_limit = 3
    assert body["upgrade_url"]
    assert "capped by your plan" in body["summary"]


def test_scan_uncapped_envelope_is_clean(client, monkeypatch):
    _mock_card_chain(monkeypatch, multi=[_opp()])
    body = client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr()).get_json()
    assert body["capped_by_plan"] is False
    assert "upgrade_url" not in body


def test_me_carries_upgrade_url(client, monkeypatch):
    _patch_appsrv(monkeypatch, list_markets=lambda: [])
    r = client.get("/v1/me", headers=_hdr())
    assert r.status_code == 200
    assert r.get_json()["upgrade_url"]


# --- token-bomb trim ---------------------------------------------------------------------

def test_decision_view_omits_extend_research(client, monkeypatch):
    _mock_card_chain(monkeypatch, multi=[_opp()])
    r = client.get(f"/v1/scan?{_WIN}&markets=2&view=decision", headers=_hdr())
    card = r.get_json()["opportunities"][0]
    assert "extend_research" not in card
    assert card["verdict"] and card["bias"] == "bullish"


def test_full_view_keeps_extend_research(client, monkeypatch):
    _mock_card_chain(monkeypatch, multi=[_opp()])
    r = client.get(f"/v1/scan?{_WIN}&markets=2&view=full", headers=_hdr())
    assert "extend_research" in r.get_json()["opportunities"][0]


def test_symbols_prefix_and_limit_paging(client, monkeypatch):
    _patch_appsrv(monkeypatch,
                  list_symbols=lambda m: [{"symbol": s, "name": s}
                                          for s in ("AAPL", "AAL", "MSFT")])
    r = client.get("/v1/markets/2/symbols?prefix=aa&limit=1", headers=_hdr())
    body = r.get_json()
    assert body["total"] == 3 and body["matched"] == 2 and body["count"] == 1
    assert body["symbols"][0]["symbol"] == "AAPL"
    assert "note" in body                            # truncation is explicit


# --- daily-pick staleness guard -----------------------------------------------------------

def _mock_daily_pick(monkeypatch, featured_date):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "daily_pick_raw",
                        lambda: {"opp": _opp(), "featured_date": featured_date})
    monkeypatch.setattr(ac, "track_record", lambda: {"summary": {"count": 1}})


def test_daily_pick_stale_note_when_old(client, monkeypatch):
    _mock_daily_pick(monkeypatch, "2026-01-05")
    body = client.get("/v1/daily-pick", headers=_hdr()).get_json()
    assert "2026-01-05" in body["stale_note"]
    assert body["as_of"]


def test_daily_pick_fresh_has_no_stale_note(client, monkeypatch):
    from apiserver import routes
    _mock_daily_pick(monkeypatch, routes._last_trading_day().isoformat())
    body = client.get("/v1/daily-pick", headers=_hdr()).get_json()
    assert "stale_note" not in body


# ==================== gateway contract fixes (2026-06-12 verified review) ====================

# --- 429 honesty: Retry-After + the minute|day window discriminator -----------------

class _FakeRatePipe:
    """Stands in for the redis pipeline in check_rate_limit: returns fixed counters."""
    def __init__(self, minute, day):
        self._res = [minute, True, day, True]

    def incr(self, *a):
        return self

    def expire(self, *a):
        return self

    def execute(self):
        return self._res


class _FakeRateRedis:
    def __init__(self, minute, day):
        self.minute, self.day = minute, day

    def pipeline(self):
        return _FakeRatePipe(self.minute, self.day)


def _rate_limited_client(app, monkeypatch, minute, day):
    """Authenticated client whose redis rate counters read (minute, day) - the REAL
    check_rate_limit runs (unlike the main fixture, which mocks it away)."""
    from apiserver import auth, ml_quota
    monkeypatch.setattr(auth, "resolve_customer", lambda key: dict(_CUSTOMER))
    monkeypatch.setattr(auth, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(auth, "_redis", _FakeRateRedis(minute, day))
    monkeypatch.setattr(ml_quota, "remaining", lambda cust: None)
    return app.test_client()


def test_429_minute_cap_has_retry_after_and_minute_scope(app, monkeypatch):
    rate = _ENT["rate"]                                   # dev: 60/min, 5000/day
    c = _rate_limited_client(app, monkeypatch, minute=rate["per_minute"] + 1, day=10)
    r = c.get("/v1/me", headers=_hdr())
    assert r.status_code == 429
    assert r.headers["X-RateLimit-Scope"] == "minute"
    assert 1 <= int(r.headers["Retry-After"]) <= 60       # seconds to the minute boundary
    body = r.get_json()["error"]
    assert body["code"] == "rate_limited" and body["scope"] == "minute"


def test_429_day_cap_has_day_scope_and_day_window_headers(app, monkeypatch):
    rate = _ENT["rate"]
    c = _rate_limited_client(app, monkeypatch, minute=1, day=rate["per_day"] + 1)
    r = c.get("/v1/me", headers=_hdr())
    assert r.status_code == 429
    assert r.headers["X-RateLimit-Scope"] == "day"
    assert 1 <= int(r.headers["Retry-After"]) <= 86400    # seconds to the next UTC midnight
    # the headers describe the DAY window (never the futile-auto-retry minute window)
    assert int(r.headers["X-RateLimit-Limit"]) == rate["per_day"]
    assert r.headers["X-RateLimit-Remaining"] == "0"
    import time as _time
    assert int(r.headers["X-RateLimit-Reset"]) == (int(_time.time()) // 86400 + 1) * 86400
    assert r.get_json()["error"]["scope"] == "day"


def test_within_limits_has_no_retry_after(app, monkeypatch):
    c = _rate_limited_client(app, monkeypatch, minute=1, day=1)
    from apiserver import appserver_client as ac
    monkeypatch.setattr(ac, "list_markets", lambda: [])
    r = c.get("/v1/me", headers=_hdr())
    assert r.status_code == 200
    assert "Retry-After" not in r.headers and "X-RateLimit-Scope" not in r.headers
    assert r.headers["X-RateLimit-Limit"] == str(_ENT["rate"]["per_minute"])


# --- direction validation: a 400 naming the valid values, never a silent empty 200 --

@pytest.mark.parametrize("path", [
    "/v1/scan?direction=sideways",
    "/v1/opportunities?market=2&direction=sideways",
    "/v1/analyze/AAPL?market=2&direction=sideways",
    "/v1/seasonal-chart?market=2&symbol=AAPL&direction=sideways",
])
def test_invalid_direction_is_400_naming_valid_values(client, monkeypatch, path):
    _mock_card_chain(monkeypatch, multi=[], by_symbol=[_opp()])
    r = client.get(path, headers=_hdr())
    assert r.status_code == 400
    msg = r.get_json()["error"]["message"]
    assert "long" in msg and "short" in msg and "sideways" in msg


def test_direction_short_codes_and_case_accepted(client, monkeypatch):
    _patch_appsrv(monkeypatch, opportunities=lambda *a, **k: [])
    for d in ("S", "l", "LONG", "Short"):
        r = client.get("/v1/opportunities?market=2&direction=%s" % d, headers=_hdr())
        assert r.status_code == 200, d


def test_score_item_invalid_direction_is_400(client, monkeypatch):
    _mock_card_chain(monkeypatch)
    r = client.post("/v1/score", json={"market": "2", "opportunities": [
        {"symbol": "AAPL", "date": "2026-07-01", "days_out": 21, "direction": "sideways"}]},
        headers=_hdr())
    assert r.status_code == 400
    msg = r.get_json()["error"]["message"]
    assert "long" in msg and "short" in msg


def test_score_normalizes_l_s_directions(client, monkeypatch):
    from apiserver import appserver_client as ac, ml_quota
    monkeypatch.setattr(ml_quota, "consume", lambda cust, n=1: n)
    monkeypatch.setattr(ac, "ml_scores",
                        lambda market, items: [{"ml_score": 80, "win_prob": 0.8,
                                                "pred_return": 5.0, "pred_mfe": 7.0} for _ in items])
    _mock_card_chain(monkeypatch)
    r = client.post("/v1/score", json={"market": "2", "opportunities": [
        {"symbol": "AAPL", "date": "2026-07-01", "days_out": 21, "direction": "S"}]},
        headers=_hdr())
    assert r.status_code == 200
    assert r.get_json()["scores"][0]["direction"] == "short"


# --- uniform JSON error envelope on framework errors (405 etc.) ---------------------

def test_post_to_get_route_is_json_405_with_allow(client):
    r = client.post("/v1/scan", headers=_hdr())
    assert r.status_code == 405
    body = r.get_json()
    assert body["error"]["code"] == "method_not_allowed" and body["error"]["message"]
    assert "GET" in r.headers["Allow"]


def test_get_on_score_is_json_405(client):
    r = client.get("/v1/score", headers=_hdr())
    assert r.status_code == 405
    assert r.get_json()["error"]["code"] == "method_not_allowed"
    assert "POST" in r.headers["Allow"]


def test_404_envelope_unchanged(client):
    r = client.get("/v1/no-such-endpoint", headers=_hdr())
    assert r.status_code == 404
    assert r.get_json()["error"]["code"] == "not_found"


# --- /score batch cap ----------------------------------------------------------------

def test_score_batch_over_cap_is_400_naming_cap(client, monkeypatch):
    from apiserver import routes
    items = [{"symbol": "AAPL", "date": "2026-07-01", "days_out": 21, "direction": "long"}
             for _ in range(routes._SCORE_BATCH_CAP + 1)]
    r = client.post("/v1/score", json={"market": "2", "opportunities": items}, headers=_hdr())
    assert r.status_code == 400
    msg = r.get_json()["error"]["message"]
    assert str(routes._SCORE_BATCH_CAP) in msg and str(len(items)) in msg


def test_score_batch_at_cap_passes(client, monkeypatch):
    from apiserver import appserver_client as ac, ml_quota
    monkeypatch.setattr(ml_quota, "consume", lambda cust, n=1: n)
    monkeypatch.setattr(ac, "ml_scores",
                        lambda market, items: [{"ml_score": 80, "win_prob": 0.8,
                                                "pred_return": 5.0, "pred_mfe": 7.0} for _ in items])
    _mock_card_chain(monkeypatch)
    from apiserver import routes
    items = [{"symbol": "AAPL", "date": "2026-07-01", "days_out": 21, "direction": "long"}
             for _ in range(routes._SCORE_BATCH_CAP)]
    r = client.post("/v1/score", json={"market": "2", "opportunities": items}, headers=_hdr())
    assert r.status_code == 200
    assert r.get_json()["granted"] == routes._SCORE_BATCH_CAP


# --- demo token: /v1/scan and /v1/opportunities scoped to the allowlist -------------------

def _demo_client(app, monkeypatch):
    from apiserver import auth
    demo = {"user_id": "demo", "email": "demo@tradewave.ai", "tier": "demo",
            "entitlements": tiers.tier_for("demo")}
    monkeypatch.setattr(auth, "resolve_customer", lambda key: dict(demo))
    monkeypatch.setattr(auth, "check_rate_limit", lambda cust: (True, {}))
    monkeypatch.setattr(auth, "record_usage", lambda *a, **k: None)
    from apiserver import ml_quota
    monkeypatch.setattr(ml_quota, "remaining", lambda cust: None)
    monkeypatch.setattr(ml_quota, "consume", lambda cust, n=1: 0)
    monkeypatch.setattr(ml_quota, "refund", lambda cust, n=1: None)
    return app.test_client()


def test_demo_scan_returns_only_allowlist_symbols(app, monkeypatch):
    # a mix of allowlisted (AAPL) and non-allowlisted (GOOG) rows on market 2 (demo's only
    # in-scope market) - the demo response must contain ONLY the allowlist symbol, and
    # evaluated_count must honestly reflect the filtered (not full-market) universe.
    rows = [_opp(symbol="AAPL"), _opp(symbol="GOOG"), _opp(symbol="TSLA", entry="2026-07-02")]
    _mock_card_chain(monkeypatch, multi=rows)
    demo_client = _demo_client(app, monkeypatch)
    r = demo_client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    symbols_seen = {o["symbol"] for o in body["opportunities"]}
    assert symbols_seen <= {"AAPL", "MSFT", "NVDA", "AMZN", "TSLA"}
    assert "GOOG" not in symbols_seen
    assert body["evaluated_count"] == 2                    # AAPL + TSLA only, not GOOG


def test_demo_scan_all_non_allowlist_is_honestly_empty(app, monkeypatch):
    rows = [_opp(symbol="GOOG"), _opp(symbol="META", entry="2026-07-02")]
    _mock_card_chain(monkeypatch, multi=rows)
    demo_client = _demo_client(app, monkeypatch)
    r = demo_client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    body = r.get_json()
    assert body["evaluated_count"] == 0
    assert body["opportunities"] == []


def test_real_key_scan_unaffected_by_demo_scoping(client, monkeypatch):
    # a paying key (the default `client` fixture, tier=dev) must see every row - the demo
    # allowlist filter must be a true no-op for a non-demo entitlement.
    rows = [_opp(symbol="AAPL"), _opp(symbol="GOOG"), _opp(symbol="META", entry="2026-07-02")]
    _mock_card_chain(monkeypatch, multi=rows)
    r = client.get(f"/v1/scan?{_WIN}&markets=2", headers=_hdr())
    body = r.get_json()
    symbols_seen = {o["symbol"] for o in body["opportunities"]}
    assert symbols_seen == {"AAPL", "GOOG", "META"}
    assert body["evaluated_count"] == 3


def test_demo_opportunities_scoped_to_allowlist(app, monkeypatch):
    # /v1/opportunities is a single-market enumeration route with the same bulk-exposure
    # shape as /v1/scan (audit 2026-07-10 sweep finding) - it must get the same scoping.
    from apiserver import appserver_client as ac
    rows = [_opp(symbol="AAPL"), _opp(symbol="GOOG")]
    monkeypatch.setattr(ac, "market_name_map", lambda: {"2": "S&P 500 STOCKS"})
    monkeypatch.setattr(ac, "opportunities", lambda *a, **k: list(rows))
    monkeypatch.setattr(ac, "_win_rate_for_opp", lambda o: 0.9)
    demo_client = _demo_client(app, monkeypatch)
    r = demo_client.get("/v1/opportunities?market=2", headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    symbols_seen = {o["symbol"] for o in body["opportunities"]}
    assert symbols_seen == {"AAPL"}
    assert body["evaluated_count"] == 1


def test_real_key_opportunities_unaffected_by_demo_scoping(client, monkeypatch):
    from apiserver import appserver_client as ac
    rows = [_opp(symbol="AAPL"), _opp(symbol="GOOG")]
    monkeypatch.setattr(ac, "market_name_map", lambda: {"2": "S&P 500 STOCKS"})
    monkeypatch.setattr(ac, "opportunities", lambda *a, **k: list(rows))
    monkeypatch.setattr(ac, "_win_rate_for_opp", lambda o: 0.9)
    r = client.get("/v1/opportunities?market=2", headers=_hdr())
    body = r.get_json()
    symbols_seen = {o["symbol"] for o in body["opportunities"]}
    assert symbols_seen == {"AAPL", "GOOG"}


# --- tier rank MAX(explicit, bundled) at the resolution layer -----------------------------

def test_strategist_with_explicit_dev_sub_resolves_pro():
    # the exact defect the spec fixes: bundled-pro must not be demoted by a lower explicit sub.
    assert tiers.api_tier_from_user({"tier": "strategist", "api_tier": "dev"}) == "pro"


def test_explorer_with_explicit_dev_sub_resolves_dev():
    assert tiers.api_tier_from_user({"tier": "explorer", "api_tier": "dev"}) == "dev"


def test_chart_argument_validation_keeps_367_calendar_days_inclusive():
    from apiserver.routes import _clean_chart_args

    assert _clean_chart_args("2026-01-01", "367", "20", "AAPL") == (
        "2026-01-01",
        "367",
        "20",
    )
    with pytest.raises(ValueError, match="between 1 and 367"):
        _clean_chart_args("2026-01-01", "368", "20", "AAPL")


def test_chart_years_accept_max_for_all_history():
    from apiserver import routes
    assert routes._clean_chart_args("2026-01-01", "365", "max")[2] == str(routes.ALL_HISTORY_YEARS)
    assert routes._clean_chart_args("2026-01-01", "365", "ALL")[2] == str(routes.ALL_HISTORY_YEARS)
    assert routes._clean_chart_args("2026-01-01", "365", "120")[2] == "120"
    with pytest.raises(ValueError):
        routes._clean_chart_args("2026-01-01", "365", "151")
    with pytest.raises(ValueError):
        routes._clean_chart_args("2026-01-01", "365", "lots")


# ---- Timing Check (2026-12-08) -------------------------------------------------------------

def _timing_body(verdict="consistent"):
    week = {"week": 1, "date": "2026-07-08", "count": 20, "helped": 15,
            "older": {"count": 10, "helped": 7, "first": 2006, "last": 2015},
            "newer": {"count": 10, "helped": 8, "first": 2016, "last": 2025},
            "median_change": 2.0, "average_change": 1.5, "median_effect": 2.0,
            "average_effect": 1.5, "worst_year": 2014, "worst_change": -6.0,
            "worst_effect": -6.0, "consistent": verdict == "consistent"}
    return {"symbol": "HD", "resource_id": "2", "action": "sell", "start": "2026-07-01",
            "horizon_weeks": 4, "years": 20, "sample_years": 20, "first_year": 2006,
            "last_year": 2025, "weeks": [week], "verdict": verdict,
            "consistent_weeks": [1] if verdict == "consistent" else [],
            "rule": {}, "access": {"mode": "plan", "free_checks_left": None}}


def test_timing_check_passes_the_engine_answer_and_drops_access(client, monkeypatch):
    from apiserver import appserver_client as ac
    calls = []
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "resolve_market_for_symbol", lambda sym, scope: ["2"])
    monkeypatch.setattr(ac, "get", lambda path, params=None: calls.append((path, params)) or _timing_body())
    response = client.get("/v1/timing-check?symbol=hd&action=sell&weeks=4", headers=_hdr())
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert calls == [("/TimingCheck", {"resourceID": "2", "symbol": "HD", "action": "sell",
                                       "weeks": "4", "years": "20", "cycle": "all"})]
    assert "access" not in body and "resource_id" not in body
    assert body["market"] == {"id": "2", "name": "S&P 500 STOCKS"}
    assert body["steady_weeks"] == [1] and body["weeks"][0]["worst_year"] == 2014
    assert body["summary"][0] == "Selling HD: waiting helped in a steady way for 1 of 1 weeks."
    assert "Jul 8" in body["summary"][1] and body["disclaimer"]


def test_timing_check_none_verdict_summary(client, monkeypatch):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "resolve_market_for_symbol", lambda sym, scope: ["2"])
    monkeypatch.setattr(ac, "get", lambda path, params=None: _timing_body("none"))
    body = client.get("/v1/timing-check?symbol=HD&action=sell&weeks=4", headers=_hdr()).get_json()
    assert body["summary"][0] == "Selling HD: timing has not mattered much in the next 4 weeks."


@pytest.mark.parametrize("query", ["symbol=HD", "symbol=HD&action=hold", "action=sell",
                                   "symbol=HD&action=sell&weeks=5", "symbol=HD&action=sell&years=7",
                                   "symbol=HD&action=sell&years=101",
                                   "symbol=HD&action=sell&cycle=pe5"])
def test_timing_check_bad_input_never_calls_the_engine(client, monkeypatch, query):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "get", lambda *a, **k: pytest.fail("engine called"))
    assert client.get("/v1/timing-check?" + query, headers=_hdr()).status_code == 400


def test_timing_check_passes_long_history_and_pe_cycle(client, monkeypatch):
    from apiserver import appserver_client as ac
    calls = []
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "resolve_market_for_symbol", lambda sym, scope: ["2"])
    monkeypatch.setattr(ac, "get", lambda path, params=None: calls.append(params)
                        or {**_timing_body("none"), "years": "all", "cycle": "pe2"})
    body = client.get("/v1/timing-check?symbol=HD&action=sell&weeks=4&years=all&cycle=PE%2B2",
                      headers=_hdr()).get_json()
    assert calls[0]["years"] == "all" and calls[0]["cycle"] == "pe2"
    assert body["cycle"] == "pe2" and "20 PE+2 years" in body["summary"][1]


def test_timing_check_out_of_scope_market_is_403(client, monkeypatch):
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "get", lambda *a, **k: pytest.fail("engine called"))
    response = client.get("/v1/timing-check?symbol=GC&action=sell&market=7", headers=_hdr())
    assert response.status_code == 403


@pytest.mark.parametrize("status, code", [(422, 404), (500, 503), (None, 503)])
def test_timing_check_upstream_errors(client, monkeypatch, status, code):
    import requests
    from apiserver import appserver_client as ac
    _mock_card_chain(monkeypatch)
    monkeypatch.setattr(ac, "resolve_market_for_symbol", lambda sym, scope: ["2"])

    def boom(*a, **k):
        err = requests.HTTPError("x")
        if status:
            err.status_code = status
        raise err
    monkeypatch.setattr(ac, "get", boom)
    assert client.get("/v1/timing-check?symbol=HD&action=buy", headers=_hdr()).status_code == code
