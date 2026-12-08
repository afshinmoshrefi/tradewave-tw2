import React, { useState, useContext } from 'react'
import ReactDOM from 'react-dom'
import { UserContext } from './UserContext'
import { themeColors } from './Common'
import './styles/TrendScorePopup.css'

// Help guide for Timing Check (owner 2026-12-08). Opened from Help and Guides and by
// Tara's "Open the Timing Check guide" link (data-action="open-timingcheck-popup").
const TimingCheckGuidePopup = ({ onClose }) => {
    const { UITheme, seasonalAppDivH } = useContext(UserContext)
    const tc = themeColors(UITheme)
    const [closing, setClosing] = useState(false)
    const dark = UITheme === 'dark'

    const handleClose = () => { setClosing(true); setTimeout(() => onClose(), 200) }
    const handleOverlayClick = (e) => { if (e.target === e.currentTarget) handleClose() }

    const textColor = tc.text
    const cardBg = dark ? 'rgba(255,255,255,0.05)' : 'rgba(0,0,0,0.03)'
    const cardBorder = dark ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)'
    const green = '#22c55e'
    const blue = '#3b82f6'
    const amber = '#f59e0b'
    const purple = '#a78bfa'
    const red = '#ef4444'

    const popupMaxH = seasonalAppDivH ? seasonalAppDivH * 0.9 : window.innerHeight * 0.85
    const popupStyle = {
        backgroundColor: dark ? '#1e1e2e' : '#ffffff', color: textColor, maxHeight: `${popupMaxH}px`,
        position: 'fixed', left: '50%', top: '50%', transform: 'translate(-50%, -50%)',
    }
    const cardStyle = { background: cardBg, border: `1px solid ${cardBorder}`, borderRadius: '8px', padding: '12px', marginBottom: '10px' }
    const small = { fontSize: '12px', opacity: 0.8, lineHeight: 1.55 }

    const point = (color, title, text) => (
        <div key={title} style={{ ...cardStyle, marginBottom: '8px', display: 'flex', gap: '8px', padding: '10px 12px' }}>
            <div style={{ width: '4px', alignSelf: 'stretch', borderRadius: '2px', backgroundColor: color, flexShrink: 0 }} />
            <div>
                <div style={{ fontSize: '12px', fontWeight: 700, color, marginBottom: '2px' }}>{title}</div>
                <div style={small}>{text}</div>
            </div>
        </div>
    )

    return ReactDOM.createPortal(
        <div className="trend-score-overlay" onClick={handleOverlayClick}>
            <div className={`trend-score-popup${closing ? ' closing' : ''}${dark ? ' dark-scroll' : ''}`} style={popupStyle} role="dialog" aria-label="Timing Check guide">
                <div className="ts-header">
                    <h2 style={{ color: textColor }}>Timing Check</h2>
                    <button className="ts-close-btn" style={{ color: textColor }} onClick={handleClose} aria-label="Close">&times;</button>
                </div>

                <div className="ts-body">
                    <div style={{ ...cardStyle, background: dark ? 'rgba(167,139,250,0.10)' : 'rgba(167,139,250,0.08)', border: `1px solid ${dark ? 'rgba(167,139,250,0.25)' : 'rgba(167,139,250,0.2)'}`, textAlign: 'center', padding: '14px' }}>
                        <div style={{ fontSize: '15px', fontWeight: 600, marginBottom: '6px' }}>
                            Already planning to buy or sell? Check if waiting a few weeks helped in past years.
                        </div>
                        <div style={{ fontSize: '12px', opacity: 0.75 }}>
                            You pick the symbol and the time limit. TradeWave checks every coming week against acting today.
                        </div>
                    </div>

                    <div className="ts-section-title">How to Open It</div>
                    <div style={cardStyle}>
                        <ol style={{ ...small, margin: 0, paddingLeft: '18px' }}>
                            <li>Load a symbol in the Wave Viewer.</li>
                            <li>Open the <b>Analysis</b> menu in the bar chart toolbar and pick <b>Timing Check</b>.</li>
                            <li>Choose <b>Sell</b> or <b>Buy</b>, within 4, 8, 13 or 26 weeks.</li>
                            <li>Optional: type an amount, for example 50000, to see the result in dollars.</li>
                            <li>Optional: pick more <b>History</b> (pick a number, All years, or Other to type any number from 8 to 100) or one <b>PE cycle</b> year.</li>
                            <li>Click <b>Check</b>.</li>
                        </ol>
                        <div style={{ ...small, marginTop: '8px' }}>
                            Or ask Tara: <i>"I plan to sell HD within 8 weeks. Sell now or wait?"</i> Tara runs the check and opens the full table.
                        </div>
                    </div>

                    <div className="ts-section-title">Reading One Row</div>
                    {point(blue, 'Wait until', 'The date of a coming week. The window always starts today.')}
                    {point(green, 'Waiting helped', 'In how many past years waiting until that date beat acting today. For a sell, the price was higher. For a buy, the price was lower.')}
                    {point(purple, 'Median year', 'Half of the past years did better than this and half did worse. A plus means waiting helped you.')}
                    {point(red, 'Worst year', 'The worst result for you, and the year it happened. Always check it before you decide.')}

                    <div className="ts-section-title">What Steady Means</div>
                    <div style={cardStyle}>
                        <div style={small}>A week gets the green <b style={{ color: green }}>✓ Steady</b> mark only when all three are true:</div>
                        <ul style={{ ...small, margin: '6px 0 0', paddingLeft: '18px' }}>
                            <li>Waiting helped in at least 2 of 3 years.</li>
                            <li>It helped in both the older half and the newer half of the years.</li>
                            <li>The median year also helped.</li>
                        </ul>
                    </div>
                    {point(amber, 'No steady week?', 'The answer says timing has not mattered much. That is useful: you can act on your own schedule. Many large stocks get this answer.')}

                    <div className="ts-section-title">Good to Know</div>
                    <div style={cardStyle}>
                        <ul style={{ ...small, margin: 0, paddingLeft: '18px' }}>
                            <li>It never names one "best" week. One lucky week can look good by chance.</li>
                            <li>A PE cycle year keeps only 1 year in 4 (PE+0 is an election year). It needs at least 8 such years, so pick 40 years or more. Picking a PE year sets History to All years.</li>
                            <li>Download CSV saves every week with all the numbers.</li>
                            <li>Free accounts use one weekly free belief check per Timing Check.</li>
                            <li>Taxes, fees and your own cash needs are not included.</li>
                        </ul>
                    </div>

                    <div className="ts-footer-note">
                        Timing Check shows history only. It is not a forecast or a recommendation.
                    </div>
                </div>
            </div>
        </div>,
        document.body
    )
}

export default TimingCheckGuidePopup
