import React, { useEffect, useRef } from 'react';
import { BsXLg } from 'react-icons/bs';
import { phoneHelpFor } from './phoneHelpContent';
import './styles/PhoneChartHelp.css';
import { openWhatsNew } from './whatsNew';

// Bottom sheet that explains the phone swipe page the user is on.
// Replaces the desktop help panel on phones; the video guides stay one tap away.
// `landscape` picks the wording for a phone held sideways (phoneHelpContent.js).
const PhoneChartHelp = ({ slide, theme, onClose, onOpenVideos, landscape = false }) => {
  const help = phoneHelpFor(slide, { landscape });
  const closeRef = useRef(null);

  useEffect(() => {
    if (closeRef.current) closeRef.current.focus();
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  if (!help) return null;
  const light = theme === 'light';

  return (
    <div className="phone-help-backdrop" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div
        className={'phone-help-sheet' + (light ? ' phone-help-sheet--light' : '')}
        role="dialog"
        aria-modal="true"
        aria-labelledby="phone-help-title"
      >
        <div className="phone-help-head">
          <h2 id="phone-help-title" className="phone-help-title">{help.title}</h2>
          <button ref={closeRef} type="button" className="phone-help-close" aria-label="Close help" onClick={onClose}>
            <BsXLg size={16} aria-hidden="true" />
          </button>
        </div>
        <div className="phone-help-body">
          <h3 className="phone-help-h">What You Are Looking At</h3>
          {help.what.map((t) => <p key={t}>{t}</p>)}
          {help.terms && (
            <dl className="phone-help-terms">
              {help.terms.map(([term, def]) => (
                <div key={term} className="phone-help-term">
                  <dt>{term}</dt>
                  <dd>{def}</dd>
                </div>
              ))}
            </dl>
          )}
          <h3 className="phone-help-h">Why It Helps You</h3>
          <p>{help.why}</p>
          {help.how && help.how.length > 0 && (
            <>
              <h3 className="phone-help-h">How To Use It</h3>
              <ul>{help.how.map((t) => <li key={t}>{t}</li>)}</ul>
            </>
          )}
          {help.note && <p className="phone-help-note">{help.note}</p>}
        </div>
        <div className="phone-help-foot">
          {onOpenVideos && (
            <button type="button" className="phone-help-videos" onClick={onOpenVideos}>Intro Video</button>
          )}
          {/* Release notes (owner 2026-12-11): the window that opens after sign-in. */}
          <button type="button" className="phone-help-videos" onClick={() => { onClose(); openWhatsNew() }}>What's New</button>
          <button type="button" className="phone-help-done" onClick={onClose}>Got It</button>
        </div>
      </div>
    </div>
  );
};

export default PhoneChartHelp;
