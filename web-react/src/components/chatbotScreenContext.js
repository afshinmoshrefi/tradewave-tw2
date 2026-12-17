// Build the allowlisted UI snapshot Tara needs to explain what the user can actually see.
// This intentionally carries metadata and derived directional summaries only - never raw price series.

import { getBottomSlideName, getLandscapeSlideName, getMobileSlideName, MOBILE_SLIDE_TO_TARA_PANEL } from './bottomSlides';
import { projectionPeriodDays } from './projectionPeriod';

export const BOTTOM_SLIDES = ['trend_chart', 'wave_stats', 'price_chart'];
const BOTTOM_SLIDE_INDEX = Object.freeze(
  BOTTOM_SLIDES.reduce((indices, slide, index) => ({ ...indices, [slide]: index }), {}),
);
const WINDOW_PATH_STATES = ['supports', 'against', 'flat', 'unknown'];

const asArrayWithRows = (value) => Array.isArray(value) && value.length > 0;

// Preserve a genuine 0 while representing absent/invalid chart fields as null. MFE/MAE
// consumers must never turn missing path evidence into a false claim of zero adverse movement.
export const parseOptionalNumber = (value) => {
  const parsed = Number.parseFloat(value);
  return Number.isFinite(parsed) ? parsed : null;
};

// Loading another setup in the same market must leave the opportunity list intact.
// OppTable deduplicates identical query URLs, so clearing same-market rows cannot
// trigger a replacement fetch and strands the table on "Loading ...". A real market
// change does alter the URL and may clear while that new list is fetched.
export const shouldClearOpportunityTable = (currentMarket, targetMarket) => {
  const current = String(currentMarket || '').trim();
  const target = String(targetMarket || '').trim();
  return target !== '' && target !== current;
};

// Tara is desktop-only, where the lower Swiper order is a stable semantic contract:
// Trend Chart, Wave Stats, Price Chart. Return whether a validated move was applied so
// unsupported values cannot accidentally move the carousel.
export const showBottomSlide = (swiper, slide) => {
  const index = BOTTOM_SLIDE_INDEX[slide];
  if (!Number.isInteger(index) || typeof swiper?.slideTo !== 'function') return false;
  swiper.slideTo(index);
  return true;
};

// Apply Tara's global guidance-tooltip action through the same App-level setter used by
// the visible toolbar switch. Return whether an action was applied so malformed values
// cannot be treated as booleans by JavaScript truthiness.
export const applyTooltipPreference = (spec, setTooltipsEnabled) => {
  if (typeof spec?.show_tooltips !== 'boolean' || typeof setTooltipsEnabled !== 'function') {
    return false;
  }
  setTooltipsEnabled(spec.show_tooltips);
  return true;
};

// Tara's ordinal commands refer to what the user can actually see, after TableBox applies
// its active-list mode, text filters, and current sort. Prefer that processed snapshot over
// the raw OppList4 order; use the raw rows only before TableBox has published its first snapshot.
export const buildOpportunityTableContext = (visibleRows, fallbackRows, limit = 50) => {
  const source = Array.isArray(visibleRows)
    ? visibleRows
    : (Array.isArray(fallbackRows) ? fallbackRows : []);
  const safeLimit = Number.isInteger(limit) && limit > 0 ? limit : 50;
  return source.slice(0, safeLimit).map(row => ({
    date: row?.date,
    symbol: row?.symbol,
    days_out: row?.daysOut,
    direction: row?.lOrS,
    avg_profit: row?.avg_profit,
    sharpe_ratio: row?.sharpe_ratio,
  }));
};

export const deriveDirectionFromBars = (bars, fallback = 'long') => {
  if (!Array.isArray(bars)) return fallback === 'short' ? 'short' : 'long';
  let upYears = 0;
  let downYears = 0;
  bars.forEach((row) => {
    const rawReturn = Number.parseFloat(String(row?.pct || '').split(',')[0]);
    if (rawReturn > 0) upYears += 1;
    if (rawReturn < 0) downYears += 1;
  });
  if (downYears > upYears) return 'short';
  if (upYears > downYears) return 'long';
  return fallback === 'short' ? 'short' : 'long';
};

// Summarize the normalized Trend Chart path over the loaded TradeWave window without
// sending the curve (or any raw prices) to Tara.  The curve is a 0-100 normalized index,
// so this intentionally reports direction only - never a percentage return.
export const deriveSeasonalWindowPath = (cycle, startDate, daysOut, direction = 'long') => {
  if (!Array.isArray(cycle) || cycle.length < 2) return 'unknown';
  const days = Number.parseInt(String(daysOut), 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(startDate || '')) || !Number.isInteger(days) || days < 1 || days > 366) {
    return 'unknown';
  }

  const start = new Date(`${startDate}T00:00:00Z`);
  if (Number.isNaN(start.getTime())) return 'unknown';
  const end = new Date(start.getTime());
  // TradeWave counts the entry date as day 1.
  end.setUTCDate(end.getUTCDate() + days - 1);
  const endDate = `${end.getUTCFullYear()}-${String(end.getUTCMonth() + 1).padStart(2, '0')}-${String(end.getUTCDate()).padStart(2, '0')}`;

  const rows = cycle
    .map((row, index) => ({
      index,
      date: String(Array.isArray(row) ? row[0] : ''),
      value: Number(Array.isArray(row) ? row[1] : Number.NaN),
    }))
    .filter(row => /^\d{4}-\d{2}-\d{2}$/.test(row.date) && Number.isFinite(row.value));
  if (rows.length < 2) return 'unknown';

  const findRow = (target) => {
    const exact = rows.find(row => row.date === target);
    if (exact) return exact;
    const monthDay = target.substring(5);
    return rows.find(row => row.date.substring(5) === monthDay) || null;
  };

  const first = findRow(startDate);
  const last = findRow(endDate);
  // A reversed index means the supplied normalized cycle does not contain this whole
  // cross-year window in chronological order; returning unknown is safer than inferring
  // across the chart's normalization boundary.
  if (!first || !last || last.index < first.index) return 'unknown';

  const change = last.value - first.value;
  if (Math.abs(change) < 0.05) return 'flat';
  const supports = String(direction).toLowerCase() === 'short' ? change < 0 : change > 0;
  return supports ? 'supports' : 'against';
};

export const buildChatbotScreenContext = (props = {}) => {
  const swiperIndex = Number.isInteger(props.swiper?.activeIndex)
    ? props.swiper.activeIndex
    : Number(props.initialWindowNum);
  const activeIndex = Number.isInteger(swiperIndex) && swiperIndex >= 0 && swiperIndex <= 2
    ? swiperIndex
    : 0;
  // Phone portrait (Chatbot `compact`): props.swiper is the phone chart carousel, whose
  // pages are bottomSlides.js MOBILE_SLIDES - not the desktop lower panels. Reading its
  // index as a desktop panel told Tara the user was on the wrong chart.
  const phone = props.compact === true;
  // A phone held sideways (Chatbot `sidePanel`) has the opportunity table as the first
  // page of that carousel (LANDSCAPE_SLIDES), so its index is named through that list;
  // read through the portrait list every page would be reported one too early. The table
  // is not a chart page: Tara is told 'unknown' for it (her list is the chart pages).
  const phoneSlideName = props.sidePanel === true ? getLandscapeSlideName : getMobileSlideName;
  const namedPhonePage = phone
    ? phoneSlideName(props.swiper?.activeIndex, { hasAIScores: props.hasAIScores === true })
    : '';
  const phonePage = phone
    ? (namedPhonePage === 'opp_table' ? 'unknown' : (namedPhonePage || 'bar_chart'))
    : '';
  // Desktop on a scored market: the lower carousel has FOUR panels (AI Scores sits before
  // the Price Chart), so the live index is named through the same slide contract the
  // carousel uses. The three-panel list above called AI Scores "price_chart" and the
  // Price Chart "trend_chart". Without AI Scores the result is unchanged.
  const desktopHasAI = !phone && props.hasAIScores === true;
  const desktopSlide = desktopHasAI && Number.isInteger(props.swiper?.activeIndex)
    ? getBottomSlideName(props.swiper.activeIndex, { hasAIScores: true, fallback: 'trend_chart' })
    : BOTTOM_SLIDES[activeIndex];

  const bars = Array.isArray(props.seasonalBarChartData) ? props.seasonalBarChartData : [];
  const direction = props.rowIndexClicked === -1
    ? deriveDirectionFromBars(bars, props.barChartLongOrShort)
    : (props.barChartLongOrShort === 'short' ? 'short' : 'long');
  const lastBar = bars.length > 0 ? bars[bars.length - 1] : null;
  const lineChartYear = props.lineChartYear == null ? '' : String(props.lineChartYear);
  const lastBarYear = lastBar?.year == null ? '' : String(lastBar.year);
  const latestPlaceholder = lastBar !== null && String(lastBar.pct || '') === '0,0,0';
  const sameYear = lastBarYear !== '' && lastBarYear === lineChartYear;

  // Mirrors StockLineChart's display contract: an initial/no-year chart is current; a zeroed
  // current-year placeholder is current; a non-zero current-year row can still be an active trade.
  const currentPriceChart = lineChartYear === '' || lineChartYear === '0' || (latestPlaceholder && sameYear);
  const activeTradeChart = !currentPriceChart && props.tradeActive === true && sameYear;
  const derivedPriceChartMode = currentPriceChart ? 'current' : (activeTradeChart ? 'active_trade' : 'historical');
  const derivedProjectionCapable = currentPriceChart || activeTradeChart;
  const priceChartIsActive = phone ? phonePage === 'price_chart' : desktopSlide === 'price_chart';

  // Prefer the small contract published by StockLineChart itself. It reflects
  // what was actually rendered, including projection eligibility; the derived
  // values remain a rolling-deploy and first-render fallback.
  const reportedPrice = props.priceChartContext && typeof props.priceChartContext === 'object'
    && (!props.priceChartContext.symbol || props.priceChartContext.symbol === props.symbol)
    && (!props.priceChartContext.start_date || props.priceChartContext.start_date === props.startDate)
    && (!props.priceChartContext.days_out || String(props.priceChartContext.days_out) === String(props.daysOut))
    && (!props.priceChartContext.years || String(props.priceChartContext.years) === String(props.seasonalYears))
    && (!props.priceChartContext.pe_cycle || props.priceChartContext.pe_cycle === (props.PEselected || 'cons'))
    ? props.priceChartContext
    : null;
  const reportedMode = reportedPrice?.mode;
  const priceChartMode = ['current', 'active_trade', 'historical'].includes(reportedMode)
    ? reportedMode
    : derivedPriceChartMode;
  const projectionCapable = reportedPrice
    ? reportedPrice.projection_capable === true
    : derivedProjectionCapable;

  const selectedProjectionVisible = priceChartIsActive
    && projectionCapable
    && (reportedPrice
      ? reportedPrice.selected_projection_visible === true
      : props.showProjection === true && asArrayWithRows(props.consolidatedSeasonalData));

  const selectedLookbackRaw = reportedPrice?.selected_years ?? props.seasonalYears;
  const fullHistoryYearsRaw = reportedPrice?.full_history_years ?? props.maxAvailableYears;
  const selectedLookback = selectedLookbackRaw == null ? '' : String(selectedLookbackRaw);
  const fullHistoryYears = fullHistoryYearsRaw == null ? '' : String(fullHistoryYearsRaw);
  const fullHistoryProjectionVisible = priceChartIsActive
    && projectionCapable
    && (reportedPrice
      ? reportedPrice.full_history_projection_visible === true
      : props.showMaxProjection === true && asArrayWithRows(props.maxYearsConsolidatedSeasonalData))
    && fullHistoryYears !== ''
    && fullHistoryYears !== '0'
    && selectedLookback !== fullHistoryYears;

  const rowCount = Number(props.oppTableLength);
  const context = {
    active_bottom_slide: desktopSlide,
    price_chart_mode: priceChartMode,
    selected_projection_visible: selectedProjectionVisible,
    full_history_projection_visible: fullHistoryProjectionVisible,
    opportunity_table_visible: true,
    selected_lookback: selectedLookback,
    full_history_years: fullHistoryYears,
    // Calendar days ahead (Year end resolves to the days left until Dec 31).
    projection_period: reportedPrice?.projection_period_days != null
      ? String(reportedPrice.projection_period_days)
      : (props.projectionPeriod == null ? '' : String(projectionPeriodDays(props.projectionPeriod))),
    opportunity_rows: Number.isFinite(rowCount) && rowCount >= 0 ? Math.floor(rowCount) : 0,
    selected_window_path: deriveSeasonalWindowPath(
      props.consolidatedSeasonalData,
      props.startDate,
      props.daysOut,
      direction,
    ),
    full_history_window_path: deriveSeasonalWindowPath(
      props.maxYearsConsolidatedSeasonalData,
      props.startDate,
      props.daysOut,
      direction,
    ),
  };

  if (phone) {
    // The desktop panel name when the page has one; the bar chart and Cumulative Return
    // pages do not, so the server reads the exact page from phone_page.
    context.active_bottom_slide = MOBILE_SLIDE_TO_TARA_PANEL[phonePage] || 'unknown';
    context.phone_page = phonePage;
    // How the phone is held: Tara is a sheet under the chart when upright and a panel
    // beside it when sideways, so "the chart above" is only true for one of them.
    context.phone_layout = props.sidePanel === true ? 'landscape' : 'portrait';
    // Tara's sheet covers the opportunity table while the user is chatting.
    context.opportunity_table_visible = false;
  }
  // Whether the AI Scores panel exists in this layout's carousel right now (both layouts
  // render it only on the scored markets). The server refuses "show AI Scores" without
  // it, and before 2026-12-05 no client sent it, so that command never worked. Desktop
  // sends it only when true, which keeps its snapshot on other markets as it was.
  if (phone || desktopHasAI) context.ai_scores_available = props.hasAIScores === true;

  // Keep the payload vocabulary closed even if a future refactor changes the helper.
  if (!WINDOW_PATH_STATES.includes(context.selected_window_path)) context.selected_window_path = 'unknown';
  if (!WINDOW_PATH_STATES.includes(context.full_history_window_path)) context.full_history_window_path = 'unknown';

  const reportedYear = reportedPrice?.year == null ? '' : String(reportedPrice.year);
  const priceChartYear = reportedYear || lineChartYear;
  if (priceChartMode !== 'current' && priceChartYear !== '') context.price_chart_year = priceChartYear;
  return context;
};
