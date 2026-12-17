// Price chart projection length (owner 2026-12-17). The control lives in the price
// chart title bar only (it replaced the Settings checkbox + dropdown and the 3M/6M/1Y/2Y
// title-bar range buttons). Stored values are stable IDs: a number of CALENDAR days
// ('7', '14', '30', '60', '90') or 'ye' (to Dec 31 of the current US/New York year).
// "Off" is not a period: it is showProjection === false, so the user's last length is
// kept for the next time the projection is turned back on.

export const PROJECTION_DEFAULT = '90'
export const PROJECTION_YEAR_END = 'ye'

export const PROJECTION_OPTIONS = [
  { value: '7', label: '1 week', short: '1W' },
  { value: '14', label: '2 weeks', short: '2W' },
  { value: '30', label: '1 month', short: '1M' },
  { value: '60', label: '2 months', short: '2M' },
  { value: '90', label: '3 months', short: '3M' },
  { value: PROJECTION_YEAR_END, label: 'Year end', short: 'YE' },
]
const ALLOWED = new Set(PROJECTION_OPTIONS.map(option => option.value))

// Any saved value (old Settings values 14/30/60/90 as strings or numbers, the new ones,
// or junk) becomes an allowed ID. Unknown values fall back to the default.
export const cleanProjectionPeriod = (value) => {
  if (value === null || value === undefined) return PROJECTION_DEFAULT
  const text = String(value).trim().toLowerCase()
  return ALLOWED.has(text) ? text : PROJECTION_DEFAULT
}

export const projectionOption = (value) => (
  PROJECTION_OPTIONS.find(option => option.value === cleanProjectionPeriod(value))
)

// Today's date in New York as YYYY-MM-DD (the market's calendar, not the browser's).
export const nyTodayISO = (now = new Date()) => {
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
    }).formatToParts(now)
    const get = (type) => (parts.find(part => part.type === type) || {}).value
    return `${get('year')}-${get('month')}-${get('day')}`
  } catch (e) {
    const yyyy = now.getFullYear()
    const mm = String(now.getMonth() + 1).padStart(2, '0')
    const dd = String(now.getDate()).padStart(2, '0')
    return `${yyyy}-${mm}-${dd}`
  }
}

const dayNumber = (iso) => {
  const [y, m, d] = String(iso).slice(0, 10).split('-').map(Number)
  return Date.UTC(y, m - 1, d) / 86400000
}

const isoFromDayNumber = (n) => new Date(n * 86400000).toISOString().slice(0, 10)

// The last calendar date the projection may reach, starting from the chart's last
// price date `fromISO`. Year end is Dec 31 of the current New York year.
export const projectionEndDate = (period, fromISO, todayISO = nyTodayISO()) => {
  const clean = cleanProjectionPeriod(period)
  if (clean === PROJECTION_YEAR_END) return `${String(todayISO).slice(0, 4)}-12-31`
  return isoFromDayNumber(dayNumber(fromISO) + Number(clean))
}

// Calendar days the projection covers from `fromISO` (0 when Year end is already reached).
export const projectionPeriodDays = (period, fromISO = nyTodayISO(), todayISO = nyTodayISO()) => (
  Math.max(0, dayNumber(projectionEndDate(period, fromISO, todayISO)) - dayNumber(fromISO))
)

// The future dates the projection is drawn on: every weekday after `fromISO` up to
// the end date, or (weekly price chart) every 5th weekday.
export const projectionFutureDates = (period, fromISO, { weekly = false, todayISO = nyTodayISO() } = {}) => {
  const end = dayNumber(projectionEndDate(period, fromISO, todayISO))
  const dates = []
  let tradingDays = 0
  for (let n = dayNumber(fromISO) + 1; n <= end; n++) {
    const dow = new Date(n * 86400000).getUTCDay()
    if (dow === 0 || dow === 6) continue
    tradingDays++
    if (weekly && tradingDays % 5 !== 0) continue
    dates.push(isoFromDayNumber(n))
  }
  return dates
}

// Price chart zoom (owner 2026-12-17): with a projection drawn, show the projection plus
// the same number of recent bars (at least `minHistory`), as an index range on a chart of
// `historyLength` price bars followed by `projectionCount` projection points. null = full chart.
export const projectionZoomRange = (historyLength, projectionCount, { minHistory = 10 } = {}) => {
  const history = Number(historyLength) || 0
  const ahead = Number(projectionCount) || 0
  if (history < 2 || ahead < 1) return null
  const back = Math.max(ahead, minHistory)
  const min = Math.max(0, history - 1 - back)
  return { min, max: history - 1 + ahead }
}
