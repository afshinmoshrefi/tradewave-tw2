import React, { useState } from 'react'
import ReactDOM from 'react-dom'
import { BsBoxArrowUp } from 'react-icons/bs'
import { liveSwiper } from './swiperInstance'
import { canvasPngFile, makePhoneShareImage, phoneShareFileName, phoneShareTitle, shareOrDownload } from './phoneShare'
import './styles/PhoneShareButton.css'

// Phone "Share chart" button (owner 2026-12-09). Shown only when a pattern is loaded.
// It shares the chart page on screen, on the phone's own theme colors.
const PhoneShareButton = ({ swiper, slides, activeIndex, info, theme, className = '' }) => {
  const [busy, setBusy] = useState(false)
  const [ready, setReady] = useState(null) // { canvas, file, title } when the share needs a second tap
  const [note, setNote] = useState('')

  const background = theme === 'light' ? 'white' : 'black'
  const slide = Array.isArray(slides) ? slides[activeIndex] : null

  const finish = (result) => {
    if (result === 'downloaded') setNote('Picture saved.')
    else if (result === 'failed') setNote('Could not make the picture. Try again.')
    else setNote('')
    if (result === 'downloaded' || result === 'failed') setTimeout(() => setNote(''), 2500)
  }

  const share = async () => {
    if (busy) return
    const live = liveSwiper(swiper)
    const element = live && live.slides ? live.slides[live.activeIndex] : null
    setBusy(true)
    setNote('')
    try {
      const canvas = await makePhoneShareImage(element, info, slide, background)
      if (!canvas) { finish('failed'); return }
      const file = canvasPngFile(canvas, phoneShareFileName(info, slide, background))
      const title = phoneShareTitle(info, slide).title
      const result = await shareOrDownload(canvas, file, title)
      if (result === 'needs_tap') setReady({ canvas, file, title })
      else finish(result)
    } catch (error) {
      console.log('Phone share error:', error)
      finish('failed')
    } finally {
      setBusy(false)
    }
  }

  const shareReady = async () => {
    const picture = ready
    setReady(null)
    finish(await shareOrDownload(picture.canvas, picture.file, picture.title))
  }

  return (
    <>
      <button
        type="button"
        className={`phone-share-btn ${className}`}
        aria-label="Share this chart as a picture"
        aria-busy={busy}
        disabled={busy}
        onClick={share}
      >
        <BsBoxArrowUp size={17} aria-hidden="true" />
      </button>
      {note && ReactDOM.createPortal(<div className="phone-share-note" role="status">{note}</div>, document.body)}
      {ready && ReactDOM.createPortal(
        <div className="phone-share-cover" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setReady(null) }}>
          <div className="phone-share-sheet" role="dialog" aria-modal="true" aria-label="Share chart">
            <p>Your picture is ready.</p>
            <div className="phone-share-actions">
              <button type="button" className="phone-share-secondary" onClick={() => setReady(null)}>Cancel</button>
              <button type="button" className="phone-share-primary" onClick={shareReady}>Share</button>
            </div>
          </div>
        </div>,
        document.body
      )}
    </>
  )
}

export default PhoneShareButton
