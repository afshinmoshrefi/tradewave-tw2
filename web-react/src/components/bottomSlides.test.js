import {
  BOTTOM_SLIDES,
  BOTTOM_SLIDES_WITH_AI,
  getBottomSlideIndex,
  getBottomSlideName,
  getBottomSlides,
  getLandscapeSlideName,
  getLandscapeSlides,
  LANDSCAPE_LEGACY_SLIDES,
  MOBILE_SLIDES,
  MOBILE_SLIDES_WITH_AI,
  resolveLandscapeSlideIndex,
  resolveTaraLandscapeSlideIndex,
  getMobileSlideName,
  getMobileSlides,
  MOBILE_SLIDE_TO_TARA_PANEL,
  resolveTaraMobileSlideIndex,
  TARA_PANEL_TO_MOBILE_SLIDE,
  resolveBottomSlidePresentation,
  resolveMobileSlideIndex,
  sanitizeBottomSlide,
  supportsAIScoreSlide,
} from './bottomSlides';

test('keeps the legacy three-slide order when AI Scores is unavailable', () => {
  expect(getBottomSlides()).toBe(BOTTOM_SLIDES);
  expect(getBottomSlides({ hasAIScores: false })).toEqual([
    'trend_chart',
    'wave_stats',
    'price_chart',
  ]);
  expect(getBottomSlideIndex('price_chart')).toBe(2);
});

test('adds AI Scores as the third lower-panel destination', () => {
  expect(getBottomSlides({ hasAIScores: true })).toBe(BOTTOM_SLIDES_WITH_AI);
  expect(getBottomSlides({ hasAIScores: true })).toEqual([
    'trend_chart',
    'wave_stats',
    'ai_scores',
    'price_chart',
  ]);
  expect(getBottomSlideIndex('ai_scores', { hasAIScores: true })).toBe(2);
  expect(getBottomSlideIndex('price_chart', { hasAIScores: true })).toBe(3);
});

test('shows the AI Score destination only for U.S. stock groups and ETFs', () => {
  expect(supportsAIScoreSlide('DOW 30 STOCKS')).toBe(true);
  expect(supportsAIScoreSlide('NASDAQ 100 STOCKS')).toBe(true);
  expect(supportsAIScoreSlide('S&P 500 STOCKS')).toBe(true);
  expect(supportsAIScoreSlide('RUSSELL 1000 STOCKS')).toBe(true);
  expect(supportsAIScoreSlide('WILSHIRE 5000')).toBe(true);
  expect(supportsAIScoreSlide('ETFs')).toBe(true);
  expect(supportsAIScoreSlide('FUTURES & COMMODITIES')).toBe(false);
  expect(supportsAIScoreSlide('TORONTO STOCKS')).toBe(false);
});

test('rejects unavailable destinations and supports an intentional fallback', () => {
  expect(getBottomSlideIndex('ai_scores')).toBe(-1);
  expect(sanitizeBottomSlide('ai_scores')).toBe('trend_chart');
  expect(sanitizeBottomSlide('ai_scores', { fallback: 'wave_stats' })).toBe('wave_stats');
  expect(sanitizeBottomSlide('ai_scores', { hasAIScores: true })).toBe('ai_scores');
  expect(sanitizeBottomSlide('settings', { fallback: 'settings' })).toBe('trend_chart');
});

test('resolves numeric Swiper positions through the active semantic slide list', () => {
  expect(getBottomSlideName(2)).toBe('price_chart');
  expect(getBottomSlideName(2, { hasAIScores: true })).toBe('ai_scores');
  expect(getBottomSlideName(3, { hasAIScores: true })).toBe('price_chart');
  expect(getBottomSlideName(9, { hasAIScores: true, fallback: 'wave_stats' })).toBe('wave_stats');
});

test('preserves a saved AI Scores destination until market eligibility resolves', () => {
  expect(resolveBottomSlidePresentation('ai_scores', {
    hasAIScores: false,
    aiEligibilityResolved: false,
  })).toEqual({
    visibleSlide: 'wave_stats',
    preserveRequestedSlide: true,
  });
});

test('restores AI Scores when eligible and falls back only after an ineligible result', () => {
  expect(resolveBottomSlidePresentation('ai_scores', {
    hasAIScores: true,
    aiEligibilityResolved: true,
  })).toEqual({
    visibleSlide: 'ai_scores',
    preserveRequestedSlide: false,
  });
  expect(resolveBottomSlidePresentation('ai_scores', {
    hasAIScores: false,
    aiEligibilityResolved: true,
  })).toEqual({
    visibleSlide: 'wave_stats',
    preserveRequestedSlide: false,
  });
});

// --- Phone-portrait carousel (owner request 2026-08-17) --------------------

test('phone slides match the desktop order; AI Scores only on AI markets (owner 2026-12-05)', () => {
  expect(getMobileSlides({ hasAIScores: true })).toEqual([
    'bar_chart', 'seasonal_chart', 'trade_detail', 'ai_scores', 'price_chart', 'cumulative_return',
  ])
  expect(getMobileSlides({ hasAIScores: false })).toEqual([
    'bar_chart', 'seasonal_chart', 'trade_detail', 'price_chart', 'cumulative_return',
  ])
  expect(getMobileSlides()).not.toContain('ai_scores')
})

test('legacy chartTo numbers keep their destinations whatever the slide order', () => {
  // 0/1/2 have always meant bar chart / price chart / trade detail on a phone.
  const withAI = { hasAIScores: true }
  expect(resolveMobileSlideIndex(0, withAI)).toBe(0)   // bar chart
  expect(resolveMobileSlideIndex(1, withAI)).toBe(4)   // price chart
  expect(resolveMobileSlideIndex(2, withAI)).toBe(2)   // trade detail

  const noAI = { hasAIScores: false }
  expect(resolveMobileSlideIndex(0, noAI)).toBe(0)
  expect(resolveMobileSlideIndex(1, noAI)).toBe(3)
  expect(resolveMobileSlideIndex(2, noAI)).toBe(2)
  // Raw numbers past the legacy three resolve to nothing (the old chartTo(4) bug).
  expect(resolveMobileSlideIndex(4, withAI)).toBe(-1)
})

test('a semantic phone destination resolves, and ai_scores is unreachable off AI markets', () => {
  expect(resolveMobileSlideIndex('ai_scores', { hasAIScores: true })).toBe(3)
  expect(resolveMobileSlideIndex('seasonal_chart', { hasAIScores: true })).toBe(1)
  expect(resolveMobileSlideIndex('seasonal_chart', { hasAIScores: false })).toBe(1)
  expect(resolveMobileSlideIndex('ai_scores', { hasAIScores: false })).toBe(-1)
  expect(resolveMobileSlideIndex(undefined, { hasAIScores: true })).toBe(-1)
})

test('phone AI eligibility uses the same market allowlist as the desktop carousel', () => {
  for (const market of ['DOW 30 STOCKS', 'S&P 500 STOCKS', 'ETFs', 'etfs']) {
    expect(supportsAIScoreSlide(market)).toBe(true)
  }
  for (const market of ['CRYPTO CURRENCIES', 'INDICES ALL', 'FUTURES & COMMODITIES',
                        'FOREX ALL', 'GOVERNMENT BONDS', 'LONDON EXCHANGE', 'TORONTO STOCKS']) {
    expect(supportsAIScoreSlide(market)).toBe(false)
  }
})

test("every Tara panel name has a phone page, and the phone-only pages have no panel name", () => {
  const withAI = { hasAIScores: true }
  expect(resolveTaraMobileSlideIndex('trend_chart', withAI)).toBe(1)   // trend chart page
  expect(resolveTaraMobileSlideIndex('wave_stats', withAI)).toBe(2)    // Pattern Stats page
  expect(resolveTaraMobileSlideIndex('ai_scores', withAI)).toBe(3)
  expect(resolveTaraMobileSlideIndex('price_chart', withAI)).toBe(4)
  expect(resolveTaraMobileSlideIndex('price_chart', { hasAIScores: false })).toBe(3)
  // No AI Scores page off the scored markets: nothing to slide to.
  expect(resolveTaraMobileSlideIndex('ai_scores', { hasAIScores: false })).toBe(-1)
  // Phone page names and unknown values are not Tara panel names.
  for (const value of ['bar_chart', 'seasonal_chart', 'toString', '', undefined]) {
    expect(resolveTaraMobileSlideIndex(value, withAI)).toBe(-1)
  }
  // The two tables are exact inverses, so a page reported to Tara round-trips.
  for (const [panel, page] of Object.entries(TARA_PANEL_TO_MOBILE_SLIDE)) {
    expect(MOBILE_SLIDE_TO_TARA_PANEL[page]).toBe(panel)
  }
  expect(Object.keys(MOBILE_SLIDE_TO_TARA_PANEL)).toHaveLength(4)
})

test('names the phone page at a carousel index', () => {
  expect(getMobileSlideName(0, { hasAIScores: true })).toBe('bar_chart')
  expect(getMobileSlideName(3, { hasAIScores: true })).toBe('ai_scores')
  expect(getMobileSlideName(3, { hasAIScores: false })).toBe('price_chart')
  expect(getMobileSlideName(5, { hasAIScores: true })).toBe('cumulative_return')
  expect(getMobileSlideName(5, { hasAIScores: false })).toBe('')
  expect(getMobileSlideName(undefined)).toBe('')
})

// ---- Phone landscape -------------------------------------------------------------

test('landscape is the table, then the portrait pages in the portrait order', () => {
  expect(getLandscapeSlides({ hasAIScores: true })).toEqual(['opp_table', ...MOBILE_SLIDES_WITH_AI])
  expect(getLandscapeSlides({ hasAIScores: false })).toEqual(['opp_table', ...MOBILE_SLIDES])
  expect(getLandscapeSlides({ hasAIScores: true })).toEqual([
    'opp_table', 'bar_chart', 'seasonal_chart', 'trade_detail', 'ai_scores', 'price_chart', 'cumulative_return',
  ])
  expect(getLandscapeSlides()).not.toContain('ai_scores')
})

test('landscape legacy chartTo numbers keep the pages they meant before the reorder', () => {
  // The old raw-index order: 0 table, 1 bar, 2 price, 3 stats, 4 cumulative, 5 trend.
  expect(LANDSCAPE_LEGACY_SLIDES).toEqual([
    'opp_table', 'bar_chart', 'price_chart', 'trade_detail', 'cumulative_return', 'seasonal_chart',
  ])
  for (const hasAIScores of [true, false]) {
    const pages = getLandscapeSlides({ hasAIScores })
    LANDSCAPE_LEGACY_SLIDES.forEach((page, number) => {
      expect(pages[resolveLandscapeSlideIndex(number, { hasAIScores })]).toBe(page)
    })
    // No seventh legacy number, and never a raw index that the AI page would shift.
    expect(resolveLandscapeSlideIndex(6, { hasAIScores })).toBe(-1)
    expect(resolveLandscapeSlideIndex(-1, { hasAIScores })).toBe(-1)
  }
  // The callers that exist today: OppTable/ReportsDashboard 1, bar chart 0/2/5, trend 0.
  const withAI = { hasAIScores: true }
  expect(resolveLandscapeSlideIndex(0, withAI)).toBe(0)   // table
  expect(resolveLandscapeSlideIndex(1, withAI)).toBe(1)   // bar chart
  expect(resolveLandscapeSlideIndex(2, withAI)).toBe(5)   // price chart
  expect(resolveLandscapeSlideIndex(5, withAI)).toBe(2)   // trend chart
  expect(resolveLandscapeSlideIndex(2, { hasAIScores: false })).toBe(4)
})

test('landscape semantic destinations resolve; ai_scores is unreachable off AI markets', () => {
  expect(resolveLandscapeSlideIndex('opp_table', { hasAIScores: true })).toBe(0)
  expect(resolveLandscapeSlideIndex('bar_chart', { hasAIScores: false })).toBe(1)
  expect(resolveLandscapeSlideIndex('ai_scores', { hasAIScores: true })).toBe(4)
  expect(resolveLandscapeSlideIndex('ai_scores', { hasAIScores: false })).toBe(-1)
  expect(resolveLandscapeSlideIndex('cumulative_return', { hasAIScores: true })).toBe(6)
  expect(resolveLandscapeSlideIndex(undefined, { hasAIScores: true })).toBe(-1)
  expect(getLandscapeSlideName(0)).toBe('opp_table')
  expect(getLandscapeSlideName(4, { hasAIScores: true })).toBe('ai_scores')
  expect(getLandscapeSlideName(4, { hasAIScores: false })).toBe('price_chart')
  expect(getLandscapeSlideName(7, { hasAIScores: true })).toBe('')
})

test('every Tara panel has a landscape page, one further along than in portrait', () => {
  for (const hasAIScores of [true, false]) {
    for (const panel of Object.keys(TARA_PANEL_TO_MOBILE_SLIDE)) {
      const portrait = resolveTaraMobileSlideIndex(panel, { hasAIScores })
      expect(resolveTaraLandscapeSlideIndex(panel, { hasAIScores })).toBe(portrait < 0 ? -1 : portrait + 1)
    }
  }
  for (const value of ['opp_table', 'bar_chart', 'toString', '', undefined]) {
    expect(resolveTaraLandscapeSlideIndex(value, { hasAIScores: true })).toBe(-1)
  }
})

