import { cleanTrendZoom, loadTrendZoom, saveTrendZoom, trendZoomRange, TREND_ZOOM_KEY } from './trendZoom'

test('a 4-week window gets one month on each side', () => {
  expect(trendZoomRange(100, 127, 365, 30)).toEqual({ min: 70, max: 157 })
})

test('the range stops at the chart edges', () => {
  expect(trendZoomRange(10, 37, 365, 30)).toEqual({ min: 0, max: 67 })
  expect(trendZoomRange(340, 380, 365, 30)).toEqual({ min: 310, max: 364 })
})

test('full chart, no data, no window or a range covering everything is no zoom', () => {
  expect(trendZoomRange(100, 127, 365, 0)).toBeNull()
  expect(trendZoomRange(100, 127, 0, 30)).toBeNull()
  expect(trendZoomRange(0, 0, 365, 30)).toBeNull()
  expect(trendZoomRange(20, 340, 365, 91)).toBeNull()
})

test('only the offered margins are accepted and the choice is remembered', () => {
  expect(cleanTrendZoom('61')).toBe(61)
  expect(cleanTrendZoom(45)).toBe(0)
  expect(cleanTrendZoom('junk')).toBe(0)
  saveTrendZoom(91)
  expect(window.localStorage.getItem(TREND_ZOOM_KEY)).toBe('91')
  expect(loadTrendZoom()).toBe(91)
  window.localStorage.setItem(TREND_ZOOM_KEY, '7')
  expect(loadTrendZoom()).toBe(0)
})

test('the trend gap follows the zoom margin and every reader sees it', () => {
  // eslint-disable-next-line global-require
  const common = require('./Common')
  const { trendChartStartDateFor } = require('./startDateNudge')
  expect(common.setTrendChartLeftGap(0)).toBe(false)
  expect(common.trend_chart_left_gap_days).toBe(14)
  expect(trendChartStartDateFor('2027-07-15')).toBe('2027-07-01')
  expect(common.setTrendChartLeftGap(30)).toBe(true)
  expect(common.trend_chart_left_gap_days).toBe(30)
  expect(trendChartStartDateFor('2027-07-15')).toBe('2027-06-15')
  expect(common.setTrendChartLeftGap(14)).toBe(true) // back to the default 14-day gap
  expect(common.setTrendChartLeftGap(0)).toBe(false)
  expect(trendChartStartDateFor('2027-07-15')).toBe('2027-07-01')
})
