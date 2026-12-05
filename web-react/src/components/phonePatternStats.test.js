import React from 'react'
import { render, screen, fireEvent, within } from '@testing-library/react'
import { UserContext } from './UserContext'
import TradeDetailMobile, { PHONE_EMPTY_PROMPT } from './TradeDetailMobile'
import { phonePatternSections, phoneDateRangeLabel, canShowTWR, cumulativeSeries } from './phonePatternStats'
import { patternStatsRows, patternDetailRows } from './patternStatsRows'
import { phoneStatText, phoneStatTone } from './PhoneStatsList'
import { patternSummary } from './patternSummary'

// A token shaped like the app's JWT: only the payload matters to jwt-decode.
const b64 = (obj) => Buffer.from(JSON.stringify(obj)).toString('base64').replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_')
const tokenWith = (claims) => `${b64({ alg: 'none' })}.${b64(claims)}.sig`

// Engine stats in the order the appserver sends them (ChartData4 stats).
const STATS = {
  'Trade Dir': 'long', 'Num Winners': 8, 'Num Losers': 7, 'Percent Profitable': '53.33%',
  'Avg Profit - All': '-1.7%', 'Avg Profit': '5.0%', 'Avg Loss': '-9.35%', 'Median Profit': '0.13%',
  'Annualized Return': '-2.1%', 'Cumulative Return': '-27.0%', 'Std Dev': '9.9%', 'Sharpe Ratio': '-0.23',
  'Sharpe Ratio2': '0.97', 'Trend Long': 25, 'Trend Short': 70, 'Trend Long1': 31, 'Trend Short1': 64,
  'Trend Score Available': true,
}
const BENCHMARK = { 'Cumulative Return': '439.26%' }
const INPUT = {
  stats: STATS, benchmarkStats: BENCHMARK, seasonalYears: '15', peSelected: 'cons',
  direction: 'long', startDate: '2026-12-05', daysOut: 30,
}

describe('phone Pattern Stats rows', () => {
  test('the two lists are the desktop tables, name for name and value for value', () => {
    const [stats, details] = phonePatternSections({ ...INPUT, showTWR: true })
    expect(stats.title).toBe('Pattern Stats')
    expect(details.title).toBe('Pattern Details')
    expect(stats.rows).toEqual(patternStatsRows(STATS, { seasonalYears: '15', peSelected: 'cons' }))
    expect(details.rows).toEqual(patternDetailRows(STATS, {
      direction: 'long', dateRange: 'Dec 5 – Jan 3', daysHold: 30, showTWR: true, benchmarkReturn: '439.26%',
    }).rows)
    expect(Object.keys(stats.rows)).toEqual(
      ['Lookback', 'Num Winners', 'Num Losers', '% Winners', 'Avg Gain', 'Avg Loss', 'Median Gain', 'Std Dev'])
    expect(Object.keys(details.rows)).toEqual(
      ['Seasonal Bias', 'Date Range', 'Calendar Days Hold', 'Sharpe Ratio', 'TradeWave Ratio', 'Trend Alignment', 'Cumulative Return', 'S&P Buy & Hold'])
  })

  test('Lookback is the engine sample, the same count as the title summary', () => {
    const stats21 = { ...STATS, 'Trade Dir': 'short', 'Num Winners': '14', 'Num Losers': '7', 'Median Profit': '0.79%' }
    const yearRows = Array.from({ length: 21 }, (_, i) => ({ year: 2006 + i, pct: '1,2,-1', completed: true }))
    const input = { ...INPUT, stats: stats21, seasonalYears: '20', startDate: '2027-06-24', daysOut: 4, yearRows }
    const [stats] = phonePatternSections(input)
    expect(stats.rows['Lookback']).toBe('21 Years (incl. 2026)')
    const summary = patternSummary({ symbol: 'NVDA', startDate: input.startDate, daysOut: 4, stats: stats21 })
    expect(summary.text).toBe('Jun 24 – Jun 27 short: 14 of 21 yrs, median +0.79%')
    // Both state 21: winners + losers, as the engine counted them.
    expect(Number(stats.rows['Num Winners']) + Number(stats.rows['Num Losers'])).toBe(21)
  })

  test('no raw engine key and no TradeWave Ratio value without the entitlement', () => {
    const sections = phonePatternSections({ ...INPUT, showTWR: false })
    const labels = sections.flatMap(section => Object.keys(section.rows))
    const values = sections.flatMap(section => Object.values(section.rows)).map(String)
    expect(labels).not.toContain('Sharpe Ratio2')
    expect(labels).not.toContain('TradeWave Ratio')
    expect(labels).not.toContain('TWR')
    expect(values).not.toContain('0.97')
  })

  test('TradeWave Ratio needs BOTH the token entitlement and the setting', () => {
    expect(canShowTWR(tokenWith({ show_sr2: 1 }), true)).toBe(true)
    expect(canShowTWR(tokenWith({ show_sr2: 1 }), false)).toBe(false)
    expect(canShowTWR(tokenWith({ show_sr2: 0 }), true)).toBe(false)
    expect(canShowTWR(tokenWith({}), true)).toBe(false)
    expect(canShowTWR('not-a-token', true)).toBe(false)
    expect(canShowTWR(undefined, true)).toBe(false)
  })

  test('date range, short bias and a benchmark that has not arrived', () => {
    expect(phoneDateRangeLabel('2026-12-05', 30)).toBe('Dec 5 – Jan 3')
    expect(phoneDateRangeLabel('2026-03-01', 1)).toBe('Mar 1 – Mar 1')
    expect(phoneDateRangeLabel('', 30)).toBe('')
    expect(phoneDateRangeLabel('2026-12-05', undefined)).toBe('')
    const [, details] = phonePatternSections({ ...INPUT, direction: 'short', benchmarkStats: [], showTWR: false })
    expect(details.rows['Seasonal Bias']).toBe('Bearish')
    expect(details.rows['S&P Buy & Hold']).toBeUndefined()
    expect(phoneStatText(details.rows['S&P Buy & Hold'])).toBe('...')
    expect(phonePatternSections({ ...INPUT, stats: [] })).toEqual([])
    expect(phonePatternSections({ ...INPUT, stats: {} })).toEqual([])
  })

  test('a loss is marked as a loss; Trend Alignment is toned by its own word', () => {
    expect(phoneStatTone('Avg Loss', '-9.35%')).toBe('bad')
    expect(phoneStatTone('Avg Gain', '5.0%')).toBe('plain')
    expect(phoneStatTone('Trend Alignment', 'Aligned · 72/100')).toBe('good')
    expect(phoneStatTone('Trend Alignment', 'Against · 25/100')).toBe('bad')
    expect(phoneStatTone('Trend Alignment', 'Unavailable')).toBe('muted')
  })
})

describe('cumulativeSeries', () => {
  test('compounds engine year rows and survives missing or malformed rows', () => {
    const rows = [{ year: '2024', pct: '10,12,-3' }, { year: '2025', pct: '-50,2,-55' }]
    const long = cumulativeSeries(rows, 'long')
    expect(long.cdataL).toEqual(['2024', '2025'])
    expect(long.cdata[0]).toBeCloseTo(10)
    expect(long.cdata[1]).toBeCloseTo(-45)
    expect(cumulativeSeries(undefined, 'long')).toEqual({ cdata: [], cdataL: [] })
    expect(cumulativeSeries([{ year: '2025' }], 'long')).toEqual({ cdata: [], cdataL: [] })
  })
})

const renderPage = (props = {}, context = {}) => {
  const chartTo = jest.fn()
  const SetVideosBoxVisible = jest.fn()
  const utils = render(
    <UserContext.Provider value={{ browserH: 844, browserW: 390, rdd: { isMobile: true, isTablet: false }, infoTextSize: '4vw', UITheme: 'dark', token: tokenWith({ show_sr2: 1 }), ...context }}>
      <TradeDetailMobile
        symbol="AAPL" startDate="2026-12-05" daysOut={30} seasonalYears="15" PEselected="cons"
        barChartLongOrShort="long" tradeDetailData={STATS} compareSecurityTradeDetailData={BENCHMARK}
        showSR2={true} tradeActive={false} lastPrice={['2026-12-04', '280']}
        chartTo={chartTo} SetVideosBoxVisible={SetVideosBoxVisible}
        {...props}
      />
    </UserContext.Provider>
  )
  return { ...utils, chartTo, SetVideosBoxVisible }
}

describe('TradeDetailMobile (phone Pattern Stats page)', () => {
  test('shows desktop names, never the old panel names or a raw key', () => {
    const { container } = renderPage()
    const stats = screen.getByTestId('phone-stats-Pattern Stats')
    const details = screen.getByTestId('phone-stats-Pattern Details')
    expect(within(stats).getByText('Lookback')).toBeInTheDocument()
    expect(within(stats).getByText('15 Years')).toBeInTheDocument()
    expect(within(stats).getByText('Avg Gain')).toBeInTheDocument()
    expect(within(details).getByText('TradeWave Ratio')).toBeInTheDocument()
    expect(within(details).getByText('0.97')).toBeInTheDocument()
    expect(within(details).getByText('S&P Buy & Hold')).toBeInTheDocument()
    expect(within(details).getByText('439.26%')).toBeInTheDocument()
    expect(within(details).getByText('Dec 5 – Jan 3')).toBeInTheDocument()
    const text = container.textContent
    for (const gone of ['Sharpe Ratio2', 'Wave Detail', 'Wave Profit Loss', 'Wave Info', 'strategy', 'Avg Profit', 'MED Profit']) {
      expect(text).not.toContain(gone)
    }
    expect(text).not.toMatch(/—/)
  })

  test('TradeWave Ratio is absent without the entitlement, and with the setting off', () => {
    const noClaim = renderPage({}, { token: tokenWith({ show_sr2: 0 }) })
    expect(noClaim.container.textContent).not.toContain('TradeWave Ratio')
    expect(noClaim.container.textContent).not.toContain('0.97')
    noClaim.unmount()
    const settingOff = renderPage({ showSR2: false })
    expect(settingOff.container.textContent).not.toContain('TradeWave Ratio')
    expect(settingOff.container.textContent).not.toContain('0.97')
  })

  test('header keeps back, title and help', () => {
    const { chartTo, SetVideosBoxVisible } = renderPage({ tradeActive: true })
    expect(screen.getByText('AAPL')).toBeInTheDocument()
    expect(screen.getAllByText('Pattern Stats').length).toBeGreaterThan(0)
    expect(screen.getByText('Active')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Back to the bar chart' }))
    // By name, so the button means the bar chart in landscape too (there 0 is the table).
    expect(chartTo).toHaveBeenCalledWith('bar_chart')
    fireEvent.click(screen.getByRole('button', { name: 'What is this page?' }))
    expect(SetVideosBoxVisible).toHaveBeenCalledWith(true)
  })

  test('nothing loaded: a prompt, no half sentence; loading: says so', () => {
    const empty = renderPage({ symbol: '', tradeDetailData: [] })
    expect(screen.getByTestId('phone-stats-empty')).toHaveTextContent(PHONE_EMPTY_PROMPT)
    expect(empty.container.textContent).not.toContain('strategy')
    empty.unmount()
    renderPage({ tradeDetailData: [] })
    expect(screen.getByRole('status')).toHaveTextContent('Loading statistics for AAPL...')
  })

  test('the benchmark row waits with dots instead of a blank or a guess', () => {
    renderPage({ compareSecurityTradeDetailData: [] })
    const details = screen.getByTestId('phone-stats-Pattern Details')
    const row = within(details).getByText('S&P Buy & Hold').closest('.phone-stats-row')
    expect(row).toHaveTextContent('...')
  })
})
