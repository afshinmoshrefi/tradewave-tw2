import {
  applyTooltipPreference,
  buildChatbotScreenContext,
  buildOpportunityTableContext,
  deriveDirectionFromBars,
  deriveSeasonalWindowPath,
  parseOptionalNumber,
  showBottomSlide,
  shouldClearOpportunityTable,
} from './chatbotScreenContext';

const baseProps = {
  swiper: { activeIndex: 2 },
  initialWindowNum: 0,
  seasonalBarChartData: [{ year: 2026, pct: '0,0,0' }],
  lineChartYear: 2026,
  tradeActive: false,
  showProjection: true,
  consolidatedSeasonalData: [['2026-01-01', 0]],
  showMaxProjection: true,
  maxYearsConsolidatedSeasonalData: [['2026-01-01', 0]],
  maxAvailableYears: 40,
  seasonalYears: '17',
  projectionPeriod: '90',
  oppTableLength: 23,
};

test('preserves real zero excursions but keeps missing values null', () => {
  expect(parseOptionalNumber('0')).toBe(0);
  expect(parseOptionalNumber('-3.25')).toBe(-3.25);
  expect(parseOptionalNumber('')).toBeNull();
  expect(parseOptionalNumber(undefined)).toBeNull();
  expect(parseOptionalNumber('not-a-number')).toBeNull();
});

test('preserves opportunity rows for a same-market Tara chart load', () => {
  expect(shouldClearOpportunityTable('S&P 500', 'S&P 500')).toBe(false);
});

test('clears opportunity rows only for a real market change', () => {
  expect(shouldClearOpportunityTable('S&P 500', 'NASDAQ 100')).toBe(true);
  expect(shouldClearOpportunityTable('S&P 500', '')).toBe(false);
});

test('moves Tara lower-panel commands to the exact desktop carousel slide', () => {
  const slideTo = jest.fn();
  const swiper = { slideTo };

  expect(showBottomSlide(swiper, 'trend_chart')).toBe(true);
  expect(showBottomSlide(swiper, 'wave_stats')).toBe(true);
  expect(showBottomSlide(swiper, 'price_chart')).toBe(true);
  expect(slideTo.mock.calls).toEqual([[0], [1], [2]]);
});

test('rejects unknown lower-panel targets without moving the carousel', () => {
  const slideTo = jest.fn();

  expect(showBottomSlide({ slideTo }, 'settings')).toBe(false);
  expect(showBottomSlide(null, 'price_chart')).toBe(false);
  expect(slideTo).not.toHaveBeenCalled();
});

test('applies only explicit boolean Tara tooltip preferences', () => {
  const setTooltipsEnabled = jest.fn();

  expect(applyTooltipPreference({ show_tooltips: true }, setTooltipsEnabled)).toBe(true);
  expect(applyTooltipPreference({ show_tooltips: false }, setTooltipsEnabled)).toBe(true);
  expect(setTooltipsEnabled.mock.calls).toEqual([[true], [false]]);

  expect(applyTooltipPreference({ show_tooltips: 'false' }, setTooltipsEnabled)).toBe(false);
  expect(applyTooltipPreference({}, setTooltipsEnabled)).toBe(false);
  expect(applyTooltipPreference({ show_tooltips: true }, null)).toBe(false);
  expect(setTooltipsEnabled).toHaveBeenCalledTimes(2);
});

test('sends Tara the exact filtered and sorted visible opportunity order', () => {
  const rawRows = [
    { date: '2026-08-03', symbol: 'ROST', daysOut: 17, lOrS: 'Long', avg_profit: 5.2, sharpe_ratio: 2.48 },
    { date: '2026-08-02', symbol: 'PCAR', daysOut: 177, lOrS: 'Long', avg_profit: 19.1, sharpe_ratio: 1.32 },
  ];
  const visibleRows = [rawRows[1]];

  expect(buildOpportunityTableContext(visibleRows, rawRows)).toEqual([
    {
      date: '2026-08-02',
      symbol: 'PCAR',
      days_out: 177,
      direction: 'Long',
      avg_profit: 19.1,
      sharpe_ratio: 1.32,
    },
  ]);
  expect(buildOpportunityTableContext(null, rawRows).map(row => row.symbol)).toEqual(['ROST', 'PCAR']);
});

test('reports the active price chart and both actually visible projections', () => {
  expect(buildChatbotScreenContext(baseProps)).toEqual({
    active_bottom_slide: 'price_chart',
    price_chart_mode: 'current',
    selected_projection_visible: true,
    full_history_projection_visible: true,
    opportunity_table_visible: true,
    selected_lookback: '17',
    full_history_years: '40',
    projection_period: '90',
    opportunity_rows: 23,
    selected_window_path: 'unknown',
    full_history_window_path: 'unknown',
  });
});

test('does not call hidden price-chart projections visible on another slide', () => {
  const context = buildChatbotScreenContext({ ...baseProps, swiper: { activeIndex: 0 } });
  expect(context.active_bottom_slide).toBe('trend_chart');
  expect(context.selected_projection_visible).toBe(false);
  expect(context.full_history_projection_visible).toBe(false);
});

test('prefers the Price Chart render contract over inferred toggle state', () => {
  const context = buildChatbotScreenContext({
    ...baseProps,
    symbol: 'ROST',
    priceChartContext: {
      symbol: 'ROST',
      mode: 'historical',
      year: 2011,
      projection_capable: false,
      selected_projection_visible: false,
      full_history_projection_visible: false,
      projection_period_days: '30',
      selected_years: 'pe2-10',
      full_history_years: 40,
    },
  });

  expect(context.price_chart_mode).toBe('historical');
  expect(context.price_chart_year).toBe('2011');
  expect(context.selected_projection_visible).toBe(false);
  expect(context.selected_lookback).toBe('pe2-10');
  expect(context.projection_period).toBe('30');
});

test('ignores a stale Price Chart contract from a different loaded window', () => {
  const context = buildChatbotScreenContext({
    ...baseProps,
    symbol: 'ROST',
    startDate: '2026-08-03',
    daysOut: '17',
    seasonalYears: '40',
    PEselected: 'cons',
    priceChartContext: {
      symbol: 'ROST',
      start_date: '2026-07-01',
      days_out: '31',
      years: '10',
      pe_cycle: 'cons',
      mode: 'historical',
      year: 2011,
      projection_capable: false,
      selected_projection_visible: false,
      full_history_projection_visible: false,
    },
  });

  expect(context.price_chart_mode).toBe('current');
  expect(context.price_chart_year).toBeUndefined();
});

test('keeps projections visible on an active current-year trade', () => {
  const context = buildChatbotScreenContext({
    ...baseProps,
    seasonalBarChartData: [{ year: 2026, pct: '-1.2,2.0,-3.0' }],
    tradeActive: true,
  });
  expect(context.price_chart_mode).toBe('active_trade');
  expect(context.selected_projection_visible).toBe(true);
  expect(context.full_history_projection_visible).toBe(true);
});

test('preserves PE-cycle lookbacks as strings and identifies a historical chart', () => {
  const context = buildChatbotScreenContext({
    ...baseProps,
    seasonalYears: 'pe2-10',
    seasonalBarChartData: [{ year: 2024, pct: '3.2,4.1,-1.0' }, { year: 2026, pct: '0,0,0' }],
    lineChartYear: 2024,
    tradeActive: false,
  });
  expect(context.selected_lookback).toBe('pe2-10');
  expect(context.price_chart_mode).toBe('historical');
  expect(context.price_chart_year).toBe('2024');
  expect(context.selected_projection_visible).toBe(false);
});

test('derives an arbitrary short window from the underlying yearly moves', () => {
  const bars = [
    ...Array.from({ length: 14 }, (_, i) => ({ year: 2009 + i, pct: '-2.51,1.0,-4.0' })),
    ...Array.from({ length: 3 }, (_, i) => ({ year: 2023 + i, pct: '1.44,3.0,-1.0' })),
    { year: 2026, pct: '0,0,0' },
  ];
  expect(deriveDirectionFromBars(bars, 'long')).toBe('short');
});

test('summarizes normalized seasonal curves by direction without sending curve values', () => {
  const selected = [
    ['2026-07-31', 72],
    ['2026-08-01', 70],
    ['2026-08-05', 64],
    // The inclusive six-day window ends Aug 5; this row must not affect the result.
    ['2026-08-06', 90],
  ];
  const fullHistory = [
    ['2026-07-31', 55],
    ['2026-08-05', 61],
  ];

  expect(deriveSeasonalWindowPath(selected, '2026-07-31', 6, 'short')).toBe('supports');
  expect(deriveSeasonalWindowPath(fullHistory, '2026-07-31', 6, 'short')).toBe('against');

  const context = buildChatbotScreenContext({
    ...baseProps,
    startDate: '2026-07-31',
    daysOut: 6,
    barChartLongOrShort: 'short',
    consolidatedSeasonalData: selected,
    maxYearsConsolidatedSeasonalData: fullHistory,
  });
  expect(context.selected_window_path).toBe('supports');
  expect(context.full_history_window_path).toBe('against');
  expect(JSON.stringify(context)).not.toContain('72');
  expect(JSON.stringify(context)).not.toContain('64');
});

test('uses the derived arbitrary-window direction for the seasonal path summary', () => {
  const bars = [
    { year: 2023, pct: '-2.0,1.0,-3.0' },
    { year: 2024, pct: '-1.0,1.0,-2.0' },
    { year: 2025, pct: '0.5,2.0,-1.0' },
  ];
  const context = buildChatbotScreenContext({
    ...baseProps,
    rowIndexClicked: -1,
    seasonalBarChartData: bars,
    barChartLongOrShort: 'long', // ChartData4's arbitrary-window fallback is unreliable.
    startDate: '2026-07-31',
    daysOut: 6,
    consolidatedSeasonalData: [
      ['2026-07-31', 70],
      ['2026-08-05', 60],
    ],
  });

  expect(context.selected_window_path).toBe('supports');
});

// Phone portrait: props.swiper is the phone chart carousel (bottomSlides.js MOBILE_SLIDES).
describe('phone screen context', () => {
  const phoneProps = { ...baseProps, compact: true, hasAIScores: true };
  const onPage = (activeIndex, extra = {}) => buildChatbotScreenContext({
    ...phoneProps, ...extra, swiper: { activeIndex },
  });

  test('reports the phone page the user is on, not a desktop panel index', () => {
    expect(onPage(0).phone_page).toBe('bar_chart');
    expect(onPage(0).active_bottom_slide).toBe('unknown');
    expect(onPage(1)).toMatchObject({ phone_page: 'seasonal_chart', active_bottom_slide: 'trend_chart' });
    expect(onPage(2)).toMatchObject({ phone_page: 'trade_detail', active_bottom_slide: 'wave_stats' });
    expect(onPage(3)).toMatchObject({ phone_page: 'ai_scores', active_bottom_slide: 'ai_scores' });
    expect(onPage(4)).toMatchObject({ phone_page: 'price_chart', active_bottom_slide: 'price_chart' });
    expect(onPage(5)).toMatchObject({ phone_page: 'cumulative_return', active_bottom_slide: 'unknown' });
    // Without the AI page every later page moves up one.
    expect(onPage(3, { hasAIScores: false }).phone_page).toBe('price_chart');
    // No carousel yet: the phone opens on the bar chart.
    expect(buildChatbotScreenContext({ ...phoneProps, swiper: null }).phone_page).toBe('bar_chart');
  });

  test('a sideways phone names its pages through the landscape order (table first)', () => {
    const sideways = (activeIndex, extra = {}) => onPage(activeIndex, { sidePanel: true, ...extra });
    // The table page is not a chart page: unknown, never the bar chart it would be by index.
    expect(sideways(0)).toMatchObject({ phone_page: 'unknown', active_bottom_slide: 'unknown' });
    expect(sideways(1).phone_page).toBe('bar_chart');
    expect(sideways(2)).toMatchObject({ phone_page: 'seasonal_chart', active_bottom_slide: 'trend_chart' });
    expect(sideways(3)).toMatchObject({ phone_page: 'trade_detail', active_bottom_slide: 'wave_stats' });
    expect(sideways(4)).toMatchObject({ phone_page: 'ai_scores', active_bottom_slide: 'ai_scores' });
    expect(sideways(5)).toMatchObject({ phone_page: 'price_chart', active_bottom_slide: 'price_chart' });
    expect(sideways(6).phone_page).toBe('cumulative_return');
    expect(sideways(4, { hasAIScores: false }).phone_page).toBe('price_chart');
    expect(sideways(0).opportunity_table_visible).toBe(false);
    // How the phone is held travels too, so Tara does not say "the chart above" sideways.
    expect(sideways(1).phone_layout).toBe('landscape');
    expect(onPage(1).phone_layout).toBe('portrait');
    expect(buildChatbotScreenContext({ ...baseProps, sidePanel: true })).not.toHaveProperty('phone_layout');
  });

  test('Pattern Stats (page 3) is no longer mistaken for the price chart', () => {
    // Index 2 is the desktop price chart, so the projection lines were reported as
    // visible while the phone user was reading Pattern Stats.
    expect(onPage(2).selected_projection_visible).toBe(false);
    expect(onPage(2).full_history_projection_visible).toBe(false);
    expect(onPage(4).selected_projection_visible).toBe(true);
  });

  test('says whether the AI Scores page exists and that the table is covered', () => {
    expect(onPage(0).ai_scores_available).toBe(true);
    expect(onPage(0, { hasAIScores: false }).ai_scores_available).toBe(false);
    expect(onPage(0).opportunity_table_visible).toBe(false);
  });

  test('desktop without AI Scores keeps the three-panel mapping and gets no phone fields', () => {
    const desktop = buildChatbotScreenContext(baseProps);
    expect(desktop.active_bottom_slide).toBe('price_chart');        // index 2 of 3
    expect(desktop.opportunity_table_visible).toBe(true);
    expect(desktop).not.toHaveProperty('ai_scores_available');
    expect(desktop).not.toHaveProperty('phone_page');
    expect(buildChatbotScreenContext({ ...baseProps, hasAIScores: false })).toEqual(desktop);
  });
});

// Desktop on a scored market: AI Scores is the third of FOUR lower panels.
describe('desktop screen context with the AI Scores panel', () => {
  const onPanel = (activeIndex) => buildChatbotScreenContext({
    ...baseProps, hasAIScores: true, swiper: { activeIndex },
  });

  test('says the AI Scores panel exists, so "show AI Scores" is not refused', () => {
    expect(onPanel(0).ai_scores_available).toBe(true);
    expect(onPanel(0)).not.toHaveProperty('phone_page');
    expect(onPanel(0).opportunity_table_visible).toBe(true);
  });

  test('names all four panels from the live carousel index', () => {
    expect(onPanel(0).active_bottom_slide).toBe('trend_chart');
    expect(onPanel(1).active_bottom_slide).toBe('wave_stats');
    expect(onPanel(2).active_bottom_slide).toBe('ai_scores');       // was reported as price_chart
    expect(onPanel(3).active_bottom_slide).toBe('price_chart');     // was reported as trend_chart
    expect(onPanel(9).active_bottom_slide).toBe('trend_chart');
  });

  test('projection lines are reported only while the Price Chart panel is showing', () => {
    expect(onPanel(2).selected_projection_visible).toBe(false);
    expect(onPanel(3).selected_projection_visible).toBe(true);
  });

  test('before the carousel reports in, the saved legacy panel number is used', () => {
    const context = buildChatbotScreenContext({ ...baseProps, hasAIScores: true, swiper: null, initialWindowNum: 1 });
    expect(context.active_bottom_slide).toBe('wave_stats');
  });
});
