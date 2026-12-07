import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import ReactDOM from 'react-dom'
import { Bar } from 'react-chartjs-2'
import { themeColors } from './Common'
import { askStudyQuestion, deleteSavedStudy, deleteSharedStudy, fetchStudy, listSavedStudies, saveStudy, shareStudy } from './studyService'
import { downloadStudyPdf } from './studyPdf'
import './styles/StudyDialog.css'

// TradeWave Study dialog: "When SYMBOL was down (or up) in window A, what did
// it do in window B?" Every return and statistic shown here is the appserver's
// /Study value. This file only picks calendar windows and formats text; it
// must never compute an average, a median, or a percent-up figure.

const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
// Non-leap month lengths: the engine counts inclusive calendar days and Feb 29
// can never start a window, so February is always 28 here.
const MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
const QUARTERS = [
  { quarter: 1, startMonth: 1, days: 90 },
  { quarter: 2, startMonth: 4, days: 91 },
  { quarter: 3, startMonth: 7, days: 92 },
  { quarter: 4, startMonth: 10, days: 92 },
]
export const STUDY_LOOKBACKS = [
  { value: '10', label: '10 years' },
  { value: '15', label: '15 years' },
  { value: '20', label: '20 years' },
  { value: '25', label: '25 years' },
  { value: '30', label: '30 years' },
  { value: '100', label: 'All years' },
]
// Plain-language names first, with the viewer's own cycle codes alongside so
// the two controls read as the same thing.
export const STUDY_CYCLES = [
  { value: 'cons', label: 'All years', note: '', word: '' },
  { value: 'pe0', label: 'Election years (PE)', note: 'election years only', word: 'election' },
  { value: 'pe1', label: 'Post-election years (PE+1)', note: 'post-election years only', word: 'post-election' },
  { value: 'pe2', label: 'Midterm years (PE+2)', note: 'midterm years only', word: 'midterm' },
  { value: 'pe3', label: 'Pre-election years (PE+3)', note: 'pre-election years only', word: 'pre-election' },
]
export const STUDY_STARTERS = [
  { id: 'down-month', label: 'After a down month, what did the next month do?', mode: 'month', condition: 'down' },
  { id: 'down-quarter', label: 'After a down quarter, what did the next quarter do?', mode: 'quarter', condition: 'down' },
  { id: 'up-month', label: 'After a strong month, what did the next month do?', mode: 'month', condition: 'up' },
]

const pad = value => String(value).padStart(2, '0')
const mmdd = (month, day) => `${pad(month)}-${pad(day)}`
const dayOfYear = (month, day) => MONTH_DAYS.slice(0, month - 1).reduce((sum, days) => sum + days, 0) + day
const fromDayOfYear = (value) => {
  let remaining = ((value - 1) % 365 + 365) % 365 + 1
  for (let index = 0; index < 12; index += 1) {
    if (remaining <= MONTH_DAYS[index]) return { month: index + 1, day: remaining }
    remaining -= MONTH_DAYS[index]
  }
  return { month: 12, day: 31 }
}
const shortDate = (month, day) => `${MONTH_SHORT[month - 1]} ${day}`

// Today's calendar month in America/New_York, the market's clock.
export const newYorkMonth = (now = new Date()) => {
  const parts = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', month: 'numeric' }).formatToParts(now)
  return Number(parts.find(part => part.type === 'month')?.value) || now.getMonth() + 1
}
export const lastCompletedMonth = (now) => { const month = newYorkMonth(now); return month === 1 ? 12 : month - 1 }
export const lastCompletedQuarter = (now) => { const quarter = Math.ceil(newYorkMonth(now) / 3); return quarter === 1 ? 4 : quarter - 1 }

export const monthWindow = month => ({ mode: 'month', month })
export const quarterWindow = quarter => ({ mode: 'quarter', quarter })
export const customWindow = (fromMonth, fromDay, toMonth, toDay) => ({ mode: 'custom', fromMonth, fromDay, toMonth, toDay })

// A picker choice -> the engine window (MM-DD start, inclusive day count) plus
// the two ways the window is named in copy: `name` ("November") and `phrase`
// ("in November").
export const resolveWindow = (choice) => {
  if (choice.mode === 'quarter') {
    const spec = QUARTERS[choice.quarter - 1]
    return { start: mmdd(spec.startMonth, 1), days: spec.days, name: `Q${spec.quarter}`, phrase: `in Q${spec.quarter}` }
  }
  if (choice.mode === 'custom') {
    const from = dayOfYear(choice.fromMonth, choice.fromDay)
    const to = dayOfYear(choice.toMonth, choice.toDay)
    const name = `${shortDate(choice.fromMonth, choice.fromDay)} to ${shortDate(choice.toMonth, choice.toDay)}`
    return { start: mmdd(choice.fromMonth, choice.fromDay), days: ((to - from + 365) % 365) + 1, name, phrase: `from ${name}` }
  }
  return { start: mmdd(choice.month, 1), days: MONTH_DAYS[choice.month - 1], name: MONTH_NAMES[choice.month - 1], phrase: `in ${MONTH_NAMES[choice.month - 1]}` }
}

// THEN on "Auto": the next month, the next quarter, or the next range of the
// same length starting the day after WHEN ends (wrapping past Dec 31).
export const autoThenWindow = (when) => {
  if (when.mode === 'month') return monthWindow(when.month === 12 ? 1 : when.month + 1)
  if (when.mode === 'quarter') return quarterWindow(when.quarter === 4 ? 1 : when.quarter + 1)
  const resolved = resolveWindow(when)
  const first = dayOfYear(when.fromMonth, when.fromDay) + resolved.days
  const start = fromDayOfYear(first)
  const end = fromDayOfYear(first + resolved.days - 1)
  return customWindow(start.month, start.day, end.month, end.day)
}

const STUDY_FOCUS = ['mae', 'mfe']
// Size limit ("down more than 5%"): a percent above 0 and up to 100, or null for any
// loss or gain. The server picks the years; this only names the size in copy.
export const cleanMinMove = (value) => {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) && number > 0 && number <= 100 ? number : null
}
// 'down', or 'down more than 5%' with a size limit.
export const conditionText = (condition, minMove) => (minMove ? `${condition} more than ${minMove}%` : condition)
// Session entries saved by an older build have no conditionText.
const condWord = query => query?.conditionText || query?.condition || ''
// The optional second condition (owner 2026-12-07): "crude up in September AND up in
// November". A year matches only when both held. At most two conditions.
const secondCondition = ({ andSymbol, andResourceID, andCondition, andWhen, andMinMove, whenSymbol }) => {
  if (!andWhen || !andCondition) return {}
  const resolved = resolveWindow(andWhen)
  const symbol = String(andSymbol || whenSymbol || '').toUpperCase()
  const size = cleanMinMove(andMinMove)
  return {
    twoConditions: true,
    andSymbol: symbol,
    andResourceID,
    andCondition,
    andStart: resolved.start,
    andDays: resolved.days,
    andName: resolved.name,
    andPhrase: resolved.phrase,
    andSubject: symbol ? `${symbol} ${resolved.name}` : resolved.name,
    andMinMove: size,
    andConditionText: conditionText(andCondition, size),
  }
}
export const buildStudyQuery = ({ condition, when, then, years, pe, since = null, whenSymbol = '', whenResourceID, thenSymbol, thenResourceID, focus = null, minMove = null, andSymbol = '', andResourceID, andCondition = null, andWhen = null, andMinMove = null }) => {
  const whenResolved = resolveWindow(when)
  const thenResolved = resolveWindow(then || autoThenWindow(andWhen && andCondition ? andWhen : when))
  const cleanWhen = String(whenSymbol || '').toUpperCase()
  const cleanThen = String(thenSymbol || cleanWhen).toUpperCase()
  // Two symbols: the sentence names the THEN symbol separately.
  const twoSymbols = Boolean(cleanWhen && cleanThen && cleanWhen !== cleanThen)
  return {
    whenSymbol: cleanWhen,
    whenResourceID,
    thenSymbol: cleanThen,
    thenResourceID: thenResourceID ?? whenResourceID,
    twoSymbols,
    // Every line names the symbol ("CL November"), so no window stands alone.
    whenSubject: cleanWhen ? `${cleanWhen} ${whenResolved.name}` : whenResolved.name,
    thenSubject: cleanThen ? `${cleanThen} ${thenResolved.name}` : thenResolved.name,
    condition,
    whenStart: whenResolved.start,
    whenDays: whenResolved.days,
    thenStart: thenResolved.start,
    thenDays: thenResolved.days,
    years: Number(years),
    since: since ? Number(since) : null,
    pe,
    whenName: whenResolved.name,
    whenPhrase: whenResolved.phrase,
    thenName: thenResolved.name,
    thenPhrase: thenResolved.phrase,
    // 'mae' or 'mfe' when the typed question asked about the worst dip or best gain.
    focus: STUDY_FOCUS.includes(focus) ? focus : null,
    minMove: cleanMinMove(minMove),
    conditionText: conditionText(condition, cleanMinMove(minMove)),
    ...secondCondition({ andSymbol, andResourceID: andResourceID ?? whenResourceID, andCondition, andWhen, andMinMove, whenSymbol: cleanWhen }),
  }
}

// "CL September was up", or with two conditions "CL September and CL November were both
// up" / "CL September was up and XOM November was down". study_text.py when_clause matches.
const andWord = query => query?.andConditionText || query?.andCondition || ''
export const whenClause = (query) => {
  if (!query?.twoConditions) return `${query.whenSubject} was ${condWord(query)}`
  if (condWord(query) === andWord(query)) return `${query.whenSubject} and ${query.andSubject} were both ${condWord(query)}`
  return `${query.whenSubject} was ${condWord(query)} and ${query.andSubject} was ${andWord(query)}`
}
// The other years: one condition "CL November was not down"; two "not both held".
export const notClause = query => (query?.twoConditions
  ? `${query.whenSubject} and ${query.andSubject} did not both hold`
  : `${query.whenSubject} was not ${condWord(query)}`)

const cycleWord = pe => STUDY_CYCLES.find(cycle => cycle.value === pe)?.word || ''
const cycleNote = pe => STUDY_CYCLES.find(cycle => cycle.value === pe)?.note || ''
export const studySentence = (symbol, query) => {
  const note = [cycleNote(query.pe), query.since ? `since ${query.since}` : ''].filter(Boolean).join(', ')
  const whenSymbol = query.whenSymbol || symbol
  const thenPart = `what did ${query.thenSymbol || whenSymbol} do`
  const second = query.twoConditions
    ? ` and ${query.andSymbol === whenSymbol ? '' : `${query.andSymbol} was `}${andWord(query)} ${query.andPhrase}`
    : ''
  return `When ${whenSymbol} was ${condWord(query)} ${query.whenPhrase}${second}, ${thenPart} ${query.thenPhrase}?${note ? ` (${note})` : ''}`
}

// Display formatting only. The engine already rounded these values.
const isNumber = value => typeof value === 'number' && Number.isFinite(value)
export const signedPercent = value => (isNumber(value) ? `${value > 0 ? '+' : ''}${value.toFixed(2)}%` : '-')
const plainPercent = value => (isNumber(value) ? `${value.toFixed(2)}%` : '-')
const wholePercent = value => (isNumber(value) ? `${Math.round(value)}%` : '-')
const yearsWord = count => (count === 1 ? 'year' : 'years')
const timesWord = count => (count === 1 ? 'time' : 'times')

export const studyVerdict = (response, query) => {
  const matching = response?.summary?.matching
  const others = response?.summary?.others
  if (!matching || !matching.count) {
    return [query.twoConditions ? `${whenClause(query)} in none of these years.` : `${query.whenSubject} was never ${condWord(query)} in these years.`]
  }
  const lines = [
    `${whenClause(query)} in ${response.matched_count} of ${response.pair_count} years. `
    + `In ${matching.count === 1 ? 'that 1 year' : `those ${matching.count} years`}, ${query.thenSubject} rose ${matching.up} ${timesWord(matching.up)} `
    + `(${wholePercent(matching.pct_up)}), average ${signedPercent(matching.average)}.`,
  ]
  if (others && others.count) {
    lines.push(`In the other ${others.count} ${yearsWord(others.count)}, ${query.thenSubject} rose ${others.up} ${timesWord(others.up)} (${wholePercent(others.pct_up)}).`)
  }
  const path = studyPathLine(response, query)
  if (path) lines.push(path)
  return lines
}

// Worst dip (MAE) or best gain (MFE) inside the THEN window, for the matching years.
// No new math: it lists the engine's own per-year values and names the deepest one.
export const studyPathLine = (response, query) => {
  if (!query?.focus) return ''
  const key = query.focus === 'mae' ? 'then_mae' : 'then_mfe'
  const pairs = (response?.pairs || []).filter(pair => pair.matched && isNumber(pair[key]))
  if (!pairs.length) return ''
  const pick = query.focus === 'mae'
    ? pairs.reduce((a, b) => (b[key] < a[key] ? b : a))
    : pairs.reduce((a, b) => (b[key] > a[key] ? b : a))
  const label = query.focus === 'mae' ? 'worst dip' : 'best gain'
  const list = pairs.map(pair => `${pair.then_year} ${signedPercent(pair[key])}`).join(', ')
  return `${query.thenSubject} ${label} in those years: ${list}. `
    + `The ${query.focus === 'mae' ? 'deepest dip' : 'biggest gain'} was ${signedPercent(pick[key])} in ${pick.then_year}.`
}

export const studyLiveLine = (live, query) => {
  if (!live) return ''
  const prefix = `${live.when_year}: `
  if (live.when_state === 'waiting') return `${prefix}${query.whenSubject} has not started yet.`
  if (live.when_state === 'running') return `${prefix}${query.whenSubject} is still under way.`
  const whenReturn = isNumber(live.when_return) ? ` (${signedPercent(live.when_return)})` : ''
  let met = live.condition_met === false ? `was not ${condWord(query)}` : `was ${condWord(query)}`
  let shownReturn = whenReturn
  if (query.twoConditions) {
    met = `${met}${whenReturn}. ${andStatus(live, query)}`
    shownReturn = ''
  }
  let thenText = `${query.thenSubject} has not started yet.`
  if (live.then_state === 'running') {
    thenText = `${query.thenSubject} is under way${isNumber(live.then_return) ? ` (${signedPercent(live.then_return)} so far)` : ''}.`
  } else if (live.then_state === 'done') {
    thenText = isNumber(live.then_return) ? `${query.thenSubject} finished at ${signedPercent(live.then_return)}.` : `${query.thenSubject} has finished.`
  }
  return `${prefix}${query.whenSubject} ${met}${shownReturn}. ${thenText}`
}

// The second condition's live state, worded like the first one's.
const andStatus = (live, query) => {
  if (live.and_state === 'waiting') return `${query.andSubject} has not started yet`
  if (live.and_state === 'running') return `${query.andSubject} is still under way`
  const ret = isNumber(live.and_return) ? ` (${signedPercent(live.and_return)})` : ''
  return `${query.andSubject} ${live.and_condition_met === false ? 'was not' : 'was'} ${andWord(query)}${ret}`
}

const andPart = (pair, query) => (query?.twoConditions ? `${query.andSubject} ${signedPercent(pair.and_return)}` : '')
export const pairDetailLine = (pair, query) => (
  `${pair.then_year}: ${query.whenSubject} ${signedPercent(pair.when_return)}. ${query.twoConditions ? `${andPart(pair, query)}. ` : ''}${query.thenSubject} ${signedPercent(pair.then_return)}, `
  + `best point ${signedPercent(pair.then_mfe)}, worst point ${signedPercent(pair.then_mae)}.`
)
export const pairTooltipLine = (pair, query) => (
  `${pair.then_year} - ${query.whenSubject} ${signedPercent(pair.when_return)}, ${query.twoConditions ? `${andPart(pair, query)}, ` : ''}${query.thenSubject} ${signedPercent(pair.then_return)}`
)

// "What this means": a fixed rule over the server's own % Up values. No new math:
// it only compares the two numbers the table already shows.
export const studyMeaning = (response, query) => {
  const matching = response?.summary?.matching
  const others = response?.summary?.others
  if (!matching?.count || !others?.count || !isNumber(matching.pct_up) || !isNumber(others.pct_up)) return ''
  const gap = matching.pct_up - others.pct_up
  const tilt = gap <= -10 ? 'was weaker than usual' : gap >= 10 ? 'was stronger than usual' : 'did about the same as usual'
  const few = Math.min(matching.count, others.count) < 8
    ? ` One group has only ${Math.min(matching.count, others.count)} years, so this is a weak signal.` : ''
  return `When ${whenClause(query)}, ${query.thenSubject} ${tilt}: it rose ${wholePercent(matching.pct_up)} of the time, against ${wholePercent(others.pct_up)} in the other years.${few}`
}

// Theme bar colors are either `rgb(r, g, b)` (dark) or CSS names (light).
const NAMED_RGB = { green: '0, 128, 0', red: '255, 0, 0' }
export const dimColor = (color, alpha = 0.28) => {
  const text = String(color || '').trim()
  const rgb = text.match(/^rgb\(([^)]+)\)$/i)
  if (rgb) return `rgba(${rgb[1]}, ${alpha})`
  if (NAMED_RGB[text.toLowerCase()]) return `rgba(${NAMED_RGB[text.toLowerCase()]}, ${alpha})`
  return text
}

// The WHEN bar (and the second condition's bar): orange in a matching year, grey when not.
// The THEN bar: green when it rose, red when it fell. One meaning per color.
export const WHEN_MATCH_COLOR = 'rgb(232, 137, 40)'
export const WHEN_OTHER_COLOR = 'rgba(150, 150, 150, 0.75)'

// One group of years. `indexes` are positions in `pairs`, so a click maps back.
export const studyChartData = (pairs, tc, selectedIndex, indexes = pairs.map((_, index) => index)) => {
  const rows = indexes.map(index => pairs[index])
  const outline = indexes.map(index => (index === selectedIndex ? 2 : 0))
  const bar = { borderColor: tc.text, borderWidth: outline, barPercentage: 0.9, categoryPercentage: 0.75 }
  return {
    labels: rows.map(pair => String(pair.then_year)),
    datasets: [
      { ...bar, label: 'when', data: rows.map(pair => pair.when_return), backgroundColor: rows.map(pair => (pair.matched ? WHEN_MATCH_COLOR : WHEN_OTHER_COLOR)) },
      ...(rows.some(pair => isNumber(pair.and_return))
        ? [{ ...bar, label: 'and', data: rows.map(pair => pair.and_return), backgroundColor: rows.map(pair => (pair.matched ? WHEN_MATCH_COLOR : WHEN_OTHER_COLOR)) }]
        : []),
      { ...bar, label: 'then', data: rows.map(pair => pair.then_return), backgroundColor: rows.map(pair => (pair.then_return >= 0 ? tc.barGreen : tc.barRed)) },
    ],
  }
}

// Matching years first, then the other years. Empty groups are left out.
export const studyChartGroups = (pairs) => {
  const matching = []
  const others = []
  pairs.forEach((pair, index) => (pair.matched ? matching : others).push(index))
  return [{ key: 'matching', indexes: matching }, { key: 'others', indexes: others }].filter(group => group.indexes.length)
}

// One y range for both groups, so their zero lines and scales line up. Display only.
export const studyChartRange = (pairs) => {
  const values = pairs.flatMap(pair => [pair.when_return, pair.and_return, pair.then_return]).filter(isNumber)
  const low = Math.min(0, ...values)
  const high = Math.max(0, ...values)
  // Steps of 10 (5 for a small range) so 0% is always a labelled line.
  const step = high - low > 20 ? 10 : 5
  return { min: Math.floor(low / step) * step, max: Math.ceil(high / step) * step, step }
}

// The THEN window as an ordinary Wave Viewer pattern for the THEN symbol.
export const studyViewerLink = (marketId, symbol, request) => {
  if (!request?.then_start || !request?.then_days) return ''
  const years = request.pe && request.pe !== 'cons' ? `${request.pe}-${request.years}` : String(request.years)
  const market = request.then_resourceID ?? marketId
  const ticker = request.then_symbol || symbol
  const fields = [market, String(ticker || '').toUpperCase(), request.then_start, request.then_days, years].join('|')
  return `/app/?o=${window.btoa(fields)}`
}

const SUMMARY_ROWS = [
  { key: 'matching', label: 'Matching years' },
  { key: 'others', label: 'Other years' },
  { key: 'all', label: 'All years' },
]

const chartOptions = (pairs, query, tc, onSelect, indexes, range) => ({
  responsive: true,
  maintainAspectRatio: false,
  animation: false,
  onClick: (_event, elements) => { if (elements?.length) onSelect(indexes[elements[0].index]) },
  plugins: {
    legend: { display: false },
    tooltip: {
      displayColors: false,
      callbacks: {
        title: () => '',
        label: context => (pairs[indexes[context.dataIndex]] ? pairTooltipLine(pairs[indexes[context.dataIndex]], query) : ''),
      },
    },
  },
  scales: {
    x: { grid: { display: false }, ticks: { color: tc.tickColor, maxRotation: 90, autoSkip: true } },
    y: { min: range.min, max: range.max, grid: { color: tc.gridColor }, ticks: { stepSize: range.step, color: tc.tickColor, callback: value => `${value}%` } },
  },
})

// A study in the dialog's own shape. Ready questions build one locally; a typed
// question gets one from /StudyQuestion. `*_options` are the markets that also
// list the symbol, so the user can override the market.
export const starterStudy = (starter, now, symbol, resourceID, marketLabel, previous) => ({
  condition: starter.condition,
  when: starter.mode === 'quarter' ? quarterWindow(lastCompletedQuarter(now)) : monthWindow(lastCompletedMonth(now)),
  then: null,
  years: previous?.years || '20',
  since: previous?.since ?? null,
  pe: previous?.pe || 'cons',
  when_symbol: symbol, when_resourceID: String(resourceID), when_label: '', when_options: marketLabel ? [{ resourceID: String(resourceID), label: marketLabel }] : [],
  then_symbol: symbol, then_resourceID: String(resourceID), then_label: '', then_options: [],
})

export const studyToQuery = study => buildStudyQuery({
  condition: study.condition,
  when: study.when,
  then: study.then,
  years: study.years,
  since: study.since,
  pe: study.pe,
  whenSymbol: study.when_symbol,
  whenResourceID: study.when_resourceID,
  thenSymbol: study.then_symbol,
  thenResourceID: study.then_resourceID,
  focus: study.focus,
  minMove: study.min_move,
  andSymbol: study.and_symbol,
  andResourceID: study.and_resourceID,
  andCondition: study.and_condition,
  andWhen: study.and_when,
  andMinMove: study.and_min_move,
})

// The ready question as a full sentence: symbol and windows named on both sides.
export const starterQuestion = (starter, now, symbol, resourceID) =>
  studySentence(symbol, studyToQuery(starterStudy(starter, now, symbol, resourceID)))

const shiftWindow = (win, by) => {
  if (win?.mode === 'month') return monthWindow(((win.month - 1 + by + 12) % 12) + 1)
  if (win?.mode === 'quarter') return quarterWindow(((win.quarter - 1 + by + 4) % 4) + 1)
  return null
}

// Quick follow-ups: each changes one thing of the current study and keeps the
// rest. They run without the AI.
export const studyFollowUps = (study, query) => {
  if (!study || !query) return []
  const list = []
  if (query.twoConditions) {
    // Two conditions: offer each one alone; flips and shifts are typed questions.
    const only = Object.fromEntries(Object.entries(study).filter(([key]) => !key.startsWith('and_')))
    const thenWindow = study.then || autoThenWindow(study.and_when)
    list.push({ id: 'drop-and', text: `Only ${query.whenSubject} ${condWord(query)}`, study: { ...only, then: thenWindow } })
    list.push({
      id: 'drop-when',
      text: `Only ${query.andSubject} ${andWord(query)}`,
      study: {
        ...only, then: thenWindow, condition: study.and_condition, when: study.and_when, min_move: study.and_min_move ?? null,
        when_symbol: study.and_symbol, when_resourceID: study.and_resourceID, when_label: study.and_label || '', when_options: study.and_options || [],
      },
    })
  }
  const flip = study.condition === 'down' ? 'up' : 'down'
  if (!query.twoConditions) list.push({ id: 'flip', text: `What if ${query.whenSubject} was ${conditionText(flip, query.minMove)}?`, study: { ...study, condition: flip } })
  // A size limit can be dropped again: back to any loss or gain.
  if (query.minMove && !query.twoConditions) list.push({ id: 'size', text: `Any ${study.condition === 'down' ? 'loss' : 'gain'} at all`, study: { ...study, min_move: null } })
  const nextWhen = shiftWindow(study.when, 1)
  const nextThen = study.then ? shiftWindow(study.then, 1) : null
  if (!query.twoConditions && nextWhen && (!study.then || nextThen)) {
    const next = { ...study, when: nextWhen, then: nextThen }
    const nextQuery = studyToQuery(next)
    list.push({ id: 'later', text: `One ${study.when.mode} later: ${nextQuery.whenSubject}, then ${nextQuery.thenSubject}`, study: next })
  }
  // A cycle uses all the history there is; back to all years starts at 20.
  list.push(study.pe === 'cons'
    ? { id: 'pe', text: 'Election years only', study: { ...study, pe: 'pe0', years: '100' } }
    : { id: 'pe', text: 'All years again', study: { ...study, pe: 'cons', years: study.since ? '100' : '20' } })
  if (study.pe === 'cons') {
    const years = String(study.years) === '30' ? '20' : '30'
    list.push({ id: 'years', text: `Look back ${years} years`, study: { ...study, years, since: null } })
  } else {
    const word = cycleWord(study.pe)
    list.push(String(study.years) === '100' && !study.since
      ? { id: 'years', text: `Only the last 5 ${word} years`, study: { ...study, years: '5' } }
      : { id: 'years', text: `All ${word} years`, study: { ...study, years: '100', since: null } })
  }
  return list
}

export const studyYearsLabel = (response, query) => {
  if (!query) return ''
  const used = response?.pair_count
  if (!isNumber(used)) return STUDY_LOOKBACKS.find(option => option.value === String(query.years))?.label || `${query.years} years`
  // Say how many years were really used and from when: a cycle or a short
  // history gives fewer years than asked for.
  const word = cycleWord(query.pe)
  const first = response.first_year ? ` since ${response.first_year}` : ''
  const all = !query.since && used < query.years ? ' (all the history there is)' : ''
  return `${used} ${word ? `${word} ` : ''}${yearsWord(used)}${first}${all}`
}

// ---- This session: every answered study stays in a list, so the user can
// compare ideas without starting over. Kept for this browser tab only.
const SESSION_KEY = 'tw_study_session_v1'
const SESSION_MAX = 20

export const studySessionEntry = (study, query, response) => {
  const sentence = studySentence(query.whenSymbol, query)
  const yearsLabel = studyYearsLabel(response, query)
  return { id: [sentence, yearsLabel, query.whenResourceID, query.thenResourceID].join('|'), sentence, yearsLabel, study, query, response }
}

// The same study asked again moves to the end instead of being listed twice.
export const addToSession = (list, entry) => [...list.filter(item => item.id !== entry.id), entry].slice(-SESSION_MAX)

const loadSession = () => {
  try {
    const list = JSON.parse(window.sessionStorage.getItem(SESSION_KEY) || '[]')
    return Array.isArray(list) ? list.filter(item => item && item.id && item.response && item.query && item.study) : []
  } catch (_) { return [] }
}

// CSV: one row per year of every study. Server values only, never prices.
const CSV_HEADER = ['Question', 'Looking back', 'When symbol', 'When window', 'Then symbol', 'Then window',
  'Condition', 'Years', 'When year', 'Then year', 'When return %', 'Then return %', 'Matched',
  'Then best gain %', 'Then worst drop %', 'Size limit %']
// Added only when a listed study has a second condition, so other exports keep their shape.
const CSV_SECOND = ['Second symbol', 'Second window', 'Second condition', 'Second year', 'Second return %', 'Second size limit %']
// A text cell that starts like a formula is made plain text for spreadsheets.
export const csvCell = (value) => {
  if (value === null || value === undefined) return ''
  let text = String(value)
  if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text)) text = `'${text}`
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}
export const studyCsv = (entries) => {
  const second = entries.some(entry => entry.query?.twoConditions)
  const rows = [second ? [...CSV_HEADER, ...CSV_SECOND] : CSV_HEADER]
  entries.forEach(({ sentence, yearsLabel, query, response }) => {
    const cycle = STUDY_CYCLES.find(item => item.value === query.pe)?.label || 'All years'
    ;(response.pairs || []).forEach(pair => rows.push([
      sentence, yearsLabel, query.whenSymbol, query.whenName, query.thenSymbol, query.thenName,
      query.condition, cycle, pair.when_year, pair.then_year, pair.when_return, pair.then_return,
      pair.matched ? 'yes' : 'no', pair.then_mfe, pair.then_mae, query.minMove ?? '',
      ...(!second ? [] : query.twoConditions
        ? [query.andSymbol, query.andName, query.andCondition, pair.and_year, pair.and_return, query.andMinMove ?? '']
        : ['', '', '', '', '', '']),
    ]))
  })
  return rows.map(row => row.map(csvCell).join(',')).join('\r\n')
}
const downloadCsv = (entries) => {
  const blob = new Blob(['﻿', studyCsv(entries)], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `tradewave-study-${new Date().toISOString().slice(0, 10)}.csv`
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// The compare table: one row per study, the engine's own numbers.
const SessionTable = ({ entries, currentId, onShow, onRemove, busy }) => (
  <div className="tw-study-table-wrap">
    <table className="tw-study-table tw-study-session-table">
      <thead>
        <tr><th scope="col">Question</th><th scope="col">Matched</th><th scope="col">% Up when matched</th><th scope="col">% Up other years</th><th scope="col">Average when matched</th>{onRemove && <th scope="col"><span className="tw-study-sr">Remove</span></th>}</tr>
      </thead>
      <tbody>
        {entries.map(entry => {
          const matching = entry.response.summary?.matching
          const others = entry.response.summary?.others
          const current = entry.id === currentId
          return (
            <tr key={entry.id} className={current ? 'tw-study-session-current' : undefined}>
              <th scope="row">
                <button type="button" className="tw-study-session-pick" disabled={busy || current} aria-current={current ? 'true' : undefined} onClick={() => onShow(entry)}>
                  {entry.sentence}
                </button>
                <small>{current ? 'Showing now · ' : ''}{entry.yearsLabel}</small>
              </th>
              <td data-label="Matched">{entry.response.matched_count} of {entry.response.pair_count}</td>
              <td data-label="% Up when matched">{matching ? wholePercent(matching.pct_up) : '-'}</td>
              <td data-label="% Up other years">{others ? wholePercent(others.pct_up) : '-'}</td>
              <td data-label="Average when matched">{matching ? signedPercent(matching.average) : '-'}</td>
              {onRemove && (
                <td>
                  <button type="button" className="tw-study-session-remove" aria-label={`Remove: ${entry.sentence}`} title="Remove from this list" onClick={() => onRemove(entry)}>Remove</button>
                </td>
              )}
            </tr>
          )
        })}
      </tbody>
    </table>
  </div>
)

// Print view: every study of the session on plain paper. "Save as PDF" in the
// print window makes the PDF. Bars are drawn from the server's returns.
const PrintView = ({ entries }) => (
  <div className="tw-study-print">
    <h1>TradeWave Study</h1>
    <p className="tw-study-print-date">Printed {new Date().toLocaleDateString()}</p>
    {entries.length > 1 && <SessionTable entries={entries} currentId={null} onShow={() => {}} busy />}
    {entries.map((entry, number) => {
      const pairs = entry.response.pairs || []
      const scale = Math.max(1, ...pairs.map(pair => Math.abs(pair.then_return || 0)))
      const meaning = studyMeaning(entry.response, entry.query)
      return (
        <section key={entry.id} className="tw-study-print-study">
          <h2>{entries.length > 1 ? `${number + 1}. ` : ''}{entry.sentence}</h2>
          <p>Looking back {entry.yearsLabel}</p>
          {studyVerdict(entry.response, entry.query).map(line => <p key={line}><strong>{line}</strong></p>)}
          {meaning && <p>What this means: {meaning}</p>}
          <table className="tw-study-print-years">
            <thead>
              <tr><th>Year</th><th>{entry.query.whenSubject}</th><th>Matched</th><th>{entry.query.thenSubject}</th><th aria-hidden="true" /></tr>
            </thead>
            <tbody>
              {pairs.map(pair => (
                <tr key={`${pair.when_year}-${pair.then_year}`}>
                  <td>{pair.then_year}</td>
                  <td>{signedPercent(pair.when_return)}</td>
                  <td>{pair.matched ? 'yes' : ''}</td>
                  <td>{signedPercent(pair.then_return)}</td>
                  <td className="tw-study-print-bar-cell">
                    <span className={pair.then_return >= 0 ? 'tw-study-print-bar up' : 'tw-study-print-bar down'} style={{ width: `${(Math.abs(pair.then_return || 0) / scale) * 100}%` }} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )
    })}
    {entries[0]?.response.conventions && <p className="tw-study-print-note">{entries[0].response.conventions}</p>}
  </div>
)

// ---- Saved studies: the question and its settings, never numbers.
const SAVED_FIELDS = ['when_symbol', 'when_resourceID', 'when_label', 'then_symbol', 'then_resourceID', 'then_label',
  'condition', 'when', 'then', 'years', 'since', 'pe']
const AND_FIELDS = ['and_symbol', 'and_resourceID', 'and_label', 'and_condition', 'and_when']
const SAME_FIELDS = ['when_symbol', 'when_resourceID', 'then_symbol', 'then_resourceID', 'condition', 'when', 'then', 'years', 'since', 'pe', 'min_move',
  'and_symbol', 'and_resourceID', 'and_condition', 'and_when', 'and_min_move']
// A size limit or a second condition is kept only when set, so other studies keep their old shape.
export const savedStudyOf = study => ({
  ...Object.fromEntries(SAVED_FIELDS.map(key => [key, study[key] ?? null])),
  ...(cleanMinMove(study.min_move) ? { min_move: cleanMinMove(study.min_move) } : {}),
  ...(study.and_when && study.and_condition ? Object.fromEntries(AND_FIELDS.map(key => [key, study[key] ?? null])) : {}),
  ...(study.and_when && study.and_condition && cleanMinMove(study.and_min_move) ? { and_min_move: cleanMinMove(study.and_min_move) } : {}),
})
// The same question whatever the labels say ("since" missing = null; years as text).
export const studyKey = study => JSON.stringify(SAME_FIELDS.map((key) => {
  const value = study?.[key] ?? null
  return key === 'years' && value !== null ? String(value) : value
}))
// How many saved studies are run fresh when the first screen opens (rate limit care).
const SAVED_PREVIEW = 6

const studySides = (study) => {
  const sides = [{ side: 'when', symbol: study.when_symbol }]
  if (study.and_when && study.and_symbol && study.and_symbol !== study.when_symbol) sides.push({ side: 'and', symbol: study.and_symbol })
  if (study.then_symbol && !sides.some(item => item.symbol === study.then_symbol)) sides.push({ side: 'then', symbol: study.then_symbol })
  return sides
}

// Where a shared link can be posted. Each opens the site's own "new post" page with
// the question and the link filled in; the user still checks and posts it there.
export const shareTargets = (url, sentence) => {
  const text = `${sentence} Here is what history says:`
  const q = encodeURIComponent
  return [
    { id: 'x', label: 'X', href: `https://x.com/intent/post?text=${q(text)}&url=${q(url)}` },
    { id: 'stocktwits', label: 'StockTwits', href: `https://stocktwits.com/widgets/share?body=${q(`${text} ${url}`)}` },
    { id: 'reddit', label: 'Reddit', href: `https://www.reddit.com/submit?url=${q(url)}&title=${q(sentence)}` },
    { id: 'email', label: 'Email', href: `mailto:?subject=${q(sentence)}&body=${q(`${text}\n\n${url}`)}` },
  ]
}

const typeHint = symbol => `For example: if ${symbol || 'CL'} was weak in November, how did ${symbol || 'CL'} do in December?`

// With no chart loaded, a question that names its own symbols ("if CL was down in July,
// how did Exxon do in December?") must still work. AAPL (Dow 30, in every plan) only fills
// a side the user left out; the first named symbol then loads into the chart (owner 2026-12-04).
export const DEFAULT_STUDY_SYMBOL = 'AAPL'
export const DEFAULT_STUDY_RESOURCE = '0'

export const StudyDialog = ({ onClose, UITheme, resourceID: chartResourceID, symbol, marketLabel: chartMarketLabel, token, now, initialQuestion, onAskTara, onStudyAnswered }) => {
  // Latest callback without re-creating runStudy (its deps are [token]).
  const onStudyAnsweredRef = useRef(onStudyAnswered)
  onStudyAnsweredRef.current = onStudyAnswered
  const tc = useMemo(() => themeColors(UITheme), [UITheme])
  const chartSymbol = String(symbol || '').trim().toUpperCase()
  const cleanSymbol = chartSymbol || DEFAULT_STUDY_SYMBOL
  const resourceID = chartSymbol ? chartResourceID : DEFAULT_STUDY_RESOURCE
  const marketLabel = chartSymbol ? chartMarketLabel : 'Dow 30'
  const [text, setText] = useState('')
  const [study, setStudy] = useState(null)
  const [askedCount, setAskedCount] = useState(0)
  const [asking, setAsking] = useState(false)
  const [notice, setNotice] = useState(null) // { message, suggestion }
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [upgradeError, setUpgradeError] = useState('') // the free-checks-used-up message, which gets a plans link
  const [answer, setAnswer] = useState(null) // { response, query }
  const [selectedIndex, setSelectedIndex] = useState(null)
  const [session, setSession] = useState(loadSession)
  const [currentId, setCurrentId] = useState(null)
  const [printCount, setPrintCount] = useState(0)
  const [makingPdf, setMakingPdf] = useState(false)
  const [saved, setSaved] = useState([])
  const [savedResults, setSavedResults] = useState({}) // id -> fresh /Study response
  const [savedMessage, setSavedMessage] = useState('')
  const [saving, setSaving] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(null)
  const [share, setShare] = useState(null) // { key, id, url, image_url, sentence }
  const [shareOpen, setShareOpen] = useState(false)
  const [sharing, setSharing] = useState(false)
  const [shareMessage, setShareMessage] = useState('')
  const [confirmUnshare, setConfirmUnshare] = useState(false)
  const sharePanelRef = useRef(null)
  const abortRef = useRef(null)
  const dialogRef = useRef(null)
  const inputRef = useRef(null)
  const bodyRef = useRef(null)
  const previousFocus = useRef(document.activeElement)

  const ready = Boolean(cleanSymbol && token && resourceID !== undefined && resourceID !== null && Number(resourceID) >= 0)
  const busy = loading || asking

  const startRequest = () => {
    if (abortRef.current) abortRef.current.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setError('')
    setUpgradeError('')
    setNotice(null)
    return controller
  }
  const finishRequest = (controller) => {
    if (abortRef.current === controller) { abortRef.current = null; setLoading(false); setAsking(false) }
  }
  const showError = (controller, err) => {
    if (controller.signal.aborted || err?.name === 'AbortError') return
    setError(err?.message || 'The answer could not be loaded. Please try again.')
    setUpgradeError(err?.upgrade === true ? err.message : '')
  }

  const runStudy = useCallback((nextStudy) => {
    const controller = startRequest()
    const query = studyToQuery(nextStudy)
    setStudy(nextStudy)
    setLoading(true)
    setSelectedIndex(null)
    fetchStudy({ ...query, resourceID: query.whenResourceID, symbol: query.whenSymbol, token }, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return
        setAnswer({ response, query })
        if (typeof onStudyAnsweredRef.current === 'function') onStudyAnsweredRef.current(nextStudy)
        setAskedCount(count => count + 1)
        const entry = studySessionEntry(nextStudy, query, response)
        setSession(list => addToSession(list, entry))
        setCurrentId(entry.id)
      })
      .catch((err) => { if (!controller.signal.aborted) setAnswer(null); showError(controller, err) })
      .finally(() => finishRequest(controller))
  }, [token]) // eslint-disable-line react-hooks/exhaustive-deps

  const ask = (event) => {
    event.preventDefault()
    askText(text.trim())
  }
  const askText = (question) => {
    if (!question || !ready || busy) return
    const controller = startRequest()
    setAsking(true)
    askStudyQuestion({ text: question, symbol: cleanSymbol, resourceID, previous: study, token }, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return
        abortRef.current = null
        setAsking(false)
        if (result.ok) { setText(''); runStudy(result.study) } else setNotice({ message: result.message, suggestion: result.suggestion, choices: result.choices })
      })
      .catch((err) => { showError(controller, err); finishRequest(controller) })
  }

  // Start over: drop the answer and the follow-up chain, back to the first screen.
  const startOver = () => {
    if (abortRef.current) abortRef.current.abort()
    abortRef.current = null
    setLoading(false)
    setAsking(false)
    setAnswer(null)
    setStudy(null)
    setNotice(null)
    setError('')
    setText('')
    setSelectedIndex(null)
    setAskedCount(0)
    setCurrentId(null)
    window.setTimeout(() => inputRef.current?.focus(), 0)
  }

  // Show a study from this session again. Its answer is kept, so no new request.
  const showEntry = (entry) => {
    if (abortRef.current) abortRef.current.abort()
    abortRef.current = null
    setLoading(false)
    setAsking(false)
    setError('')
    setNotice(null)
    setStudy(entry.study)
    setAnswer({ response: entry.response, query: entry.query })
    setSelectedIndex(null)
    setCurrentId(entry.id)
    setAskedCount(count => count + 1)
  }
  const clearSession = () => setSession(list => list.filter(item => item.id === currentId))
  // Remove one study from the list (a mistake, or not wanted in the print or CSV).
  const removeEntry = entry => setSession(list => list.filter(item => item.id !== entry.id))
  // The list shows when it holds anything besides the answer on screen.
  const showList = session.length > 1 || (session.length === 1 && session[0].id !== currentId)
  const nothingToExport = session.length === 0
  // A real PDF file, for systems without "Save as PDF" in the print window.
  const savePdf = () => {
    if (makingPdf || !session.length) return
    setMakingPdf(true)
    setError('')
    downloadStudyPdf(session, entry => ({
      verdict: studyVerdict(entry.response, entry.query),
      meaning: studyMeaning(entry.response, entry.query),
    }))
      .catch(() => setError('The PDF could not be made. Please try Print instead.'))
      .finally(() => setMakingPdf(false))
  }

  useEffect(() => {
    try { window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(session)) } catch (_) { /* storage full or blocked: the list still works */ }
  }, [session])

  // Print: the print view is the only thing on the page while printing.
  useEffect(() => {
    if (!printCount) return undefined
    document.body.classList.add('tw-study-printing')
    const done = () => document.body.classList.remove('tw-study-printing')
    window.addEventListener('afterprint', done)
    const timer = window.setTimeout(() => { try { window.print() } catch (_) { done() } }, 50)
    return () => { window.clearTimeout(timer); window.removeEventListener('afterprint', done); done() }
  }, [printCount])

  const chooseStarter = (starter) => {
    if (ready) runStudy(starterStudy(starter, now, cleanSymbol, resourceID, marketLabel, study))
  }

  const changeMarket = (side, resourceIDValue) => {
    const option = (study[`${side}_options`] || []).find(item => String(item.resourceID) === resourceIDValue)
    if (!option) return
    const next = { ...study, [`${side}_resourceID`]: String(option.resourceID), [`${side}_label`]: option.name || study[`${side}_label`] }
    // One symbol on several sides moves together.
    ;['when', 'and', 'then'].filter(other => other !== side && study[`${other}_symbol`] === study[`${side}_symbol`]).forEach((other) => {
      next[`${other}_resourceID`] = next[`${side}_resourceID`]
      next[`${other}_label`] = next[`${side}_label`]
    })
    runStudy(next)
  }

  // Saved studies load when the dialog opens; the newest few run fresh so each
  // card shows this year's state and the engine's current numbers.
  useEffect(() => {
    if (!ready) return undefined
    const controller = new AbortController()
    listSavedStudies(token, controller.signal)
      .then(async ({ studies }) => {
        if (controller.signal.aborted) return
        setSaved(studies)
        for (const item of [...studies].reverse().slice(0, SAVED_PREVIEW)) {
          if (controller.signal.aborted) return
          try {
            const query = studyToQuery(item.study)
            const result = await fetchStudy({ ...query, resourceID: query.whenResourceID, symbol: query.whenSymbol, token, preview: true }, controller.signal)
            if (!controller.signal.aborted) setSavedResults(results => ({ ...results, [item.id]: result }))
          } catch (_) { /* the card still offers Run */ }
        }
      })
      .catch(() => { if (!controller.signal.aborted) setSavedMessage('Your saved studies could not be loaded.') })
    return () => controller.abort()
  }, [ready, token]) // eslint-disable-line react-hooks/exhaustive-deps

  const currentKey = study ? studyKey(study) : ''
  const savedCurrent = saved.find(item => studyKey(item.study) === currentKey)
  const saveCurrent = () => {
    if (!study || !answer || saving || savedCurrent) return
    setSaving(true)
    setSavedMessage('')
    saveStudy({ question: studySentence(cleanSymbol, answer.query), study: savedStudyOf(study), token })
      .then(({ studies, saved: record }) => {
        setSaved(studies)
        setSavedResults(results => ({ ...results, [record.id]: answer.response }))
      })
      .catch(err => setSavedMessage(err?.message || 'This study could not be saved.'))
      .finally(() => setSaving(false))
  }
  const sharedCurrent = share && share.key === currentKey ? share : null
  // The question header is sticky: bring the opened panel just below it, wherever the user had scrolled.
  useEffect(() => {
    const panel = sharePanelRef.current
    if (!panel || !shareOpen) return
    const header = panel.parentElement?.querySelector('.tw-study-question')
    const scroller = panel.closest('.tw-study-body')
    if (!header || !scroller) return
    const gap = panel.getBoundingClientRect().top - header.getBoundingClientRect().bottom - 8
    if (gap < 0) scroller.scrollTop += gap
  }, [shareOpen, sharedCurrent])
  const shareCurrent = () => {
    setShareMessage('')
    setConfirmUnshare(false)
    if (sharedCurrent) { setShareOpen(open => !open); return }
    if (!study || !answer || sharing) return
    setSharing(true)
    const key = currentKey
    shareStudy({ study: savedStudyOf(study), token })
      .then(({ share: made }) => { setShare({ ...made, key }); setShareOpen(true) })
      .catch(err => setShareMessage(err?.message || 'The share link could not be made.'))
      .finally(() => setSharing(false))
  }
  const copyShareLink = () => {
    if (!sharedCurrent) return
    const done = () => setShareMessage('Link copied.')
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(sharedCurrent.url).then(done, () => setShareMessage('Select the link and copy it.'))
    } else {
      setShareMessage('Select the link and copy it.')
    }
  }
  const nativeShare = () => {
    if (!sharedCurrent || !navigator.share) return
    navigator.share({ title: sharedCurrent.sentence, text: sharedCurrent.sentence, url: sharedCurrent.url }).catch(() => {})
  }
  const stopSharing = () => {
    if (!sharedCurrent) return
    if (!confirmUnshare) { setConfirmUnshare(true); return }
    deleteSharedStudy({ id: sharedCurrent.id, token })
      .then(() => { setShare(null); setShareOpen(false); setShareMessage('The shared page was deleted. The link no longer works.') })
      .catch(err => setShareMessage(err?.message || 'The shared page could not be deleted.'))
      .finally(() => setConfirmUnshare(false))
  }
  const runSaved = (item) => {
    const result = savedResults[item.id]
    if (!result) { runStudy(item.study); return }
    // Already run fresh when the dialog opened: show it without asking again.
    const query = studyToQuery(item.study)
    const entry = studySessionEntry(item.study, query, result)
    setSession(list => addToSession(list, entry))
    showEntry(entry)
  }
  const removeSaved = (item) => {
    if (confirmDelete !== item.id) { setConfirmDelete(item.id); return }
    setConfirmDelete(null)
    deleteSavedStudy({ id: item.id, token })
      .then(({ studies }) => setSaved(studies))
      .catch(err => setSavedMessage(err?.message || 'This study could not be deleted.'))
  }

  // A question Tara handed over is asked as soon as the dialog is ready.
  useEffect(() => {
    if (!initialQuestion?.text || !ready) return
    setText(initialQuestion.text)
    askText(initialQuestion.text.trim())
  }, [initialQuestion?.id, ready]) // eslint-disable-line react-hooks/exhaustive-deps

  // A new answer starts at the top, so "I checked" shows the new question.
  useEffect(() => { if (bodyRef.current) bodyRef.current.scrollTop = 0 }, [answer])

  // Abort on close/unmount.
  useEffect(() => () => { if (abortRef.current) abortRef.current.abort(); abortRef.current = null }, [])

  // The parent passes a fresh onClose each render; keep the mount-only effect below stable.
  const onCloseRef = useRef(onClose)
  useEffect(() => { onCloseRef.current = onClose }, [onClose])

  useEffect(() => {
    const oldOverflow = document.body.style.overflow
    const restoreFocus = previousFocus.current
    document.body.style.overflow = 'hidden'
    const focusable = () => [...(dialogRef.current?.querySelectorAll('button:not(:disabled),select:not(:disabled),input:not(:disabled),a[href]') || [])]
    ;(inputRef.current || focusable()[0])?.focus()
    const onKey = (event) => {
      if (event.key === 'Escape') { onCloseRef.current(); return }
      if (event.key !== 'Tab') return
      const nodes = focusable()
      if (!nodes.length) return
      if (event.shiftKey && document.activeElement === nodes[0]) { event.preventDefault(); nodes[nodes.length - 1].focus() }
      else if (!event.shiftKey && document.activeElement === nodes[nodes.length - 1]) { event.preventDefault(); nodes[0].focus() }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = oldOverflow
      window.removeEventListener('keydown', onKey)
      restoreFocus?.focus?.()
    }
  }, [])

  const response = answer?.response
  const ranQuery = answer?.query
  const pairs = useMemo(() => (Array.isArray(response?.pairs) ? response.pairs : []), [response])
  const chartGroups = useMemo(() => {
    if (!ranQuery) return []
    const range = studyChartRange(pairs)
    return studyChartGroups(pairs).map(group => ({
      ...group,
      title: group.key === 'matching'
        ? `${whenClause(ranQuery)} (${group.indexes.length} ${yearsWord(group.indexes.length)})`
        : `${notClause(ranQuery)} (${group.indexes.length} ${yearsWord(group.indexes.length)})`,
      data: studyChartData(pairs, tc, selectedIndex, group.indexes),
      options: chartOptions(pairs, ranQuery, tc, setSelectedIndex, group.indexes, range),
    }))
  }, [pairs, ranQuery, tc, selectedIndex])
  const selectedPair = selectedIndex !== null ? pairs[selectedIndex] : null
  const viewerLink = response ? studyViewerLink(resourceID, cleanSymbol, response.request) : ''
  const liveLine = response && ranQuery ? studyLiveLine(response.live, ranQuery) : ''
  const meaning = response && ranQuery ? studyMeaning(response, ranQuery) : ''
  // Say the years really used: a symbol with shorter history gives fewer years.
  const yearsLabel = studyYearsLabel(response, ranQuery)

  // After an answer the question box moves to a footer that always stays on
  // screen, with quick follow-ups. A follow-up only says what changes.
  const followUp = Boolean(cleanSymbol && token && response && ranQuery && study)
  const quickFollowUps = followUp ? studyFollowUps(study, ranQuery) : []
  const askForm = (
    <form className="tw-study-ask" onSubmit={ask}>
      <label className="tw-study-ask-label" htmlFor="tw-study-question">
        {followUp ? 'Ask a follow-up' : 'Type your question'}
      </label>
      <div className="tw-study-ask-row">
        <textarea
          id="tw-study-question"
          ref={inputRef}
          rows={2}
          maxLength={300}
          value={text}
          placeholder={followUp ? 'Say only what changes, for example: what about XOM? or and January?' : typeHint(cleanSymbol)}
          onChange={event => setText(event.target.value.replace(/\s*\n\s*/g, ' '))}
          onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) ask(event) }}
          autoComplete="off"
        />
        <button type="submit" className="tw-study-primary" disabled={busy || !ready || !text.trim()} aria-busy={asking}>
          {asking ? 'Reading...' : 'Ask'}
        </button>
      </div>
      {!followUp && <p className="tw-study-ask-help">You can name any symbol or company, for example: if crude was down in November, how did Exxon do in December?</p>}
    </form>
  )
  const alerts = (
    <div className="tw-study-alerts" aria-live="polite">
      {asking && <p role="status" className="tw-study-message">Reading your question...</p>}
      {loading && <p role="status" className="tw-study-message">Looking through the history...</p>}
      {error && (
        <p role="alert" className="tw-study-message tw-study-error">
          {error}
          {error === upgradeError && <> <a className="tw-study-upgrade-link" href="/pricing" target="_blank" rel="noopener noreferrer">See plans</a></>}
        </p>
      )}
      {notice && (
        <div className="tw-study-message tw-study-notice-box" role="status">
          <p>{notice.message}</p>
          {[...(notice.choices || []), ...(notice.suggestion ? [notice.suggestion] : [])].map(choice => (
            <button key={choice.text} type="button" className="tw-study-starter tw-study-suggestion" onClick={() => runStudy(choice.study)}>
              {choice.text}
            </button>
          ))}
        </div>
      )}
    </div>
  )

  return ReactDOM.createPortal(
    <div className="tw-study-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section
        ref={dialogRef}
        className="tw-study-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="Ask a Question"
        style={{
          '--study-bg': tc.panelBg,
          '--study-card': tc.statValueBg,
          '--study-text': tc.text,
          '--study-muted': tc.textSecondary,
          '--study-border': tc.border,
          '--study-control': tc.controlBar,
          '--study-positive': tc.barGreen,
          '--study-negative': tc.barRed,
        }}
      >
        <header className="tw-study-header">
          <h2>Ask a Question{onAskTara && <span className="tw-study-with-tara">with Tara</span>}</h2>
          <button type="button" className="tw-study-close" aria-label="Close Ask a Question" onClick={onClose}>×</button>
        </header>
        <div className="tw-study-body" ref={bodyRef}>
          {!cleanSymbol ? (
            <p role="status" className="tw-study-message">Load a symbol in the Wave Viewer first, then ask a question about it.</p>
          ) : !token ? (
            <p role="status" className="tw-study-message">Waiting for your session to load. Sign in to ask a question.</p>
          ) : (
            <>
              {!followUp && askForm}

              {!response && saved.length > 0 && (
                <div className="tw-study-session tw-study-saved" aria-label="Your saved studies" role="region">
                  <div className="tw-study-session-top"><h4>Your Saved Studies ({saved.length})</h4></div>
                  <ul className="tw-study-saved-list">
                    {[...saved].reverse().map((item) => {
                      const result = savedResults[item.id]
                      const query = studyToQuery(item.study)
                      const matching = result?.summary?.matching
                      const others = result?.summary?.others
                      const live = result ? studyLiveLine(result.live, query) : ''
                      const met = result?.live?.condition_met === true
                      return (
                        <li key={item.id} className={met ? 'tw-study-saved-met' : undefined}>
                          <p className="tw-study-saved-question">★ {item.question}</p>
                          {result && (
                            <p className="tw-study-saved-meta">
                              {whenClause(query)} in {result.matched_count} of {result.pair_count} years. {query.thenSubject} rose {wholePercent(matching?.pct_up)} of the time then, against {wholePercent(others?.pct_up)} in the other years.
                            </p>
                          )}
                          {live && <p className="tw-study-saved-live">{met ? 'Condition met this year. ' : ''}{live}</p>}
                          <div className="tw-study-saved-actions">
                            <button type="button" className="tw-study-primary" disabled={busy} onClick={() => runSaved(item)}>Run</button>
                            <button type="button" className="tw-study-session-remove" aria-label={confirmDelete === item.id ? `Yes, delete: ${item.question}` : `Delete: ${item.question}`} onClick={() => removeSaved(item)}>
                              {confirmDelete === item.id ? 'Yes, delete' : 'Delete'}
                            </button>
                          </div>
                        </li>
                      )
                    })}
                  </ul>
                </div>
              )}
              {savedMessage && <p role="status" className="tw-study-message tw-study-error">{savedMessage}</p>}

              {!response && session.length > 0 && (
                <div className="tw-study-session" aria-label="Your studies this session" role="region">
                  <div className="tw-study-session-top">
                    <h4>Your Studies This Session ({session.length})</h4>
                    <button type="button" className="tw-study-start-over" disabled={makingPdf} onClick={savePdf}>{makingPdf ? 'Making PDF...' : 'Download PDF'}</button>
                    <button type="button" className="tw-study-start-over" onClick={() => setPrintCount(count => count + 1)}>Print</button>
                    <button type="button" className="tw-study-start-over" onClick={() => downloadCsv(session)}>Download CSV</button>
                    <button type="button" className="tw-study-start-over" onClick={() => setSession([])}>Clear list</button>
                  </div>
                  <SessionTable entries={session} currentId={null} onShow={showEntry} onRemove={removeEntry} busy={busy} />
                </div>
              )}

              {!response && (
                <div className="tw-study-starters">
                  <p className="tw-study-lead">Or tap a ready question about {cleanSymbol}{marketLabel ? ` (${marketLabel})` : ''}:</p>
                  <ul>
                    {STUDY_STARTERS.map(starter => (
                      <li key={starter.id}><button type="button" className="tw-study-starter" disabled={busy} onClick={() => chooseStarter(starter)}>{starterQuestion(starter, now, cleanSymbol, resourceID)}</button></li>
                    ))}
                  </ul>
                  {onAskTara && (
                    <p className="tw-study-tara-hint">Not sure what to ask? <button type="button" className="tw-study-start-over" onClick={onAskTara}>Ask Tara</button></p>
                  )}
                </div>
              )}

              {!followUp && alerts}

              {response && ranQuery && study && (
                <div className="tw-study-answer">
                  <div className="tw-study-question" key={`${askedCount}-${studySentence(cleanSymbol, ranQuery)}`}>
                    <div className="tw-study-question-top">
                      <p className="tw-study-question-tag">{askedCount > 1 ? 'Your new question' : 'Your question'}</p>
                      <div className="tw-study-tools">
                        <button type="button" className={`tw-study-start-over${savedCurrent ? ' tw-study-saved-on' : ''}`} disabled={saving || Boolean(savedCurrent)} onClick={saveCurrent}>
                          {savedCurrent ? '★ Saved' : saving ? 'Saving...' : '☆ Save'}
                        </button>
                        <button type="button" className={`tw-study-start-over${sharedCurrent ? ' tw-study-saved-on' : ''}`} disabled={sharing} aria-expanded={Boolean(sharedCurrent && shareOpen)} onClick={shareCurrent}>
                          {sharing ? 'Making link...' : 'Share'}
                        </button>
                        <button type="button" className="tw-study-start-over tw-study-wide-only" disabled={nothingToExport || makingPdf} onClick={savePdf}>{makingPdf ? 'Making PDF...' : 'Download PDF'}</button>
                        <button type="button" className="tw-study-start-over tw-study-wide-only" disabled={nothingToExport} onClick={() => setPrintCount(count => count + 1)}>Print</button>
                        <button type="button" className="tw-study-start-over tw-study-wide-only" disabled={nothingToExport} onClick={() => downloadCsv(session)}>Download CSV</button>
                        <button type="button" className="tw-study-start-over" onClick={startOver}>Start over</button>
                      </div>
                    </div>
                    <p className="tw-study-question-text">{studySentence(cleanSymbol, ranQuery)}</p>
                    <p className="tw-study-question-meta">Looking back {yearsLabel}</p>
                  </div>
                    {shareMessage && <p role="status" className="tw-study-share-message">{shareMessage}</p>}
                    {sharedCurrent && shareOpen && (
                      <div className="tw-study-share" role="region" aria-label="Share this study" ref={sharePanelRef}>
                        <img src={sharedCurrent.image_url} alt="The picture people see with your link" />
                        <div className="tw-study-share-body">
                          <p>Anyone with this link can see this answer, without signing in. The numbers stay as they are today. Search engines do not list it.</p>
                          <div className="tw-study-share-link">
                            <input readOnly aria-label="Share link" value={sharedCurrent.url} onFocus={event => event.target.select()} />
                            <button type="button" className="tw-study-primary" onClick={copyShareLink}>Copy link</button>
                          </div>
                          <div className="tw-study-share-targets">
                            {typeof navigator !== 'undefined' && navigator.share && (
                              <button type="button" className="tw-study-start-over" onClick={nativeShare}>Share on this device</button>
                            )}
                            {shareTargets(sharedCurrent.url, sharedCurrent.sentence).map(target => (
                              <a key={target.id} className="tw-study-start-over" href={target.href} target="_blank" rel="noopener noreferrer">{target.label}</a>
                            ))}
                            <a className="tw-study-start-over" href={sharedCurrent.url} target="_blank" rel="noopener noreferrer">Open page</a>
                          </div>
                          <button type="button" className="tw-study-session-remove" onClick={stopSharing}>{confirmUnshare ? 'Yes, delete the shared page' : 'Stop sharing'}</button>
                        </div>
                      </div>
                    )}
                  <div className="tw-study-checked">
                    <div className="tw-study-markets">
                      {studySides(study).map(({ side, symbol: sideSymbol }) => {
                        const sideOptions = study[`${side}_options`] || []
                        const current = String(study[`${side}_resourceID`])
                        const label = study[`${side}_label`]
                        return (
                          <div className="tw-study-market" key={side}>
                            <span className="tw-study-market-symbol">{sideSymbol}{label && label !== sideSymbol ? <small>{label}</small> : null}</span>
                            {sideOptions.length > 1 ? (
                              <label className="tw-study-field" htmlFor={`tw-study-market-${side}`}>
                                <span>{sideSymbol} market</span>
                                <select id={`tw-study-market-${side}`} value={current} disabled={busy} onChange={event => changeMarket(side, event.target.value)}>
                                  {sideOptions.map(option => <option key={option.resourceID} value={String(option.resourceID)}>{option.label}{option.name ? ` (${option.name})` : ''}</option>)}
                                </select>
                              </label>
                            ) : sideOptions.length === 1 ? (
                              <span className="tw-study-market-label">{sideOptions[0].label}</span>
                            ) : null}
                          </div>
                        )
                      })}
                    </div>
                  </div>
                  <div className="tw-study-verdict">
                    {studyVerdict(response, ranQuery).map(line => <p key={line}>{line}</p>)}
                  </div>
                  {meaning && (
                    <p className="tw-study-meaning"><span className="tw-study-checked-tag">What this means:</span> {meaning}</p>
                  )}
                  {response.small_sample && (
                    <p className="tw-study-notice" role="note">
                      Only {response.matched_count} {yearsWord(response.matched_count)} matched{ranQuery.twoConditions ? ` (${whenClause(ranQuery)})` : ranQuery.minMove ? ` (${ranQuery.whenSubject} ${condWord(ranQuery)})` : ''}. Treat this with care.
                    </p>
                  )}
                  {liveLine && <p className="tw-study-live">{liveLine}</p>}
                  {response.access?.mode === 'free_check' && Number.isFinite(response.access.free_checks_left) && (
                    <p className="tw-study-free-checks">Free belief checks left this week: {response.access.free_checks_left} of {response.access.free_checks_per_week}.</p>
                  )}
                  {showList && (
                    <div className="tw-study-session" aria-label="Your studies this session" role="region">
                      <div className="tw-study-session-top">
                        <h4>Your Studies This Session ({session.length})</h4>
                        <button type="button" className="tw-study-start-over" onClick={clearSession}>Clear list</button>
                      </div>
                      <SessionTable entries={session} currentId={currentId} onShow={showEntry} onRemove={removeEntry} busy={busy} />
                    </div>
                  )}

                  <div className="tw-study-table-wrap">
                    <table className="tw-study-table">
                      <thead>
                        <tr><th scope="col"><span className="tw-study-sr">Group</span></th><th scope="col">Years</th><th scope="col">Rose</th><th scope="col">% Up</th><th scope="col">Average</th><th scope="col">Median</th></tr>
                      </thead>
                      <tbody>
                        {SUMMARY_ROWS.map(({ key, label }) => {
                          const stats = response.summary?.[key]
                          return (
                            <tr key={key}>
                              <th scope="row">{label}</th>
                              <td>{stats ? stats.count : '-'}</td>
                              <td>{stats ? stats.up : '-'}</td>
                              <td>{stats ? plainPercent(stats.pct_up) : '-'}</td>
                              <td>{stats ? signedPercent(stats.average) : '-'}</td>
                              <td>{stats ? signedPercent(stats.median) : '-'}</td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>

                  {pairs.length > 0 && (
                    <>
                      <h4>{ranQuery.whenSubject}{ranQuery.twoConditions ? `, ${ranQuery.andSubject}` : ''} and {ranQuery.thenSubject}, Year by Year</h4>
                      <div className="tw-study-legend" aria-hidden="true">
                        <span><i style={{ background: WHEN_MATCH_COLOR }} />{whenClause(ranQuery)}</span>
                        <span><i style={{ background: WHEN_OTHER_COLOR }} />{notClause(ranQuery)}</span>
                        <span><i style={{ background: tc.barGreen }} />{ranQuery.thenSubject} rose</span>
                        <span><i style={{ background: tc.barRed }} />{ranQuery.thenSubject} fell</span>
                      </div>
                      <div className="tw-study-groups">
                        {chartGroups.map(group => (
                          <div className="tw-study-group" key={group.key} style={{ flexGrow: group.indexes.length }}>
                            <p className="tw-study-group-title">{group.title}</p>
                            <div className="tw-study-chart" role="img" aria-label={`${group.title}. For each year, the left bar is ${ranQuery.whenSubject}${ranQuery.twoConditions ? `, the middle bar is ${ranQuery.andSubject}` : ''} and the right bar is ${ranQuery.thenSubject}.`}>
                              <Bar data={group.data} options={group.options} />
                            </div>
                          </div>
                        ))}
                      </div>
                      <label className="tw-study-field tw-study-year-pick" htmlFor="tw-study-year">
                        <span>Year detail</span>
                        <select id="tw-study-year" value={selectedIndex === null ? '' : String(selectedIndex)} onChange={event => setSelectedIndex(event.target.value === '' ? null : Number(event.target.value))}>
                          <option value="">Tap a bar or pick a year</option>
                          {pairs.map((pair, index) => <option key={`${pair.when_year}-${pair.then_year}`} value={index}>{pair.then_year}{pair.matched ? ' (matched)' : ''}</option>)}
                        </select>
                      </label>
                      <p className="tw-study-detail" aria-live="polite">{selectedPair ? pairDetailLine(selectedPair, ranQuery) : ''}</p>
                    </>
                  )}

                  <div className="tw-study-actions">
                    {viewerLink && ranQuery && <a className="tw-study-primary" href={viewerLink}>Open {ranQuery.thenSubject} in Wave Viewer</a>}
                  </div>
                  {response.conventions && <p className="tw-study-footnote">{response.conventions}</p>}
                </div>
              )}
            </>
          )}
        </div>
        {followUp && (
          <footer className="tw-study-footer">
            {alerts}
            <div className="tw-study-chips" role="group" aria-label="Quick follow-ups">
              {quickFollowUps.map(item => (
                <button key={item.id} type="button" className="tw-study-chip" disabled={busy} onClick={() => runStudy(item.study)}>{item.text}</button>
              ))}
            </div>
            {askForm}
          </footer>
        )}
      </section>
      {printCount > 0 && session.length > 0 && ReactDOM.createPortal(<PrintView entries={session} />, document.body)}
    </div>,
    document.body,
  )
}

export default StudyDialog
