// Trend chart zoom (owner 2026-12-07): show the opportunity window with a margin of
// days on each side, so a 4-week pattern fills the chart for articles and blogs instead
// of 1/12 of the width. View only: the data, the window and every number stay the same.
// The chart's x axis is a category axis (one label per day), so the zoom is an index
// range set as the axis min/max; Chart.js then fits the y axis to the visible days.

export const TREND_ZOOM_KEY = 'tw_trend_zoom_days' // localStorage; value = margin in days
export const TREND_ZOOM_OPTIONS = [
  { days: 0, label: 'Full', short: 'Full' },
  { days: 14, label: '± 2 weeks', short: '±2 wk' },
  { days: 30, label: '± 1 month', short: '±1 mo' },
  { days: 61, label: '± 2 months', short: '±2 mo' },
  { days: 91, label: '± 3 months', short: '±3 mo' },
]
const ALLOWED = new Set(TREND_ZOOM_OPTIONS.map(option => option.days))

export const cleanTrendZoom = (value) => {
  const days = Number(value)
  return ALLOWED.has(days) ? days : 0
}

export const loadTrendZoom = () => {
  try { return cleanTrendZoom(window.localStorage.getItem(TREND_ZOOM_KEY)) } catch (e) { return 0 }
}

export const saveTrendZoom = (days) => {
  try { window.localStorage.setItem(TREND_ZOOM_KEY, String(cleanTrendZoom(days))) } catch (e) { /* private mode */ }
}

// The visible index range for window indexes x0..x1 on a chart of `length` days, or
// null for the full chart (no zoom, no data, or no window placed yet).
export const trendZoomRange = (x0, x1, length, marginDays) => {
  const margin = cleanTrendZoom(marginDays)
  if (!margin || !(length > 1)) return null
  const last = length - 1
  const lo = Math.max(0, Math.min(last, Number(x0) || 0))
  const hi = Math.max(lo, Math.min(last, Number(x1) || 0))
  if (hi <= lo) return null
  const min = Math.max(0, lo - margin)
  const max = Math.min(last, hi + margin)
  return min === 0 && max === last ? null : { min, max }
}
