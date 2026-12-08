import { lookbackLabel, lookbackSampleLabel, sampleYears, seasonalBias, patternStatsRows, patternDetailRows } from './patternStatsRows'

const stats = {
  'Num Winners': 13, 'Num Losers': 11, 'Percent Profitable': '54.17%',
  'Avg Profit': '0.39%', 'Median Profit': '0.12%', 'Avg Profit - All': '-0.17%', 'Avg Loss': '-0.83%', 'Std Dev': '0.95%',
  'Sharpe Ratio': '-0.2', 'Sharpe Ratio2': '0.72', 'Cumulative Return': '-4.05%',
  'Trend Long': 19, 'Trend Long1': 12, 'Trend Score Available': true,
}

test('lookback wording matches the old Years Filter', () => {
  expect(lookbackLabel('24', 'cons')).toBe('24 Years')
  expect(lookbackLabel('24', 'pe0')).toBe('24 PE Years')
  expect(lookbackLabel('24', 'pe1')).toBe('24 PE+1 Years')
})

test('seasonal bias', () => {
  expect(seasonalBias('long')).toBe('Bullish')
  expect(seasonalBias('short')).toBe('Bearish')
})

test('Pattern Stats rows and order; Avg Gain is winning years only', () => {
  const rows = patternStatsRows(stats, { seasonalYears: '24', peSelected: 'cons' })
  expect(Object.keys(rows)).toEqual(['Lookback', 'Num Winners', 'Num Losers', '% Winners', 'Avg Gain', 'Avg Loss', 'Median Gain', 'Std Dev'])
  expect(rows['Avg Gain']).toBe('0.39%')
  expect(rows['% Winners']).toBe('54.17%')
  expect(rows['Median Gain']).toBe('0.12%')
})

test('Pattern Details hides TradeWave Ratio without entitlement', () => {
  const opts = { direction: 'long', dateRange: 'Dec 2 - Dec 17', daysHold: 16, benchmarkReturn: '494.04%' }
  const on = patternDetailRows(stats, { ...opts, showTWR: true })
  expect(Object.keys(on.rows)).toEqual(['Seasonal Bias', 'Date Range', 'Calendar Days Hold', 'Sharpe Ratio', 'TradeWave Ratio', 'Trend Alignment', 'Cumulative Return', 'S&P Buy & Hold'])
  expect(on.rows['TradeWave Ratio']).toBe('0.72')
  expect(on.trendIcon).toBe('u')
  const off = patternDetailRows(stats, { ...opts, showTWR: false })
  expect(off.rows['TradeWave Ratio']).toBeUndefined()
})

// ---- The sample the engine counted (phone Lookback row and title summary) ----
const years = (from, to, activeLast = false) => Array.from({ length: to - from + 1 }, (_, i) => ({
  year: from + i, pct: '1,2,-1', completed: !(activeLast && from + i === to),
}))

test('the sample is the engine count of winners and losers', () => {
  expect(sampleYears({ 'Num Winners': '14', 'Num Losers': '7' })).toBe(21)
  expect(sampleYears({ 'Num Winners': 13, 'Num Losers': 7 })).toBe(20)
  expect(sampleYears({})).toBeNull()
  expect(sampleYears(undefined)).toBeNull()
})

test('lookback equals the setting when the sample does: the desktop wording, unchanged', () => {
  // AAPL Dec 8, 20 years: 2006-2025 completed, 2026 still open and not counted.
  const stats20 = { 'Num Winners': '13', 'Num Losers': '7' }
  expect(lookbackSampleLabel(stats20, { seasonalYears: '20', peSelected: 'cons', yearRows: years(2006, 2026, true) })).toBe('20 Years')
  expect(lookbackSampleLabel({ 'Num Winners': 6, 'Num Losers': 4 }, { seasonalYears: '10', peSelected: 'pe2' })).toBe('10 PE+2 Years')
  expect(lookbackSampleLabel({}, { seasonalYears: '20', peSelected: 'cons' })).toBe('20 Years')
})

test('a window that already finished this year is counted, and the row says so', () => {
  // NVDA Jun 24, 20 years, asked in December 2026: the engine returns 2006-2026, all completed.
  const stats21 = { 'Num Winners': '14', 'Num Losers': '7' }
  expect(lookbackSampleLabel(stats21, { seasonalYears: '20', peSelected: 'cons', yearRows: years(2006, 2026) })).toBe('21 Years (incl. 2026)')
  // Without year rows that match the sample, no year is named.
  expect(lookbackSampleLabel(stats21, { seasonalYears: '20', peSelected: 'cons' })).toBe('21 Years (20 selected)')
  expect(lookbackSampleLabel(stats21, { seasonalYears: '20', peSelected: 'cons', yearRows: years(2010, 2026) })).toBe('21 Years (20 selected)')
})

test('a short history shows the years it has, beside the years asked for', () => {
  expect(lookbackSampleLabel({ 'Num Winners': 5, 'Num Losers': 4 }, { seasonalYears: '20', peSelected: 'cons', yearRows: years(2017, 2025) })).toBe('9 Years (20 selected)')
  expect(lookbackSampleLabel({ 'Num Winners': 5, 'Num Losers': 2 }, { seasonalYears: '10', peSelected: 'pe1' })).toBe('7 PE+1 Years (10 selected)')
})

test('avgGainTip shows both averages, labeled, or nothing when one is missing', () => {
    const { avgGainTip } = require('./patternStatsRows')
    expect(avgGainTip({ 'Avg Profit': '2.64%', 'Avg Profit - All': '2.02%' })).toBe('Winning years: 2.64%\nAll years: 2.02%')
    expect(avgGainTip({ 'Avg Profit': '2.64%' })).toBe('')
    expect(avgGainTip(null)).toBe('')
})
