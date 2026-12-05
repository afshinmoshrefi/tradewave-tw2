import React from 'react'
import { render, screen } from '@testing-library/react'
import { UserContext } from './UserContext'
import SeasonalChartStats, { PHONE_TREND_STAT_LABELS, phoneSharpeText, symbolBuyHoldLabel } from './SeasonalChartStats'

const STATS = { 'Sharpe Ratio': '0.48', 'Sharpe Ratio2': '0.96', 'Avg Profit': '42.03%', 'Percent Profitable': '80.0%', 'Cumulative Return': '2679.65%' }
const phone = { isMobile: true, isTablet: false }
const desktop = { isMobile: false, isTablet: false }

const renderStrip = (rdd, props = {}, size = { browserW: 320, browserH: 568 }) => render(
  <UserContext.Provider value={{ rdd, ...size }}>
    <SeasonalChartStats UITheme="dark" tradeDetailData={STATS} securityBHstats={{ 'Cumulative Return': '440.6%' }} symbol="NVDA" height="10%" {...props} />
  </UserContext.Provider>
)

test('phone strip: Sharpe and TradeWave Ratio share one unbroken value', () => {
  expect(phoneSharpeText(STATS, true)).toBe('0.48/0.96')
  expect(phoneSharpeText(STATS, false)).toBe('0.48')
  expect(phoneSharpeText({ 'Sharpe Ratio': '-0.14' }, true)).toBe('-0.14')
  expect(phoneSharpeText(undefined, true)).toBe('')
  // No " - " (it read as a range and wrapped out of the strip), no space to wrap at.
  expect(phoneSharpeText(STATS, true)).not.toMatch(/\s/)
})

test('phone strip shows the four engine values unchanged in one non-wrapping row', () => {
  const { container } = renderStrip(phone, { showSR2: true })
  const strip = container.querySelector('.seasonal-chart-stats--phone')
  expect(strip).toBeInTheDocument()
  expect(strip.getAttribute('data-fit-level')).toBe('0')
  const cells = Array.from(strip.querySelectorAll('.scs-cell'))
  expect(cells.map(cell => cell.querySelector('.scs-label').textContent)).toEqual(PHONE_TREND_STAT_LABELS[0])
  expect(cells.map(cell => cell.querySelector('.scs-value').textContent)).toEqual(['0.48/0.96', '42.03%', '80.0%', '2679.65%'])
  expect(screen.getByLabelText('Cumulative return 2679.65%')).toBeInTheDocument()
  expect(strip.style.fontSize).toBe('') // sized by the stylesheet (never below 11px), not 2.7vw
})

test('a sideways phone uses the same strip, with SR as one figure and the symbol named on its own buy and hold', () => {
  const { container } = renderStrip(phone, { showSR2: true, symbol: 'AAPL', securityBHstats: { 'Cumulative Return': '11987.7%' } }, { browserW: 844, browserH: 390 })
  const strip = container.querySelector('.seasonal-chart-stats--phone')
  expect(strip).toBeInTheDocument()
  const cells = Array.from(strip.querySelectorAll('.scs-cell'))
  expect(cells.map(cell => cell.querySelector('.scs-label').textContent)).toEqual([...PHONE_TREND_STAT_LABELS[0], 'AAPL B&H'])
  // "0.48/0.96", never "0.48   0.96" (two numbers with a gap read as unrelated values).
  expect(cells[0].querySelector('.scs-value').textContent).toBe('0.48/0.96')
  expect(cells[4].querySelector('.scs-value').textContent).toBe('11987.7%')
  expect(screen.getByLabelText('AAPL buy and hold 11987.7%')).toBeInTheDocument()
  expect(symbolBuyHoldLabel('AAPL')).toBe('AAPL B&H')
  expect(symbolBuyHoldLabel('')).toBe('B&H')
  // Upright there is no fifth cell.
  const upright = renderStrip(phone, { showSR2: true, symbol: 'AAPL', securityBHstats: { 'Cumulative Return': '11987.7%' } })
  expect(upright.container.querySelectorAll('.scs-cell')).toHaveLength(4)
  expect(upright.container.querySelector('[data-symbol-buy-hold]')).toBeNull()
})

test('a strip too narrow for five cells drops the buy and hold cell rather than cutting a number', () => {
  // jsdom has no layout: report the strip as overflowing until the last level.
  const scroll = jest.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockImplementation(() => 500)
  const client = jest.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => 288)
  const { container } = renderStrip(phone, { showSR2: true, symbol: 'AAPL', phoneFitKey: 'tara|1' }, { browserW: 568, browserH: 320 })
  const strip = container.querySelector('.seasonal-chart-stats--phone')
  expect(strip.getAttribute('data-fit-level')).toBe(String(PHONE_TREND_STAT_LABELS.length))
  expect(strip.querySelectorAll('.scs-cell')).toHaveLength(4)
  expect(container.querySelector('[data-symbol-buy-hold]')).toBeNull()
  scroll.mockRestore(); client.mockRestore()
})

test('every fit level labels the same four values', () => {
  PHONE_TREND_STAT_LABELS.forEach(labels => expect(labels).toHaveLength(4))
  expect(PHONE_TREND_STAT_LABELS[1].join('').length).toBeLessThan(PHONE_TREND_STAT_LABELS[0].join('').length)
})

test('desktop strip is unchanged: five cells with Buy and Hold, both ratios spaced apart', () => {
  const { container } = renderStrip(desktop, { showSR2: true }, { browserW: 1600, browserH: 900 })
  expect(container.querySelector('.seasonal-chart-stats--phone')).not.toBeInTheDocument()
  expect(container.querySelectorAll('.info-cell')).toHaveLength(5)
  expect(container.textContent).toContain('Sharpe Ratio')
  expect(container.textContent).toContain('0.48   0.96')
  expect(container.textContent).toContain('440.6%')
})
