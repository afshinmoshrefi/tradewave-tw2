import React from 'react';

// Tara's "Add to <list>" card. Words come from the server as plain text and are drawn as
// text (never as HTML). The pattern is saved only by a click on Add; see
// taraPortfolioConfirm.js for the contract.
const TaraPortfolioConfirm = ({ card, compact, onAdd, onCancel }) => {
  if (!card || !card.token) return null;
  const open = card.status === 'ready' || card.status === 'saving';
  const saving = card.status === 'saving';
  return (
    <div
      className={compact ? 'tara-confirm tara-confirm-phone' : 'tara-confirm'}
      role="group"
      aria-label={card.title}
    >
      <div className="tara-confirm-title">{card.title}</div>
      {card.lines.map((line, index) => (
        <div key={index} className="tara-confirm-line">{line}</div>
      ))}
      {open && (
        <div className="tara-confirm-actions">
          <button
            type="button"
            className="tara-confirm-add"
            disabled={saving}
            onClick={(event) => { event.stopPropagation(); if (!saving) onAdd(card.token); }}
          >
            {saving ? 'Adding...' : 'Add'}
          </button>
          <button
            type="button"
            className="tara-confirm-cancel"
            disabled={saving}
            onClick={(event) => { event.stopPropagation(); if (!saving) onCancel(card.token); }}
          >
            Cancel
          </button>
        </div>
      )}
      {card.result && (
        <div
          className={card.status === 'done' ? 'tara-confirm-result' : 'tara-confirm-result tara-confirm-result-warn'}
          role="status"
        >
          {card.result}
        </div>
      )}
    </div>
  );
};

export default TaraPortfolioConfirm;
