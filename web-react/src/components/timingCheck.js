import { appserverURL } from './Common'
import { twFetch } from './twFetch'

// Timing Check (owner 2026-12-08): "I plan to buy or sell anyway - in past years, did
// waiting a few weeks help?" The appserver /TimingCheck endpoint owns every return,
// median and count (ChartData4 engine). This module builds the request and the words.
// "effect" values are already from the user's side: plus = waiting helped
// (a higher sale price, or a lower purchase price).

export const TIMING_HORIZONS = [4, 8, 13, 26]
// 'all' = every year TradeWave has for the symbol (plan caps still apply on the server).
// Quick choices; "Other" takes any whole number from 8 to 100 (the engine takes any count).
export const TIMING_YEARS = [10, 15, 20, 25, 30, 40, 50, 'all']
export const TIMING_MIN_YEARS = 8
export const TIMING_MAX_YEARS = 100
export const yearsLabel = y => (y === 'all' ? 'All years' : `${y} years`)
export const parseYears = v => (v === 'all' ? 'all' : Number(v))
// Typed years: a whole number from 8 to 100, else null.
export const typedYears = text => {
  const n = Number(String(text ?? '').trim())
  return Number.isInteger(n) && n >= TIMING_MIN_YEARS && n <= TIMING_MAX_YEARS ? n : null
}

// US presidential cycle year (PE+0 = election year). A PE year keeps 1 year in 4.
export const TIMING_CYCLES = [
  { value: 'all', label: 'All years' },
  { value: 'pe0', label: 'PE+0 (election)' },
  { value: 'pe1', label: 'PE+1 (post-election)' },
  { value: 'pe2', label: 'PE+2 (midterm)' },
  { value: 'pe3', label: 'PE+3 (pre-election)' },
]
export const currentCycle = (date = new Date()) => `pe${date.getFullYear() % 4}`
export const cycleLabel = cycle => (/^pe[0-3]$/.test(cycle || '') ? `PE+${cycle[2]}` : '')

export class TimingCheckError extends Error {
  constructor(message, status = 0, upgrade = false) {
    super(message)
    this.name = 'TimingCheckError'
    this.status = status
    this.upgrade = upgrade
  }
}

const FALLBACK = {
  401: 'Sign in to run a Timing Check.',
  403: 'Timing Check is not available for this market on your plan.',
  422: 'There is not enough history for this symbol.',
  429: 'Too many requests. Wait a moment and try again.',
}

export const fetchTimingCheck = async ({ resourceID, symbol, action, weeks, years, cycle = 'all', token }, signal) => {
  const query = new URLSearchParams({
    resourceID: String(resourceID), symbol: String(symbol || '').trim().toUpperCase(),
    action, weeks: String(weeks), years: String(years), cycle: String(cycle || 'all'), token: token || '',
  })
  const response = await twFetch(`${appserverURL()}/TimingCheck?${query}`, { signal })
  let body = null
  try { body = await response.json() } catch (_) { body = null }
  if (!response.ok) {
    const message = typeof body?.error === 'string' && body.error.trim() ? body.error.trim() : ''
    throw new TimingCheckError(message || FALLBACK[response.status] || 'The Timing Check could not be loaded. Please try again.',
      response.status, body?.upgrade === true)
  }
  if (!body || !Array.isArray(body.weeks) || !body.verdict) {
    throw new TimingCheckError('The Timing Check service returned an invalid response.', response.status)
  }
  return body
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
export const shortDate = (iso) => {
  const [, m, d] = String(iso || '').split('-').map(Number)
  return m >= 1 && m <= 12 && d ? `${MONTHS[m - 1]} ${d}` : ''
}

export const signedPct = value => (typeof value === 'number' && Number.isFinite(value)
  ? `${value > 0 ? '+' : ''}${value.toFixed(2)}%` : 'n/a')

// Dollar effect of an engine percent on the amount the user typed (whole dollars).
export const effectMoney = (amount, effect) => {
  const base = Number(amount)
  if (!Number.isFinite(base) || base <= 0 || typeof effect !== 'number' || !Number.isFinite(effect)) return ''
  const dollars = Math.round(base * effect / 100)
  const text = `$${Math.abs(dollars).toLocaleString('en-US')}`
  return dollars > 0 ? `+${text}` : dollars < 0 ? `-${text}` : text
}

export const parseAmount = text => {
  const n = Number(String(text || '').replace(/[$,\s]/g, ''))
  return Number.isFinite(n) && n > 0 ? n : null
}

const listWords = items => (items.length <= 1 ? items.join('')
  : `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`)

// Headline + plain-English lines. Never names one "best" week.
export const timingSummary = (body) => {
  const symbol = String(body.symbol || '').toUpperCase()
  const doing = body.action === 'buy' ? 'Buying' : 'Selling'
  const acting = body.action === 'buy' ? 'buying' : 'selling'
  const weeks = body.weeks || []
  const steady = weeks.filter(w => w.consistent)
  const when = `the next ${body.horizon_weeks} weeks`
  if (body.verdict === 'few_years') {
    return {
      headline: `${doing} ${symbol}: Too Few Years to Judge Timing`,
      lines: [`TradeWave has only ${body.sample_years} completed ${cycleLabel(body.cycle) ? `${cycleLabel(body.cycle)} ` : ''}${body.sample_years === 1 ? 'year' : 'years'} for these weeks. That is too few to say whether waiting helped.`,
        cycleLabel(body.cycle) ? 'A PE cycle year keeps only 1 year in 4. Pick All years under History.' : 'Pick more years under History if TradeWave has them.'],
    }
  }
  if (body.verdict === 'none') {
    return {
      headline: `${doing} ${symbol}: Timing Has Not Mattered Much in the Next ${body.horizon_weeks} Weeks`,
      lines: [`No week in ${when} beat ${acting} today in a steady way. In these years, waiting did not reliably help.`],
    }
  }
  return {
    headline: `${doing} ${symbol}: Waiting Helped in a Steady Way for ${steady.length} of ${weeks.length} ${weeks.length === 1 ? 'Week' : 'Weeks'}`,
    lines: [`Steady weeks: ${listWords(steady.map(w => `${shortDate(w.date)} (helped in ${w.helped} of ${w.count} years)`))}.`,
      'Check the worst year for each week before you decide. A steady record still had bad years.'],
  }
}

export const steadyRuleText = (body) => {
  const last = (body.weeks || [])[body.weeks.length - 1]
  const halves = last && last.older?.first
    ? ` the older half (${last.older.first} to ${last.older.last}) and the newer half (${last.newer.first} to ${last.newer.last})`
    : ' both halves of the years'
  return `Steady means waiting helped in at least 2 of 3 years, in${halves}, and the median year also helped.`
}

export const timingCsvRows = (body, amount) => {
  const money = parseAmount(amount)
  const header = ['Wait until', 'Weeks', 'Years waiting helped', 'Years', 'Median year for you', 'Average result for you',
    'Worst year', 'Worst result for you', 'Older half helped', 'Newer half helped', 'Steady',
    ...(money ? ['Median on amount', 'Worst result on amount'] : [])]
  const rows = (body.weeks || []).map(w => [w.date, w.week, w.helped, w.count, signedPct(w.median_effect),
    signedPct(w.average_effect), w.worst_year, signedPct(w.worst_effect),
    `${w.older.helped} of ${w.older.count}`, `${w.newer.helped} of ${w.newer.count}`, w.consistent ? 'Yes' : 'No',
    ...(money ? [effectMoney(money, w.median_effect), effectMoney(money, w.worst_effect)] : [])])
  return [
    ['Timing Check', String(body.symbol).toUpperCase(), body.action === 'buy' ? 'Buy' : 'Sell'],
    ['Acting today', body.start], ['Years', `${body.first_year}-${body.last_year}`],
    ...(cycleLabel(body.cycle) ? [['PE cycle year', `${cycleLabel(body.cycle)} years only`]] : []),
    ['Plus means waiting helped you (a higher sale price or a lower purchase price).'],
    [], header, ...rows, [],
    ['History only, not a forecast or a recommendation. Source: TradeWave.ai'],
  ]
}

export const csvText = rows => rows.map(row => row.map(cell => {
  const text = String(cell ?? '')
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}).join(',')).join('\n')
