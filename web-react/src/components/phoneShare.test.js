import { phoneShareTitle, phoneSharePart, phoneShareFileName } from './phoneShare'

const info = { symbol: 'SPX', company: 'S&P 500 Index', startDate: '2026-12-16', daysOut: 63, years: 24 }

test('chart pages get the same titles as the desktop pictures', () => {
  expect(phoneShareTitle(info, 'seasonal_chart').title).toBe('S&P 500 Index (SPX): 24-Year Trend Chart')
  expect(phoneShareTitle(info, 'bar_chart').title).toBe('S&P 500 Index (SPX): 24-Year Returns by Year')
})

test('other pages use the page name', () => {
  expect(phoneShareTitle(info, 'cumulative_return').title).toBe('S&P 500 Index (SPX): Cumulative Return')
  expect(phoneSharePart('cumulative_return')).toBe('cumulative-return')
})

test('file name names the symbol, the window, the page and the background', () => {
  expect(phoneShareFileName(info, 'seasonal_chart', 'black')).toBe('SPX-12-16-to-02-16-63d-trend-black.png')
})
