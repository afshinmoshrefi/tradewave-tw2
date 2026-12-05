// Keep lower-carousel state semantic so inserting an optional panel does not change
// what a saved destination means. The arrays are frozen because their order is the
// desktop Swiper contract.
export const BOTTOM_SLIDES = Object.freeze([
  'trend_chart',
  'wave_stats',
  'price_chart',
]);

export const BOTTOM_SLIDES_WITH_AI = Object.freeze([
  'trend_chart',
  'wave_stats',
  'ai_scores',
  'price_chart',
]);

const AI_SCORE_MARKETS = new Set([
  'DOW 30 STOCKS',
  'NASDAQ 100 STOCKS',
  'S&P 500 STOCKS',
  'RUSSELL 1000 STOCKS',
  'WILSHIRE 5000',
  'ETFS',
]);

export const supportsAIScoreSlide = market => (
  AI_SCORE_MARKETS.has(String(market || '').trim().toUpperCase())
);

// Phone portrait carries its own carousel. Same contract as the desktop lower
// carousel above: semantic names, so inserting the optional AI panel cannot
// silently change where an existing chartTo() destination lands. Owner decision
// 2026-12-05: the phone matches the desktop order - bar chart, then the trend
// chart ('seasonal_chart'), Pattern Stats ('trade_detail'), AI Scores, the price
// chart, and Cumulative Return last.
export const MOBILE_SLIDES = Object.freeze([
  'bar_chart',
  'seasonal_chart',
  'trade_detail',
  'price_chart',
  'cumulative_return',
]);

export const MOBILE_SLIDES_WITH_AI = Object.freeze([
  'bar_chart',
  'seasonal_chart',
  'trade_detail',
  'ai_scores',
  'price_chart',
  'cumulative_return',
]);

// Chart headers shared with desktop still call chartTo(0/1/2). On phone portrait
// those numbers have always meant bar chart / price chart / trade detail, so map
// them to those names rather than to raw indices that the AI slide would shift.
export const MOBILE_LEGACY_SLIDES = Object.freeze([
  'bar_chart',
  'price_chart',
  'trade_detail',
]);

export const getMobileSlides = ({ hasAIScores = false } = {}) => (
  hasAIScores === true ? MOBILE_SLIDES_WITH_AI : MOBILE_SLIDES
);

export const getMobileSlideIndex = (slide, options = {}) => (
  getMobileSlides(options).indexOf(slide)
);

// Accepts a legacy number or a semantic name and returns the index to slide to,
// or -1 when the destination is not present (e.g. ai_scores on a non-AI market).
export const resolveMobileSlideIndex = (destination, { hasAIScores = false } = {}) => {
  const semantic = typeof destination === 'number'
    ? MOBILE_LEGACY_SLIDES[destination]
    : destination;
  if (!semantic) return -1;
  return getMobileSlideIndex(semantic, { hasAIScores });
};

// Tara names the four desktop lower panels in her signed view action
// (taraActionContract VALID_BOTTOM_SLIDES). This is the phone page that shows each one.
// The phone-only pages (bar_chart, cumulative_return) have no desktop panel name.
export const TARA_PANEL_TO_MOBILE_SLIDE = Object.freeze({
  trend_chart: 'seasonal_chart',
  wave_stats: 'trade_detail',
  ai_scores: 'ai_scores',
  price_chart: 'price_chart',
});

export const MOBILE_SLIDE_TO_TARA_PANEL = Object.freeze({
  seasonal_chart: 'trend_chart',
  trade_detail: 'wave_stats',
  ai_scores: 'ai_scores',
  price_chart: 'price_chart',
});

// Index of the phone page for one of Tara's panel names, or -1 when the phone has no
// such page right now (ai_scores on a market that is not scored).
export const resolveTaraMobileSlideIndex = (panel, options = {}) => {
  const slide = Object.prototype.hasOwnProperty.call(TARA_PANEL_TO_MOBILE_SLIDE, panel)
    ? TARA_PANEL_TO_MOBILE_SLIDE[panel]
    : '';
  return slide ? getMobileSlideIndex(slide, options) : -1;
};

// The semantic name of the phone page at a carousel index ('' when out of range).
export const getMobileSlideName = (index, options = {}) => {
  const slides = getMobileSlides(options);
  return Number.isInteger(index) && slides[index] ? slides[index] : '';
};

// Phone landscape has no room for the table under the chart, so the opportunity table
// is the first carousel page ('opp_table') and the chart pages follow in the SAME order
// as phone portrait. Derived from MOBILE_SLIDES so the two can never drift apart.
export const LANDSCAPE_SLIDES = Object.freeze(['opp_table', ...MOBILE_SLIDES]);

export const LANDSCAPE_SLIDES_WITH_AI = Object.freeze(['opp_table', ...MOBILE_SLIDES_WITH_AI]);

// Before 2026-12-05 the landscape carousel was addressed by raw index, in this order.
// Shared chart components still call chartTo(n) with those numbers on a landscape
// phone (OppTable and ReportsDashboard: 1 = bar chart; SeasonalBarChart: 0 = back to
// the table, 2 = price chart, 5 = trend chart; SeasonalChart and GenericLineChart:
// 0 = table; StockLineChart: 1 = bar chart). Each number keeps the page it always
// meant, whatever the on-screen order is now.
export const LANDSCAPE_LEGACY_SLIDES = Object.freeze([
  'opp_table',
  'bar_chart',
  'price_chart',
  'trade_detail',
  'cumulative_return',
  'seasonal_chart',
]);

export const getLandscapeSlides = ({ hasAIScores = false } = {}) => (
  hasAIScores === true ? LANDSCAPE_SLIDES_WITH_AI : LANDSCAPE_SLIDES
);

export const getLandscapeSlideIndex = (slide, options = {}) => (
  getLandscapeSlides(options).indexOf(slide)
);

// Accepts a legacy number or a semantic name and returns the landscape index to slide
// to, or -1 when the destination is not present (ai_scores on a market that is not scored).
export const resolveLandscapeSlideIndex = (destination, { hasAIScores = false } = {}) => {
  const semantic = typeof destination === 'number'
    ? LANDSCAPE_LEGACY_SLIDES[destination]
    : destination;
  if (!semantic) return -1;
  return getLandscapeSlideIndex(semantic, { hasAIScores });
};

// Landscape index of the page that shows one of Tara's panel names, or -1.
export const resolveTaraLandscapeSlideIndex = (panel, options = {}) => {
  const slide = Object.prototype.hasOwnProperty.call(TARA_PANEL_TO_MOBILE_SLIDE, panel)
    ? TARA_PANEL_TO_MOBILE_SLIDE[panel]
    : '';
  return slide ? getLandscapeSlideIndex(slide, options) : -1;
};

// The semantic name of the landscape page at a carousel index ('' when out of range).
export const getLandscapeSlideName = (index, options = {}) => {
  const slides = getLandscapeSlides(options);
  return Number.isInteger(index) && slides[index] ? slides[index] : '';
};

export const getBottomSlides = ({ hasAIScores = false } = {}) => (
  hasAIScores === true ? BOTTOM_SLIDES_WITH_AI : BOTTOM_SLIDES
);

export const getBottomSlideIndex = (slide, options = {}) => (
  getBottomSlides(options).indexOf(slide)
);

export const sanitizeBottomSlide = (
  slide,
  { hasAIScores = false, fallback = 'trend_chart' } = {},
) => {
  const slides = getBottomSlides({ hasAIScores });
  if (slides.includes(slide)) return slide;
  if (slides.includes(fallback)) return fallback;
  return BOTTOM_SLIDES[0];
};

export const getBottomSlideName = (
  index,
  { hasAIScores = false, fallback = 'trend_chart' } = {},
) => {
  const slides = getBottomSlides({ hasAIScores });
  return Number.isInteger(index) && slides[index]
    ? slides[index]
    : sanitizeBottomSlide(fallback, { hasAIScores });
};

// A saved AI Scores destination must survive the short period before OppTable
// resolves the selected market's eligibility. Show Wave Stats as a harmless
// placeholder, but do not replace the saved semantic destination until the
// market has definitively resolved as unsupported.
export const resolveBottomSlidePresentation = (
  requestedSlide,
  {
    hasAIScores = false,
    aiEligibilityResolved = true,
    fallback = 'wave_stats',
  } = {},
) => {
  const preserveRequestedSlide = requestedSlide === 'ai_scores'
    && hasAIScores !== true
    && aiEligibilityResolved !== true;
  const visibleSlide = preserveRequestedSlide
    ? sanitizeBottomSlide(fallback, { hasAIScores: false })
    : sanitizeBottomSlide(requestedSlide, { hasAIScores, fallback });

  return {
    visibleSlide,
    preserveRequestedSlide,
  };
};
