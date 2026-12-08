import React, { useState } from 'react';
import { themeColors } from './Common';

// Tara "format A": 4 short colored-bar lines + disclaimer, rendered from the server's
// `reply_parts`. Every string is plain text and rendered as JSX text nodes (never innerHTML).

const BUTTON_KINDS = ['ask', 'cycle', 'study', 'popup'];
const MAX_BUTTONS = 3;
// Popup ids the Chatbot already handles (data-action ids); anything else is hidden.
export const KNOWN_POPUP_IDS = [
  'open-sharpe-popup', 'open-trend-popup', 'open-seasonal-popup', 'open-trendchart-popup',
  'open-barchart-popup', 'open-projection-popup', 'open-pecycle-popup', 'open-mfemae-popup',
  'open-twr-popup', 'open-watchlist-popup', 'open-opptable-popup', 'open-gettingstarted-popup',
  'open-daysout-popup', 'open-years-popup', 'open-filtering-popup', 'open-aiscores-popup', 'open-timingcheck-popup',
];
const PCT_RE = /([+-]?\d+(?:\.\d+)?%)/g;

const isStr = (v) => typeof v === 'string' && v.trim() !== '';

// Returns a normalized parts object, or null when the payload is not usable.
export const validateTaraParts = (parts) => {
  if (!parts || typeof parts !== 'object' || parts.format !== 'A') return null;
  if (!isStr(parts.lead)) return null;
  for (const key of ['facts', 'how', 'what_if', 'disclaimer']) {
    if (parts[key] != null && typeof parts[key] !== 'string') return null;
  }
  let rows = [];
  if (parts.rows != null) {
    if (!Array.isArray(parts.rows)) return null;
    for (const r of parts.rows) {
      if (!r || typeof r !== 'object' || !isStr(r.symbol)) return null;
      for (const k of ['avg', 'detail', 'prompt']) {
        if (r[k] != null && typeof r[k] !== 'string') return null;
      }
    }
    rows = parts.rows;
  }
  if (!isStr(parts.facts) && rows.length === 0) return null;
  let buttons = [];
  if (parts.buttons != null) {
    if (!Array.isArray(parts.buttons)) return null;
    buttons = parts.buttons.filter((b) => (
      b && typeof b === 'object' && BUTTON_KINDS.includes(b.kind) && isStr(b.label)
    )).slice(0, MAX_BUTTONS);
  }
  const shown = Number.isInteger(parts.rows_shown) && parts.rows_shown > 0 ? parts.rows_shown : rows.length;
  return {
    lead: parts.lead,
    facts: isStr(parts.facts) ? parts.facts : '',
    rows,
    rowsShown: Math.min(shown, rows.length),
    how: isStr(parts.how) ? parts.how : '',
    whatIf: isStr(parts.what_if) ? parts.what_if : '',
    disclaimer: isStr(parts.disclaimer) ? parts.disclaimer : '',
    buttons,
  };
};

// Bold signed percentages; everything else stays a text node.
const withBoldPercents = (text, boldStyle) => String(text).split(PCT_RE).map((piece, i) => (
  i % 2 === 1 ? <b key={i} style={boldStyle}>{piece}</b> : piece
));

const TaraFormatA = ({ parts, theme, isLoading, onAsk, onCycle, onStudy, onPopup }) => {
  const [expanded, setExpanded] = useState(false);
  const p = validateTaraParts(parts);
  if (!p) return null;
  const dark = theme === 'dark';
  const tc = themeColors(theme);
  const c = {
    lead: tc.text,
    facts: dark ? '#6aadff' : '#1a6bb5',
    factsBold: dark ? '#a9cfff' : '#0f4f8c',
    how: dark ? '#9a9aa6' : '#6b6b73',
    howBold: dark ? '#c4c4cc' : '#44444b',
    wif: dark ? '#b48cff' : '#6b3fc4',
    wifBold: dark ? '#d6c2ff' : '#4d2799',
    leadBold: tc.text,
  };
  const line = (cls, color, boldColor, children, extra) => (
    <div className={`tara-fa-line ${cls}`} style={{ borderLeftColor: color, color, ...extra }}>
      {children}
    </div>
  );
  const bold = (color) => ({ color });
  const hasMore = p.rows.length > p.rowsShown;
  const visibleRows = expanded ? p.rows : p.rows.slice(0, p.rowsShown);

  const buttons = p.buttons.filter((b) => (
    b.kind !== 'study' || typeof onStudy === 'function'
  )).filter((b) => (
    b.kind !== 'popup' || (KNOWN_POPUP_IDS.includes(b.popup || b.id) && typeof onPopup === 'function')
  )).filter((b) => (
    b.kind === 'ask' ? isStr(b.prompt) : b.kind === 'cycle' ? isStr(b.cycle) : b.kind === 'study' ? isStr(b.text) : true
  ));

  const click = (b) => {
    if (isLoading) return;
    if (b.kind === 'ask') onAsk && onAsk(b.prompt);
    else if (b.kind === 'cycle') onCycle && onCycle(b.cycle);
    else if (b.kind === 'study') onStudy && onStudy(b.text);
    else if (b.kind === 'popup') onPopup && onPopup(b.popup || b.id);
  };

  return (
    <div className="tara-fa" data-testid="tara-format-a">
      {line('lead', dark ? '#ffffff' : '#222222', c.leadBold, withBoldPercents(p.lead, bold(c.leadBold)), { fontWeight: 700, fontSize: '1.05em', color: c.lead })}
      {(p.facts || p.rows.length > 0) && line('num', c.facts, c.factsBold, (
        <>
          {p.facts && <div>{withBoldPercents(p.facts, bold(c.factsBold))}</div>}
          {p.rows.length > 0 && (
            <ul className="tara-fa-rows">
              {visibleRows.map((r, i) => {
                // A row with its own prompt loads that exact pattern with one tap: the
                // prompt is sent as a chat message, like the "Study <symbol>" button.
                const tap = isStr(r.prompt) && typeof onAsk === 'function';
                return (
                  <li
                    key={i}
                    className={tap ? 'tara-fa-row-tap' : undefined}
                    role={tap ? 'button' : undefined}
                    tabIndex={tap ? 0 : undefined}
                    aria-label={tap ? `Load ${r.symbol}` : undefined}
                    onClick={tap ? () => { if (!isLoading) onAsk(r.prompt); } : undefined}
                    onKeyDown={tap ? (event) => {
                      if (event.key !== 'Enter' && event.key !== ' ' && event.key !== 'Spacebar') return;
                      event.preventDefault();
                      if (!isLoading) onAsk(r.prompt);
                    } : undefined}
                  >
                    <b style={bold(c.factsBold)}>{r.symbol}</b>
                    {r.avg ? <> {withBoldPercents(r.avg, bold(c.factsBold))}</> : null}
                    {r.detail ? <span> - {r.detail}</span> : null}
                  </li>
                );
              })}
            </ul>
          )}
          {hasMore && !expanded && (
            <button
              type="button"
              className="tara-fa-pill tara-fa-more"
              style={{ color: c.facts, borderColor: c.facts }}
              onClick={() => setExpanded(true)}
            >
              {`Show all ${p.rows.length}`}
            </button>
          )}
        </>
      ))}
      {p.how && line('how', c.how, c.howBold, withBoldPercents(p.how, bold(c.howBold)))}
      {p.whatIf && line('wif', c.wif, c.wifBold, withBoldPercents(p.whatIf, bold(c.wifBold)))}
      {buttons.length > 0 && (
        <div className="tara-fa-btns">
          {buttons.map((b, i) => (
            <button
              key={i}
              type="button"
              className="tara-fa-pill"
              disabled={!!isLoading}
              onClick={() => click(b)}
              style={{ color: c.wif, borderColor: c.wif }}
            >
              {b.label}
            </button>
          ))}
        </div>
      )}
      {p.disclaimer && <div className="tara-fa-foot" style={{ color: c.how }}>{p.disclaimer}</div>}
    </div>
  );
};

export default TaraFormatA;
