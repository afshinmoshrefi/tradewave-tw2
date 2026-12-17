import React, { useEffect, useRef, useState } from 'react'
import ReactDOM from 'react-dom'
import { BsCheck, BsChevronDown, BsZoomIn } from 'react-icons/bs'
import './styles/SeasonalChart.css'

// Price chart history zoom (owner 2026-12-17): how much price history the current price
// chart shows. It replaced the 3M/6M/1Y/2Y title-bar buttons with one dropdown, like the
// Trend chart zoom. Independent of the projection length (ProjectionButton). The stored
// values are the old chartRange IDs ('3m', '6m', '1y', '2y'), shared with Settings.
export const PRICE_RANGE_OPTIONS = [
  { value: '3m', label: '3 months', short: '3M' },
  { value: '6m', label: '6 months', short: '6M' },
  { value: '1y', label: '1 year', short: '1Y' },
  { value: '2y', label: '2 years', short: '2Y' },
]

const PriceRangeButton = ({ value, onChange, fontSize }) => {
  const [open, setOpen] = useState(false)
  const [spot, setSpot] = useState(null)
  const buttonRef = useRef(null)
  const menuRef = useRef(null)
  const current = PRICE_RANGE_OPTIONS.find(option => option.value === value) || PRICE_RANGE_OPTIONS[1]

  const toggle = () => {
    if (open) { setOpen(false); return }
    const box = buttonRef.current.getBoundingClientRect()
    const menuW = 132
    const left = Math.max(4, Math.min(box.left, window.innerWidth - menuW - 4))
    const below = box.bottom + 4
    const menuH = PRICE_RANGE_OPTIONS.length * 32 + 30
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
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', close)
    }
  }, [open])

  const pick = (next) => {
    setOpen(false)
    if (next !== current.value) onChange(next)
  }

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className="tw-price-range-button"
        aria-label={`Price chart zoom: ${current.label}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={toggle}
        style={{
          marginLeft: '10px',
          padding: '1px 6px 1px 6px',
          fontSize,
          fontFamily: 'inherit',
          lineHeight: 'inherit',
          color: '#1a1a1a',
          backgroundColor: 'rgba(255,255,255,0.85)',
          border: '1px solid rgba(255,255,255,0.85)',
          borderRadius: '4px',
          cursor: 'pointer',
          whiteSpace: 'nowrap',
          fontWeight: '600',
          display: 'inline-flex',
          alignItems: 'center',
          gap: '3px',
        }}
      >
        <BsZoomIn size={13} aria-hidden="true" />
        {current.short}
        <BsChevronDown size={9} aria-hidden="true" />
      </button>
      {open && spot && ReactDOM.createPortal(
        <div ref={menuRef} className="tw-trend-zoom-menu" role="menu" aria-label="Price chart zoom" style={spot}>
          <div className="tw-trend-zoom-head">Zoom (price history)</div>
          {PRICE_RANGE_OPTIONS.map(option => (
            <button
              key={option.value}
              type="button"
              role="menuitemradio"
              aria-checked={option.value === current.value}
              className="tw-trend-zoom-item"
              onClick={() => pick(option.value)}
            >
              <span className="tw-trend-zoom-tick">{option.value === current.value ? <BsCheck size={16} aria-hidden="true" /> : null}</span>
              {option.label}
            </button>
          ))}
        </div>,
        document.body
      )}
    </>
  )
}

export default PriceRangeButton
