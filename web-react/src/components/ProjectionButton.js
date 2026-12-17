import React, { useEffect, useRef, useState } from 'react'
import ReactDOM from 'react-dom'
import { BsCheck, BsChevronDown, BsZoomIn } from 'react-icons/bs'
import { PROJECTION_OPTIONS, projectionOption } from './projectionPeriod'
import './styles/SeasonalChart.css'

// Price chart projection control (owner 2026-12-17): the "Proj" pill in the price chart
// title bar opens a menu like the Trend chart zoom: Off, 1 week .. 3 months, Year end.
// It is the only place the gold projection line is turned on/off and sized.
const OFF = 'off'

// phone: a 24px pill like the phone "Current" button, with a 44px tap target and taller menu rows.
const ProjectionButton = ({ show, period, onChange, fontSize, phone = false }) => {
  const [open, setOpen] = useState(false)
  const [spot, setSpot] = useState(null)
  const buttonRef = useRef(null)
  const menuRef = useRef(null)
  const current = show ? projectionOption(period) : null
  const items = [{ value: OFF, label: 'Off (full chart)' }, ...PROJECTION_OPTIONS]

  const toggle = () => {
    if (open) { setOpen(false); return }
    const box = buttonRef.current.getBoundingClientRect()
    const menuW = phone ? 160 : 132
    const left = Math.max(4, Math.min(box.left, window.innerWidth - menuW - 4))
    const below = box.bottom + 4
    const menuH = items.length * (phone ? 44 : 32) + 30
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

  const selected = current ? current.value : OFF
  const pick = (value) => {
    setOpen(false)
    if (value === selected) return
    if (value === OFF) onChange({ show: false })
    else onChange({ show: true, period: value })
  }

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className={'tw-projection-button' + (phone ? ' phone-price-proj' : '')}
        aria-label={`Price chart projection: ${current ? current.label : 'Off'}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={toggle}
        style={phone ? {
          color: current ? '#1a1a1a' : '#ffffff',
          backgroundColor: current ? '#e8a838' : 'rgba(255,255,255,0.10)',
          borderColor: current ? '#e8a838' : 'rgba(255,255,255,0.35)',
        } : {
          marginLeft: '10px',
          padding: '1px 6px 1px 8px',
          fontSize,
          fontFamily: 'inherit',
          lineHeight: 'inherit',
          color: current ? '#1a1a1a' : 'rgba(255,255,255,0.7)',
          backgroundColor: current ? '#e8a838' : 'rgba(255,255,255,0.10)',
          border: current ? '1px solid #e8a838' : '1px solid rgba(255,255,255,0.25)',
          borderRadius: '4px',
          cursor: 'pointer',
          whiteSpace: 'nowrap',
          fontWeight: current ? '600' : '400',
          display: 'inline-flex',
          alignItems: 'center',
          gap: '3px',
        }}
      >
        <BsZoomIn size={13} aria-hidden="true" />
        {current ? current.short : 'Off'}
        <BsChevronDown size={9} aria-hidden="true" />
      </button>
      {open && spot && ReactDOM.createPortal(
        <div ref={menuRef} className={'tw-trend-zoom-menu' + (phone ? ' tw-projection-menu--phone' : '')} role="menu" aria-label="Price chart projection" style={spot}>
          <div className="tw-trend-zoom-head">Zoom projection</div>
          {items.map(option => (
            <button
              key={option.value}
              type="button"
              role="menuitemradio"
              aria-checked={option.value === selected}
              className="tw-trend-zoom-item"
              onClick={() => pick(option.value)}
            >
              <span className="tw-trend-zoom-tick">{option.value === selected ? <BsCheck size={16} aria-hidden="true" /> : null}</span>
              {option.label}
            </button>
          ))}
        </div>,
        document.body
      )}
    </>
  )
}

export default ProjectionButton
