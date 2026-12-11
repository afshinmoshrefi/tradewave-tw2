// Plain grid table for the desktop Wave Stats view (Pattern Stats / Pattern Details).
// One header row, then label | value rows with thin grid lines.

import React, { useState, useContext } from 'react'
import Tippy from '@tippyjs/react'
import { BsArrowUp, BsArrowDown, BsArrowLeft, BsInfoCircle } from 'react-icons/bs'
import { UserContext } from './UserContext'
import { themeColors } from './Common'
import TrendScorePopup from './TrendScorePopup'
import './styles/PatternTable.css'

// Owner 2026-12-11: plain 'green' was unreadable on the black theme; use a bright green there.
const alignedGreen = (theme) => theme === 'dark' ? '#4ade80' : 'green'

const valueColor = (label, value, tc, theme) => {
    if (label === 'Trend Alignment') {
        if (typeof value === 'string' && value.startsWith('Aligned')) return alignedGreen(theme)
        if (typeof value === 'string' && value.startsWith('Against')) return 'red'
        return 'gray'
    }
    const n = parseFloat(value)
    return Number.isFinite(n) && n < 0 ? 'red' : tc.text
}

const PatternTable = ({ title, rows, tooltips = {}, valueTips = {}, tooltipSW, trendIcon = '', lastPriceDate }) => {
    const { UITheme } = useContext(UserContext)
    const tc = themeColors(UITheme)
    const [showTrendPopup, SetShowTrendPopup] = useState(false)
    const labels = Object.keys(rows)
    const cellBorder = { borderColor: tc.border }

    return (
        <div className="pattern-table noselect" style={{ borderColor: tc.border, color: tc.text }} data-testid={`pattern-table-${title}`}>
            <div className="pattern-table-title" style={{ ...cellBorder, backgroundColor: tc.statsBarBg, color: tc.text }}>
                {title}
            </div>
            {labels.map((label, i) => {
                const value = rows[label]
                const isTrend = label === 'Trend Alignment'
                const longTip = tooltipSW && tooltips[label] ? tooltips[label] : ''
                // valueTips show on hover even when the long tooltips are off.
                const valueTip = valueTips[label] || ''
                const tip = [valueTip, longTip || (isTrend ? 'Trend vs pattern direction' + (lastPriceDate ? ' as of ' + lastPriceDate : '') : '')]
                    .filter(Boolean).join('\n\n')
                const rowBg = i % 2 === 0 ? tc.statValueBg : tc.statLabelBg
                return (
                    <Tippy key={label} disabled={!tip} placement={isTrend ? 'top' : 'right'} content={<div theme="tw" style={{ whiteSpace: 'pre-line' }}>{tip}</div>}>
                        <div className="pattern-table-row" style={{ backgroundColor: rowBg }}>
                            <div className="pattern-table-label" style={cellBorder}>
                                {label}
                                {isTrend && <BsInfoCircle size={12} className="pattern-table-info" onClick={(e) => { e.stopPropagation(); SetShowTrendPopup(true) }} />}
                            </div>
                            <div className="pattern-table-value" style={{ ...cellBorder, color: valueColor(label, value, tc, UITheme) }}>
                                <span>{value}</span>
                                {isTrend && trendIcon === 'u' && <BsArrowUp size={14} style={{ fill: alignedGreen(UITheme), flexShrink: 0 }} />}
                                {isTrend && trendIcon === 'd' && <BsArrowDown size={14} style={{ fill: 'red', flexShrink: 0 }} />}
                                {isTrend && trendIcon === 'n' && <BsArrowLeft size={14} style={{ fill: 'gray', flexShrink: 0 }} />}
                            </div>
                        </div>
                    </Tippy>
                )
            })}
            {showTrendPopup && <TrendScorePopup onClose={() => SetShowTrendPopup(false)} />}
        </div>
    )
}

export default PatternTable
