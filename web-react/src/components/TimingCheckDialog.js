import React, { useEffect, useRef, useState } from 'react'
import ReactDOM from 'react-dom'
import {
  TIMING_CYCLES, TIMING_HORIZONS, TIMING_YEARS, csvText, currentCycle, cycleLabel, effectMoney,
  fetchTimingCheck, parseAmount, parseYears, shortDate, signedPct, steadyRuleText, timingCsvRows,
  timingSummary, typedYears, yearsLabel,
} from './timingCheck'
import './styles/TimingCheckDialog.css'

// Timing Check (owner 2026-12-08): the user already plans to buy or sell the loaded symbol.
// For each coming week, how often did waiting beat acting today in past years?
// initialBody: a result Tara already ran in chat. It is shown as is (no second request).
export const TimingCheckDialog = ({ UITheme, onClose, symbol, resourceID, token, initialBody = null }) => {
  const [action, setAction] = useState(initialBody?.action === 'buy' ? 'buy' : 'sell')
  const [weeks, setWeeks] = useState(TIMING_HORIZONS.includes(initialBody?.horizon_weeks) ? initialBody.horizon_weeks : 13)
  const startYears = initialBody?.years === 'all' || typedYears(initialBody?.years) ? initialBody.years : 20
  const [years, setYears] = useState(startYears)
  // "Other": the user types any whole number of years (8 to 100).
  const [otherYears, setOtherYears] = useState(TIMING_YEARS.includes(startYears) ? '' : String(startYears))
  const [other, setOther] = useState(!TIMING_YEARS.includes(startYears))
  const pickYears = (value) => {
    if (value === 'other') { setOther(true); setOtherYears(''); return }
    setOther(false); setYears(parseYears(value))
  }
  const runYears = other ? typedYears(otherYears) : years
  const [cycle, setCycle] = useState(TIMING_CYCLES.some(c => c.value === initialBody?.cycle) ? initialBody.cycle : 'all')
  const nowCycle = currentCycle()
  const pickCycle = (value) => {
    setCycle(value)
    // A PE year keeps 1 year in 4: 20 years leaves only 5, too few to judge.
    if (value !== 'all' && (other ? (typedYears(otherYears) || 0) < 40 : typeof years === 'number' && years < 40)) {
      setOther(false); setYears('all')
    }
  }
  const [amount, setAmount] = useState('')
  const [state, setState] = useState(initialBody ? { status: 'done', body: initialBody } : { status: 'idle' })
  const abortRef = useRef(null)

  useEffect(() => {
    const onKey = event => { if (event.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); abortRef.current?.abort() }
  }, [onClose])

  const run = async () => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setState({ status: 'loading' })
    try {
      const body = await fetchTimingCheck({ resourceID, symbol, action, weeks, years: runYears, cycle, token }, controller.signal)
      if (!controller.signal.aborted) setState({ status: 'done', body })
    } catch (error) {
      if (controller.signal.aborted) return
      setState({ status: 'error', message: error.message, upgrade: !!error.upgrade })
    }
  }

  const download = (body) => {
    const blob = new Blob([csvText(timingCsvRows(body, amount))], { type: 'text/csv;charset=utf-8' })
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = `${String(body.symbol).toUpperCase()} TradeWave Timing Check ${body.action} ${body.start}.csv`
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  }

  const money = parseAmount(amount)
  const body = state.status === 'done' ? state.body : null
  const summary = body ? timingSummary(body) : null
  const sym = String(symbol || '').toUpperCase()

  // A portal on <body>, like Ask a Question: on a phone the dialog must sit above
  // Tara's chat sheet and the top bar, not inside the chart page.
  return ReactDOM.createPortal(
    <div className="tw-timing-cover" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <div className={`tw-timing-dialog tw-timing-${UITheme === 'light' ? 'light' : 'dark'}`} role="dialog" aria-modal="true" aria-label="Timing Check">
        <div className="tw-timing-top">
          <span className="tw-timing-tag">Timing Check</span>
          <button type="button" className="tw-timing-close" aria-label="Close" onClick={onClose}>×</button>
        </div>
        <div className="tw-timing-body">
          <p className="tw-timing-intro">Already planning to buy or sell? See how often waiting beat acting today, week by week, in past years.</p>
          <div className="tw-timing-form">
            <label>I plan to
              <select aria-label="Buy or sell" value={action} onChange={e => setAction(e.target.value)}>
                <option value="sell">Sell</option>
                <option value="buy">Buy</option>
              </select>
            </label>
            <span className="tw-timing-symbol">{sym || 'no symbol'}</span>
            <label>within
              <select aria-label="Within weeks" value={weeks} onChange={e => setWeeks(Number(e.target.value))}>
                {TIMING_HORIZONS.map(w => <option key={w} value={w}>{w} weeks</option>)}
              </select>
            </label>
            <label>Amount
              <input aria-label="Amount in dollars (optional)" inputMode="decimal" placeholder="optional, e.g. 50000" value={amount} onChange={e => setAmount(e.target.value)} />
            </label>
            <label>History
              <select aria-label="Years of history" value={other ? 'other' : String(years)} onChange={e => pickYears(e.target.value)}>
                {TIMING_YEARS.map(y => <option key={y} value={String(y)}>{yearsLabel(y)}</option>)}
                <option value="other">Other...</option>
              </select>
              {other && (
                <input className="tw-timing-years" aria-label="Number of years (8 to 100)" inputMode="numeric" autoFocus placeholder="8-100"
                  value={otherYears} onChange={e => setOtherYears(e.target.value.replace(/[^0-9]/g, '').slice(0, 3))} />
              )}
              {other && <span className="tw-timing-unit">years</span>}
            </label>
            <label title="US presidential cycle. PE+0 is an election year. One PE year keeps 1 year in 4.">PE cycle
              <select aria-label="PE cycle year" value={cycle} onChange={e => pickCycle(e.target.value)}>
                {TIMING_CYCLES.map(c => <option key={c.value} value={c.value}>{c.label}{c.value === nowCycle ? ' - now' : ''}</option>)}
              </select>
            </label>
            <button type="button" className="tw-timing-primary" disabled={!sym || state.status === 'loading' || !runYears} onClick={run}>
              {state.status === 'loading' ? 'Checking...' : 'Check'}
            </button>
          </div>

          {!sym && <p className="tw-timing-note">Load a symbol in the Wave Viewer first.</p>}
          {other && !runYears && <p className="tw-timing-note">Type a whole number of years from 8 to 100.</p>}
          {state.status === 'error' && <p className="tw-timing-error" role="alert">{state.message}{state.upgrade ? ' See Pricing for unlimited checks.' : ''}</p>}

          {body && (
            <div className="tw-timing-result" aria-live="polite">
              <h2>{summary.headline}</h2>
              {summary.lines.map(line => <p key={line}>{line}</p>)}
              <p className="tw-timing-sub">
                Acting today = {shortDate(body.start)}. {body.sample_years} completed {cycleLabel(body.cycle) ? `${cycleLabel(body.cycle)} ` : ''}years ({body.first_year} to {body.last_year}).
                {' '}Plus means waiting helped you: {body.action === 'buy' ? 'a lower purchase price' : 'a higher sale price'}.
                {' '}Median year: half of the years did better and half did worse.
              </p>
              <div className="tw-timing-table-wrap">
                <table className="tw-timing-table">
                  <thead>
                    <tr>
                      <th>Wait until</th>
                      <th>Waiting helped</th>
                      <th title="Half of the past years did better than this and half did worse (the median).">Median year</th>
                      <th>Worst year</th>
                      {money && <th>Median on ${money.toLocaleString('en-US')}</th>}
                      {money && <th>Worst on ${money.toLocaleString('en-US')}</th>}
                      <th>Steady</th>
                    </tr>
                  </thead>
                  <tbody>
                    {body.weeks.map(w => (
                      <tr key={w.week} className={w.consistent ? 'tw-timing-steady' : ''}>
                        <td>{shortDate(w.date)} <span className="tw-timing-dim tw-timing-week">({w.week} wk)</span></td>
                        <td>
                          <span className="tw-timing-count">{w.helped} of {w.count}</span>
                          <span className="tw-timing-bar" aria-hidden="true"><span style={{ width: `${w.count ? (100 * w.helped / w.count) : 0}%` }} /></span>
                        </td>
                        <td className={w.median_effect > 0 ? 'tw-timing-pos' : w.median_effect < 0 ? 'tw-timing-neg' : ''}>{signedPct(w.median_effect)}</td>
                        <td className={w.worst_effect < 0 ? 'tw-timing-neg' : ''}>{signedPct(w.worst_effect)} <span className="tw-timing-dim">({w.worst_year})</span></td>
                        {money && <td>{effectMoney(money, w.median_effect)}</td>}
                        {money && <td>{effectMoney(money, w.worst_effect)}</td>}
                        <td>{w.consistent ? <span className="tw-timing-check" aria-label="Steady">✓</span> : ''}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="tw-timing-foot">{steadyRuleText(body)}</p>
              <p className="tw-timing-foot">History only, not a forecast or a recommendation. Taxes, fees and your own cash needs are not included. Source: TradeWave.ai</p>
              {body.access?.mode === 'free_check' && body.access.free_checks_left !== null && (
                <p className="tw-timing-foot">Free belief checks left this week: {body.access.free_checks_left} of {body.access.free_checks_per_week}.</p>
              )}
            </div>
          )}
        </div>
        <div className="tw-timing-actions">
          {body && <button type="button" className="tw-timing-secondary" onClick={() => download(body)}>Download CSV</button>}
          <button type="button" className="tw-timing-secondary" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>,
    document.body
  )
}

export default TimingCheckDialog
