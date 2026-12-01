import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import ReactDOM from 'react-dom'
import { Bar } from 'react-chartjs-2'
import { themeColors } from './Common'
import { fetchStudy } from './studyService'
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
const WINDOW_MODES = [
  { value: 'month', label: 'Month' },
  { value: 'quarter', label: 'Quarter' },
  { value: 'custom', label: 'Custom dates' },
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
  { value: 'cons', label: 'All years', note: '' },
  { value: 'pe0', label: 'Election years (PE)', note: 'election years only' },
  { value: 'pe1', label: 'Post-election years (PE+1)', note: 'post-election years only' },
  { value: 'pe2', label: 'Midterm years (PE+2)', note: 'midterm years only' },
  { value: 'pe3', label: 'Pre-election years (PE+3)', note: 'pre-election years only' },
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
const clampDay = (month, day) => Math.min(Math.max(1, Number(day) || 1), MONTH_DAYS[month - 1])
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

export const buildStudyQuery = ({ condition, when, then, years, pe }) => {
  const whenResolved = resolveWindow(when)
  const thenResolved = resolveWindow(then || autoThenWindow(when))
  return {
    condition,
    whenStart: whenResolved.start,
    whenDays: whenResolved.days,
    thenStart: thenResolved.start,
    thenDays: thenResolved.days,
    years: Number(years),
    pe,
    whenName: whenResolved.name,
    whenPhrase: whenResolved.phrase,
    thenName: thenResolved.name,
    thenPhrase: thenResolved.phrase,
  }
}

const cycleNote = pe => STUDY_CYCLES.find(cycle => cycle.value === pe)?.note || ''
export const studySentence = (symbol, query) => {
  const note = cycleNote(query.pe)
  return `When ${symbol} was ${query.condition} ${query.whenPhrase}, what did it do ${query.thenPhrase}?${note ? ` (${note})` : ''}`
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
  if (!matching || !matching.count) return [`${query.whenName} was never ${query.condition} in these years.`]
  const lines = [
    `${query.whenName} was ${query.condition} in ${response.matched_count} of ${response.pair_count} years. `
    + `In ${matching.count === 1 ? 'that 1 year' : `those ${matching.count} years`}, ${query.thenName} rose ${matching.up} ${timesWord(matching.up)} `
    + `(${wholePercent(matching.pct_up)}), average ${signedPercent(matching.average)}.`,
  ]
  if (others && others.count) {
    lines.push(`In the other ${others.count} ${yearsWord(others.count)}, ${query.thenName} rose ${others.up} ${timesWord(others.up)} (${wholePercent(others.pct_up)}).`)
  }
  return lines
}

export const studyLiveLine = (live, query) => {
  if (!live) return ''
  const prefix = `${live.when_year}: `
  if (live.when_state === 'waiting') return `${prefix}${query.whenName} has not started yet.`
  if (live.when_state === 'running') return `${prefix}${query.whenName} is still under way.`
  const whenReturn = isNumber(live.when_return) ? ` (${signedPercent(live.when_return)})` : ''
  const met = live.condition_met === false ? `was not ${query.condition}` : `was ${query.condition}`
  let thenText = `${query.thenName} has not started yet.`
  if (live.then_state === 'running') {
    thenText = `${query.thenName} is under way${isNumber(live.then_return) ? ` (${signedPercent(live.then_return)} so far)` : ''}.`
  } else if (live.then_state === 'done') {
    thenText = isNumber(live.then_return) ? `${query.thenName} finished at ${signedPercent(live.then_return)}.` : `${query.thenName} has finished.`
  }
  return `${prefix}${query.whenName} ${met}${whenReturn}. ${thenText}`
}

export const pairDetailLine = (pair, query) => (
  `${pair.then_year}: ${query.whenName} ${signedPercent(pair.when_return)}. ${query.thenName} ${signedPercent(pair.then_return)}, `
  + `best point ${signedPercent(pair.then_mfe)}, worst point ${signedPercent(pair.then_mae)}.`
)
export const pairTooltipLine = (pair, query) => (
  `${pair.then_year} - ${query.whenName} ${signedPercent(pair.when_return)}, ${query.thenName} ${signedPercent(pair.then_return)}`
)

// Theme bar colors are either `rgb(r, g, b)` (dark) or CSS names (light).
const NAMED_RGB = { green: '0, 128, 0', red: '255, 0, 0' }
export const dimColor = (color, alpha = 0.28) => {
  const text = String(color || '').trim()
  const rgb = text.match(/^rgb\(([^)]+)\)$/i)
  if (rgb) return `rgba(${rgb[1]}, ${alpha})`
  if (NAMED_RGB[text.toLowerCase()]) return `rgba(${NAMED_RGB[text.toLowerCase()]}, ${alpha})`
  return text
}

export const studyChartData = (pairs, tc, selectedIndex) => {
  const tone = pair => (pair.then_return >= 0 ? tc.barGreen : tc.barRed)
  return {
    labels: pairs.map(pair => String(pair.then_year)),
    datasets: [{
      label: 'Return',
      data: pairs.map(pair => pair.then_return),
      backgroundColor: pairs.map(pair => (pair.matched ? tone(pair) : dimColor(tone(pair)))),
      borderColor: pairs.map(() => tc.text),
      borderWidth: pairs.map((_, index) => (index === selectedIndex ? 2 : 0)),
    }],
  }
}

// The THEN window as an ordinary Wave Viewer pattern for this symbol.
export const studyViewerLink = (marketId, symbol, request) => {
  if (!request?.then_start || !request?.then_days) return ''
  const years = request.pe && request.pe !== 'cons' ? `${request.pe}-${request.years}` : String(request.years)
  const fields = [marketId, String(symbol || '').toUpperCase(), request.then_start, request.then_days, years].join('|')
  return `/app/?o=${window.btoa(fields)}`
}

const WindowPicker = ({ idPrefix, legend, value, onChange }) => {
  const setMode = (mode) => {
    if (mode === value.mode) return
    if (mode === 'month') onChange(monthWindow(value.mode === 'custom' ? value.fromMonth : QUARTERS[(value.quarter || 1) - 1].startMonth))
    else if (mode === 'quarter') onChange(quarterWindow(Math.ceil((value.mode === 'custom' ? value.fromMonth : value.month) / 3)))
    else {
      const resolved = resolveWindow(value)
      const [month, day] = resolved.start.split('-').map(Number)
      const end = fromDayOfYear(dayOfYear(month, day) + resolved.days - 1)
      onChange(customWindow(month, day, end.month, end.day))
    }
  }
  const setCustom = (patch) => {
    const next = { ...value, ...patch }
    onChange(customWindow(next.fromMonth, clampDay(next.fromMonth, next.fromDay), next.toMonth, clampDay(next.toMonth, next.toDay)))
  }
  const monthOptions = MONTH_NAMES.map((name, index) => <option key={name} value={index + 1}>{name}</option>)
  const dayOptions = month => Array.from({ length: MONTH_DAYS[month - 1] }, (_, index) => <option key={index + 1} value={index + 1}>{index + 1}</option>)
  return (
    <div className="tw-study-picker">
      <div className="tw-study-tabs" role="group" aria-label={`${legend} window type`}>
        {WINDOW_MODES.map(mode => (
          <button key={mode.value} type="button" aria-pressed={value.mode === mode.value} onClick={() => setMode(mode.value)}>{mode.label}</button>
        ))}
      </div>
      {value.mode === 'month' && (
        <label className="tw-study-field" htmlFor={`${idPrefix}-month`}>
          <span>{legend} month</span>
          <select id={`${idPrefix}-month`} value={value.month} onChange={event => onChange(monthWindow(Number(event.target.value)))}>{monthOptions}</select>
        </label>
      )}
      {value.mode === 'quarter' && (
        <label className="tw-study-field" htmlFor={`${idPrefix}-quarter`}>
          <span>{legend} quarter</span>
          <select id={`${idPrefix}-quarter`} value={value.quarter} onChange={event => onChange(quarterWindow(Number(event.target.value)))}>
            {QUARTERS.map(spec => <option key={spec.quarter} value={spec.quarter}>{`Q${spec.quarter} (${MONTH_SHORT[spec.startMonth - 1]} - ${MONTH_SHORT[spec.startMonth + 1]})`}</option>)}
          </select>
        </label>
      )}
      {value.mode === 'custom' && (
        <div className="tw-study-custom">
          <label className="tw-study-field" htmlFor={`${idPrefix}-from-month`}>
            <span>{legend} from month</span>
            <select id={`${idPrefix}-from-month`} value={value.fromMonth} onChange={event => setCustom({ fromMonth: Number(event.target.value) })}>{monthOptions}</select>
          </label>
          <label className="tw-study-field is-day" htmlFor={`${idPrefix}-from-day`}>
            <span>{legend} from day</span>
            <select id={`${idPrefix}-from-day`} value={value.fromDay} onChange={event => setCustom({ fromDay: Number(event.target.value) })}>{dayOptions(value.fromMonth)}</select>
          </label>
          <label className="tw-study-field" htmlFor={`${idPrefix}-to-month`}>
            <span>{legend} to month</span>
            <select id={`${idPrefix}-to-month`} value={value.toMonth} onChange={event => setCustom({ toMonth: Number(event.target.value) })}>{monthOptions}</select>
          </label>
          <label className="tw-study-field is-day" htmlFor={`${idPrefix}-to-day`}>
            <span>{legend} to day</span>
            <select id={`${idPrefix}-to-day`} value={value.toDay} onChange={event => setCustom({ toDay: Number(event.target.value) })}>{dayOptions(value.toMonth)}</select>
          </label>
        </div>
      )}
    </div>
  )
}

const SUMMARY_ROWS = [
  { key: 'matching', label: 'Matching years' },
  { key: 'others', label: 'Other years' },
  { key: 'all', label: 'All years' },
]

const chartOptions = (pairs, query, tc, onSelect) => ({
  responsive: true,
  maintainAspectRatio: false,
  animation: false,
  onClick: (_event, elements) => { if (elements?.length) onSelect(elements[0].index) },
  plugins: {
    legend: { display: false },
    tooltip: {
      displayColors: false,
      callbacks: {
        title: () => '',
        label: context => (pairs[context.dataIndex] ? pairTooltipLine(pairs[context.dataIndex], query) : ''),
      },
    },
  },
  scales: {
    x: { grid: { display: false }, ticks: { color: tc.tickColor, maxRotation: 90, autoSkip: true } },
    y: { grid: { color: tc.gridColor }, ticks: { color: tc.tickColor, callback: value => `${value}%` } },
  },
})

export const StudyDialog = ({ onClose, UITheme, resourceID, symbol, marketLabel, token, now }) => {
  const tc = useMemo(() => themeColors(UITheme), [UITheme])
  const cleanSymbol = String(symbol || '').trim().toUpperCase()
  const [showStarters, setShowStarters] = useState(true)
  const [showEditor, setShowEditor] = useState(false)
  const [condition, setCondition] = useState('down')
  const [when, setWhen] = useState(() => monthWindow(lastCompletedMonth(now)))
  const [then, setThen] = useState(null) // null = Auto
  const [years, setYears] = useState('20')
  const [pe, setPe] = useState('cons')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [answer, setAnswer] = useState(null) // { response, query }
  const [selectedIndex, setSelectedIndex] = useState(null)
  const abortRef = useRef(null)
  const dialogRef = useRef(null)
  const editorRef = useRef(null)
  const previousFocus = useRef(document.activeElement)

  const query = useMemo(() => buildStudyQuery({ condition, when, then, years, pe }), [condition, when, then, years, pe])
  const ready = Boolean(cleanSymbol && token && resourceID !== undefined && resourceID !== null && Number(resourceID) >= 0)

  const cancelRequest = useCallback(() => {
    if (abortRef.current) abortRef.current.abort()
    abortRef.current = null
    setLoading(false)
  }, [])

  const runStudy = useCallback((nextQuery) => {
    if (abortRef.current) abortRef.current.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setLoading(true)
    setError('')
    setSelectedIndex(null)
    fetchStudy({ ...nextQuery, resourceID, symbol: cleanSymbol, token }, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return
        setAnswer({ response, query: nextQuery })
      })
      .catch((err) => {
        if (controller.signal.aborted || err?.name === 'AbortError') return
        setAnswer(null)
        setError(err?.message || 'The answer could not be loaded. Please try again.')
      })
      .finally(() => {
        if (abortRef.current === controller) { abortRef.current = null; setLoading(false) }
      })
  }, [resourceID, cleanSymbol, token])

  // Abort on close/unmount.
  useEffect(() => () => { if (abortRef.current) abortRef.current.abort(); abortRef.current = null }, [])

  // The parent passes a fresh onClose each render; keep the mount-only effect below stable.
  const onCloseRef = useRef(onClose)
  useEffect(() => { onCloseRef.current = onClose }, [onClose])

  useEffect(() => {
    const oldOverflow = document.body.style.overflow
    const restoreFocus = previousFocus.current
    document.body.style.overflow = 'hidden'
    const focusable = () => [...(dialogRef.current?.querySelectorAll('button:not(:disabled),select:not(:disabled),a[href]') || [])]
    // First control = the first starter; the close button is the fallback.
    const first = dialogRef.current?.querySelector('.tw-study-body button:not(:disabled), .tw-study-body select')
    ;(first || focusable()[0])?.focus()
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

  // Any edit cancels the request in flight; the shown answer keeps its own question heading.
  const edit = setter => (value) => { cancelRequest(); setter(value) }
  const changeWhen = edit(setWhen)
  const changeThen = edit(setThen)

  const chooseStarter = (starter) => {
    const nextWhen = starter.mode === 'quarter' ? quarterWindow(lastCompletedQuarter(now)) : monthWindow(lastCompletedMonth(now))
    cancelRequest()
    setCondition(starter.condition)
    setWhen(nextWhen)
    setThen(null)
    setShowStarters(false)
    setShowEditor(true)
    if (ready) runStudy(buildStudyQuery({ condition: starter.condition, when: nextWhen, then: null, years, pe }))
  }
  const writeOwn = () => { setShowStarters(false); setShowEditor(true) }
  const focusEditor = () => {
    setShowEditor(true)
    setShowStarters(false)
    window.setTimeout(() => {
      editorRef.current?.scrollIntoView?.({ block: 'start', behavior: 'smooth' })
      editorRef.current?.querySelector('button, select')?.focus()
    }, 0)
  }
  const submit = (event) => { event.preventDefault(); if (ready && !loading) runStudy(query) }

  const response = answer?.response
  const ranQuery = answer?.query
  const pairs = useMemo(() => (Array.isArray(response?.pairs) ? response.pairs : []), [response])
  const chartData = useMemo(() => studyChartData(pairs, tc, selectedIndex), [pairs, tc, selectedIndex])
  const options = useMemo(() => (ranQuery ? chartOptions(pairs, ranQuery, tc, setSelectedIndex) : null), [pairs, ranQuery, tc])
  const selectedPair = selectedIndex !== null ? pairs[selectedIndex] : null
  const viewerLink = response ? studyViewerLink(resourceID, cleanSymbol, response.request) : ''
  const liveLine = response && ranQuery ? studyLiveLine(response.live, ranQuery) : ''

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
          <h2>Ask a Question</h2>
          <button type="button" className="tw-study-close" aria-label="Close Ask a Question" onClick={onClose}>×</button>
        </header>
        <div className="tw-study-body">
          {!cleanSymbol ? (
            <p role="status" className="tw-study-message">Load a symbol in the Wave Viewer first, then ask a question about it.</p>
          ) : !token ? (
            <p role="status" className="tw-study-message">Waiting for your session to load. Sign in to ask a question.</p>
          ) : (
            <>
              {showStarters && (
                <div className="tw-study-starters">
                  <p className="tw-study-lead">Pick a question about {cleanSymbol}, or write your own.</p>
                  <ul>
                    {STUDY_STARTERS.map(starter => (
                      <li key={starter.id}><button type="button" className="tw-study-starter" onClick={() => chooseStarter(starter)}>{starter.label}</button></li>
                    ))}
                    <li><button type="button" className="tw-study-starter is-own" onClick={writeOwn}>Write my own question</button></li>
                  </ul>
                </div>
              )}

              {showEditor && (
                <>
                  <div className="tw-study-sentence-row">
                    <p className="tw-study-sentence" aria-live="polite">{studySentence(cleanSymbol, query)}</p>
                    {!showStarters && <button type="button" className="tw-study-link" onClick={() => setShowStarters(true)}>Starters</button>}
                  </div>

                  <form className="tw-study-editor" ref={editorRef} onSubmit={submit}>
                    <div className="tw-study-row">
                      <div className="tw-study-row-label">When</div>
                      <div className="tw-study-row-body">
                        <div className="tw-study-inline">
                          <span className="tw-study-symbol">{cleanSymbol}{marketLabel ? <small>{marketLabel}</small> : null}</span>
                          <span className="tw-study-word">was</span>
                          <div className="tw-study-toggle" role="group" aria-label="Condition">
                            <button type="button" aria-pressed={condition === 'down'} onClick={() => edit(setCondition)('down')}>Down</button>
                            <button type="button" aria-pressed={condition === 'up'} onClick={() => edit(setCondition)('up')}>Up</button>
                          </div>
                        </div>
                        <WindowPicker idPrefix="tw-study-when" legend="When" value={when} onChange={changeWhen} />
                      </div>
                    </div>

                    <div className="tw-study-row">
                      <div className="tw-study-row-label">Then</div>
                      <div className="tw-study-row-body">
                        {then === null ? (
                          <div className="tw-study-inline">
                            <span className="tw-study-auto-value">{query.thenName}</span>
                            <span className="tw-study-tag">Auto</span>
                            <button type="button" className="tw-study-link" onClick={() => changeThen(autoThenWindow(when))}>Change</button>
                          </div>
                        ) : (
                          <>
                            <WindowPicker idPrefix="tw-study-then" legend="Then" value={then} onChange={changeThen} />
                            <button type="button" className="tw-study-link" onClick={() => changeThen(null)}>Back to Auto</button>
                          </>
                        )}
                      </div>
                    </div>

                    <div className="tw-study-row">
                      <div className="tw-study-row-label">Years</div>
                      <div className="tw-study-row-body tw-study-years">
                        <label className="tw-study-field" htmlFor="tw-study-lookback">
                          <span>Lookback</span>
                          <select id="tw-study-lookback" value={years} onChange={event => edit(setYears)(event.target.value)}>
                            {STUDY_LOOKBACKS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                          </select>
                        </label>
                        <label className="tw-study-field" htmlFor="tw-study-cycle">
                          <span>Election cycle</span>
                          <select id="tw-study-cycle" value={pe} onChange={event => edit(setPe)(event.target.value)}>
                            {STUDY_CYCLES.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                          </select>
                        </label>
                      </div>
                    </div>

                    <div className="tw-study-actions">
                      <button type="submit" className="tw-study-primary" disabled={loading || !ready} aria-busy={loading}>
                        {loading ? 'Loading...' : 'Show Answer'}
                      </button>
                    </div>
                  </form>
                </>
              )}

              <div className="tw-study-alerts" aria-live="polite">
                {loading && <p role="status" className="tw-study-message">Looking through the history...</p>}
                {error && <p role="alert" className="tw-study-message tw-study-error">{error}</p>}
              </div>

              {response && ranQuery && (
                <div className="tw-study-answer">
                  <h3>{studySentence(cleanSymbol, ranQuery)}</h3>
                  <div className="tw-study-verdict">
                    {studyVerdict(response, ranQuery).map(line => <p key={line}>{line}</p>)}
                  </div>
                  {response.small_sample && (
                    <p className="tw-study-notice" role="note">
                      Only {response.matched_count} {yearsWord(response.matched_count)} matched. Treat this with care.
                    </p>
                  )}
                  {liveLine && <p className="tw-study-live">{liveLine}</p>}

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
                      <h4>{ranQuery.thenName} Return, Year by Year</h4>
                      <div className="tw-study-chart" role="img" aria-label={`${ranQuery.thenName} return for each year. Bright bars are years that matched.`}>
                        <Bar data={chartData} options={options} />
                      </div>
                      <p className="tw-study-legend">Bright bars: years that matched. Dimmed bars: other years.</p>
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
                    {viewerLink && <a className="tw-study-primary" href={viewerLink}>Open in Wave Viewer</a>}
                    <button type="button" className="tw-study-secondary" onClick={focusEditor}>Edit Question</button>
                  </div>
                  {response.conventions && <p className="tw-study-footnote">{response.conventions}</p>}
                </div>
              )}
            </>
          )}
        </div>
      </section>
    </div>,
    document.body,
  )
}

export default StudyDialog
