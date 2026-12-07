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
