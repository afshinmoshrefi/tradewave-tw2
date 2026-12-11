import React, { useState } from 'react'
import ReactDOM from 'react-dom'
import { themeColors, lsGet, lsSet } from './Common'
import { WHATS_NEW_RELEASE, whatsNewAutoShowEnabled, setWhatsNewAutoShow } from './whatsNew'
import './styles/TrendScorePopup.css'
import './styles/WhatsNewDialog.css'

// TradeWave 2.0 release notes window (owner 2026-12-11). Opens once after sign-in for a
// new release, and from Help any time. The checkbox turns the automatic opening off/on.
// Mounted outside UserContext (next to the Getting Started video), so the theme is a prop.
const WhatsNewDialog = ({ onClose, UITheme, release = WHATS_NEW_RELEASE }) => {
    const tc = themeColors(UITheme)
    const dark = UITheme === 'dark'
    const [closing, setClosing] = useState(false)
    const [autoShow, setAutoShow] = useState(() => whatsNewAutoShowEnabled(lsGet))

    const handleClose = () => { setClosing(true); setTimeout(() => onClose(), 200) }
    const handleOverlayClick = (e) => { if (e.target === e.currentTarget) handleClose() }
    const toggleAutoShow = (e) => {
        setAutoShow(e.target.checked)
        setWhatsNewAutoShow(lsGet, lsSet, e.target.checked)
    }

    const popupMaxH = window.innerHeight * 0.9
    const popupStyle = {
        backgroundColor: dark ? '#1e1e2e' : '#ffffff', color: tc.text, maxHeight: `${popupMaxH}px`,
        position: 'fixed', left: '50%', top: '50%', transform: 'translate(-50%, -50%)',
    }

    return ReactDOM.createPortal(
        <div className="trend-score-overlay" onClick={handleOverlayClick}>
            <div className={`trend-score-popup tw-whats-new${dark ? ' is-dark dark-scroll' : ''}${closing ? ' closing' : ''}`}
                style={popupStyle} role="dialog" aria-modal="true" aria-label={release.title}>
                <div className="tw-whats-new__hero">
                    <div className="tw-whats-new__badge">Release Notes</div>
                    <h2 className="tw-whats-new__title">{release.title}</h2>
                    <div className="tw-whats-new__intro">{release.intro}</div>
                    <button type="button" className="tw-whats-new__close" onClick={handleClose} aria-label="Close">&times;</button>
                </div>

                <div className="ts-body tw-whats-new__body">
                    {release.groups.map((group) => (
                        <section key={group.title} className="tw-whats-new__group">
                            <h3 className="tw-whats-new__group-title">{group.title}</h3>
                            <ul className="tw-whats-new__list">
                                {group.items.map((item) => (
                                    <li key={item.title} className={'tw-whats-new__item' + (item.star ? ' is-star' : '')}>
                                        <div className="tw-whats-new__item-title">
                                            {item.star && <span className="tw-whats-new__star" aria-label="Highlight">&#9733;</span>}
                                            {item.title}
                                        </div>
                                        <div className="tw-whats-new__item-text">{item.text}</div>
                                    </li>
                                ))}
                            </ul>
                        </section>
                    ))}
                </div>

                <div className="tw-whats-new__footer">
                    <label className="tw-whats-new__toggle">
                        <input type="checkbox" checked={autoShow} onChange={toggleAutoShow} />
                        <span>Show this page after sign-in when TradeWave has a new release</span>
                    </label>
                    <button type="button" className="tw-whats-new__done" onClick={handleClose}>Got It</button>
                </div>
            </div>
        </div>,
        document.body
    )
}

export default WhatsNewDialog
