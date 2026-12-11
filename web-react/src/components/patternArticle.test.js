import { adviceWordsIn, buildPatternArticle, patternArticleText } from './patternArticle'

// KO, Jul 15 - Aug 11, "10 years" on 2026-12-07: 11 completed windows (2016-2026).
const RET = { 2016: -4.12, 2017: 1.92, 2018: 2.45, 2019: 2.03, 2020: 3.29, 2021: 0.49, 2022: 1.13, 2023: 0.58, 2024: 7.47, 2025: 1.99, 2026: 4.89 }
const ROWS = Object.entries(RET).map(([year, ret]) => ({
  year: Number(year), completed: true, pct: `${ret},${Math.max(ret, 0) + 1},${year === '2016' ? -5.54 : -0.94}`, price: '1,1',
}))
const STATS = {
  'Num Winners': '10', 'Num Losers': '1', 'Trade Dir': 'long',
  'Avg Profit': '2.64%', 'Avg Loss': '-4.12%', 'Avg Profit - All': '2.02%', 'Median Profit': '2.0%',
  'Sharpe Ratio': '0.6', 'Cumulative Return': '24.17%',
  'Trend Long': 36, 'Trend Long1': 34, 'Trend Short': 10, 'Trend Short1': 19, 'Trend Score Available': true,
  last_trade_date: '2026-12-04',
}
const KO = { symbol: 'KO', company: 'The Coca-Cola Company', startDate: '2027-07-15', daysOut: 28, rows: ROWS, stats: STATS, benchmarkReturn: '240.77%' }

test('the KO article states counts, the losing year and the trend against it', () => {
  const article = buildPatternArticle(KO)
  expect(article.headline).toBe('The Coca-Cola Company (KO) From July 15 to August 11: Rose in 10 of 11 Years, With the Price Trend Against It')
  expect(article.alert.level).toBe('against')
  expect(article.alert.text).toMatch(/^Price trend: Against \(36 out of 100\)\./)
  const text = patternArticleText(article)
  expect(text).toContain('KO rose in 10 of these 11 windows. The year that did not rise: 2016 (-4.12%).')
  expect(text).toContain('The best year was 2024, at +7.47%.')
  expect(text).toContain('In the 10 winning years, the average gain was 2.64%. The losing year finished at -4.12%.')
  expect(text).toContain('Across all 11 years, the average result was 2.02% and the middle result (the median) was 2.0%.')
  expect(text).toContain('the deepest dip in any year was -5.54% (2016)')
  expect(text).toContain('over 11 completed years (2016 to 2026)')
  expect(text).toContain('The S&P Buy & Hold figure on the same screen is 240.77%.')
  expect(text).not.toMatch(/91/)          // no bare percent headline
  expect(text).not.toMatch(/—/)      // no em dash
  expect(adviceWordsIn(text)).toEqual([])
})

test('every number in the article comes from the engine values or the dates', () => {
  const text = patternArticleText(buildPatternArticle(KO))
  const allowed = new Set([
    ...Object.values(STATS).map(String), ...Object.values(RET).map(v => Math.abs(v).toFixed(2)), ...Object.keys(RET),
    '-5.54', '5.54', '10', '11', '28', '15', '11', '36', '100', '240.77', '2026-12-04',
  ].flatMap(v => String(v).replace(/[%+-]/g, ' ').split(' ')).filter(Boolean).concat(['2026-12-04']))
  const numbers = text.replace(/TradeWave\.ai/g, '').match(/\d+(?:\.\d+)?(?:-\d+-\d+)?/g)
  const unknown = numbers.filter(n => !(allowed.has(n) || allowed.has(n.replace(/^0+(?=\d)/, ''))))
  expect(unknown).toEqual([])
})

test('aligned trend: no warning box; short patterns say fell', () => {
  const aligned = buildPatternArticle({ ...KO, stats: { ...STATS, 'Trend Long': 72 } })
  expect(aligned.alert).toBeNull()
  expect(aligned.headline).toBe('The Coca-Cola Company (KO) From July 15 to August 11: Rose in 10 of 11 Years')
  const shortRows = ROWS.map(row => ({ ...row, pct: row.pct.replace(/^-?[\d.]+/, m => String(-Number(m))) }))
  const short = buildPatternArticle({ ...KO, rows: shortRows, stats: { ...STATS, 'Trade Dir': 'short', 'Trend Short': 70 } })
  expect(short.headline).toMatch(/Fell in 10 of 11 Years$/)
  expect(patternArticleText(short)).toContain('The year that did not fall: 2016 (+4.12%).')
})

test('no article when the engine counts and the rows disagree, or nothing is loaded', () => {
  expect(buildPatternArticle({ ...KO, stats: { ...STATS, 'Num Losers': '2' } })).toBeNull()
  expect(buildPatternArticle({ ...KO, rows: [] })).toBeNull()
  expect(buildPatternArticle({ ...KO, stats: null })).toBeNull()
})

test('the article never describes a TradeWave method or tells the user how to act (owner 2026-12-11)', () => {
  // TradeWave provides historical information only; the user creates the method.
  const text = patternArticleText(buildPatternArticle(KO))
  expect(text).not.toMatch(/method|acts? only|set before any entry|not the trigger|How TradeWave Reads/i)
  expect(text).toContain('Putting It Together')
  expect(text).toContain('TradeWave shows the history. How to use it is your decision.')
})

// Santa Claus Rally on SPX (owner 2026-12-11: "Explain This Pattern is not right" in a
// named view). The rows and stats are the period's; the date controls still hold an
// unrelated window (Dec 11 + 30 days) and must never reach the article.
const SANTA = {
  period: {
    id: 'santa_claus_rally', name: 'Santa Claus Rally',
    definition: 'The last 5 trading days of December and the first 2 trading days of January, 7 trading days in all.',
    source: "Yale and Jeffrey Hirsch, Stock Trader's Almanac",
  },
  trend: { base: 'prior_close' },
  condition: null,
}
const SANTA_VIEW = { ...KO, symbol: 'SPX', company: 'S&P 500 Index', startDate: '2026-12-11', daysOut: 30, named: SANTA }

test('a named period article names the period and its rule, not the date controls', () => {
  const article = buildPatternArticle(SANTA_VIEW)
  expect(article.headline).toBe('S&P 500 Index (SPX) Santa Claus Rally: Rose in 10 of 11 Years, With the Price Trend Against It')
  const text = patternArticleText(article)
  expect(text).toContain('This one is the Santa Claus Rally: the last 5 trading days of December and the first 2 trading days of January, 7 trading days in all. Source: Yale and Jeffrey Hirsch, Stock Trader\'s Almanac.')
  expect(text).toContain('SPX rose in 10 of these 11 years.')
  expect(text).toContain('through the Santa Claus Rally in these years, one trading day at a time, from the close before it starts.')
  expect(text).toContain('Taking only the Santa Claus Rally each year')
  expect(text).not.toMatch(/December 11|January 9|30-day|window shaded|S&P Buy & Hold/)
  expect(text).not.toMatch(/—/)
  expect(adviceWordsIn(text)).toEqual([])
})

test('a named period with a lead-in condition says which years it counts', () => {
  const named = { ...SANTA, condition: { lead_in: 'down', month: 11, month_name: 'November', whole_month: true, matched: 11, of_total: 20 } }
  const text = patternArticleText(buildPatternArticle({ ...SANTA_VIEW, named }))
  expect(text).toContain('It counts only the years when November was down: 11 of 20.')
})

test('no article while the named view is still loading (never the date controls instead)', () => {
  expect(buildPatternArticle({ ...SANTA_VIEW, named: {} })).toBeNull()
})
