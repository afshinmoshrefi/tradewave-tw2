// analyticsYear.js - the "Analytics year" dataset selection for this browser tab.
//
// The appserver can hold one opportunity/price release per analytics year (2026 live,
// 2027 frozen, ...). Contract (docs/TRADEWAVE_ECOSYSTEM.md, "Analytics year datasets"):
//   - Dataset routes accept ?analytics_year=YYYY. An unknown year is a 400
//     analytics_year_unavailable; an omitted year is the server's default (the current
//     America/New_York year's release when installed).
//   - /AnalyticsYears lists the installed releases and the omitted-year default.
//   - Responses echo X-TW-Analytics-Year / X-TW-Release-Id (and, for explicit requests,
//     analytics_year + release_id in the JSON body).
//
// State lives in the URL (?analytics_year=YYYY, only when the user chose a year), so a
// refresh, back/forward and a copied link keep it and two tabs never share it. Nothing is
// persisted to cookies or localStorage. The module-level "active" year is what twFetch
// appends to every appserver dataset request; App.js keeps it in sync with its state.

export const ANALYTICS_YEAR_PARAM = 'analytics_year';

// Appserver routes whose data depends on the analytics release. Keep in step with
// appserver.py _ANALYTICS_EMPTY_PAYLOADS. Everything else (quotes, ML scores, portfolios,
// Tara, Study, watchlists) stays on its own data and never receives the param.
const DATASET_ROUTE_RE = /\/appserver\/(OppList4|OppBySymbol|ChartData4|YearsMetaData2|ChartHistorical2|StockMetaData|GetListSymbols|ResolveSymbol|consolidated_seasonal_chart2|dr_report_publish)\//;

let activeYear = null;

export const isValidYearText = (value) => typeof value === 'string' && /^\d{4}$/.test(value);

export const readAnalyticsYearFromUrl = (search) => {
  const value = new URLSearchParams(search || '').get(ANALYTICS_YEAR_PARAM);
  return isValidYearText(value) ? Number(value) : null;
};

// The calendar year in New York (the market's clock), independent of the browser zone.
export const nyCurrentYear = (now = new Date()) => {
  try {
    const year = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', year: 'numeric' }).format(now);
    const parsed = Number.parseInt(year, 10);
    if (Number.isFinite(parsed)) return parsed;
  } catch (e) { /* very old browsers: fall back to the local year */ }
  return now.getFullYear();
};

// explicit (URL) year when chosen; otherwise the NY year when that release is installed,
// otherwise the server-reported default. null while the release list is still unknown.
export const resolveEffectiveAnalyticsYear = ({ explicit, info, now }) => {
  if (explicit) return explicit;
  if (!info || !Array.isArray(info.available_years)) return null;
  const ny = nyCurrentYear(now);
  if (info.available_years.indexOf(ny) !== -1) return ny;
  return info.default_year || null;
};

export const setActiveAnalyticsYear = (year) => { activeYear = year ? Number(year) : null; };
export const getActiveAnalyticsYear = () => activeYear;

export const isAnalyticsDatasetUrl = (url) => typeof url === 'string' && DATASET_ROUTE_RE.test(url);

export const withAnalyticsYear = (url, year) => {
  if (!year || !isAnalyticsDatasetUrl(url)) return url;
  if (new RegExp('[?&]' + ANALYTICS_YEAR_PARAM + '=').test(url)) return url;
  return url + (url.indexOf('?') === -1 ? '?' : '&') + ANALYTICS_YEAR_PARAM + '=' + Number(year);
};

const isLeapYear = (year) => (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;

// Same month/day in another year; Feb 29 becomes Feb 28 when that year has none.
export const remapDateToYear = (date, year) => {
  if (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}/.test(date) || !year) return date;
  const mmdd = date.substring(5, 10);
  if (mmdd === '02-29' && !isLeapYear(Number(year))) return `${year}-02-28`;
  return `${year}-${mmdd}`;
};

// Move a date by the year difference of a switch (keeps windows that cross Jan 1 intact).
export const shiftDateByYears = (date, fromYear, toYear) => {
  if (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}/.test(date) || !fromYear || !toYear) return date;
  return remapDateToYear(date, Number(date.substring(0, 4)) + (Number(toYear) - Number(fromYear)));
};

// The market's "today" in New York (same Feb 29 -> Mar 1 rule as Common.getTodayDate). Year,
// month and day all come from the SAME clock as nyCurrentYear: mixing the New York year with
// the browser's local month/day showed 2026-01-01 to a UTC browser at 23:59 ET on Dec 31.
const nyTodayDate = (now = new Date()) => {
  let yyyy; let mm; let dd;
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
    }).formatToParts(now);
    const get = (type) => (parts.find((p) => p.type === type) || {}).value;
    yyyy = get('year'); mm = get('month'); dd = get('day');
  } catch (e) { /* very old browsers: local date below */ }
  if (!yyyy || !mm || !dd) {
    yyyy = String(now.getFullYear());
    mm = String(now.getMonth() + 1).padStart(2, '0');
    dd = String(now.getDate()).padStart(2, '0');
  }
  if (mm === '02' && dd === '29') return `${yyyy}-03-01`;
  return `${yyyy}-${mm}-${dd}`;
};

// ...placed inside the active analytics year. The wave viewer treats this as "today", so a
// 2027 release opens on the same calendar day of 2027. Identical to getTodayDate() whenever
// the active year is the current one.
export const getAnalyticsTodayDate = (now = new Date()) => {
  const today = nyTodayDate(now);
  return activeYear ? remapDateToYear(today, activeYear) : today;
};

// Keep the tab's explicit year on every URL the app writes (pattern links, query scrubs).
export const keepAnalyticsYearInUrl = (url, year) => {
  if (!year || typeof url !== 'string') return url;
  const hashIndex = url.indexOf('#');
  const base = hashIndex === -1 ? url : url.substring(0, hashIndex);
  const hash = hashIndex === -1 ? '' : url.substring(hashIndex);
  const queryIndex = base.indexOf('?');
  const path = queryIndex === -1 ? base : base.substring(0, queryIndex);
  const params = new URLSearchParams(queryIndex === -1 ? '' : base.substring(queryIndex + 1));
  params.set(ANALYTICS_YEAR_PARAM, String(year));
  return `${path}?${params.toString()}${hash}`;
};

export const urlWithAnalyticsYear = (href, year) => {
  const url = new URL(href);
  if (year) url.searchParams.set(ANALYTICS_YEAR_PARAM, String(year));
  else url.searchParams.delete(ANALYTICS_YEAR_PARAM);
  return url.pathname + url.search + url.hash;
};

// A response is stale when it answers a different analytics year than the one now active.
export const isStaleAnalyticsResponse = (requestedYear, res) => {
  if (!requestedYear) return false;
  if (activeYear !== Number(requestedYear)) return true;
  const echoed = res && res.headers && typeof res.headers.get === 'function'
    ? res.headers.get('X-TW-Analytics-Year') : null;
  return Boolean(echoed) && Number(echoed) !== Number(requestedYear);
};
