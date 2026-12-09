// Analytics year selector: URL state, New York default, twFetch param + stale-response drop.

import {
  getAnalyticsTodayDate, isAnalyticsDatasetUrl, keepAnalyticsYearInUrl, nyCurrentYear,
  readAnalyticsYearFromUrl, remapDateToYear, resolveEffectiveAnalyticsYear, setActiveAnalyticsYear,
  shiftDateByYears, urlWithAnalyticsYear, withAnalyticsYear,
} from './analyticsYear';

const resp = (status, headers = {}) => ({
  status,
  ok: status >= 200 && status < 300,
  headers: { get: (k) => (k in headers ? headers[k] : null) },
});

afterEach(() => setActiveAnalyticsYear(null));

describe('URL state', () => {
  test('reads only a four-digit year', () => {
    expect(readAnalyticsYearFromUrl('?o=abc&analytics_year=2027')).toBe(2027);
    expect(readAnalyticsYearFromUrl('?analytics_year=27')).toBeNull();
    expect(readAnalyticsYearFromUrl('?analytics_year=2027x')).toBeNull();
    expect(readAnalyticsYearFromUrl('')).toBeNull();
  });

  test('writes and removes the param without touching the rest of the URL', () => {
    expect(urlWithAnalyticsYear('https://x.test/app/?o=abc&view=wave#t', 2027))
      .toBe('/app/?o=abc&view=wave&analytics_year=2027#t');
    expect(urlWithAnalyticsYear('https://x.test/app/?analytics_year=2027&o=abc', null)).toBe('/app/?o=abc');
  });

  test('pattern-link and scrub writes keep an explicit year', () => {
    expect(keepAnalyticsYearInUrl('/app/?o=abc&s=sig', 2027)).toBe('/app/?o=abc&s=sig&analytics_year=2027');
    expect(keepAnalyticsYearInUrl('/app/', 2027)).toBe('/app/?analytics_year=2027');
    expect(keepAnalyticsYearInUrl('/app/?o=abc', null)).toBe('/app/?o=abc');
  });
});

describe('default year', () => {
  const info = { available_years: [2026, 2027], default_year: 2026 };

  test('New York clock decides the year, not the browser zone', () => {
    // 2027-01-01 03:30 UTC is still Dec 31 in New York
    expect(nyCurrentYear(new Date('2027-01-01T03:30:00Z'))).toBe(2026);
    expect(nyCurrentYear(new Date('2027-01-01T05:01:00Z'))).toBe(2027);
  });

  test('explicit wins; otherwise NY year when installed; else the server default', () => {
    expect(resolveEffectiveAnalyticsYear({ explicit: 2026, info, now: new Date('2027-06-01T12:00:00Z') })).toBe(2026);
    expect(resolveEffectiveAnalyticsYear({ explicit: null, info, now: new Date('2026-12-31T23:59:00-05:00') })).toBe(2026);
    expect(resolveEffectiveAnalyticsYear({ explicit: null, info, now: new Date('2027-01-01T00:01:00-05:00') })).toBe(2027);
    expect(resolveEffectiveAnalyticsYear({ explicit: null, info: { available_years: [2026], default_year: 2026 },
      now: new Date('2027-03-01T12:00:00Z') })).toBe(2026);
    expect(resolveEffectiveAnalyticsYear({ explicit: null, info: null })).toBeNull();
  });
});

describe('dates on a switch', () => {
  test('Feb 29 becomes Feb 28 in a non-leap year', () => {
    expect(remapDateToYear('2028-02-29', 2027)).toBe('2027-02-28');
    expect(remapDateToYear('2027-07-15', 2026)).toBe('2026-07-15');
    expect(shiftDateByYears('2026-12-28', 2026, 2027)).toBe('2027-12-28');
    expect(shiftDateByYears('2027-01-03', 2027, 2026)).toBe('2026-01-03'); // Dec/Jan windows keep their offset
  });

  test('the viewer today follows the active year', () => {
    const now = new Date(2026, 11, 7, 12, 0, 0);
    expect(getAnalyticsTodayDate(now)).toBe('2026-12-07');
    setActiveAnalyticsYear(2027);
    expect(getAnalyticsTodayDate(now)).toBe('2027-12-07');
  });
});

describe('dataset routes', () => {
  test('only appserver dataset routes carry the param', () => {
    expect(isAnalyticsDatasetUrl('/appserver/OppList4/0/July/15/5/5/-/0/0?token=t')).toBe(true);
    expect(isAnalyticsDatasetUrl('/appserver/ChartData4/0/2027-07-15/KO/22/5?token=t')).toBe(true);
    expect(isAnalyticsDatasetUrl('/appserver/MLScoreBatch/0?token=t')).toBe(false);
    expect(isAnalyticsDatasetUrl('/appserver/StockLastPrice/0/KO?token=t')).toBe(false);
    expect(withAnalyticsYear('/appserver/YearsMetaData2/0/2027/7/15?token=t', 2027))
      .toBe('/appserver/YearsMetaData2/0/2027/7/15?token=t&analytics_year=2027');
    expect(withAnalyticsYear('/appserver/ChartData4/0/x?token=t&analytics_year=2026', 2027))
      .toBe('/appserver/ChartData4/0/x?token=t&analytics_year=2026');
    expect(withAnalyticsYear('/appserver/ChartData4/0/x?token=t', null)).toBe('/appserver/ChartData4/0/x?token=t');
  });
});

describe('twFetch', () => {
  let twFetch;
  let analytics;

  beforeEach(() => {
    jest.resetModules();
    analytics = require('./analyticsYear');
    ({ twFetch } = require('./twFetch'));
    global.fetch = jest.fn();
  });

  test('appends the active year to dataset routes only', async () => {
    analytics.setActiveAnalyticsYear(2027);
    global.fetch.mockResolvedValue(resp(200, { 'X-TW-Analytics-Year': '2027' }));
    await twFetch('/appserver/OppList4/0/July/15/5/5/-/0/0?token=t');
    await twFetch('/appserver/get_user_watchlist_names?token=t');
    expect(global.fetch.mock.calls[0][0]).toBe('/appserver/OppList4/0/July/15/5/5/-/0/0?token=t&analytics_year=2027');
    expect(global.fetch.mock.calls[1][0]).toBe('/appserver/get_user_watchlist_names?token=t');
  });

  test('a response that lands after a year switch is dropped as an AbortError', async () => {
    analytics.setActiveAnalyticsYear(2026);
    let release;
    global.fetch.mockReturnValue(new Promise((resolve) => { release = resolve; }));
    const pending = twFetch('/appserver/ChartData4/0/2026-07-15/KO/22/5?token=t');
    analytics.setActiveAnalyticsYear(2027);           // user switched while 2026 was in flight
    release(resp(200, { 'X-TW-Analytics-Year': '2026' }));
    await expect(pending).rejects.toMatchObject({ name: 'AbortError', staleAnalyticsYear: true });
  });

  test('a response echoing another year is dropped even without a switch', async () => {
    analytics.setActiveAnalyticsYear(2027);
    global.fetch.mockResolvedValue(resp(200, { 'X-TW-Analytics-Year': '2026' }));
    await expect(twFetch('/appserver/ChartData4/0/x?token=t')).rejects.toMatchObject({ name: 'AbortError' });
  });

  test('with no year known yet the request is untouched and never dropped', async () => {
    global.fetch.mockResolvedValue(resp(200, { 'X-TW-Analytics-Year': '2026' }));
    const res = await twFetch('/appserver/ChartData4/0/x?token=t');
    expect(res.status).toBe(200);
    expect(global.fetch.mock.calls[0][0]).toBe('/appserver/ChartData4/0/x?token=t');
  });
});

describe('getAnalyticsTodayDate uses one clock (New York) for year, month and day', () => {
  afterEach(() => setActiveAnalyticsYear(null));
  it('shows Dec 31 at 23:59 ET even when the browser clock (UTC) is already Jan 1', () => {
    const now = new Date('2027-01-01T04:59:00Z');
    setActiveAnalyticsYear(nyCurrentYear(now)); // 2026
    expect(getAnalyticsTodayDate(now)).toBe('2026-12-31');
  });
  it('shows Jan 1 of the new year two minutes later', () => {
    const now = new Date('2027-01-01T05:01:00Z');
    setActiveAnalyticsYear(nyCurrentYear(now)); // 2027
    expect(getAnalyticsTodayDate(now)).toBe('2027-01-01');
  });
});

describe('frozen release entry-date limit', () => {
  // eslint-disable-next-line global-require
  const ay = require('./analyticsYear');
  // eslint-disable-next-line global-require
  const { monthsOptionsList, monthsOptionsListS } = require('./Common');
  const info = {
    available_years: [2026, 2027],
    default_year: 2026,
    releases: [
      { year: 2026, release_id: 'tw2026-live', last_entry_date: null },
      { year: 2027, release_id: 'tw2027-x', last_entry_date: '2027-12-03' },
    ],
  };
  const days = (n) => Array.from({ length: n }, (_, i) => ({ id: i + 1, value: String(i + 1), label: String(i + 1) }));

  afterEach(() => ay.setActiveAnalyticsLastEntryDate(null));

  test('the limit comes from /AnalyticsYears, never from code', () => {
    expect(ay.lastEntryDateForYear(info, 2027)).toBe('2027-12-03');
    expect(ay.lastEntryDateForYear(info, 2026)).toBeNull();
    expect(ay.lastEntryDateForYear(null, 2027)).toBeNull();
    expect(ay.lastEntryDateForYear({ available_years: [2027] }, 2027)).toBeNull();
  });

  test('December day list stops at the last valid day; other months and live years are untouched', () => {
    expect(ay.filterDaysOfMonthList(days(31), 12, 2027, '2027-12-03').map((d) => d.id)).toEqual([1, 2, 3]);
    expect(ay.filterDaysOfMonthList(days(30), 11, 2027, '2027-12-03')).toHaveLength(30);
    expect(ay.filterDaysOfMonthList(days(31), 12, 2026, null)).toHaveLength(31);
    ay.setActiveAnalyticsLastEntryDate('2027-12-03');                       // module default
    expect(ay.filterDaysOfMonthList(days(31), 12, 2027)).toHaveLength(3);
  });

  test('month list drops only months that are entirely invalid (offset select ids respected)', () => {
    const cut = (list, limit) => ay.filterMonthsOptionsList(list, 2027, limit).map((m) => m.value);
    expect(cut(monthsOptionsList, '2027-12-03')).toContain('December');     // Dec 1 to 3 are valid
    expect(cut(monthsOptionsList, '2027-11-30')).not.toContain('December');
    expect(cut(monthsOptionsList, '2027-11-30')).toContain('November');
    expect(cut(monthsOptionsListS, '2027-10-15')).toEqual(monthsOptionsListS.slice(0, 10).map((m) => m.value));
    expect(ay.filterMonthsOptionsList(monthsOptionsList, 2026, null)).toBe(monthsOptionsList);
  });

  test('opening or switching to 2027 on 2026-12-07 lands on 2027-12-03', () => {
    const view = ay.clampViewToAnalyticsLimit({
      startDate: '2027-12-07', trendChartStartDate: '2027-11-23', tableYear: 2027,
      tableMonthNumber: 12, tableDay: 7, gapDays: 14, limit: '2027-12-03',
    });
    expect(view).toEqual({
      changed: true, startDate: '2027-12-03', trendChartStartDate: '2027-11-19', tableMonthNumber: 12, tableDay: 3,
    });
    const fine = ay.clampViewToAnalyticsLimit({
      startDate: '2027-07-15', trendChartStartDate: '2027-07-01', tableYear: 2027,
      tableMonthNumber: 7, tableDay: 15, gapDays: 14, limit: '2027-12-03',
    });
    expect(fine.changed).toBe(false);
    const live = ay.clampViewToAnalyticsLimit({
      startDate: '2026-12-20', trendChartStartDate: '2026-12-06', tableYear: 2026,
      tableMonthNumber: 12, tableDay: 20, gapDays: 14, limit: null,
    });
    expect(live.changed).toBe(false);
  });

  test('a year switch shifts then clamps (link, arrows and input clamp the same way)', () => {
    const shifted = ay.shiftDateByYears('2026-12-20', 2026, 2027);
    expect(ay.isPastAnalyticsLimit(shifted, ay.lastEntryDateForYear(info, 2027))).toBe(true);
    expect(ay.clampDateToAnalyticsLimit(shifted, '2027-12-03')).toBe('2027-12-03');
    expect(ay.clampDateToAnalyticsLimit('2027-12-03', '2027-12-03')).toBe('2027-12-03');
    expect(ay.clampDateToAnalyticsLimit('2027-12-20', null)).toBe('2027-12-20');
  });

  test('chart date clamp keeps the trend start paired with the opportunity start', () => {
    ay.setActiveAnalyticsLastEntryDate('2027-12-03');
    expect(ay.clampDateToAnalyticsLimit('2027-12-20')).toBe('2027-12-03');
    expect(ay.clampTrendStartToAnalyticsLimit('2027-12-06', 14)).toBe('2027-11-19'); // 2027-12-03 - 14
    expect(ay.clampTrendStartToAnalyticsLimit('2027-11-19', 14)).toBe('2027-11-19'); // already at the limit
    expect(ay.clampTrendStartToAnalyticsLimit('2027-07-01', 14)).toBe('2027-07-01');
  });

  test('the note is short and has no em dash', () => {
    const text = ay.analyticsLimitNoteText(2027, '2027-12-03');
    expect(text).toBe('The 2027 analytics year has opportunities through December 3, 2027. Showing December 3, 2027.');
    expect(text).not.toMatch(/—/);
  });
});

describe('year switch landing (owner rule 2026-12-09)', () => {
  const { firstTradingDayOfYear, yearSwitchLandingDate } = require('./analyticsYear');
  test('first trading day skips Jan 1, weekends and the observed Monday holiday', () => {
    expect(firstTradingDayOfYear(2027)).toBe('2027-01-04'); // Jan 1 Fri, Jan 2-3 weekend
    expect(firstTradingDayOfYear(2026)).toBe('2026-01-02'); // Jan 1 Thu
    expect(firstTradingDayOfYear(2023)).toBe('2023-01-03'); // Jan 1 Sun -> Jan 2 observed
    expect(firstTradingDayOfYear(2028)).toBe('2028-01-03'); // Jan 1 Sat
  });
  test('switching to another year lands on its first trading day; back to now = today', () => {
    const dec9 = new Date('2026-12-09T15:00:00Z');
    expect(yearSwitchLandingDate(2027, dec9)).toBe('2027-01-04');
    expect(yearSwitchLandingDate(2026, dec9)).toBe('2026-12-09');
    expect(yearSwitchLandingDate(null, dec9)).toBe(null);
  });
});
