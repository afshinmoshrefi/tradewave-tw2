// Row builders for the desktop Wave Stats view: the "Pattern Stats" and
// "Pattern Details" tables. Pure functions so the row set can be unit tested.
// Every number shown here comes from the appserver (ChartData4 stats) - the only
// value derived in the browser is % Loser, which is 100 - Percent Profitable.

import { waveInfoRows } from './waveInfoRows'

// "24 Years", or "24 PE+1 Years" when an election-cycle filter is on.
// Same wording the old General box used for "Years Filter".
export const lookbackLabel = (seasonalYears, peSelected) => {
    if (!peSelected || peSelected === 'cons') return `${seasonalYears} Years`
    let ftext = String(peSelected).toUpperCase()
    ftext = ftext === 'PE0' ? 'PE' : ftext.replace('PE', 'PE+')
    return `${seasonalYears} ${ftext} Years`
}

// The complement of the server's Percent Profitable, rounded the same way
// (2 decimals), so the two always add up to 100%.
export const loserPercent = (percentProfitable) => {
    const p = parseFloat(percentProfitable)
    if (!Number.isFinite(p)) return ''
    const v = Math.round((100 - p) * 100) / 100
    return `${Number.isInteger(v) ? v.toFixed(1) : v}%`
}

export const seasonalBias = (direction) => (direction === 'short' ? 'Bearish' : 'Bullish')

export const patternStatsRows = (stats, { seasonalYears, peSelected }) => ({
    'Lookback': lookbackLabel(seasonalYears, peSelected),
    'Num Winners': stats['Num Winners'],
    'Num Losers': stats['Num Losers'],
    '% Winners': stats['Percent Profitable'],
    '% Loser': loserPercent(stats['Percent Profitable']),
    'Avg Gain': stats['Avg Profit'],      // average of the WINNING years (owner decision 2026-12-03)
    'Avg Loss': stats['Avg Loss'],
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
