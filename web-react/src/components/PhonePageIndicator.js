// Page indicator for the phone chart carousel: one dot per page plus the number and
// name of the page on screen ("2/6 Trend Chart"). Tap a dot to jump to that page.
// It sits in its own strip under the carousel, so it never covers a chart.

import React from 'react'

// Short on-screen names, keyed by the semantic slide names in bottomSlides.js.
export const PHONE_PAGE_NAMES = Object.freeze({
    opp_table: 'Opportunity Table', // phone landscape only: the table is its first page
    bar_chart: 'Bar Chart',
    seasonal_chart: 'Trend Chart',
    trade_detail: 'Pattern Stats',
    ai_scores: 'AI Scores',
    price_chart: 'Price Chart',
    cumulative_return: 'Cumulative Return',
})

export const phonePageName = (slide) => PHONE_PAGE_NAMES[slide] || ''

// "2/6 Trend Chart"; '' when the index is not a page.
export const phonePageLabel = (slides, index) => {
    const name = Array.isArray(slides) ? phonePageName(slides[index]) : ''
    return name ? `${index + 1}/${slides.length} ${name}` : ''
}

const PhonePageIndicator = ({ slides, activeIndex, onJump, hidden = false }) => {
    const count = Array.isArray(slides) ? slides.length : 0
    const active = Math.min(Math.max(Number.isInteger(activeIndex) ? activeIndex : 0, 0), Math.max(count - 1, 0))
    return (
        <nav
            className={'phone-page-indicator' + (hidden ? ' phone-page-indicator--hidden' : '')}
            aria-label="Chart pages"
            aria-hidden={hidden ? 'true' : undefined}
            data-phone-page-indicator
        >
            <div className="phone-page-dots">
                {(slides || []).map((slide, i) => (
                    <button
                        key={slide}
                        type="button"
                        className={'phone-page-dot' + (i === active ? ' is-active' : '')}
                        aria-label={`${phonePageName(slide)}, page ${i + 1} of ${count}`}
                        aria-current={i === active ? 'page' : undefined}
                        data-phone-page-dot={slide}
                        tabIndex={hidden ? -1 : undefined}
                        onClick={() => onJump(slide)}
                    >
                        <span aria-hidden="true" />
                    </button>
                ))}
            </div>
            <span className="phone-page-label" aria-live="polite">{phonePageLabel(slides, active)}</span>
        </nav>
    )
}

export default PhonePageIndicator
