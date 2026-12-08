import { adviceWordsIn } from './patternArticle'
import { csvText, effectMoney, parseAmount, steadyRuleText, timingCsvRows, timingSummary } from './timingCheck'

const week = (k, date, helped, consistent, median = 1.2, worst = -6, worstYear = 2014) => ({
  week: k, date, count: 20, helped, consistent, median_effect: median, average_effect: median,
  worst_effect: worst, worst_year: worstYear,
  older: { count: 10, helped: 7, first: 2006, last: 2015 }, newer: { count: 10, helped: 8, first: 2016, last: 2025 },
})
const BODY = {
  symbol: 'ko', action: 'sell', start: '2026-12-08', horizon_weeks: 4, sample_years: 20, first_year: 2006, last_year: 2025,
  verdict: 'consistent',
  weeks: [week(1, '2026-12-15', 11, false, 0.1), week(2, '2026-12-22', 15, true), week(3, '2026-12-29', 14, true), week(4, '2027-01-05', 9, false, -0.4)],
}

test('steady weeks are listed with their counts; no single best week', () => {
  const s = timingSummary(BODY)
  expect(s.headline).toBe('Selling KO: Waiting Helped in a Steady Way for 2 of 4 Weeks')
  expect(s.lines[0]).toBe('Steady weeks: Dec 22 (helped in 15 of 20 years) and Dec 29 (helped in 14 of 20 years).')
  expect(s.lines.join(' ')).not.toMatch(/best/i)
  expect(adviceWordsIn([s.headline, ...s.lines].join(' '))).toEqual([])
})

test('no steady week says timing has not mattered; few years says so', () => {
  const none = timingSummary({ ...BODY, action: 'buy', verdict: 'none', horizon_weeks: 13 })
  expect(none.headline).toBe('Buying KO: Timing Has Not Mattered Much in the Next 13 Weeks')
  expect(none.lines[0]).toBe('No week in the next 13 weeks beat buying today in a steady way. In these years, waiting did not reliably help.')
  expect(timingSummary({ ...BODY, verdict: 'few_years', sample_years: 6 }).headline).toBe('Selling KO: Too Few Years to Judge Timing')
  const pe = timingSummary({ ...BODY, verdict: 'few_years', sample_years: 5, cycle: 'pe2' })
  expect(pe.lines[0]).toBe('TradeWave has only 5 completed PE+2 years for these weeks. That is too few to say whether waiting helped.')
  expect(pe.lines[1]).toBe('A PE cycle year keeps only 1 year in 4. Pick All years under History.')
})

test('rule text names the two halves of the years', () => {
  expect(steadyRuleText(BODY)).toBe('Steady means waiting helped in at least 2 of 3 years, in the older half (2006 to 2015) and the newer half (2016 to 2025), and the median year also helped.')
})

test('dollar effect on the typed amount', () => {
  expect(parseAmount('$50,000')).toBe(50000)
  expect(parseAmount('abc')).toBeNull()
  expect(effectMoney(50000, 2.8)).toBe('+$1,400')
  expect(effectMoney(50000, -6)).toBe('-$3,000')
  expect(effectMoney(null, 2)).toBe('')
})

test('CSV has every week, both halves, and the dollar columns only with an amount', () => {
  const plain = timingCsvRows(BODY, '')
  const header = plain.find(r => r[0] === 'Wait until')
  expect(header).not.toContain('Median on amount')
  const withMoney = timingCsvRows(BODY, '50000')
  const rows = withMoney.filter(r => /^\d{4}-\d{2}-\d{2}$/.test(r[0]) && r.length > 3)
  expect(rows).toHaveLength(4)
  expect(rows[1]).toEqual(['2026-12-22', 2, 15, 20, '+1.20%', '+1.20%', 2014, '-6.00%', '7 of 10', '8 of 10', 'Yes', '+$600', '-$3,000'])
  expect(csvText([['a,b', 'c"d']])).toBe('"a,b","c""d"')
})

test('history and PE cycle choices', () => {
  const { TIMING_YEARS, yearsLabel, parseYears, currentCycle, cycleLabel } = require('./timingCheck')
  expect(TIMING_YEARS.map(yearsLabel)).toEqual(['10 years', '15 years', '20 years', '25 years', '30 years', '40 years', '50 years', 'All years'])
  const { typedYears } = require('./timingCheck')
  expect([typedYears('37'), typedYears('8'), typedYears('100')]).toEqual([37, 8, 100])
  expect([typedYears('7'), typedYears('101'), typedYears('12.5'), typedYears('')]).toEqual([null, null, null, null])
  expect(parseYears('all')).toBe('all')
  expect(parseYears('40')).toBe(40)
  expect(currentCycle(new Date(2026, 11, 8))).toBe('pe2')
  expect(cycleLabel('pe0')).toBe('PE+0')
  expect(cycleLabel('all')).toBe('')
})
