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
