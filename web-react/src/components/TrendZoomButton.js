import React, { useEffect, useRef, useState } from 'react'
import ReactDOM from 'react-dom'
import { BsCheck, BsZoomIn } from 'react-icons/bs'
import { TREND_ZOOM_OPTIONS } from './trendZoom'

// Trend chart zoom (owner 2026-12-09): only the zoom icon in the chart header. A tap
// opens the choices; the header has room for the icon but not for a dropdown.
// The menu is a portal on <body> at the icon, so the header never clips it.
const TrendZoomButton = ({ value, onChange }) => {
  const [open, setOpen] = useState(false)
  const [spot, setSpot] = useState(null)
  const buttonRef = useRef(null)
  const menuRef = useRef(null)
  const zoomed = Number(value) > 0
  const current = TREND_ZOOM_OPTIONS.find(option => option.days === Number(value)) || TREND_ZOOM_OPTIONS[0]

  const toggle = () => {
    if (open) { setOpen(false); return }
    const box = buttonRef.current.getBoundingClientRect()
    const menuW = 132
    const left = Math.max(4, Math.min(box.left, window.innerWidth - menuW - 4))
    const below = box.bottom + 4
    const menuH = TREND_ZOOM_OPTIONS.length * 32 + 30
    const top = below + menuH > window.innerHeight ? Math.max(4, box.top - menuH - 4) : below
    setSpot({ left, top, width: menuW })
    setOpen(true)
  }

  useEffect(() => {
    if (!open) return undefined
    const away = (event) => {
      if (menuRef.current?.contains(event.target) || buttonRef.current?.contains(event.target)) return
      setOpen(false)
    }
    const onKey = (event) => { if (event.key === 'Escape') setOpen(false) }
    const close = () => setOpen(false)
    document.addEventListener('mousedown', away)
    document.addEventListener('touchstart', away, { passive: true })
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('touchstart', away)
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', close)
    }
  }, [open])

  const pick = (days) => { setOpen(false); if (days !== Number(value)) onChange(days) }

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className={'tw-trend-zoom' + (zoomed ? ' is-zoomed' : '')}
        aria-label={`Trend chart zoom: ${current.label}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={toggle}
      >
        <BsZoomIn size={17} aria-hidden="true" />
      </button>
      {open && spot && ReactDOM.createPortal(
        <div ref={menuRef} className="tw-trend-zoom-menu" role="menu" aria-label="Trend chart zoom" style={spot}>
          <div className="tw-trend-zoom-head">Zoom</div>
          {TREND_ZOOM_OPTIONS.map(option => (
            <button
              key={option.days}
              type="button"
              role="menuitemradio"
              aria-checked={option.days === Number(value)}
              className="tw-trend-zoom-item"
              onClick={() => pick(option.days)}
            >
              <span className="tw-trend-zoom-tick">{option.days === Number(value) ? <BsCheck size={16} aria-hidden="true" /> : null}</span>
              {option.label}
            </button>
          ))}
        </div>,
        document.body
      )}
    </>
  )
}

export default TrendZoomButton
