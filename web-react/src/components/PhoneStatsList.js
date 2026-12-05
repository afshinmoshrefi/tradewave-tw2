// Phone Pattern Stats page body: the desktop "Pattern Stats" and "Pattern Details"
// tables (same row builders, patternStatsRows.js) as two plain lists, one under the
// other, in text a phone can read. Every value is the engine's own, shown unchanged.

import React, { useCallback, useEffect, useRef, useState } from 'react'
import ReactDOM from 'react-dom'
import { BsArrowUp, BsArrowDown, BsArrowLeft, BsInfoCircle, BsChevronDown } from 'react-icons/bs'
import TrendScorePopup from './TrendScorePopup'
import './styles/PhonePatternStats.css'

const TREND_LABEL = 'Trend Alignment'

// Same rules as the desktop tables: a negative number is a loss, and Trend Alignment
// is coloured by its own word.
export const phoneStatTone = (label, value) => {
    if (label === TREND_LABEL) {
        if (typeof value === 'string' && value.startsWith('Aligned')) return 'good'
        if (typeof value === 'string' && value.startsWith('Against')) return 'bad'
        return 'muted'
    }
    const n = parseFloat(value)
    return Number.isFinite(n) && n < 0 ? 'bad' : 'plain'
}

// A value that has not arrived yet (the S&P benchmark loads after the pattern) shows
// as dots, never as a blank cell or a made-up number.
export const phoneStatText = (value) => (
    value === undefined || value === null || value === '' ? '...' : String(value)
)

const TREND_ARROW = {
    u: { Icon: BsArrowUp, tone: 'good', text: 'higher than the prior reading' },
    d: { Icon: BsArrowDown, tone: 'bad', text: 'lower than the prior reading' },
    n: { Icon: BsArrowLeft, tone: 'muted', text: 'unchanged from the prior reading' },
}

const PhoneStatsList = ({ sections, theme, lastPriceDate }) => {
    const scrollRef = useRef(null)
    const [moreBelow, SetMoreBelow] = useState('')
    const [showTrendPopup, SetShowTrendPopup] = useState(false)

    // Name what is still below the fold, so the second table is never a surprise.
    const measure = useCallback(() => {
        const box = scrollRef.current
        if (!box) return
        const remaining = box.scrollHeight - box.clientHeight - box.scrollTop
        if (!(remaining > 6)) { SetMoreBelow(''); return }
        const titles = Array.from(box.querySelectorAll('[data-phone-stats-title]'))
        const hidden = titles.find(el => el.offsetTop >= box.scrollTop + box.clientHeight - 4)
        SetMoreBelow(hidden ? hidden.textContent : 'More')
    }, [])

    useEffect(() => {
        measure()
        const t = setTimeout(measure, 250) // after the carousel has laid the page out
        window.addEventListener('resize', measure)
        return () => { clearTimeout(t); window.removeEventListener('resize', measure) }
    }, [measure, sections])

    const showMore = () => {
        const box = scrollRef.current
        if (!box) return
        const titles = Array.from(box.querySelectorAll('[data-phone-stats-title]'))
        const next = titles.find(el => el.offsetTop > box.scrollTop + 4)
        const top = next ? next.offsetTop : box.scrollHeight
        if (typeof box.scrollTo === 'function') box.scrollTo({ top, behavior: 'smooth' })
        else box.scrollTop = top
    }

    return (
        <div className={'phone-stats' + (theme === 'light' ? ' phone-stats--light' : '')}>
            <div className="phone-stats-scroll" ref={scrollRef} onScroll={measure}>
                {sections.map(section => (
                    <section key={section.title} className="phone-stats-section" aria-label={section.title} data-testid={`phone-stats-${section.title}`}>
                        <h3 className="phone-stats-title" data-phone-stats-title>{section.title}</h3>
                        <dl className="phone-stats-rows">
                            {Object.keys(section.rows).map(label => {
                                const value = section.rows[label]
                                const isTrend = label === TREND_LABEL
                                const arrow = isTrend ? TREND_ARROW[section.trendIcon] : null
                                return (
                                    <div key={label} className="phone-stats-row">
                                        <dt className="phone-stats-label">
                                            {label}
                                            {isTrend && (
                                                <button type="button" className="phone-stats-info" aria-label="What is Trend Alignment?" onClick={() => SetShowTrendPopup(true)}>
                                                    <BsInfoCircle size={14} aria-hidden="true" />
                                                </button>
                                            )}
                                        </dt>
                                        <dd className={`phone-stats-value phone-stats-value--${phoneStatTone(label, value)}`} title={isTrend && lastPriceDate ? `As of ${lastPriceDate}` : undefined}>
                                            <span>{phoneStatText(value)}</span>
                                            {arrow && <arrow.Icon size={15} className={`phone-stats-arrow phone-stats-value--${arrow.tone}`} role="img" aria-label={arrow.text} />}
                                        </dd>
                                    </div>
                                )
                            })}
                        </dl>
                    </section>
                ))}
            </div>
            {/* Its own bar under the list, never on top of it: the old floating pill sat
                over a row and hid its value on a 320px screen. */}
            {moreBelow && (
                <button type="button" className="phone-stats-more" onClick={showMore} aria-label={moreBelow === 'More' ? 'Show more statistics' : `Show ${moreBelow}`}>
                    {moreBelow} <BsChevronDown size={11} aria-hidden="true" />
                </button>
            )}
            {/* On the page body, not inside the carousel: a swipe page is a transformed box,
                which would pin a "fixed" popup to the page instead of the screen. */}
            {showTrendPopup && ReactDOM.createPortal(
                <TrendScorePopup onClose={() => SetShowTrendPopup(false)} />, document.body)}
        </div>
    )
}

export default PhoneStatsList
