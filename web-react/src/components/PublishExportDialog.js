import React, { useState } from 'react'
import { PUBLISH_ITEMS } from './publishExport'
import './styles/PublishExportDialog.css'

// The Wave Viewer download choices (owner 2026-12-07): which pictures, and a white or
// black background. The work is done by the layout (onDownload); this only collects.
export const PublishExportDialog = ({ UITheme, busy, ready = true, status, onDownload, onClose }) => {
  const [picked, setPicked] = useState(() => Object.fromEntries(PUBLISH_ITEMS.map(item => [item.id, true])))
  const [background, setBackground] = useState(UITheme === 'light' ? 'white' : 'black')
  const chosen = PUBLISH_ITEMS.filter(item => picked[item.id]).map(item => item.id)
  // Nothing loaded: only a short message, no choices (owner 2026-12-09).
  if (!ready) {
    return (
      <div className="tw-publish-cover" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
        <div className={`tw-publish-dialog tw-publish-${UITheme === 'light' ? 'light' : 'dark'}`} role="alertdialog" aria-modal="true" aria-label="Download pictures">
          <div className="tw-publish-top">
            <h3>Download Pictures</h3>
            <button type="button" className="tw-publish-close" aria-label="Close" onClick={onClose}>×</button>
          </div>
          <p className="tw-publish-status" role="alert">Load a pattern first. Then click the download icon again to save its pictures.</p>
          <div className="tw-publish-actions">
            <button type="button" className="tw-publish-primary" onClick={onClose}>OK</button>
          </div>
        </div>
      </div>
    )
  }
  return (
    <div className="tw-publish-cover" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}>
      <div className={`tw-publish-dialog tw-publish-${UITheme === 'light' ? 'light' : 'dark'}`} role="dialog" aria-modal="true" aria-label="Download pictures">
        <div className="tw-publish-top">
          <h3>Download Pictures</h3>
          <button type="button" className="tw-publish-close" aria-label="Close" disabled={busy} onClick={onClose}>×</button>
        </div>
        <p className="tw-publish-note">Sharp pictures for articles and blogs. Each one is a separate PNG file.</p>
        <fieldset disabled={busy}>
          <legend>Pictures</legend>
          {PUBLISH_ITEMS.map(item => (
            <label key={item.id} className="tw-publish-row">
              <input type="checkbox" checked={Boolean(picked[item.id])} onChange={() => setPicked(prev => ({ ...prev, [item.id]: !prev[item.id] }))} />
              <span>{item.label}</span>
            </label>
          ))}
        </fieldset>
        <fieldset disabled={busy}>
          <legend>Background</legend>
          {['white', 'black'].map(value => (
            <label key={value} className="tw-publish-row">
              <input type="radio" name="tw-publish-bg" value={value} checked={background === value} onChange={() => setBackground(value)} />
              <span>{value === 'white' ? 'White' : 'Black'}</span>
            </label>
          ))}
        </fieldset>
        {chosen.length > 1 && <p className="tw-publish-note">Your browser may ask once to allow several downloads.</p>}
        {status && <p className="tw-publish-status" aria-live="polite">{status}</p>}
        <div className="tw-publish-actions">
          <button type="button" className="tw-publish-primary" disabled={busy || chosen.length === 0} onClick={() => onDownload(chosen, background)}>
            {busy ? 'Making pictures...' : `Download ${chosen.length} ${chosen.length === 1 ? 'picture' : 'pictures'}`}
          </button>
        </div>
      </div>
    </div>
  )
}

export default PublishExportDialog
