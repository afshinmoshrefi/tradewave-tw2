// What the phone Pattern Stats page shows: the SAME two tables as the desktop Pattern
// Stats view (patternStatsRows.js), so a number or a name can never differ between a
// phone and a desktop. Pure, so the row set and the TWR entitlement are unit tested.

import jwt_decode from 'jwt-decode'
import { incrementDate, monthsOptionsListS, cumulativeReturn } from './Common'
import { patternStatsRows, patternDetailRows, lookbackSampleLabel } from './patternStatsRows'
import { phoneDateRange } from './patternSummary'

// "Dec 5 – Jan 3" (spaced en-dash): the phone's one date-range format, shared with the
// title summary (patternSummary.phoneDateRange). The desktop row keeps its own wording.
// The end date is the last day held (start + days - 1). '' when the inputs are not usable.
export const phoneDateRangeLabel = (startDate, daysOut) => {
    const days = parseInt(daysOut, 10)
    if (typeof startDate !== 'string' || !/^\d{4}-\d{2}-\d{2}/.test(startDate) || !Number.isFinite(days)) return ''
    const end = incrementDate(startDate.substring(0, 10), days - 1)
    const startMonth = monthsOptionsListS[parseInt(startDate.substring(5, 7), 10) - 1]
    const endMonth = monthsOptionsListS[parseInt(end.substring(5, 7), 10) - 1]
    if (!startMonth || !endMonth) return ''
    return phoneDateRange(
        `${startMonth.label} ${parseInt(startDate.substring(8, 10), 10)}`,
        `${endMonth.label} ${parseInt(end.substring(8, 10), 10)}`)
}

// TradeWave Ratio is shown only to a user whose token carries the entitlement AND who
// has it switched on - the same two conditions as the desktop view and the table columns.
export const canShowTWR = (token, showSR2) => {
    let entitled = false
    try { entitled = jwt_decode(token).show_sr2 === 1 } catch (e) { /* No TWR without a valid entitlement. */ }
    return entitled && showSR2 === true
}

export const statsAreReady = (stats) => (
    !!stats && typeof stats === 'object' && !Array.isArray(stats) && Object.keys(stats).length > 0
)

export const phonePatternSections = ({
    stats, benchmarkStats, seasonalYears, peSelected, direction, startDate, daysOut, showTWR, yearRows,
}) => {
    if (!statsAreReady(stats)) return []
    const details = patternDetailRows(stats, {
        direction,
        dateRange: phoneDateRangeLabel(startDate, daysOut),
        daysHold: daysOut,
        showTWR: showTWR === true,
        benchmarkReturn: statsAreReady(benchmarkStats) ? benchmarkStats['Cumulative Return'] : undefined,
    })
    // Lookback states the engine's sample, the same count as the title summary's
    // "N of M yrs" (patternSummary.js). Equal to the desktop row whenever the sample
    // is the years setting; see lookbackSampleLabel for the two cases where it is not.
    const statRows = {
        ...patternStatsRows(stats, { seasonalYears, peSelected }),
        'Lookback': lookbackSampleLabel(stats, { seasonalYears, peSelected, yearRows }),
    }
    return [
        { title: 'Pattern Stats', rows: statRows },
        { title: 'Pattern Details', rows: details.rows, trendIcon: details.trendIcon },
    ]
}

// Common.cumulativeReturn over engine year rows. Rows that are missing or malformed give
// an empty series (an empty chart) rather than an error that takes the whole layout down.
export const cumulativeSeries = (rows, direction) => {
    try {
        return cumulativeReturn(Array.isArray(rows) ? rows : [], direction)
    } catch (e) {
        return { cdata: [], cdataL: [] }
    }
}

// The loaded pattern's own win/loss record, in the shape the AI panel's Historical Record
// row expects. The scorer supplies a record only for the shorter comparison horizons it
// recalculates, so the card for the pattern's OWN duration has none; this is the same
// figure the Pattern Stats page shows, so the two can never disagree (defect TW-R14-03).
// Shared by the portrait and landscape phone layouts.
export const loadedPatternRecord = (stats, calendarDays, direction) => {
    if (!stats || typeof stats !== 'object') return null
    const winners = Number(stats['Num Winners'])
    const losers = Number(stats['Num Losers'])
    if (!Number.isFinite(winners) || !Number.isFinite(losers)) return null
    const sampleSize = winners + losers
    if (sampleSize <= 0) return null
    const days = Number(calendarDays)
    if (!Number.isFinite(days) || days <= 0) return null
    return { sampleSize, positiveYears: winners, calendarDays: days, direction }
}
