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
const DATASET_ROUTE_RE = /\/appserver\/(OppList4|OppBySymbol|ChartData4|NamedPeriod|YearsMetaData2|ChartHistorical2|StockMetaData|GetListSymbols|ResolveSymbol|consolidated_seasonal_chart2|dr_report_publish)\//;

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

// First NYSE trading day of a calendar year: Jan 1 is always closed; when it falls on a
// Sunday the holiday is observed Monday Jan 2; weekends are closed. (2027: Jan 1 is a
// Friday, so the first trading day is Monday Jan 4.)
export const firstTradingDayOfYear = (year) => {
  const y = Number(year);
  const jan1Weekday = new Date(Date.UTC(y, 0, 1)).getUTCDay(); // 0 = Sunday
  for (let day = 2; day <= 7; day += 1) {
    const weekday = new Date(Date.UTC(y, 0, day)).getUTCDay();
    if (weekday === 0 || weekday === 6) continue;
    if (day === 2 && jan1Weekday === 0) continue; // observed New Year holiday
    return `${y}-01-0${day}`;
  }
  return `${y}-01-02`;
};

// Where the viewer lands when the user switches the analytics year (owner rule 2026-12-09):
// back to the current New York year -> today; any other year -> that year's first trading
// day in January (a December 2026 view switched to 2027 opens on 2027-01-04, not Dec 2027).
// Date-locked (free) markets keep the server's lock date and do not use this.
export const yearSwitchLandingDate = (toYear, now = new Date()) => {
  if (!toYear) return null;
  if (Number(toYear) === nyCurrentYear(now)) return nyTodayDate(now);
  return firstTradingDayOfYear(toYear);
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

// ---------------------------------------------------------------------------------------
// Frozen release entry-date limit (owner rule 2026-12-07). A frozen release can only offer
// an opportunity whose most recent historical sample had already happened at its price
// cutoff: last valid entry date = price_cutoff + 1 year (2027 release: 2027-12-03),
// the same in consecutive and PE mode. /AnalyticsYears reports it per release as
// `last_entry_date` (null = no limit, e.g. the live release), so nothing is hardcoded here.
// The server rejects later dates (400 date_not_available_in_release); the viewer never
// offers or moves to them.
// ---------------------------------------------------------------------------------------
export const DATE_NOT_AVAILABLE_IN_RELEASE = 'date_not_available_in_release';

let activeLastEntryDate = null;

const isIsoDate = (value) => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}/.test(value);

export const lastEntryDateForYear = (info, year) => {
  if (!info || !Array.isArray(info.releases) || !year) return null;
  const release = info.releases.find((r) => Number(r.year) === Number(year));
  return release && isIsoDate(release.last_entry_date) ? release.last_entry_date.substring(0, 10) : null;
};

export const setActiveAnalyticsLastEntryDate = (date) => {
  activeLastEntryDate = isIsoDate(date) ? date.substring(0, 10) : null;
};
export const getActiveAnalyticsLastEntryDate = () => activeLastEntryDate;

export const isPastAnalyticsLimit = (date, limit = activeLastEntryDate) =>
  Boolean(limit) && isIsoDate(date) && date.substring(0, 10) > limit;

// The date itself when allowed, otherwise the release's last valid entry date.
export const clampDateToAnalyticsLimit = (date, limit = activeLastEntryDate) =>
  (isPastAnalyticsLimit(date, limit) ? limit : date);

const pad2 = (n) => (Number(n) < 10 ? '0' : '') + Number(n);

// Opportunity-table day list for one month: drop days past the limit.
// list items are { id, value, label } with the day number as id.
export const filterDaysOfMonthList = (list, monthNumber, year, limit = activeLastEntryDate) => {
  if (!Array.isArray(list) || !limit || !year || !monthNumber) return list;
  const prefix = `${year}-${pad2(monthNumber)}-`;
  return list.filter((item) => !isPastAnalyticsLimit(prefix + pad2(item.id), limit));
};

// Month list (Common.monthsOptionsList shape; the month comes from range[0] 'MM-DD' because
// those ids are offset by one): drop months that are entirely past the limit (their first
// day is already past it).
export const filterMonthsOptionsList = (list, year, limit = activeLastEntryDate) => {
  if (!Array.isArray(list) || !limit || !year) return list;
  return list.filter((item) => {
    const first = item && Array.isArray(item.range) && /^\d{2}-\d{2}$/.test(item.range[0]) ? item.range[0] : null;
    return !first || !isPastAnalyticsLimit(`${year}-${first}`, limit);
  });
};

const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
  'September', 'October', 'November', 'December'];

export const formatLimitDate = (date) => {
  if (!isIsoDate(date)) return String(date || '');
  return `${MONTH_NAMES[Number(date.substring(5, 7)) - 1]} ${Number(date.substring(8, 10))}, ${date.substring(0, 4)}`;
};

// One short sentence for the viewer's note. No em dashes (house rule).
export const analyticsLimitNoteText = (year, limit) =>
  `The ${year} analytics year has opportunities through ${formatLimitDate(limit)}. Showing ${formatLimitDate(limit)}.`;

export const addDaysIso = (date, days) => {
  const d = new Date(Date.UTC(Number(date.substring(0, 4)), Number(date.substring(5, 7)) - 1,
    Number(date.substring(8, 10))));
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().substring(0, 10);
};

// The trend chart starts a fixed gap before the opportunity start (startDateNudge.js keeps
// the pair in lockstep). Its ceiling is therefore the limit minus that gap, so a clamped
// start and a clamped trend start stay paired.
export const clampTrendStartToAnalyticsLimit = (date, gapDays, limit = activeLastEntryDate) => {
  if (!limit || !isIsoDate(date)) return date;
  const ceiling = addDaysIso(limit, -Number(gapDays || 0));
  return date.substring(0, 10) > ceiling ? ceiling : date;
};

// Opening or switching into a frozen year whose mapped dates fall past the limit: land the
// table and the chart on the last valid date. Pure; App.js applies the result.
export const clampViewToAnalyticsLimit = ({
  startDate, trendChartStartDate, tableYear, tableMonthNumber, tableDay, gapDays,
  limit = activeLastEntryDate,
}) => {
  const result = {
    changed: false, startDate, trendChartStartDate, tableMonthNumber, tableDay,
  };
  if (!limit) return result;
  const tableDate = `${tableYear}-${pad2(tableMonthNumber)}-${pad2(tableDay)}`;
  if (tableYear && tableMonthNumber && tableDay && isPastAnalyticsLimit(tableDate, limit)) {
    result.tableMonthNumber = Number(limit.substring(5, 7));
    result.tableDay = Number(limit.substring(8, 10));
    result.changed = true;
  }
  if (isPastAnalyticsLimit(startDate, limit)) {
    result.startDate = limit;
    result.trendChartStartDate = addDaysIso(limit, -Number(gapDays || 0));
    result.changed = true;
  } else if (trendChartStartDate) {
    const trend = clampTrendStartToAnalyticsLimit(trendChartStartDate, gapDays, limit);
    if (trend !== trendChartStartDate) { result.trendChartStartDate = trend; result.changed = true; }
  }
  return result;
};
