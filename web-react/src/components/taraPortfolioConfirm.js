// Tara's "Add to <list>" card: the data side.
//
// When the user asks Tara to save a pattern ("save this", "add the second one to my
// Swing list"), the server does NOT save. It answers with `portfolio_confirm`: a signed,
// short-lived token for one exact pattern and one list, plus the words for the card.
// The chat draws the card from that field only (TaraPortfolioConfirm.js). Nothing in the
// reply HTML can make a card or start a save: the only call to /chatbot/portfolio_add is
// the Add button's own click handler, and the server verifies the token (this user, this
// pattern, this list, not expired) before it saves through the app's own route.

import { normalizeTaraRow } from './taraListRows';

const TOKEN_RE = /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/;
export const TARA_LISTED_ROWS_MAX = 10;
// No readable answer came back (the network dropped, a gateway error): the server may or
// may not have saved, so the card never says "nothing was saved" on its own authority.
export const TARA_SAVE_UNCONFIRMED = 'I could not confirm the save. Check the Portfolio Manager before trying again.';
export const TARA_SAVE_CANCELLED = 'Cancelled. Nothing was saved.';
// Server answers after which the same card may be tried again (nothing was written and
// the server released the card).
const RETRYABLE = new Set(['failed', 'busy']);

// The server's card -> { token, title, lines, status: 'ready', result: '' } or null.
export const normalizeTaraPortfolioConfirm = (raw) => {
  if (!raw || typeof raw !== 'object') return null;
  const token = typeof raw.token === 'string' && raw.token.length <= 4096 && TOKEN_RE.test(raw.token)
    ? raw.token : '';
  const title = typeof raw.title === 'string' ? raw.title.trim().slice(0, 140) : '';
  const lines = Array.isArray(raw.lines)
    ? raw.lines.filter(line => typeof line === 'string' && line.trim()).slice(0, 4)
      .map(line => line.trim().slice(0, 160))
    : [];
  if (!token || !title || lines.length === 0) return null;
  return { token, title, lines, status: 'ready', result: '' };
};

// The rows of the list an answer showed, in order (an unusable row stays as null so
// "the second one" still counts the rows the user sees). Sent back with the next message.
export const normalizeTaraListedRows = (raw) => (
  Array.isArray(raw) ? raw.slice(0, TARA_LISTED_ROWS_MAX).map(row => normalizeTaraRow(row)) : []
);

// The remembered list after an answer: a new list replaces it; an Add card keeps it (so
// "now add the third one" still works); any other answer clears it, so "the second one"
// never reaches back past an unrelated answer to an old list.
export const nextTaraListedRows = (previous, listedRows, hasConfirmCard) => {
  if (Array.isArray(listedRows) && listedRows.some(Boolean)) return listedRows;
  return hasConfirmCard && Array.isArray(previous) ? previous : [];
};

// The answer of /chatbot/portfolio_add -> what the card shows next.
// { status: 'done' | 'failed' | 'ready', result: text, saved: bool }
export const taraPortfolioAddOutcome = (data) => {
  const body = data && typeof data === 'object' ? data : {};
  const message = typeof body.message === 'string' && body.message.trim()
    ? body.message.trim().slice(0, 400) : TARA_SAVE_UNCONFIRMED;
  if (body.ok === true) return { status: 'done', result: message, saved: body.saved === true };
  return { status: RETRYABLE.has(body.status) ? 'ready' : 'failed', result: message, saved: false };
};
