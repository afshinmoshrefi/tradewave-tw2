import { lookbackLabel, loserPercent, seasonalBias, patternStatsRows, patternDetailRows } from './patternStatsRows'

const stats = {
  'Num Winners': 13, 'Num Losers': 11, 'Percent Profitable': '54.17%',
  'Avg Profit': '0.39%', 'Avg Profit - All': '-0.17%', 'Avg Loss': '-0.83%', 'Std Dev': '0.95%',
  'Sharpe Ratio': '-0.2', 'Sharpe Ratio2': '0.72', 'Cumulative Return': '-4.05%',
  'Trend Long': 19, 'Trend Long1': 12, 'Trend Score Available': true,
}

test('lookback wording matches the old Years Filter', () => {
  expect(lookbackLabel('24', 'cons')).toBe('24 Years')
  expect(lookbackLabel('24', 'pe0')).toBe('24 PE Years')
  expect(lookbackLabel('24', 'pe1')).toBe('24 PE+1 Years')
})

test('% Loser is the complement of Percent Profitable', () => {
  expect(loserPercent('54.17%')).toBe('45.83%')
  expect(loserPercent('100.0%')).toBe('0.0%')
  expect(loserPercent('50.0%')).toBe('50.0%')
  expect(loserPercent(undefined)).toBe('')
})

test('seasonal bias', () => {
  expect(seasonalBias('long')).toBe('Bullish')
  expect(seasonalBias('short')).toBe('Bearish')
})

test('Pattern Stats rows and order; Avg Gain is winning years only', () => {
  const rows = patternStatsRows(stats, { seasonalYears: '24', peSelected: 'cons' })
  expect(Object.keys(rows)).toEqual(['Lookback', 'Num Winners', 'Num Losers', '% Winners', '% Loser', 'Avg Gain', 'Avg Loss', 'Std Dev'])
  expect(rows['Avg Gain']).toBe('0.39%')
  expect(rows['% Winners']).toBe('54.17%')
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
