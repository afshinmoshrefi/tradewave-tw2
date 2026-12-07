"""Analytics dataset registry: which opportunity/price release backs each analytics year.

One entry per analytics year. The per-year declarations live in config.ANALYTICS_DATASETS
(env-agnostic); a release that carries its own manifest (data/<year>/manifest.json) supplies
its release id, PE phase, risk-free rate and price cutoff from that manifest, so those values
are written once, by the generator, and never copied into code.

Contract (docs/TRADEWAVE_ECOSYSTEM.md, "Analytics year datasets"):
  * An explicit analytics_year must be a registered year, else AnalyticsYearUnavailable.
  * An omitted analytics_year resolves to the current America/New_York calendar year's release
    when it is installed, otherwise to the operational release (config.ANALYTICS_OPERATIONAL_YEAR)
    with a notice. While the operational release is the current year this is exactly the
    pre-registry behavior.
  * Loading is lazy and cheap: building the registry reads only small manifest/config files and
    checks a few paths. No dataset is loaded into memory here.

This module has no heavy imports so the appserver, the tests and tooling can all use it.
"""
from __future__ import annotations

import ast
import datetime as _dt
import hashlib
import json
import logging
import os
import threading
from dataclasses import dataclass
from typing import Mapping, Optional

LIVE = 'live'
FROZEN = 'frozen'

logger = logging.getLogger(__name__)


class AnalyticsYearUnavailable(ValueError):
    """An explicit analytics_year that is not installed on this server."""

    def __init__(self, requested, available_years):
        super().__init__(f'analytics_year {requested!r} is not available')
        self.requested = requested
        self.available_years = list(available_years)


@dataclass(frozen=True)
class AnalyticsDataset:
    year: int
    release_id: str
    data_root: str          # ends with '/'; holds <market>/ trees and <name>_symbols.csv
    csv_folder: str         # ends with '/'; <EXCHANGE>/<SYM>.csv price files
    price_source: str       # LIVE (downloaded + refreshed daily) or FROZEN (read-only snapshot)
    price_cutoff: Optional[str]
    pe_phase: int
    risk_free: float

    @property
    def frozen(self) -> bool:
        return self.price_source == FROZEN

    @property
    def pe_suffix(self) -> str:
        return f'_PE{self.pe_phase}'

    def symbols_path(self, resource_id, live_symbols_paths: Mapping[str, str]) -> str:
        """This release's <name>_symbols.csv for a market id. The file NAME comes from the
        live map (config.available_resources_path), so market exposure stays exactly the
        configured one; only the directory differs per release."""
        live_path = live_symbols_paths[str(resource_id)]
        return os.path.join(self.data_root, os.path.basename(live_path))

    def resource_folder(self, resource_id, live_symbols_paths: Mapping[str, str]) -> str:
        """Market folder with a trailing slash (opportunities/, opp_by_symbol/ live under it)."""
        return self.symbols_path(resource_id, live_symbols_paths).replace('_symbols.csv', '') + '/'

    def price_csv_path(self, exchange: str, symbol: str) -> str:
        return f'{self.csv_folder}{exchange}/{symbol}.csv'

    def last_entry_date(self, mode: Optional[str] = None) -> Optional[_dt.date]:
        """Last opportunity entry date this release can honestly offer, or None (no limit).

        Owner rule (2026-12-07): a frozen release's opportunity on date D is valid only if the
        same calendar date one year earlier had already happened at the price cutoff. With
        cutoff C the last valid entry date is C + 1 year (2027 release: cutoff 2026-12-03 ->
        2027-12-03; the cutoff day has a real close, confirmed by the analytics engine review
        2026-12-07; a Feb 29 cutoff maps to Feb 28). The owner
        clarified that the same limit applies in every mode, PE included, so `mode` is
        accepted for call-site clarity but does not change the answer. A live release keeps
        no limit (its prices keep moving with the calendar)."""
        del mode  # one limit per frozen release, every mode
        if not self.frozen or not self.price_cutoff:
            return None
        cutoff = _dt.date.fromisoformat(str(self.price_cutoff)[:10])
        try:
            return cutoff.replace(year=cutoff.year + 1)
        except ValueError:  # Feb 29 cutoff -> Feb 28 of the next year
            return _dt.date(cutoff.year + 1, 2, 28)

    def entry_date_valid(self, value) -> bool:
        """True when `value` (date or 'YYYY-MM-DD...') is on or before last_entry_date()."""
        limit = self.last_entry_date()
        if limit is None:
            return True
        if not isinstance(value, _dt.date):
            value = _dt.date.fromisoformat(str(value)[:10])
        return value <= limit

    def public(self) -> dict:
        return {
            'year': self.year,
            'release_id': self.release_id,
            'price_source': self.price_source,
            'price_cutoff': self.price_cutoff,
            'pe_phase': self.pe_phase,
            'risk_free': self.risk_free,
            # None = no limit (live release). Same limit in consecutive and PE mode.
            'last_entry_date': (self.last_entry_date().isoformat()
                                if self.last_entry_date() else None),
        }


@dataclass(frozen=True)
class Resolution:
    dataset: AnalyticsDataset
    explicit: bool
    fallback: bool              # omitted AND the current year's release is not installed
    current_year: int           # America/New_York calendar year used for the omitted default
    available_years: tuple
    notice: Optional[str] = None

    @property
    def year(self) -> int:
        return self.dataset.year

    @property
    def release_id(self) -> str:
        return self.dataset.release_id

    @property
    def logic_year(self) -> int:
        """The calendar year the route logic treats as 'this year' (table year, PE phase,
        future-date clamp). For a resolved release it is the release year. In the fallback
        case it stays the clock year, exactly as before the registry existed, because the
        operational tree is whatever the live pipeline has generated."""
        return self.current_year if self.fallback else self.dataset.year

    @property
    def pe_phase(self) -> int:
        return self.current_year % 4 if self.fallback else self.dataset.pe_phase

    @property
    def pe_suffix(self) -> str:
        return f'_PE{self.pe_phase}'

    @property
    def last_entry_date(self) -> Optional[_dt.date]:
        """The resolved release's last valid opportunity entry date (None = no limit)."""
        return self.dataset.last_entry_date()

    @property
    def cache_tag(self) -> str:
        """Redis key component. Fallback keeps the logic year in the tag so a fallback
        response can never be served for an explicit request of the same release."""
        if self.fallback:
            return f'{self.dataset.release_id}@{self.current_year}'
        return self.dataset.release_id


def _read_release_config(path: str) -> dict:
    """Literal top-level assignments of a release's config.py (never executed)."""
    values = {}
    if not os.path.exists(path):
        return values
    with open(path, encoding='utf-8') as handle:
        tree = ast.parse(handle.read(), filename=path)
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                values[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                continue
    return values


def _with_slash(path: str) -> str:
    return path if path.endswith('/') else path + '/'


def _build_dataset(year: int, spec: Mapping) -> Optional[AnalyticsDataset]:
    data_root = _with_slash(str(spec['data_root']))
    csv_folder = _with_slash(str(spec.get('csv_folder') or os.path.join(data_root, 'csv')))
    price_source = spec.get('price_source', LIVE)
    if price_source not in (LIVE, FROZEN):
        raise ValueError(f'analytics dataset {year}: unknown price_source {price_source!r}')
    manifest_name = spec.get('manifest')
    if not manifest_name:
        return AnalyticsDataset(
            year=int(year),
            release_id=str(spec['release_id']),
            data_root=data_root,
            csv_folder=csv_folder,
            price_source=price_source,
            price_cutoff=spec.get('price_cutoff'),
            pe_phase=int(spec['pe_phase']),
            risk_free=float(spec['risk_free']),
        )

    manifest_path = os.path.join(data_root, manifest_name)
    if not os.path.exists(manifest_path):
        return None  # release not installed on this box (staging/prod may lack it)
    with open(manifest_path, 'rb') as handle:
        raw = handle.read()
    manifest = json.loads(raw)
    release_cfg = _read_release_config(os.path.join(data_root, 'config.py'))
    base_y = int(manifest['base_y'])
    if base_y != int(year):
        raise ValueError(f'analytics dataset {year}: manifest base_y is {base_y}')
    pe_phase = int(manifest['pe_phase'])
    risk_free = float(manifest['free_rate'])
    if 'free_return' in release_cfg and float(release_cfg['free_return']) != risk_free:
        raise ValueError(f'analytics dataset {year}: manifest free_rate {risk_free} '
                         f'!= config.py free_return {release_cfg["free_return"]}')
    if 'pe_phase' in release_cfg and int(release_cfg['pe_phase']) != pe_phase:
        raise ValueError(f'analytics dataset {year}: manifest pe_phase disagrees with config.py')
    digest = manifest.get('original_sha256') or hashlib.sha256(raw).hexdigest()
    price_cutoff = release_cfg.get('price_cutoff') or manifest.get('price_cutoff')
    if price_source == FROZEN and not price_cutoff:
        raise ValueError(f'analytics dataset {year}: a frozen release needs a price_cutoff')
    return AnalyticsDataset(
        year=base_y,
        release_id=f'tw{base_y}-{str(digest)[:12]}',
        data_root=data_root,
        csv_folder=csv_folder,
        price_source=price_source,
        price_cutoff=str(price_cutoff) if price_cutoff else None,
        pe_phase=pe_phase,
        risk_free=risk_free,
    )


class AnalyticsRegistry:
    def __init__(self, declarations: Mapping, operational_year: int):
        self.operational_year = int(operational_year)
        datasets = {}
        for year, spec in sorted(declarations.items()):
            try:
                dataset = _build_dataset(int(year), spec)
            except Exception:
                if int(year) == self.operational_year:
                    raise  # the operational release must always load; fail fast
                logger.exception('analytics dataset %s is malformed and was not registered', year)
                continue
            if dataset is not None:
                datasets[dataset.year] = dataset
        if self.operational_year not in datasets:
            raise ValueError(f'operational analytics year {self.operational_year} is not registered')
        self.datasets = datasets

    @property
    def available_years(self) -> tuple:
        return tuple(sorted(self.datasets))

    @property
    def operational(self) -> AnalyticsDataset:
        return self.datasets[self.operational_year]

    def get(self, year) -> Optional[AnalyticsDataset]:
        return self.datasets.get(int(year))

    def resolve(self, requested, today: _dt.date) -> Resolution:
        current_year = int(today.year)
        available = self.available_years
        raw = '' if requested is None else str(requested).strip()
        if raw:
            if not (len(raw) == 4 and raw.isdigit()) or int(raw) not in self.datasets:
                raise AnalyticsYearUnavailable(raw, available)
            return Resolution(self.datasets[int(raw)], True, False, current_year, available)
        if current_year in self.datasets:
            return Resolution(self.datasets[current_year], False, False, current_year, available)
        notice = (f'Analytics year {current_year} is not installed on this server. '
                  f'Showing the {self.operational_year} release.')
        return Resolution(self.operational, False, True, current_year, available, notice)


_lock = threading.Lock()
_registry: Optional[AnalyticsRegistry] = None


def get_registry(config_module=None) -> AnalyticsRegistry:
    """Process-wide registry, built on first use from config.ANALYTICS_DATASETS."""
    global _registry
    if _registry is None:
        with _lock:
            if _registry is None:
                if config_module is None:
                    import config as config_module  # noqa: PLC0415 - lazy on purpose
                _registry = AnalyticsRegistry(config_module.ANALYTICS_DATASETS,
                                              config_module.ANALYTICS_OPERATIONAL_YEAR)
    return _registry


def set_registry(registry: Optional[AnalyticsRegistry]) -> None:
    """Replace (or with None, reset) the process registry. Tests only."""
    global _registry
    with _lock:
        _registry = registry
