// Bar chart "Show current year bar" (owner 2026-12-17, widened 2026-12-18). When off, the
// current year's bar is hidden: the in-progress year, the empty placeholder before this
// year's window opens, and (owner 2026-12-18) a current-year window that has already
// finished. This is a view filter only, so the data, the statistics, the "Current" price
// chart and the projection, which all key off the newest row, stay exactly as they are.
// currentYear = the viewer's analytics year (New York); omitted, only unfinished bars hide.
const rowYear = (row) => parseInt(String(row && row.year !== undefined ? row.year : '').slice(0, 4), 10)

export const visibleBarRows = (rows, showCurrentYearBar = true, currentYear = null) => {
  if (!Array.isArray(rows)) return []
  if (showCurrentYearBar !== false) return rows
  const cy = parseInt(currentYear, 10)
  let end = rows.length
  while (end > 0 && rows[end - 1] && (rows[end - 1].completed === false
    || (Number.isInteger(cy) && rowYear(rows[end - 1]) >= cy))) end--
  return end === rows.length ? rows : rows.slice(0, end)
}
