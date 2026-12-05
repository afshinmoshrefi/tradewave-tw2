"""Regression contracts for defects found in the 2026-07-25 user-flow exercise."""
import pytest

import ast
import datetime
import math
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
APPSERVER = ROOT / "appserver" / "appserver" / "appserver.py"
APP_JS = ROOT / "web-react" / "src" / "components" / "App.js"
REPORTS_JS = ROOT / "web-react" / "src" / "components" / "ReportsDashboard.js"
TEXT_BOX_INC_JS = ROOT / "web-react" / "src" / "components" / "TextBoxInc.js"
STOCK_LINE_CHART_JS = ROOT / "web-react" / "src" / "components" / "StockLineChart.js"
DESKTOP_LAYOUT_JS = ROOT / "web-react" / "src" / "components" / "DesktopLayout.js"
WATCHLIST_SETTINGS_JS = ROOT / "web-react" / "src" / "components" / "WatchlistSettings.js"
PORTFOLIO_SETTINGS_JS = ROOT / "web-react" / "src" / "components" / "PortfolioSettings.js"
CHATBOT_JS = ROOT / "web-react" / "src" / "components" / "Chatbot.js"
CHATBOT_PY = ROOT / "appserver" / "appserver" / "chatbot.py"
CONFIG_PY = ROOT / "config.py"
UI_CAPTURE_JS = ROOT / "tools" / "ui_capture" / "capture.js"


def _functions(*names):
    module = ast.parse(APPSERVER.read_text(encoding="utf-8"))
    selected = [
        node for node in module.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names
    ]
    namespace = {"math": math}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(APPSERVER), "exec"), namespace)
    return namespace


def test_browser_login_uses_post_body_instead_of_credential_url():
    server = APPSERVER.read_text(encoding="utf-8")
    client = APP_JS.read_text(encoding="utf-8")
    assert "@app.route('/login/session', methods=['POST'])" in server
    assert "url: `${appserverURL()}/login/session`" in client
    assert "let url = `${appserverURL()}/login/session`" in client
    assert "/login/${userid}/" not in client


def test_realtime_quote_sanitizer_rejects_non_finite_prices():
    ns = _functions("_finite_number", "_sanitize_realtime_prices")
    sanitize = ns["_sanitize_realtime_prices"]
    assert sanitize({
        "GOOD": ["12.5", "-0.2"],
        "NA": ["NA", "NA"],
        "NAN": [float("nan"), 1],
        "ZERO": [0, 1],
    }) == {"GOOD": [12.5, -0.2]}


def test_equity_quote_guard_rejects_a_futures_namespace_collision():
    ns = _functions(
        "_finite_number",
        "_sanitize_realtime_prices",
        "validate_realtime_quote_for_resource",
    )
    ns["_load_commodity_symbols"] = lambda: {"ES"}
    ns["_latest_equity_close"] = lambda symbol: 74.62
    validate = ns["validate_realtime_quote_for_resource"]
    assert validate("2", "ES", [7442.5, 0.1]) is None
    assert validate("7", "ES", [7442.5, 0.1]) is None
    assert validate("7", "LE", [10.71, -1.0]) is None
    ns["_latest_equity_close"] = lambda symbol: None
    assert validate("7", "ES", [7442.5, 0.1]) == [7442.5, 0.1]


def _local_eod_quote_namespace(tmp_path):
    ns = _functions("_finite_number", "_latest_local_eod_quote")
    ns.update({
        "config": SimpleNamespace(
            csv_folder=f"{tmp_path}/",
            exchange_mapping={"2": "US", "11": "ETF", "7": "COMM"},
            max_days_missing=14,
        ),
        "datetime": datetime,
        "os": os,
        "pd": pd,
        "_ML_SYMBOL_RE": re.compile(r"^[A-Z0-9.$^-]{1,15}$"),
        "_LOCAL_EOD_QUOTE_RESOURCES": frozenset({"0", "1", "2", "3", "4", "7", "11"}),
        "_LOCAL_EOD_QUOTE_CACHE_MAX": 128,
        "_local_eod_quote_cache": {},
    })
    (tmp_path / "US").mkdir()
    (tmp_path / "ETF").mkdir()
    (tmp_path / "COMM").mkdir()
    return ns


def test_futures_eod_fallback_uses_commodity_namespace(tmp_path):
    ns = _local_eod_quote_namespace(tmp_path)
    for exchange, closes in [('US', [10.89, 10.88]), ('COMM', [213.5, 216.85])]:
        pd.DataFrame({'date': ['2026-09-04', '2026-09-08'], 'close': closes}).to_csv(
            tmp_path / exchange / 'LE.csv', index=False)
    quote = ns['_latest_local_eod_quote']('7', 'LE', today=datetime.date(2026, 9, 9))
    assert quote['price'] == 216.85
    assert quote['source'] == 'eod_close' and quote['date'] == '2026-09-08'


def test_local_eod_quote_is_current_labeled_and_cache_tracks_file_replacement(tmp_path):
    ns = _local_eod_quote_namespace(tmp_path)
    quote = ns["_latest_local_eod_quote"]
    path = tmp_path / "US" / "BNY.csv"
    pd.DataFrame({
        "date": ["2026-08-04", "2026-08-05"],
        "close": [150.0, 159.0],
    }).to_csv(path, index=False)

    first = quote("2", "bny", today=datetime.date(2026, 8, 6))
    assert first["price"] == 159.0
    assert math.isclose(first["change_p"], 6.0)
    assert first["date"] == "2026-08-05"
    assert first["source"] == "eod_close"
    first["price"] = 1
    assert quote("2", "BNY", today=datetime.date(2026, 8, 6))["price"] == 159.0
    assert quote("2", "BNY", today=datetime.date(2026, 9, 1)) is None

    pd.DataFrame({
        "date": ["2026-08-05", "2026-08-06"],
        "close": [159.0, 160.0],
    }).to_csv(path, index=False)
    refreshed = quote("2", "BNY", today=datetime.date(2026, 8, 6))
    assert refreshed["price"] == 160.0
    assert refreshed["date"] == "2026-08-06"


def test_local_eod_quote_rejects_unsafe_stale_or_incomplete_data(tmp_path):
    ns = _local_eod_quote_namespace(tmp_path)
    quote = ns["_latest_local_eod_quote"]
    path = tmp_path / "US" / "BAD.csv"

    pd.DataFrame({"date": ["2026-08-05"], "close": [10]}).to_csv(path, index=False)
    assert quote("2", "BAD", today=datetime.date(2026, 8, 6)) is None

    pd.DataFrame({
        "date": ["2026-08-04", "not-a-date"],
        "close": [10, 11],
    }).to_csv(path, index=False)
    assert quote("2", "BAD", today=datetime.date(2026, 8, 6)) is None

    pd.DataFrame({
        "date": ["2026-07-01", "2026-07-02"],
        "close": [10, 11],
    }).to_csv(path, index=False)
    assert quote("2", "BAD", today=datetime.date(2026, 8, 6)) is None
    assert quote("2", "../BAD", today=datetime.date(2026, 8, 6)) is None
    assert quote("7", "BAD", today=datetime.date(2026, 8, 6)) is None


def test_opportunity_price_merge_prefers_realtime_and_bounds_local_fallback():
    ns = _functions("_opportunity_prices_for_rows")
    fallback_calls = []
    ns.update({
        "_LOCAL_EOD_FALLBACK_MAX_SYMBOLS": 2,
        "_LOCAL_FUTURES_EOD_FALLBACK_MAX_SYMBOLS": 3,
        "validate_realtime_quote_for_resource": lambda _rid, _sym, pair: pair,
        "_latest_local_eod_quote": lambda _rid, sym: (
            fallback_calls.append(sym)
            or {"price": 20.0, "change_p": 1.0, "date": "2026-08-05", "source": "eod_close"}
        ),
    })
    merge = ns["_opportunity_prices_for_rows"]
    regular = [["2026-08-06", "AAPL"], ["2026-08-06", "BNY"]]
    active = [["2026-08-06", "BNY"]]

    fallback_only = merge("2", regular, active, {})
    assert set(fallback_only) == {"AAPL", "BNY"}
    assert all(quote["source"] == "eod_close" for quote in fallback_only.values())
    assert fallback_calls == ["AAPL", "BNY"]
    fallback_calls.clear()
    merged = merge("2", regular, active, {"AAPL": [200.0, 2.0]})
    assert merged["AAPL"] == {"price": 200.0, "change_p": 2.0}
    assert merged["BNY"]["source"] == "eod_close"
    assert fallback_calls == ["BNY"]

    fallback_calls.clear()
    broad_rows = [["2026-08-06", symbol] for symbol in ("A", "B", "C")]
    assert merge("2", broad_rows, [], {"AAPL": [200.0, 2.0]}) == {}
    assert fallback_calls == []

    # A futures-wide absence uses COMM closes, while the equity outage above
    # remains bounded. Duplicate regular/active rows do not read a file twice.
    futures = merge("7", broad_rows, broad_rows, {})
    assert set(futures) == {"A", "B", "C"}
    assert fallback_calls == ["A", "B", "C"]
    fallback_calls.clear()
    assert merge("7", broad_rows + [["2026-08-06", "D"]], [], {}) == {}
    assert fallback_calls == []


class _RealtimePricePipeline:
    def __init__(self, redis):
        self.redis = redis
        self.pending = []

    def set(self, key, value, **kwargs):
        self.pending.append((key, value, kwargs))
        return self

    def execute(self):
        for key, value, kwargs in self.pending:
            self.redis.set(key, value, **kwargs)


class _RealtimePriceRedis:
    def __init__(self):
        self.data = {}

    def mget(self, keys):
        return [self.data.get(key) for key in keys]

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, nx=False, **_kwargs):
        if nx and key in self.data:
            return False
        self.data[key] = value
        return True

    def delete(self, key):
        self.data.pop(key, None)

    def pipeline(self):
        return _RealtimePricePipeline(self)


def _realtime_price_namespace():
    ns = _functions(
        "_finite_number",
        "_sanitize_realtime_prices",
        "_realtime_price_cache_key",
        "_read_realtime_price_cache",
        "_write_realtime_price_cache",
        "get_realtime_prices_cached",
    )
    ns.update({
        "config": SimpleNamespace(realtime_service_url="http://quotes/"),
        "hashlib": __import__("hashlib"),
        "json": __import__("json"),
        "logging": __import__("logging"),
        "time": __import__("time"),
        "redis_client": _RealtimePriceRedis(),
        "_REALTIME_PRICE_CACHE_PREFIX": "realtime_price:v2:",
        "_REALTIME_PRICE_FRESH_SECONDS": 3300,
        "_REALTIME_PRICE_STALE_SECONDS": 7 * 86400,
        "_REALTIME_PRICE_REFRESH_LOCK_SECONDS": 15,
        "_REALTIME_PRICE_SYMBOL_RE": re.compile(r"^[A-Z0-9.^=$_-]{1,32}$"),
    })
    return ns


def test_realtime_price_cache_returns_last_known_good_when_refresh_fails():
    ns = _realtime_price_namespace()
    now = ns["time"].time()
    ns["_write_realtime_price_cache"]({
        "AAPL": {"price": 225.5, "change_p": 1.25, "timestamp": now - 3600},
    }, fetched_at=now - 4000)
    ns["_fetch_realtime_prices_bulk"] = lambda _symbols: {}

    result = ns["get_realtime_prices_cached"](["aapl"])

    assert result["AAPL"]["price"] == 225.5
    assert result["AAPL"]["source"] == "realtime_stale"


def test_realtime_price_cache_uses_legacy_cache_during_v2_warmup():
    ns = _realtime_price_namespace()
    ns["redis_client"].data["realtime_prices"] = ns["json"].dumps({
        "KMB": [109.08, -0.73],
    })
    ns["_fetch_realtime_prices_bulk"] = lambda _symbols: {}

    result = ns["get_realtime_prices_cached"](["KMB"])

    assert result["KMB"] == {
        "price": 109.08,
        "change_p": -0.73,
        "timestamp": None,
        "source": "realtime_stale",
    }


def test_realtime_price_cache_refreshes_only_missing_symbols_and_keeps_stale_values():
    ns = _realtime_price_namespace()
    now = ns["time"].time()
    ns["_write_realtime_price_cache"]({
        "AAPL": {"price": 225.5, "change_p": 1.25, "timestamp": now},
        "MSFT": {"price": 510.0, "change_p": -0.5, "timestamp": now - 3600},
    }, fetched_at=now)
    stale_record = {
        "price": 510.0,
        "change_p": -0.5,
        "timestamp": now - 3600,
        "fetched_at": now - 4000,
    }
    ns["redis_client"].data["realtime_price:v2:MSFT"] = ns["json"].dumps(stale_record)
    requested = []

    def fetch(symbols):
        requested.extend(symbols)
        return {"NVDA": {"price": 190.0, "change_p": 2.0, "timestamp": now}}

    ns["_fetch_realtime_prices_bulk"] = fetch
    result = ns["get_realtime_prices_cached"](["AAPL", "MSFT", "NVDA"])

    assert requested == ["MSFT", "NVDA"]
    assert result["AAPL"]["source"] == "realtime"
    assert result["MSFT"]["source"] == "realtime_stale"
    assert result["NVDA"]["source"] == "realtime"


def test_realtime_price_fetch_uses_small_symbol_scoped_bulk_requests():
    ns = _functions(
        "_finite_number",
        "_sanitize_realtime_prices",
        "_fetch_realtime_prices_bulk",
    )
    calls = []

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {
                "prices": {
                    "AAPL": {
                        "price": 225.5,
                        "change_p": 1.25,
                        "timestamp": 1787255100,
                    },
                },
            }

    def get(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    ns.update({
        "config": SimpleNamespace(realtime_service_url="http://quotes/"),
        "logging": __import__("logging"),
        "requests": SimpleNamespace(get=get),
        "time": SimpleNamespace(sleep=lambda _seconds: None),
        "_REALTIME_PRICE_BULK_CHUNK_SIZE": 100,
    })

    result = ns["_fetch_realtime_prices_bulk"](["AAPL", "MSFT"])

    assert calls == [(
        "http://quotes/prices/bulk",
        {"params": {"symbols": "AAPL,MSFT"}, "timeout": (3, 10)},
    )]
    assert result["AAPL"]["price"] == 225.5
    assert "MSFT" not in result


def test_selected_equity_resource_is_preserved_for_overlapping_ticker():
    ns = _functions("resolve_resource_id")
    ns["_us_stock_groups"] = [("0", "dow"), ("2", "sp")]
    contents = {"dow": {"AAPL"}, "sp": {"AAPL", "LUV"}}
    ns["_load_us_stock_set"] = lambda resource_id, path: contents[path]
    assert ns["resolve_resource_id"]("AAPL", "2") == "2"
    assert ns["resolve_resource_id"]("AAPL", "0") == "0"


def test_report_urls_come_from_environment_public_root():
    source = APPSERVER.read_text(encoding="utf-8")
    assert source.count("config.tw2_public_url.rstrip('/')") >= 2
    assert 'report_url = f"https://tw2.trxstat.com/' not in source


def test_portfolio_footer_updates_only_for_the_selected_row():
    source = REPORTS_JS.read_text(encoding="utf-8")
    assert "if (parseInt(idx) === clickedRowIndex)" in source
    assert "SetSecurityData((current) => ({" in source


def test_nonempty_portfolio_delete_waits_for_the_selected_portfolio_count():
    source = PORTFOLIO_SETTINGS_JS.read_text(encoding="utf-8")
    assert "SetNumOppsSelectedPortfolio(-1);" in source
    assert "SetPortfolioCountFor('');" in source
    assert "SetPortfolioCountFor(value);" in source
    assert "portfolioCountFor !== delname || numOppsSelectedPortfolio < 0" in source
    count_guard = source.index("portfolioCountFor !== delname || numOppsSelectedPortfolio < 0")
    confirmation = source.index("numOppsSelectedPortfolio > 0 && !confirmDelete")
    deletion = source.index("let url = `${asURL}/del_user_portfolio_name/")
    assert count_guard < confirmation < deletion


def test_market_switch_clears_all_prior_viewer_identity_and_chart_state():
    source = APP_JS.read_text(encoding="utf-8")
    start = source.index("const switchMarket = (marketDisplayName) =>")
    end = source.index("const selectboxChanged = (event) =>", start)
    switch_market = source[start:end]
    for reset in (
        "SetSymbol('')",
        "SetCompany('')",
        "SetSeasonalBarChartData([])",
        "SetTradeDetailData([])",
        "SetConsolidatedSeasonalData([])",
        "SetMaxYearsConsolidatedSeasonalData([])",
        "SetCompareSecurityBarChartData([])",
        "SetRowIndexClicked(-1)",
    ):
        assert reset in switch_market


def test_start_date_nudges_are_real_accessible_buttons():
    source = TEXT_BOX_INC_JS.read_text(encoding="utf-8")
    assert 'aria-label="Move start date one day earlier"' in source
    assert 'aria-label="Move start date one day later"' in source
    assert source.count('<button type="button"') == 2


def test_price_chart_mode_follows_the_range_actually_requested():
    source = STOCK_LINE_CHART_JS.read_text(encoding="utf-8")
    assert "const currentChartRequest = d1 > td" in source
    assert "if (currentChartRequest) {" in source
    assert "tmp2['pct'] === '0,0,0'" not in source


def test_watchlist_names_are_bounded_and_symbol_button_passes_no_event():
    client = WATCHLIST_SETTINGS_JS.read_text(encoding="utf-8")
    server = APPSERVER.read_text(encoding="utf-8")
    assert "const WATCHLIST_NAME_MAX_LENGTH = 64" in client
    assert "WATCHLIST_NAME_MAX_LENGTH = 64" in server
    assert client.count("watchlist_names_list'] === 'invalid_name'") >= 3
    assert "onClick={() => handleAddSymbol()}" in client
    assert "onClick={handleAddSymbol}" not in client
    assert "if not name or len(name) > WATCHLIST_NAME_MAX_LENGTH:" in server
    assert "if not new_name or len(new_name) > WATCHLIST_NAME_MAX_LENGTH:" in server
    assert "return jsonify({'watchlist_names_list': 'duplicate'})" in server


def test_user_scoped_preferences_survive_reload():
    app = APP_JS.read_text(encoding="utf-8")
    desktop = DESKTOP_LAYOUT_JS.read_text(encoding="utf-8")
    assert "lsGet(TOOLTIP_ENABLED_KEY)" in app
    assert "lsGet(LEGACY_TOOLTIP_ENABLED_KEY)" in app
    assert "const persisted = lsGet('tw_short_dates');" in app
    assert "lsSet(TOOLTIP_ENABLED_KEY, next);" in desktop
    assert "lsSet('tw_short_dates', next);" in desktop
    assert "localStorage.setItem('tw_short_dates'" not in desktop


def test_tara_uses_inclusive_dates_and_strips_unknown_html_tags():
    server = CHATBOT_PY.read_text(encoding="utf-8")
    client = CHATBOT_JS.read_text(encoding="utf-8")
    assert "timedelta(days=max(num_days - 1, 0))" in server
    assert "inclusive end date" in server
    # 2026-12-05: the pattern-based strip moved to an allowlist rebuild in
    # taraHtmlSanitizer.js (tables allowed, no style/on*/data-* on table tags).
    sanitizer = (CHATBOT_JS.parent / "taraHtmlSanitizer.js").read_text(encoding="utf-8")
    assert "import { sanitizeBotHtml } from './taraHtmlSanitizer';" in client
    assert "const TEXT_TAGS = new Set(['b', 'br', 'i', 'a', 'span', 'div', 'small']);" in sanitizer
    assert "const BLOCKS_REMOVED_WITH_CONTENT = 'script|style|iframe|object|embed|svg|math|link|meta';" in sanitizer
    assert "'style'" not in sanitizer.split("const GLOBAL_ATTRS", 1)[1].split("\n", 1)[0]


def test_retired_symbols_are_filtered_after_cache_loading():
    ns = _functions("_drop_disabled_market_symbols")
    ns["config"] = SimpleNamespace(drop_symbols_by_market={"2": ["CTRA"]})
    drop = ns["_drop_disabled_market_symbols"]
    source = APPSERVER.read_text(encoding="utf-8")
    config = CONFIG_PY.read_text(encoding="utf-8")

    original = pd.DataFrame({"sym": ["AAPL", "CTRA"], "sharpe_ratio": [1.0, 2.0]})
    filtered = drop(original, "2")

    assert filtered["sym"].tolist() == ["AAPL"]
    assert original["sym"].tolist() == ["AAPL", "CTRA"]
    assert source.count("_drop_disabled_market_symbols(") == 3
    assert "'2':  ['CTRA']" in config
    assert "'3':  ['CTRA']" in config


@pytest.mark.skip(
    reason="AI-branch React (DesktopLayout tabpanel wiring + opportunityAIColumnControls) is "
    "NOT part of this release. This release restores the appserver AI-scoring/checkpoint "
    "engine only; the React client on this line is already checkpoint-ready. Re-enable when "
    "the deferred React integration from codex/ai-score-panel-20260806 lands."
)
def test_optional_ai_bottom_panel_keeps_semantic_state_and_accessible_panel_links():
    desktop = DESKTOP_LAYOUT_JS.read_text(encoding="utf-8")

    assert "preserveRequestedBottomSlide" in desktop
    assert "if (preserveRequestedBottomSlide && semantic === visibleBottomSlide) return;" in desktop
    assert desktop.count('role="tabpanel"') == 4
    for slide in ("trend_chart", "wave_stats", "ai_scores", "price_chart"):
        assert f"id={{getBottomPanelId('{slide}')}}" in desktop
        assert f"aria-labelledby={{getBottomPanelTabId('{slide}')}}" in desktop
    assert "active={activeBottomSlide === 'ai_scores'}" in desktop


def test_capture_explicit_column_visibility_bypasses_the_legacy_ai_default_migration():
    capture = UI_CAPTURE_JS.read_text(encoding="utf-8")

    visibility_block = capture[
        capture.index("if (oppTable.columnVisibility) {"):
        capture.index("if (oppTable.columnOrder)")
    ]
    assert "scoped['oppTableColumnVisibility'] = oppTable.columnVisibility;" in visibility_block
    assert "scoped['oppTableAIColumnDefaultsVersion'] = 1;" in visibility_block
