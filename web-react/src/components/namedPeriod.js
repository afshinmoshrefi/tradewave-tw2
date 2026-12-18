// namedPeriod.js - the Wave Viewer's "named period" mode (TW-TASK-0043), pure helpers.
//
// A named period (first: Hirsch's Santa Claus Rally) is a rule-based window whose dates
// differ every year. The engine (/NamedPeriod) resolves each year's true trading-day
// window and returns ChartData4-shaped rows plus the season's own dates, a trading-day
// trend and this season's status. The viewer never computes a window itself: every date
// shown here comes from the response.
//
// Link: /app/?np=<period_id>[&m=<market>&sym=<symbol>&years=<N | peK-N>][&lead_in=up|down].
// The existing 5-field ?o= link is unchanged and wins when both are present.
//
// lead_in (phase 4): only the seasons whose lead-in month (the month that contains the
// period's base close, e.g. December for the Santa Claus Rally) rose ('up') or fell
// ('down'). The engine does the filtering and the statistics.
//
// lead_month (owner 2026-12-11): a condition on another month ("if November was down, how
// did the Santa Claus Rally do?") = that whole calendar month before the period. Only with
// lead_in. Absent = the period's own lead-in month.
//
// State shape (App.js): namedPeriod = { id[, leadIn[, leadMonth]] } while the mode is on. Market, symbol, years
// and PE filter are the viewer's ordinary state, so the normal controls drive the named
// request too. enterNamedPeriod({ id, market, symbol, years }) is the one entry point
// (links, back/forward, and Tara's set_view in phase 3).

import { phoneDateRange } from './patternSummary';

export const NAMED_PERIOD_PARAM = 'np';
// Every parameter the named link owns; leaving the mode removes all of them.
export const NAMED_PERIOD_LINK_PARAMS = ['np', 'm', 'sym', 'years', 'lead_in', 'lead_month'];
export const NAMED_LEAD_IN_VALUES = ['up', 'down'];
// Used when the link names no market/symbol (the engine's own default for every v1 period).
export const NAMED_PERIOD_DEFAULT_MARKET = '5';
export const NAMED_PERIOD_DEFAULT_SYMBOL = 'SPX';

const PERIOD_ID_RE = /^[a-z0-9_]{1,40}$/;
const SYMBOL_RE = /^[A-Z0-9.-]{1,15}$/;
// Same years grammar as the ?o= link (viewerPatternLink.js).
const YEARS_RE = /^(?:pe[0-3](?:-[1-9]\d{0,2})?|[1-9]\d{0,2})$/;
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const DAY_MS = 86400000;

export const isNamedPeriodId = (value) => typeof value === 'string' && PERIOD_ID_RE.test(value);
export const isNamedLeadIn = (value) => NAMED_LEAD_IN_VALUES.includes(value);

// Parse before changing any viewer state. null = no (valid) named link. Optional fields
// that are present but malformed make the whole link invalid, like the ?o= parser.
export function parseNamedPeriodLink(search, resources) {
  const query = new URLSearchParams(search || '');
  if (query.has('o')) return null;
  const rawId = query.get(NAMED_PERIOD_PARAM);
  if (rawId === null) return null;
  const id = rawId.trim().toLowerCase();
  if (!isNamedPeriodId(id)) return null;
  // leadIn is set only when the link carries lead_in (absent = every season).
  const link = { id, market: null, resource: null, symbol: null, years: null };
  const market = query.get('m');
  if (market !== null) {
    if (!resources || !resources[market]) return null;
    link.market = market;
    link.resource = resources[market];
  }
  const symbol = query.get('sym');
  if (symbol !== null) {
    const upper = symbol.trim().toUpperCase();
    if (!SYMBOL_RE.test(upper)) return null;
    link.symbol = upper;
  }
  const years = query.get('years');
  if (years !== null) {
    const lower = years.trim().toLowerCase();
    if (!YEARS_RE.test(lower)) return null;
    link.years = lower;
  }
  const leadIn = query.get('lead_in');
  if (leadIn !== null) {
    const lower = leadIn.trim().toLowerCase();
    if (!isNamedLeadIn(lower)) return null;
    link.leadIn = lower;
  }
  const leadMonth = query.get('lead_month');
  if (leadMonth !== null) {
    const month = Number(leadMonth.trim());
    if (!link.leadIn || !isNamedLeadMonth(month)) return null;
    link.leadMonth = month;
  }
  return link;
}

// The query string (with leading "?") for a named view. `extra` keeps unrelated params
// the viewer already preserves on its own links (e.g. view).
export function isNamedLeadMonth(value) {
  return Number.isInteger(value) && value >= 1 && value <= 12;
}

export function namedPeriodLinkSearch({ id, market, symbol, years, leadIn, leadMonth }, extra = {}) {
  const params = new URLSearchParams();
  params.set(NAMED_PERIOD_PARAM, id);
  if (market !== undefined && market !== null && market !== '') params.set('m', String(market));
  if (symbol) params.set('sym', String(symbol).toUpperCase());
  if (years) params.set('years', String(years).toLowerCase());
  if (isNamedLeadIn(leadIn)) params.set('lead_in', leadIn);
  if (isNamedLeadIn(leadIn) && isNamedLeadMonth(leadMonth)) params.set('lead_month', String(leadMonth));
  Object.entries(extra || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
  });
  return '?' + params.toString();
}

// A search string with every named-link param removed ('' or '?rest').
export function searchWithoutNamedPeriod(search) {
  const params = new URLSearchParams(search || '');
  NAMED_PERIOD_LINK_PARAMS.forEach((name) => params.delete(name));
  const rest = params.toString();
  return rest ? '?' + rest : '';
}

// "pe2-10" -> { pe: 'pe2', years: '10' }; "pe2" -> { pe: 'pe2', years: '10' }; "15" -> cons.
// Same rule the ?o= link applies in App.js.
export function splitYearsSpec(years) {
  const text = String(years || '');
  if (text.startsWith('pe') && text.includes('-')) {
    const [pe, count] = text.split('-');
    return { pe, years: /^\d+$/.test(count) ? count : '10' };
  }
  if (text.startsWith('pe')) return { pe: text, years: '10' };
  return { pe: 'cons', years: /^\d+$/.test(text) ? text : '10' };
}

// The inverse, as the viewer writes it in links and API paths.
export function yearsSpec(seasonalYears, PEselected) {
  const safe = /^\d+$/.test(String(seasonalYears)) ? String(seasonalYears) : '10';
  return PEselected && PEselected !== 'cons' ? `${PEselected}-${safe}` : safe;
}

// Calendar periods (owner 2026-12-11): they cover the same calendar dates every year, so
// they are an ordinary TradeWave date range, loaded without named mode (no banner, and
// leaving them does not remove the dates). Only a lead-in condition keeps named mode,
// because it filters the seasons. Same table as appserver named_periods.py `calendar`.
export const CALENDAR_NAMED_PERIODS = {
  january_barometer: ['01-01', '01-31'],
  best_six_months: ['11-01', '04-30'],
  worst_six_months: ['05-01', '10-31'],
  september: ['09-01', '09-30'],
};

export const isCalendarNamedPeriod = (id) =>
  Object.prototype.hasOwnProperty.call(CALENDAR_NAMED_PERIODS, String(id || '').toLowerCase());

// { startDate, daysOut } of a calendar period in `todayIso`'s year (the year the Presets
// menu uses). A window that wraps the year end ends the next year. null = not calendar.
export function calendarPeriodWindow(id, todayIso) {
  const range = CALENDAR_NAMED_PERIODS[String(id || '').toLowerCase()];
  const year = parseInt(String(todayIso || '').slice(0, 4), 10);
  if (!range || !Number.isInteger(year)) return null;
  const startDate = `${year}-${range[0]}`;
  const endYear = range[1] < range[0] ? year + 1 : year;
  const end = Date.UTC(endYear, Number(range[1].slice(0, 2)) - 1, Number(range[1].slice(3)));
  const start = Date.UTC(year, Number(range[0].slice(0, 2)) - 1, Number(range[0].slice(3)));
  return { startDate, daysOut: Math.round((end - start) / DAY_MS) + 1 };
}

// The "Seasonal periods" group of the Presets menu (owner 2026-12-11). A moving period
// opens named mode; a calendar period sets the start date and days.
export const NAMED_PERIOD_PRESETS = [
  { id: 'santa_claus_rally', label: 'Santa Claus Rally' },
  { id: 'thanksgiving', label: 'Thanksgiving Trade' },
  { id: 'first_five_days', label: 'First Five Days' },
  { id: 'january_barometer', label: 'January Barometer' },
  { id: 'best_six_months', label: 'Best Six Months' },
  { id: 'worst_six_months', label: 'Sell in May' },
  { id: 'september', label: 'September Effect' },
];

// What entering named mode changes. `current` is the viewer as it is now.
//   view:     the market/symbol/years the named request uses (years null = keep the
//             viewer's own default for that market)
//   returnTo: the normal pattern Exit goes back to (null when none was loaded, or when
//             named mode is already on - the first entry's return point is kept)
export function planEnterNamedPeriod(request, current = {}) {
  if (!request || !isNamedPeriodId(String(request.id || '').toLowerCase())) return null;
  const id = String(request.id).toLowerCase();
  // Market and symbol are one pair: with no symbol (nothing loaded yet), the default
  // symbol SPX must use its own default market. SPX is not in the stock lists, so
  // "current market + SPX" returned no windows (2026-12-11).
  const symbol = request.symbol ? String(request.symbol).toUpperCase() : NAMED_PERIOD_DEFAULT_SYMBOL;
  const market = request.market && request.symbol ? String(request.market) : NAMED_PERIOD_DEFAULT_MARKET;
  const years = request.years ? splitYearsSpec(String(request.years).toLowerCase()) : null;
  const hadPattern = !current.namedPeriod && Boolean(current.symbol && current.startDate && current.daysOut);
  const returnTo = hadPattern ? {
    market: current.market,
    symbol: current.symbol,
    startDate: current.startDate,
    daysOut: String(current.daysOut),
    seasonalYears: String(current.seasonalYears),
    PEselected: current.PEselected || 'cons',
    trendChartStartDate: current.trendChartStartDate || '',
  } : null;
  const leadIn = isNamedLeadIn(request.leadIn) ? request.leadIn : null;
  const leadMonth = leadIn && isNamedLeadMonth(request.leadMonth) ? request.leadMonth : null;
  return {
    namedPeriod: leadIn ? (leadMonth ? { id, leadIn, leadMonth } : { id, leadIn }) : { id },
    view: { market, symbol, years: years ? years.years : null, pe: years ? years.pe : null },
    returnTo,
    keepReturnTo: Boolean(current.namedPeriod),
  };
}

// True when entering `plan` would show exactly the named view already on screen (same
// period, lead-in, market, symbol and years). The /NamedPeriod fetch only re-runs when one
// of those changes, so App must not clear the charts for a repeat pick: the bar chart,
// price chart, trend and stats would wait forever (owner 2026-12-18, Santa picked twice).
export function isSameNamedView(plan, current = {}) {
  const now = current.namedPeriod;
  if (!plan || !plan.namedPeriod || !now || !now.id) return false;
  const next = plan.namedPeriod;
  if (String(next.id) !== String(now.id)) return false;
  if ((next.leadIn || null) !== (now.leadIn || null)) return false;
  if ((next.leadMonth ?? null) !== (now.leadMonth ?? null)) return false;
  if (String(plan.view.market) !== String(current.market)) return false;
  if (String(plan.view.symbol) !== String(current.symbol)) return false;
  if (plan.view.years !== null && plan.view.years !== undefined) {
    if (String(plan.view.years) !== String(current.seasonalYears)) return false;
    if (String(plan.view.pe || 'cons') !== String(current.PEselected || 'cons')) return false;
  }
  return true;
}

// Tara's validated named-period view action (phase 3). `requested` is the normalized spec
// { named_period, market, symbol[, years][, lead_in] }; years missing = the viewer's
// current years.
//   target: the view the transaction waits for (taraViewKey's named form)
//   enter:  the enterNamedPeriod request
// null when the spec cannot be entered.
export function planTaraNamedPeriodAction(requested, current = {}) {
  if (!requested || !isNamedPeriodId(requested.named_period)) return null;
  const market = requested.market !== undefined && requested.market !== null ? String(requested.market) : '';
  const symbol = String(requested.symbol || '').toUpperCase();
  if (!market || !SYMBOL_RE.test(symbol)) return null;
  const years = Number.isInteger(requested.years) ? requested.years : parseInt(current.seasonalYears, 10);
  if (!Number.isInteger(years) || years < 1 || years > 99) return null;
  const hasLeadIn = requested.lead_in !== undefined && requested.lead_in !== null;
  if (hasLeadIn && !isNamedLeadIn(requested.lead_in)) return null;
  const hasLeadMonth = requested.lead_month !== undefined && requested.lead_month !== null;
  if (hasLeadMonth && (!hasLeadIn || !isNamedLeadMonth(requested.lead_month))) return null;
  const target = { named_period: requested.named_period, market, symbol, years, pe_cycle: 'cons' };
  const enter = { id: requested.named_period, market, symbol, years: String(years) };
  if (hasLeadIn) {
    target.lead_in = requested.lead_in;
    enter.leadIn = requested.lead_in;
  }
  if (hasLeadMonth) {
    target.lead_month = requested.lead_month;
    enter.leadMonth = requested.lead_month;
  }
  // enterNamedPeriod with a plain year count selects consecutive years.
  return { target, enter };
}

// The named view as the viewer has it now, in the shape taraViewKey reads. The /NamedPeriod
// fetch reports with it, and App compares it with a pending Tara transaction.
export function namedViewSnapshot({ id, market, symbol, seasonalYears, PEselected, leadIn, leadMonth }) {
  const view = {
    named_period: String(id || ''),
    market: String(market ?? ''),
    symbol: String(symbol || '').toUpperCase(),
    years: parseInt(seasonalYears, 10),
    pe_cycle: PEselected || 'cons',
  };
  if (isNamedLeadIn(leadIn)) view.lead_in = leadIn;
  if (isNamedLeadIn(leadIn) && isNamedLeadMonth(leadMonth)) view.lead_month = leadMonth;
  return view;
}

// What leaving named mode changes. restore=false (another pattern is being loaded)
// leaves the viewer state alone; restore=true goes back to the saved pattern, or stays
// on the current market/symbol in the normal viewer when there was none.
export function planExitNamedPeriod(returnTo, { restore = true } = {}) {
  return { namedPeriod: null, restoreView: restore && returnTo ? { ...returnTo } : null };
}

// --------------------------------------------------------------------------------------
// Dates and labels (all from the engine response)
// --------------------------------------------------------------------------------------
const parseIso = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
  if (!m) return null;
  const date = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return Number.isFinite(date.getTime()) ? date : null;
};

export const daysBetween = (fromIso, toIso) => {
  const a = parseIso(fromIso);
  const b = parseIso(toIso);
  if (!a || !b) return null;
  return Math.round((b.getTime() - a.getTime()) / DAY_MS);
};

export const shortDateLabel = (iso, withYear = false) => {
  const d = parseIso(iso);
  if (!d) return '';
  const text = `${MONTHS[d.getUTCMonth()]} ${d.getUTCDate()}`;
  return withYear ? `${text}, ${d.getUTCFullYear()}` : text;
};

// "Dec 24 – Jan 5" (the house range format, spaced en dash).
export const namedRangeLabel = (entry, exit, withYear = false) => {
  const a = shortDateLabel(entry, withYear);
  const b = shortDateLabel(exit, withYear);
  if (!a || !b) return '';
  return phoneDateRange(a, b);
};

// The banner's status line for this season.
export function namedPeriodStatusText(period, today) {
  if (!period || !period.entry || !period.exit) return '';
  const range = namedRangeLabel(period.entry, period.exit);
  if (period.status === 'active') return `Running now: ${range}`;
  if (period.status === 'upcoming') {
    const days = daysBetween(today || period.today, period.entry);
    if (days === null || days < 0) return `Next: ${range}`;
    if (days === 0) return `Next: ${range} (starts today)`;
    return `Next: ${range} (starts in ${days} ${days === 1 ? 'day' : 'days'})`;
  }
  if (period.status === 'completed') return `Last: ${range}`;
  return range;
}

export const namedPeriodSourceText = (period) => {
  if (!period) return '';
  const definition = String(period.definition || '').trim();
  const source = String(period.source || '').trim();
  if (definition && source) return `${definition} (${source})`;
  return definition || source;
};

// The season dates one bar stands for: entry through the period's own exit.
export function namedSeasonLabel(row) {
  if (!row || !row.entry_trade_date) return '';
  return namedRangeLabel(row.entry_trade_date, row.period_exit_date || row.exit_trade_date, true);
}

// The price-chart window for a clicked bar: that row's own base (or entry) date through
// its exit, never startDate + daysOut. `days` = calendar days from start to end.
export function namedPeriodPriceWindow(rows, year) {
  if (!Array.isArray(rows)) return null;
  const row = rows.find((r) => r && Number(r.year) === Number(year));
  if (!row) return null;
  const start = row.base_date || row.entry_trade_date;
  const end = row.exit_trade_date || row.period_exit_date;
  if (!parseIso(start) || !parseIso(end) || end < start) return null;
  return { start, end, days: daysBetween(start, end) };
}

// The window the stats panel describes (this season's entry and exit), as the
// startDate/daysOut pair the stats components already read. {} when unknown.
export function namedPeriodStatsWindow(period) {
  if (!period || !parseIso(period.entry) || !parseIso(period.exit)) return {};
  return { startDate: period.entry, daysOut: String(daysBetween(period.entry, period.exit) + 1) };
}

// --------------------------------------------------------------------------------------
// Trading-day trend chart
// --------------------------------------------------------------------------------------
// 'prior_close': day 0 is the close before the window (value 0.0); otherwise day 1 is
// the entry close. The engine's average already stops at the shortest year.
export const namedTrendFirstDay = (trend) => (trend && trend.base === 'prior_close' ? 0 : 1);

export function namedTrendLabels(trend) {
  const values = trend && Array.isArray(trend.average) ? trend.average : [];
  const first = namedTrendFirstDay(trend);
  return values.map((_, index) => `Day ${index + first}`);
}

export function namedTrendSeries(trend) {
  const values = trend && Array.isArray(trend.average) ? trend.average : [];
  if (!values.every((v) => typeof v === 'number' && Number.isFinite(v))) return { labels: [], values: [] };
  return { labels: namedTrendLabels(trend), values: values.slice() };
}

// The response belongs to this exact named request (stale or server-normalized answers
// are dropped, as the ChartData4 echo check does).
export function namedResponseMatches(request, response) {
  const echo = response && response.request;
  if (!echo || typeof echo !== 'object') return false;
  return String(echo.period_id) === String(request.id)
    && String(echo.market) === String(request.market)
    && String(echo.symbol || '').toUpperCase() === String(request.symbol || '').toUpperCase()
    // The lead-in condition must be the one asked for (absent on both sides without one).
    && (echo.lead_in || null) === (isNamedLeadIn(request.leadIn) ? request.leadIn : null)
    && (echo.lead_month || null) === (isNamedLeadIn(request.leadIn) && isNamedLeadMonth(request.leadMonth) ? request.leadMonth : null);
}

// The banner line for a lead-in condition, from the engine's condition block:
// "Only seasons when December was down: 6 of 20". '' without a valid condition.
export function namedConditionText(condition) {
  if (!condition || typeof condition !== 'object') return '';
  if (!isNamedLeadIn(condition.lead_in) || !condition.month_name) return '';
  if (!Number.isInteger(condition.matched) || !Number.isInteger(condition.of_total)) return '';
  return `Only years when ${condition.month_name} was ${condition.lead_in}: ${condition.matched} of ${condition.of_total}`;
}

// The start date / days every "date range" surface should show (phone title summary,
// share and publish titles): this season's window in named mode ('' until it loads),
// the viewer's own startDate/daysOut otherwise.
export function viewWindow(props) {
  if (!props || !props.namedPeriod) return { startDate: props ? props.startDate : '', daysOut: props ? props.daysOut : '' };
  const named = namedPeriodStatsWindow(props.namedPeriodData && props.namedPeriodData.period);
  return { startDate: named.startDate || '', daysOut: named.daysOut || '' };
}
