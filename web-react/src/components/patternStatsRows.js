// Row builders for the desktop Wave Stats view: the "Pattern Stats" and
// "Pattern Details" tables. Pure functions so the row set can be unit tested.
// Every number shown here comes from the appserver (ChartData4 stats) unchanged.

import { waveInfoRows } from './waveInfoRows'

// "24 Years", or "24 PE+1 Years" when an election-cycle filter is on.
// Same wording the old General box used for "Years Filter".
export const lookbackLabel = (seasonalYears, peSelected) => {
    if (!peSelected || peSelected === 'cons') return `${seasonalYears} Years`
    let ftext = String(peSelected).toUpperCase()
    ftext = ftext === 'PE0' ? 'PE' : ftext.replace('PE', 'PE+')
    return `${seasonalYears} ${ftext} Years`
}

// The years the statistics are built from, counted by the engine itself: Num Winners +
// Num Losers (every COMPLETED year in the sample). null when the engine sent neither.
export const sampleYears = (stats) => {
    const winners = Number(stats && stats['Num Winners'])
    const losers = Number(stats && stats['Num Losers'])
    return Number.isInteger(winners) && Number.isInteger(losers) && winners + losers > 0 ? winners + losers : null
}

// Lookback that can never disagree with "N of M yrs" in the phone title summary: both
// read the engine's sample. The years SETTING ("20 yrs") is not always the sample:
//   - a window that has already finished this year is counted as one more completed
//     year ("21 Years (incl. 2026)"; the year comes from the engine's own year rows);
//   - a symbol with a shorter history has fewer ("9 Years (20 selected)").
// When the sample equals the setting this is exactly lookbackLabel.
export const lookbackSampleLabel = (stats, { seasonalYears, peSelected, yearRows }) => {
    const plain = lookbackLabel(seasonalYears, peSelected)
    const sample = sampleYears(stats)
    const setting = parseInt(seasonalYears, 10)
    if (sample === null || !Number.isFinite(setting) || sample === setting) return plain
    const counted = lookbackLabel(sample, peSelected)
    const completed = (Array.isArray(yearRows) ? yearRows : [])
        .filter(row => row && row.completed !== false && Number.isInteger(Number(row.year)))
        .map(row => Number(row.year))
    const latest = completed.length === sample ? Math.max(...completed) : null
    const consecutive = !peSelected || peSelected === 'cons'
    if (consecutive && sample === setting + 1 && latest !== null) return `${counted} (incl. ${latest})`
    return `${counted} (${setting} selected)`
}

// Hover text for the Avg Gain value: both averages, labeled (owner 2026-12-08). The cell
// shows the winning-years average; the tip adds the all-years average.
export const avgGainTip = (stats) => {
    const win = stats && stats['Avg Profit']
    const all = stats && stats['Avg Profit - All']
    if (!win || !all) return ''
    return `Winning years: ${win}\nAll years: ${all}`
}

export const seasonalBias = (direction) => (direction === 'short' ? 'Bearish' : 'Bullish')

export const patternStatsRows = (stats, { seasonalYears, peSelected }) => ({
    'Lookback': lookbackLabel(seasonalYears, peSelected),
    'Num Winners': stats['Num Winners'],
    'Num Losers': stats['Num Losers'],
    '% Winners': stats['Percent Profitable'],
    'Avg Gain': stats['Avg Profit'],      // average of the WINNING years (owner decision 2026-12-03)
    'Avg Loss': stats['Avg Loss'],
    'Median Gain': stats['Median Profit'], // median of ALL years (owner swapped it in for % Loser 2026-12-03)
    'Std Dev': stats['Std Dev'],
})

// Returns { rows, trendIcon }. TradeWave Ratio appears only for entitled users,
// exactly as in the old Wave Info box.
export const patternDetailRows = (stats, { direction, dateRange, daysHold, showTWR, benchmarkReturn }) => {
    const info = waveInfoRows(stats, direction, showTWR)
    const rows = {
        'Seasonal Bias': seasonalBias(direction),
        'Date Range': dateRange,
        'Calendar Days Hold': daysHold,
        'Sharpe Ratio': info.rows['Sharpe Ratio'],
    }
    if (showTWR) rows['TradeWave Ratio'] = info.rows['TradeWave Ratio']
    rows['Trend Alignment'] = info.rows['Trend Alignment']
    rows['Cumulative Return'] = stats['Cumulative Return']
    rows['S&P Buy & Hold'] = benchmarkReturn
    return { rows, trendIcon: info.trendIcon }
}
