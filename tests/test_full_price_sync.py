"""Weekly full price-file refresh: validation, change detection, cache keys, write path."""

import pandas as pd
import pytest

from data_updater import full_price_sync as sync


pytestmark = pytest.mark.unit


def rows(dates, close=10.0):
    return [[d, close, close, close, close, 100, 1.0] for d in dates]


def frame(dates, close=10.0):
    return pd.DataFrame(rows(dates, close), columns=sync.csv_columns)


def test_valid_full_copy_with_longer_history_is_accepted():
    local = frame(['2002-01-02', '2002-01-03'])
    server, reason = sync.validate_full_rows(rows(['1989-01-03', '2002-01-02', '2002-01-03']), local)
    assert reason is None and len(server) == 3


@pytest.mark.parametrize('payload,reason', [
    ([], 'empty_payload'),
    ('file missing', 'empty_payload'),
    ([['2026-01-02', 1, 1, 1, 1, 1]], 'bad_row_shape'),
    ([['2026/01/02', 1, 1, 1, 1, 1, 1]], 'bad_date'),
    (rows(['2026-01-03', '2026-01-02']), 'dates_not_increasing'),
    (rows(['2026-01-02', '2026-01-02']), 'dates_not_increasing'),
    ([['2026-01-02', 1, 1, 1, 'x', 1, 1]], 'bad_close'),
    ([['2026-01-02', 1, 1, 1, float('nan'), 1, 1]], 'bad_close'),
])
def test_bad_payloads_are_refused(payload, reason):
    assert sync.validate_full_rows(payload, None) == (None, reason)


def test_server_behind_local_is_refused():
    local = frame(['2026-01-02', '2026-01-05'])
    assert sync.validate_full_rows(rows(['2026-01-02']), local) == (None, 'server_behind')


def test_truncated_server_copy_is_refused():
    local = frame([f'2026-01-{d:02d}' for d in range(1, 21)])
    assert sync.validate_full_rows(rows(['2026-01-19', '2026-01-20']), local) == (None, 'server_much_shorter')


def test_split_adjusted_history_counts_as_changed():
    local = frame(['2026-01-02', '2026-01-05'], close=823.0)
    server = frame(['2026-01-02', '2026-01-05'], close=8.23)
    assert not sync.frames_equal(local, server)
    assert sync.frames_equal(local, frame(['2026-01-02', '2026-01-05'], close=823.0))
    assert not sync.frames_equal(None, server)


def test_spbd_patterns_are_exact_per_resource():
    assert sync.spbd_patterns(['0', '4'], 'IPAR') == ['spbd_0_IPAR_*', 'spbd_4_IPAR_*']


class FakeRedis:
    def __init__(self, keys):
        self.keys = set(keys)

    def scan_iter(self, match, count):
        prefix = match[:-1]
        return [k for k in self.keys if k.startswith(prefix)]

    def delete(self, *keys):
        self.keys -= set(keys)
        return len(keys)


def test_clear_price_cache_only_touches_that_symbol():
    r = FakeRedis({'spbd_4_IPAR_2025-01-02', 'spbd_4_IPARX_2025-01-02', 'spbd_4_IPA_2025-01-02', 'chartdata_v5_4_IPAR'})
    assert sync.clear_price_cache(r, ['4'], 'IPAR') == 1
    assert 'spbd_4_IPAR_2025-01-02' not in r.keys and 'spbd_4_IPARX_2025-01-02' in r.keys


def test_main_replaces_short_local_file(tmp_path, monkeypatch):
    folder = tmp_path / 'US'
    folder.mkdir()
    frame(['2002-01-02', '2002-01-03']).to_csv(folder / 'IPAR.csv')
    frame(['2002-01-02', '2002-01-03']).to_csv(folder / 'AAPL.csv')
    monkeypatch.setattr(sync.config, 'csv_folder', str(tmp_path) + '/')
    monkeypatch.setattr(sync, 'resource_symbols_by_exchange', lambda only: {'US': (['4'], ['IPAR', 'AAPL', 'LBR'])})
    monkeypatch.setattr(sync, '_redis_client', lambda: None)
    monkeypatch.setattr(sync, 'STATUS_FILE', str(tmp_path / 'status.json'))
    import data_updater.update_client2 as uc
    monkeypatch.setattr(uc, 'set_file_date_tomorrow_if_post_market', lambda p: None)
    served = {'IPAR': rows(['1989-01-03', '2002-01-02', '2002-01-03']), 'AAPL': rows(['2002-01-02', '2002-01-03'])}
    monkeypatch.setattr(sync, 'request_symbol_update', lambda rid, s, last: {'update': served[s]})
    assert sync.main([]) == 0
    assert pd.read_csv(folder / 'IPAR.csv')['date'].iloc[0] == '1989-01-03'
    assert len(pd.read_csv(folder / 'AAPL.csv')) == 2
    assert not (folder / 'LBR.csv').exists()


def test_dry_run_writes_nothing(tmp_path, monkeypatch):
    folder = tmp_path / 'US'
    folder.mkdir()
    frame(['2002-01-02']).to_csv(folder / 'IPAR.csv')
    monkeypatch.setattr(sync.config, 'csv_folder', str(tmp_path) + '/')
    monkeypatch.setattr(sync, 'resource_symbols_by_exchange', lambda only: {'US': (['4'], ['IPAR'])})
    monkeypatch.setattr(sync, 'STATUS_FILE', str(tmp_path / 'status.json'))
    monkeypatch.setattr(sync, 'request_symbol_update', lambda rid, s, last: {'update': rows(['1989-01-03', '2002-01-02'])})
    assert sync.main(['--dry-run']) == 0
    assert pd.read_csv(folder / 'IPAR.csv')['date'].iloc[0] == '2002-01-02'
    assert not (tmp_path / 'status.json').exists()


def _setup(tmp_path, monkeypatch, symbols, served):
    folder = tmp_path / 'US'
    folder.mkdir(exist_ok=True)
    monkeypatch.setattr(sync.config, 'csv_folder', str(tmp_path) + '/')
    monkeypatch.setattr(sync, 'resource_symbols_by_exchange', lambda only: {'US': (['4'], symbols)})
    monkeypatch.setattr(sync, '_redis_client', lambda: None)
    monkeypatch.setattr(sync, 'STATUS_FILE', str(tmp_path / 'status.json'))
    import data_updater.update_client2 as uc
    monkeypatch.setattr(uc, 'set_file_date_tomorrow_if_post_market', lambda p: None)
    monkeypatch.setattr(sync, 'request_symbol_update', lambda rid, s, last: {'update': served[s]})
    return folder


def test_existing_only_never_adds_files(tmp_path, monkeypatch):
    served = {'IPAR': rows(['1989-01-03', '2002-01-02']), 'NEWCO': rows(['2020-01-02'])}
    folder = _setup(tmp_path, monkeypatch, ['IPAR', 'NEWCO'], served)
    frame(['2002-01-02']).to_csv(folder / 'IPAR.csv')
    assert sync.main(['--existing-only']) == 0
    assert pd.read_csv(folder / 'IPAR.csv')['date'].iloc[0] == '1989-01-03'
    assert not (folder / 'NEWCO.csv').exists()


def test_low_disk_stops_writes_and_fails(tmp_path, monkeypatch):
    served = {'IPAR': rows(['1989-01-03', '2002-01-02'])}
    folder = _setup(tmp_path, monkeypatch, ['IPAR'], served)
    frame(['2002-01-02']).to_csv(folder / 'IPAR.csv')
    monkeypatch.setattr(sync, 'has_room', lambda folder, needed: False)
    assert sync.main([]) == 1
    assert pd.read_csv(folder / 'IPAR.csv')['date'].iloc[0] == '2002-01-02'


def test_has_room_respects_floor(tmp_path):
    assert sync.has_room(str(tmp_path), 0, min_free_bytes=0)
    assert not sync.has_room(str(tmp_path), 0, min_free_bytes=10 ** 18)
