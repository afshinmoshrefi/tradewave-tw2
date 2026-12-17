// Bar chart "Show current year bar" (owner 2026-12-17). When off, the newest bar is
// hidden while its window is unfinished: the in-progress year, or the empty placeholder
// before this year's window opens. This is the same picture the publication reports
// get from ChartData4's report_completed_years, but done as a view filter so the data,
// the statistics (already completed years only), the "Current" price chart and the
// projection, which all key off the newest row, stay exactly as they are.
// A finished current-year window is a real completed result and is always shown.
export const visibleBarRows = (rows, showCurrentYearBar = true) => {
  if (!Array.isArray(rows)) return []
  if (showCurrentYearBar !== false) return rows
  let end = rows.length
  while (end > 0 && rows[end - 1] && rows[end - 1].completed === false) end--
  return end === rows.length ? rows : rows.slice(0, end)
}
