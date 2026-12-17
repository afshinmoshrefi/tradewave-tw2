import {
  PROJECTION_DEFAULT,
  cleanProjectionPeriod,
  nyTodayISO,
  projectionEndDate,
  projectionFutureDates,
  projectionOption,
  projectionPeriodDays,
} from './projectionPeriod'

describe('cleanProjectionPeriod (saved values migrate)', () => {
  test('old Settings values stay valid, as strings or numbers', () => {
    expect(cleanProjectionPeriod('14')).toBe('14')
    expect(cleanProjectionPeriod(30)).toBe('30')
    expect(cleanProjectionPeriod(60)).toBe('60')
    expect(cleanProjectionPeriod('90')).toBe('90')
  })
  test('new values', () => {
    expect(cleanProjectionPeriod('7')).toBe('7')
    expect(cleanProjectionPeriod('YE')).toBe('ye')
  })
  test('missing or unknown values fall back to the 3 month default', () => {
    expect(PROJECTION_DEFAULT).toBe('90')
    expect(cleanProjectionPeriod(null)).toBe('90')
    expect(cleanProjectionPeriod(undefined)).toBe('90')
    expect(cleanProjectionPeriod('45')).toBe('90')
    expect(cleanProjectionPeriod('off')).toBe('90')
  })
  test('option labels', () => {
    expect(projectionOption('ye').short).toBe('YE')
    expect(projectionOption(14).short).toBe('2W')
  })
})

describe('projection length', () => {
  test('a number is calendar days from the last price date', () => {
    expect(projectionEndDate('7', '2026-12-16', '2026-12-16')).toBe('2026-12-23')
    expect(projectionEndDate('30', '2026-12-16', '2026-12-16')).toBe('2027-01-15')
    expect(projectionPeriodDays('90', '2026-12-16', '2026-12-16')).toBe(90)
  })
  test('Year end is Dec 31 of the current New York year', () => {
    expect(projectionEndDate('ye', '2026-06-01', '2026-06-01')).toBe('2026-12-31')
    expect(projectionPeriodDays('ye', '2026-12-17', '2026-12-17')).toBe(14)
    expect(projectionPeriodDays('ye', '2026-12-31', '2026-12-31')).toBe(0)
  })
  test('New York date, not the browser date', () => {
    // 2026-12-17 03:00 UTC is still Dec 16 in New York.
    expect(nyTodayISO(new Date('2026-12-17T03:00:00Z'))).toBe('2026-12-16')
  })
})

describe('projectionFutureDates', () => {
  test('daily: every weekday up to the end date', () => {
    // Wed 2026-12-16 + 7 days = Wed 12-23: Thu, Fri, Mon, Tue, Wed.
    expect(projectionFutureDates('7', '2026-12-16', { todayISO: '2026-12-16' }))
      .toEqual(['2026-12-17', '2026-12-18', '2026-12-21', '2026-12-22', '2026-12-23'])
  })
  test('weekly: one point per 5 weekdays', () => {
    const dates = projectionFutureDates('14', '2026-12-16', { weekly: true, todayISO: '2026-12-16' })
    expect(dates).toEqual(['2026-12-23', '2026-12-30'])
  })
  test('Year end stops at Dec 31 and is empty once it is reached', () => {
    const dates = projectionFutureDates('ye', '2026-12-28', { todayISO: '2026-12-28' })
    expect(dates).toEqual(['2026-12-29', '2026-12-30', '2026-12-31'])
    expect(projectionFutureDates('ye', '2026-12-31', { todayISO: '2026-12-31' })).toEqual([])
  })
})

describe('projectionZoomRange', () => {
  const { projectionZoomRange } = require('./projectionPeriod')
  test('shows the projection plus the same span of history', () => {
    expect(projectionZoomRange(120, 21)).toEqual({ min: 98, max: 140 })
  })
  test('keeps at least minHistory bars of history', () => {
    expect(projectionZoomRange(120, 5)).toEqual({ min: 109, max: 124 })
    expect(projectionZoomRange(30, 2, { minHistory: 4 })).toEqual({ min: 25, max: 31 })
  })
  test('never starts before the first bar', () => {
    expect(projectionZoomRange(20, 60)).toEqual({ min: 0, max: 79 })
  })
  test('no projection or no data means the full chart', () => {
    expect(projectionZoomRange(120, 0)).toBeNull()
    expect(projectionZoomRange(1, 10)).toBeNull()
  })
})
