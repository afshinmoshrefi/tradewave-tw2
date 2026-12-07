import { PUBLISH_ITEMS, publishFileName, publishTitles } from './publishExport'

const KO = { symbol: 'KO', company: 'The Coca-Cola Company', startDate: '2027-07-15', daysOut: 28, years: '10' }

test('file names say the symbol, the window, the picture and the background', () => {
  expect(publishFileName(KO, 'trend', 'white')).toBe('KO-07-15-to-08-11-28d-trend-white.png')
  expect(publishFileName({ symbol: 'BRK/B', startDate: '', daysOut: 0 }, 'bar', 'black')).toBe('BRKB-bar-black.png')
})

test('titles name the security, the lookback and the window', () => {
  const titles = publishTitles(KO)
  expect(titles.trend).toEqual({ title: 'The Coca-Cola Company (KO): 10-Year Trend Chart', sub: 'Pattern window 07-15 to 08-11, 28 days' })
  expect(titles.bar.title).toBe('The Coca-Cola Company (KO): 10-Year Returns by Year')
  expect(titles.price.title).toBe('The Coca-Cola Company (KO): Price Chart')
})

test('the five pictures are offered', () => {
  expect(PUBLISH_ITEMS.map(item => item.id)).toEqual(['screen', 'bar', 'trend', 'stats', 'price'])
})
