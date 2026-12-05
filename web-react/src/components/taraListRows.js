// A row of a list Tara showed, sent back to the server when the user taps it.
//
// The server writes each phone list row with its exact setup as data attributes
// (tara_phone_surface.phone_row_html) and puts the same setup on a suggestion card
// ("Load #1"). A tap never loads the chart from these values: they go back to
// /chatbot/chat as `row_load`, where the server validates them, runs the engine study
// and answers with the normal signed set_view action. This file only keeps malformed
// values from being sent at all.

const SYMBOL_RE = /^[A-Za-z0-9.^=-]{1,15}$/;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const VALID_MARKETS = new Set(
  Array.from({ length: 17 }, (_, i) => String(i)).filter(id => id !== '14' && id !== '15')
);
const VALID_PE = new Set(['cons', 'pe0', 'pe1', 'pe2', 'pe3']);

const wholeNumber = (value) => {
  if (typeof value === 'number') return Number.isInteger(value) ? value : NaN;
  return typeof value === 'string' && /^\d{1,3}$/.test(value) ? Number(value) : NaN;
};

// Returns { symbol, market, entry_date, days_out, pe_cycle, years? } or null.
export const normalizeTaraRow = (raw) => {
  if (!raw || typeof raw !== 'object') return null;
  const symbol = typeof raw.symbol === 'string' ? raw.symbol.trim().toUpperCase() : '';
  const market = raw.market == null ? '' : String(raw.market);
  const entry = typeof raw.entry_date === 'string' ? raw.entry_date : '';
  const days = wholeNumber(raw.days_out);
  const cycle = raw.pe_cycle == null || raw.pe_cycle === '' ? 'cons' : String(raw.pe_cycle).toLowerCase();
  if (!SYMBOL_RE.test(symbol) || !VALID_MARKETS.has(market) || !DATE_RE.test(entry)) return null;
  if (!(days >= 1 && days <= 367) || !VALID_PE.has(cycle)) return null;
  const row = { symbol, market, entry_date: entry, days_out: days, pe_cycle: cycle };
  if (raw.years != null && raw.years !== '') {
    const years = wholeNumber(raw.years);
    if (!(years >= 1 && years <= 99)) return null;
    row.years = years;
  } else if (cycle === 'cons') {
    return null;            // a consecutive-years setup is not exact without its lookback
  }
  return row;
};

// The tapped element (or one of its children) -> { row, prompt } or null.
export const taraRowFromElement = (element) => {
  const node = element && typeof element.closest === 'function'
    ? element.closest('[data-tara-row]')
    : null;
  if (!node || !node.dataset) return null;
  const data = node.dataset;
  const row = normalizeTaraRow({
    symbol: data.symbol, market: data.market, entry_date: data.entry,
    days_out: data.days, years: data.years, pe_cycle: data.pe,
  });
  const prompt = typeof data.prompt === 'string' ? data.prompt.trim().slice(0, 240) : '';
  return row && prompt ? { row, prompt } : null;
};
