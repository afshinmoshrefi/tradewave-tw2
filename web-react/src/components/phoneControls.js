// Phone controls panel (the down triangle in the title bar: start date, ticker, days,
// years, cycle). It lies over the chart, so it closes once a change made in it has
// loaded. Pure, so the rule is unit tested.
//   open       the panel is open
//   keyAtOpen  the view key (taraViewKey) on the chart when the panel was opened
//   loadedKey  the view key of the load that just SUCCEEDED
// A reload of the same view (same key) leaves the panel alone, and a failed or rejected
// entry never calls this at all, so the panel stays open for the user to fix the input.
export const phoneControlsShouldClose = ({ open, keyAtOpen, loadedKey }) => Boolean(
    open && loadedKey && String(loadedKey) !== String(keyAtOpen || '')
)

// The past year a phone is showing on the Price Chart page, or null when the page is on
// the current chart / the latest year (then there is nothing to go back from).
export const phonePriceChartPastYear = ({ isPhone, showCurrent, lineChartYear, yearRows }) => {
    if (!isPhone || showCurrent) return null
    const rows = Array.isArray(yearRows) ? yearRows : []
    const latest = rows.length > 0 ? Number(rows[rows.length - 1] && rows[rows.length - 1].year) : NaN
    const shown = Number(lineChartYear)
    if (!Number.isFinite(shown) || shown === 0 || !Number.isFinite(latest) || shown === latest) return null
    return shown
}
