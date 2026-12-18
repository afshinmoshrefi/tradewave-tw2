import {
  parseNamedPeriodLink, namedPeriodLinkSearch, searchWithoutNamedPeriod, splitYearsSpec, yearsSpec,
  planEnterNamedPeriod, planExitNamedPeriod, namedPeriodStatusText, namedPeriodSourceText,
  namedSeasonLabel, namedPeriodPriceWindow, namedPeriodStatsWindow, namedTrendLabels, namedTrendSeries,
  namedResponseMatches, isSameNamedView,
} from './namedPeriod';
import { parseViewerPatternLink } from './viewerPatternLink';
import { searchAfterReload } from './refreshReset';
import { isAnalyticsDatasetUrl, withAnalyticsYear } from './analyticsYear';

const resources = { 1: 'DJ30', 5: 'S&P 500', 6: 'Nasdaq 100' };

// Engine row shapes (appserver getNamedPeriod): Santa Claus Rally, base = prior close.
const rows = [
  {
    year: 2023, pct: '1.03,1.6,-0.2', price: '4754.63,4742.83', completed: true,
    entry_trade_date: '2023-12-22', exit_trade_date: '2024-01-03', period_exit_date: '2024-01-03',
    trading_days: 7, base_date: '2023-12-21', base_price: 4746.75, high_date: '2023-12-28', low_date: '2024-01-03',
  },
  {
    year: 2024, pct: '-0.53,1.1,-0.9', price: '5974.0698,5942.4702', completed: true,
    entry_trade_date: '2024-12-24', exit_trade_date: '2025-01-03', period_exit_date: '2025-01-03',
    trading_days: 7, base_date: '2024-12-23', base_price: 5974.0698, high_date: '2024-12-24', low_date: '2024-12-31',
  },
  {
    year: 2025, pct: '0,0,0', price: '0,0', completed: false,
    entry_trade_date: '2025-12-24', exit_trade_date: null, period_exit_date: '2026-01-05',
    trading_days: 7, base_date: null, base_price: null, high_date: null, low_date: null,
  },
];

describe('named period link', () => {
  test('parses the bare id with no optional fields', () => {
    expect(parseNamedPeriodLink('?np=santa_claus_rally', resources)).toEqual({
      id: 'santa_claus_rally', market: null, resource: null, symbol: null, years: null,
    });
  });

  test('parses market, symbol and years (count and PE syntax)', () => {
    expect(parseNamedPeriodLink('?np=Santa_Claus_Rally&m=6&sym=qqq&years=pe2-12', resources)).toEqual({
      id: 'santa_claus_rally', market: '6', resource: 'Nasdaq 100', symbol: 'QQQ', years: 'pe2-12',
    });
    expect(parseNamedPeriodLink('?np=santa_claus_rally&years=20', resources).years).toBe('20');
  });

  test('rejects malformed links before any state changes', () => {
    expect(parseNamedPeriodLink('', resources)).toBeNull();
    expect(parseNamedPeriodLink('?np=', resources)).toBeNull();
    expect(parseNamedPeriodLink('?np=../etc', resources)).toBeNull();
    expect(parseNamedPeriodLink('?np=santa_claus_rally&m=99', resources)).toBeNull();
    expect(parseNamedPeriodLink('?np=santa_claus_rally&sym=$$$', resources)).toBeNull();
    expect(parseNamedPeriodLink('?np=santa_claus_rally&years=0', resources)).toBeNull();
    expect(parseNamedPeriodLink('?np=santa_claus_rally&years=pe7-10', resources)).toBeNull();
  });

  test('the existing ?o= link wins and keeps parsing exactly as before', () => {
    const o = window.btoa('5|SPX|2026-12-24|14|10');
    const search = `?o=${encodeURIComponent(o)}&np=santa_claus_rally`;
    expect(parseNamedPeriodLink(search, resources)).toBeNull();
    expect(parseViewerPatternLink(search, resources)).toMatchObject({
      market: '5', symbol: 'SPX', date: '2026-12-24', days: '14', years: '10',
    });
  });

  test('writes the np form and round-trips through the parser', () => {
    const search = namedPeriodLinkSearch({ id: 'santa_claus_rally', market: '5', symbol: 'spx', years: 'pe2-10' });
    expect(search).toBe('?np=santa_claus_rally&m=5&sym=SPX&years=pe2-10');
    expect(parseNamedPeriodLink(search, resources)).toMatchObject({ id: 'santa_claus_rally', market: '5', symbol: 'SPX', years: 'pe2-10' });
    expect(namedPeriodLinkSearch({ id: 'santa_claus_rally' }, { view: 'trend', empty: '' })).toBe('?np=santa_claus_rally&view=trend');
  });

  test('leaving named mode removes every named param and keeps the rest', () => {
    expect(searchWithoutNamedPeriod('?np=santa_claus_rally&m=5&sym=SPX&years=10&analytics_year=2027')).toBe('?analytics_year=2027');
    expect(searchWithoutNamedPeriod('?np=santa_claus_rally')).toBe('');
  });

  test('a browser refresh keeps the named link (only the analytics year is dropped)', () => {
    expect(searchAfterReload('?np=santa_claus_rally&m=5&sym=SPX&years=10')).toBeNull();
    expect(searchAfterReload('?np=santa_claus_rally&m=5&sym=SPX&years=10&analytics_year=2027'))
      .toBe('?np=santa_claus_rally&m=5&sym=SPX&years=10');
  });

  test('/NamedPeriod carries the tab analytics year like ChartData4', () => {
    const url = 'https://x/appserver/NamedPeriod/5/santa_claus_rally/SPX/10?token=t';
    expect(isAnalyticsDatasetUrl(url)).toBe(true);
    expect(withAnalyticsYear(url, 2027)).toBe(url + '&analytics_year=2027');
  });

  test('years spec splits and joins like the ?o= link', () => {
    expect(splitYearsSpec('pe2-12')).toEqual({ pe: 'pe2', years: '12' });
    expect(splitYearsSpec('pe1')).toEqual({ pe: 'pe1', years: '10' });
    expect(splitYearsSpec('15')).toEqual({ pe: 'cons', years: '15' });
    expect(yearsSpec('12', 'pe2')).toBe('pe2-12');
    expect(yearsSpec('15', 'cons')).toBe('15');
    expect(yearsSpec('junk', 'cons')).toBe('10');
  });
});

describe('enter and exit named period mode', () => {
  const normal = {
    namedPeriod: null, market: '1', symbol: 'AAPL', startDate: '2026-03-02', daysOut: '30',
    seasonalYears: '15', PEselected: 'cons', trendChartStartDate: '2026-02-16',
  };

  test('defaults to S&P 500 / SPX and keeps the viewer years when the link has none', () => {
    const plan = planEnterNamedPeriod({ id: 'santa_claus_rally' }, normal);
    expect(plan.namedPeriod).toEqual({ id: 'santa_claus_rally' });
    expect(plan.view).toEqual({ market: '5', symbol: 'SPX', years: null, pe: null });
  });

  test('a market with no symbol (nothing loaded yet) still uses the SPX default market', () => {
    // Seasonal periods menu on a fresh viewer: market 2 (S&P 500 stocks), no symbol.
    const plan = planEnterNamedPeriod({ id: 'santa_claus_rally', market: '2', symbol: '' }, { ...normal, symbol: '' });
    expect(plan.view).toEqual({ market: '5', symbol: 'SPX', years: null, pe: null });
  });

  test('uses the requested market, symbol and PE years', () => {
    const plan = planEnterNamedPeriod({ id: 'santa_claus_rally', market: '6', symbol: 'qqq', years: 'pe2-12' }, normal);
    expect(plan.view).toEqual({ market: '6', symbol: 'QQQ', years: '12', pe: 'pe2' });
  });

  test('remembers the open pattern so Exit can go back to it', () => {
    const plan = planEnterNamedPeriod({ id: 'santa_claus_rally' }, normal);
    expect(plan.returnTo).toEqual({
      market: '1', symbol: 'AAPL', startDate: '2026-03-02', daysOut: '30',
      seasonalYears: '15', PEselected: 'cons', trendChartStartDate: '2026-02-16',
    });
    expect(planExitNamedPeriod(plan.returnTo)).toEqual({ namedPeriod: null, restoreView: plan.returnTo });
  });

  test('no pattern loaded: Exit stays on the normal viewer with nothing to restore', () => {
    const plan = planEnterNamedPeriod({ id: 'santa_claus_rally' }, { ...normal, symbol: '' });
    expect(plan.returnTo).toBeNull();
    expect(planExitNamedPeriod(plan.returnTo)).toEqual({ namedPeriod: null, restoreView: null });
  });

  test('a second entry while named keeps the first return point', () => {
    const plan = planEnterNamedPeriod({ id: 'santa_claus_rally', symbol: 'QQQ' }, { ...normal, namedPeriod: { id: 'santa_claus_rally' } });
    expect(plan.keepReturnTo).toBe(true);
    expect(plan.returnTo).toBeNull();
  });

  test('loading another pattern exits without restoring', () => {
    const plan = planEnterNamedPeriod({ id: 'santa_claus_rally' }, normal);
    expect(planExitNamedPeriod(plan.returnTo, { restore: false })).toEqual({ namedPeriod: null, restoreView: null });
  });

  test('rejects an invalid id', () => {
    expect(planEnterNamedPeriod({ id: 'Santa Rally!' }, normal)).toBeNull();
    expect(planEnterNamedPeriod(null, normal)).toBeNull();
  });
});

describe('bar click price window', () => {
  test('uses the row own base date through its exit, not startDate + daysOut', () => {
    expect(namedPeriodPriceWindow(rows, 2024)).toEqual({ start: '2024-12-23', end: '2025-01-03', days: 11 });
    expect(namedPeriodPriceWindow(rows, '2023')).toEqual({ start: '2023-12-21', end: '2024-01-03', days: 13 });
  });

  test('the upcoming season falls back to its entry and period exit', () => {
    expect(namedPeriodPriceWindow(rows, 2025)).toEqual({ start: '2025-12-24', end: '2026-01-05', days: 12 });
  });

  test('an entry-close period (no base date) starts at the entry date', () => {
    const entryClose = [{ ...rows[1], base_date: null }];
    expect(namedPeriodPriceWindow(entryClose, 2024).start).toBe('2024-12-24');
  });

  test('unknown year or missing rows give no window', () => {
    expect(namedPeriodPriceWindow(rows, 1999)).toBeNull();
    expect(namedPeriodPriceWindow(null, 2024)).toBeNull();
  });

  test('tooltip and readout show the season exact dates', () => {
    expect(namedSeasonLabel(rows[1])).toBe('Dec 24, 2024 – Jan 3, 2025');
    expect(namedSeasonLabel({ year: 2020, pct: '1,1,1' })).toBe('');
  });
});

describe('trading-day trend chart', () => {
  test('prior-close periods start at Day 0', () => {
    const trend = { base: 'prior_close', days: 8, average: [0, 0.2, 0.31, 0.4, 0.5, 0.62, 0.9, 1.3], years: {} };
    expect(namedTrendLabels(trend)).toEqual(['Day 0', 'Day 1', 'Day 2', 'Day 3', 'Day 4', 'Day 5', 'Day 6', 'Day 7']);
    expect(namedTrendSeries(trend).values).toEqual(trend.average);
  });

  test('entry-close periods start at Day 1', () => {
    expect(namedTrendLabels({ base: 'entry_close', average: [0, 0.5, 0.7] })).toEqual(['Day 1', 'Day 2', 'Day 3']);
  });

  test('missing or malformed trend draws nothing', () => {
    expect(namedTrendLabels(null)).toEqual([]);
    expect(namedTrendSeries({ base: 'prior_close', average: [0, 'x'] })).toEqual({ labels: [], values: [] });
  });
});

describe('header text', () => {
  const period = {
    id: 'santa_claus_rally', name: 'Santa Claus Rally', source: "Yale and Jeffrey Hirsch, Stock Trader's Almanac",
    definition: 'The last 5 trading days of December and the first 2 trading days of January, 7 trading days in all.',
    entry: '2026-12-24', exit: '2027-01-05', status: 'upcoming', today: '2026-12-10',
  };

  test('upcoming season counts the days to its start', () => {
    expect(namedPeriodStatusText(period)).toBe('Next: Dec 24 – Jan 5 (starts in 14 days)');
    expect(namedPeriodStatusText({ ...period, today: '2026-12-23' })).toBe('Next: Dec 24 – Jan 5 (starts in 1 day)');
  });

  test('active season says it is running', () => {
    expect(namedPeriodStatusText({ ...period, status: 'active', today: '2026-12-28' })).toBe('Running now: Dec 24 – Jan 5');
  });

  test('definition carries its source and no em dash', () => {
    const text = namedPeriodSourceText(period);
    expect(text).toBe("The last 5 trading days of December and the first 2 trading days of January, 7 trading days in all. (Yale and Jeffrey Hirsch, Stock Trader's Almanac)");
    expect(text).not.toMatch(/\u2014/);
    expect(namedPeriodStatusText(period)).not.toMatch(/\u2014/);
  });

  test('stats panel window is this season entry through exit', () => {
    expect(namedPeriodStatsWindow(period)).toEqual({ startDate: '2026-12-24', daysOut: '13' });
    expect(namedPeriodStatsWindow(null)).toEqual({});
  });
});

describe('response echo', () => {
  const request = { id: 'santa_claus_rally', market: '5', symbol: 'SPX' };
  test('accepts the matching echo (years may be capped by the server)', () => {
    expect(namedResponseMatches(request, { request: { period_id: 'santa_claus_rally', market: '5', symbol: 'SPX', years: 5 } })).toBe(true);
  });
  test('drops another period, market or symbol', () => {
    expect(namedResponseMatches(request, { request: { period_id: 'other', market: '5', symbol: 'SPX' } })).toBe(false);
    expect(namedResponseMatches(request, { request: { period_id: 'santa_claus_rally', market: '6', symbol: 'SPX' } })).toBe(false);
    expect(namedResponseMatches(request, {})).toBe(false);
  });
});

describe('date range surfaces', () => {
  const { viewWindow } = require('./namedPeriod');
  test('normal mode keeps the viewer start date and days', () => {
    expect(viewWindow({ startDate: '2026-03-02', daysOut: '30' })).toEqual({ startDate: '2026-03-02', daysOut: '30' });
  });
  test('named mode shows this season, and nothing stale while it loads', () => {
    const props = { namedPeriod: { id: 'santa_claus_rally' }, startDate: '2026-03-02', daysOut: '30' };
    expect(viewWindow(props)).toEqual({ startDate: '', daysOut: '' });
    expect(viewWindow({ ...props, namedPeriodData: { period: { entry: '2026-12-24', exit: '2027-01-05' } } }))
      .toEqual({ startDate: '2026-12-24', daysOut: '13' });
  });
});

// ---------------------------------------------------------------------------------------
// Tara named_period action (phase 3)
// ---------------------------------------------------------------------------------------
describe('planTaraNamedPeriodAction', () => {
  const { planTaraNamedPeriodAction, namedViewSnapshot } = require('./namedPeriod');
  const { taraViewKey } = require('./taraActionContract');

  test('plans the enterNamedPeriod request and the target the transaction waits for', () => {
    const plan = planTaraNamedPeriodAction(
      { named_period: 'santa_claus_rally', market: '5', symbol: 'ndx', years: 12 },
      { seasonalYears: '10' },
    );
    expect(plan).toEqual({
      target: { named_period: 'santa_claus_rally', market: '5', symbol: 'NDX', years: 12, pe_cycle: 'cons' },
      enter: { id: 'santa_claus_rally', market: '5', symbol: 'NDX', years: '12' },
    });
    // The viewer state enterNamedPeriod produces gives the same key.
    const planned = planEnterNamedPeriod(plan.enter, {});
    const shown = namedViewSnapshot({
      id: planned.namedPeriod.id, market: planned.view.market, symbol: planned.view.symbol,
      seasonalYears: planned.view.years, PEselected: planned.view.pe,
    });
    expect(taraViewKey(shown)).toBe(taraViewKey(plan.target));
  });

  test('missing years keep the viewer years; invalid specs are refused', () => {
    expect(planTaraNamedPeriodAction(
      { named_period: 'santa_claus_rally', market: '5', symbol: 'SPX' }, { seasonalYears: '15' },
    ).target.years).toBe(15);
    expect(planTaraNamedPeriodAction({ named_period: 'Bad Id', market: '5', symbol: 'SPX', years: 5 })).toBeNull();
    expect(planTaraNamedPeriodAction({ named_period: 'santa_claus_rally', symbol: 'SPX', years: 5 })).toBeNull();
    expect(planTaraNamedPeriodAction({ named_period: 'santa_claus_rally', market: '5', symbol: '$$', years: 5 })).toBeNull();
    expect(planTaraNamedPeriodAction({ named_period: 'santa_claus_rally', market: '5', symbol: 'SPX' }, {})).toBeNull();
    expect(planTaraNamedPeriodAction(null)).toBeNull();
  });

  test('the named snapshot changes key when the user changes market, symbol, years or cycle', () => {
    const base = { id: 'santa_claus_rally', market: '5', symbol: 'SPX', seasonalYears: '12', PEselected: 'cons' };
    const key = taraViewKey(namedViewSnapshot(base));
    expect(key).toBe('np|santa_claus_rally|5|SPX|12|cons');
    [{ market: '6' }, { symbol: 'NDX' }, { seasonalYears: '10' }, { PEselected: 'pe2' }]
      .forEach(change => expect(taraViewKey(namedViewSnapshot({ ...base, ...change }))).not.toBe(key));
  });
});

// ---------------------------------------------------------------------------------------
// Lead-in condition (phase 4): &lead_in=up|down
// ---------------------------------------------------------------------------------------
describe('lead-in condition', () => {
  const {
    planTaraNamedPeriodAction, namedViewSnapshot, namedConditionText,
  } = require('./namedPeriod');
  const { taraViewKey } = require('./taraActionContract');

  test('the link parses, writes and round-trips lead_in; a bad value invalidates the link', () => {
    const link = parseNamedPeriodLink('?np=santa_claus_rally&m=5&sym=SPX&years=20&lead_in=Down', resources);
    expect(link.leadIn).toBe('down');
    const search = namedPeriodLinkSearch({ id: 'santa_claus_rally', market: '5', symbol: 'SPX', years: '20', leadIn: 'down' });
    expect(search).toBe('?np=santa_claus_rally&m=5&sym=SPX&years=20&lead_in=down');
    expect(parseNamedPeriodLink(search, resources).leadIn).toBe('down');
    expect(parseNamedPeriodLink('?np=santa_claus_rally&lead_in=flat', resources)).toBeNull();
    expect(parseNamedPeriodLink('?np=santa_claus_rally', resources).leadIn).toBeUndefined();
    expect(namedPeriodLinkSearch({ id: 'santa_claus_rally', leadIn: 'sideways' })).toBe('?np=santa_claus_rally');
    expect(searchWithoutNamedPeriod('?np=santa_claus_rally&lead_in=down&view=x')).toBe('?view=x');
  });

  test('entering keeps the condition in the named state only when valid', () => {
    expect(planEnterNamedPeriod({ id: 'santa_claus_rally', leadIn: 'down' }, {}).namedPeriod)
      .toEqual({ id: 'santa_claus_rally', leadIn: 'down' });
    expect(planEnterNamedPeriod({ id: 'santa_claus_rally', leadIn: 'x' }, {}).namedPeriod)
      .toEqual({ id: 'santa_claus_rally' });
  });

  test('a Tara lead_in action plans a conditioned target with its own key', () => {
    const plan = planTaraNamedPeriodAction(
      { named_period: 'santa_claus_rally', market: '5', symbol: 'SPX', years: 20, lead_in: 'down' }, {},
    );
    expect(plan.target.lead_in).toBe('down');
    expect(plan.enter.leadIn).toBe('down');
    expect(taraViewKey(plan.target)).toBe('np|santa_claus_rally|5|SPX|20|cons|down');
    const planned = planEnterNamedPeriod(plan.enter, {});
    const shown = namedViewSnapshot({
      id: planned.namedPeriod.id, market: planned.view.market, symbol: planned.view.symbol,
      seasonalYears: planned.view.years, PEselected: planned.view.pe, leadIn: planned.namedPeriod.leadIn,
    });
    expect(taraViewKey(shown)).toBe(taraViewKey(plan.target));
    // The unconditioned view is a different view.
    expect(taraViewKey({ ...shown, lead_in: undefined })).toBe('np|santa_claus_rally|5|SPX|20|cons');
    expect(planTaraNamedPeriodAction(
      { named_period: 'santa_claus_rally', market: '5', symbol: 'SPX', years: 20, lead_in: 'flat' }, {},
    )).toBeNull();
  });

  test('the response echo must carry the same condition', () => {
    const request = { id: 'santa_claus_rally', market: '5', symbol: 'SPX', leadIn: 'down' };
    const echo = { period_id: 'santa_claus_rally', market: '5', symbol: 'SPX', years: 20 };
    expect(namedResponseMatches(request, { request: { ...echo, lead_in: 'down' } })).toBe(true);
    expect(namedResponseMatches(request, { request: echo })).toBe(false);
    expect(namedResponseMatches({ ...request, leadIn: null }, { request: { ...echo, lead_in: 'down' } })).toBe(false);
    expect(namedResponseMatches({ ...request, leadIn: null }, { request: echo })).toBe(true);
  });

  test('banner line comes from the engine condition block', () => {
    expect(namedConditionText({ lead_in: 'down', month: 12, month_name: 'December', matched: 6, of_total: 20 }))
      .toBe('Only years when December was down: 6 of 20');
    expect(namedConditionText(null)).toBe('');
    expect(namedConditionText({ lead_in: 'flat', month_name: 'December', matched: 1, of_total: 2 })).toBe('');
  });
});

// Owner 2026-12-11: calendar periods are ordinary date ranges; moving periods keep named mode.
describe('calendar named periods', () => {
  const np = require('./namedPeriod');
  const { monthsAndQtrsMenu } = require('./Common');

  test('only the four fixed-date periods are calendar periods', () => {
    expect(Object.keys(np.CALENDAR_NAMED_PERIODS).sort()).toEqual(
      ['best_six_months', 'january_barometer', 'september', 'worst_six_months']);
    expect(np.isCalendarNamedPeriod('worst_six_months')).toBe(true);
    expect(np.isCalendarNamedPeriod('santa_claus_rally')).toBe(false);
    expect(np.isCalendarNamedPeriod('thanksgiving')).toBe(false);
    expect(np.isCalendarNamedPeriod('first_five_days')).toBe(false);
  });

  test('window is the preset-style range in the given year', () => {
    expect(np.calendarPeriodWindow('worst_six_months', '2026-12-11')).toEqual({ startDate: '2026-05-01', daysOut: 184 });
    expect(np.calendarPeriodWindow('best_six_months', '2026-12-11')).toEqual({ startDate: '2026-11-01', daysOut: 181 });
    expect(np.calendarPeriodWindow('best_six_months', '2027-06-01')).toEqual({ startDate: '2027-11-01', daysOut: 182 }); // 2028 is a leap year
    expect(np.calendarPeriodWindow('september', '2026-01-05')).toEqual({ startDate: '2026-09-01', daysOut: 30 });
    expect(np.calendarPeriodWindow('january_barometer', '2026-12-11')).toEqual({ startDate: '2026-01-01', daysOut: 31 });
    expect(np.calendarPeriodWindow('santa_claus_rally', '2026-12-11')).toBeNull();
  });

  test('Presets menu lists every period under a disabled Seasonal periods heading', () => {
    const labels = monthsAndQtrsMenu.map((o) => o.label);
    const head = labels.indexOf('Seasonal periods');
    expect(head).toBeGreaterThan(0);
    expect(monthsAndQtrsMenu[head].type).toBe('SEP');
    expect(labels.slice(head + 1)).toEqual(np.NAMED_PERIOD_PRESETS.map((p) => p.label));
    monthsAndQtrsMenu.slice(head + 1).forEach((o, i) => {
      expect(o.namedPeriod).toBe(np.NAMED_PERIOD_PRESETS[i].id);
    });
    expect(new Set(monthsAndQtrsMenu.map((o) => o.id)).size).toBe(monthsAndQtrsMenu.length);
  });
});

describe('lead month (owner 2026-12-11: a condition on another whole month)', () => {
  const { taraViewKey } = require('./taraActionContract');
  const { planTaraNamedPeriodAction, namedViewSnapshot } = require('./namedPeriod');
  test('links, Tara actions, keys and echo checks carry lead_month', () => {
    const link = parseNamedPeriodLink('?np=santa_claus_rally&m=5&sym=SPX&lead_in=down&lead_month=11', { 5: 'INDICES COMMON' });
    expect(link.leadIn).toBe('down');
    expect(link.leadMonth).toBe(11);
    expect(parseNamedPeriodLink('?np=santa_claus_rally&lead_month=11', {})).toBeNull();
    expect(parseNamedPeriodLink('?np=santa_claus_rally&lead_in=down&lead_month=13', {})).toBeNull();
    expect(namedPeriodLinkSearch({ id: 'santa_claus_rally', market: '5', symbol: 'SPX', leadIn: 'down', leadMonth: 11 }))
      .toBe('?np=santa_claus_rally&m=5&sym=SPX&lead_in=down&lead_month=11');
    const plan = planTaraNamedPeriodAction({ named_period: 'santa_claus_rally', market: '5', symbol: 'SPX', years: 20, lead_in: 'down', lead_month: 11 });
    expect(plan.enter.leadMonth).toBe(11);
    expect(plan.target.lead_month).toBe(11);
    expect(planTaraNamedPeriodAction({ named_period: 'santa_claus_rally', market: '5', symbol: 'SPX', years: 20, lead_month: 11 })).toBeNull();
    const snap = namedViewSnapshot({ id: 'santa_claus_rally', market: '5', symbol: 'SPX', seasonalYears: '20', PEselected: 'cons', leadIn: 'down', leadMonth: 11 });
    expect(snap.lead_month).toBe(11);
    expect(taraViewKey(snap)).toBe(taraViewKey(plan.target));
    expect(taraViewKey(snap)).not.toBe(taraViewKey({ ...plan.target, lead_month: undefined }));
    const request = { id: 'santa_claus_rally', market: '5', symbol: 'SPX', leadIn: 'down', leadMonth: 11 };
    const echo = { period_id: 'santa_claus_rally', market: '5', symbol: 'SPX', lead_in: 'down', lead_month: 11 };
    expect(namedResponseMatches(request, { request: echo })).toBe(true);
    expect(namedResponseMatches(request, { request: { ...echo, lead_month: undefined } })).toBe(false);
  });
});

describe('same named view picked again', () => {
  const cur = { namedPeriod: { id: 'santa_claus_rally' }, market: '6', symbol: 'SPX', seasonalYears: '10', PEselected: 'cons' };
  const plan = (req) => planEnterNamedPeriod(req, cur);
  test('Santa picked twice on the same symbol is the same view', () => {
    expect(isSameNamedView(plan({ id: 'santa_claus_rally', market: '6', symbol: 'SPX' }), cur)).toBe(true);
    expect(isSameNamedView(plan({ id: 'santa_claus_rally', market: '6', symbol: 'spx', years: '10' }), cur)).toBe(true);
  });
  test('any change to period, lead-in, symbol, market or years is a new view', () => {
    expect(isSameNamedView(plan({ id: 'best_six_months', market: '6', symbol: 'SPX' }), cur)).toBe(false);
    expect(isSameNamedView(plan({ id: 'santa_claus_rally', market: '6', symbol: 'SPX', leadIn: 'down' }), cur)).toBe(false);
    expect(isSameNamedView(plan({ id: 'santa_claus_rally', market: '6', symbol: 'AAPL' }), cur)).toBe(false);
    expect(isSameNamedView(plan({ id: 'santa_claus_rally', market: '5', symbol: 'SPX' }), cur)).toBe(false);
    expect(isSameNamedView(plan({ id: 'santa_claus_rally', market: '6', symbol: 'SPX', years: '20' }), cur)).toBe(false);
  });
  test('not in named mode yet is never the same view', () => {
    expect(isSameNamedView(plan({ id: 'santa_claus_rally', market: '6', symbol: 'SPX' }), { ...cur, namedPeriod: null })).toBe(false);
  });
});
