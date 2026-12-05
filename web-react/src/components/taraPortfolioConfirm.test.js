import {
  nextTaraListedRows,
  normalizeTaraListedRows,
  normalizeTaraPortfolioConfirm,
  taraPortfolioAddOutcome,
  TARA_SAVE_UNCONFIRMED,
} from './taraPortfolioConfirm';

const TOKEN = 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1In0.c2lnbmF0dXJl';
const CARD = { token: TOKEN, title: 'Add to Swing', lines: ['AAPL long · Dec 8 – Jan 6, 2027 (30 days)', '10 years · NASDAQ 100 Stocks'], expires_at: 1796485323 };

test('keeps the server card as plain text with a ready state', () => {
  expect(normalizeTaraPortfolioConfirm(CARD)).toEqual({
    token: TOKEN, title: 'Add to Swing', lines: CARD.lines, status: 'ready', result: '',
  });
  // Extra fields (a status the server did not mean, HTML, handlers) are not carried.
  const loose = normalizeTaraPortfolioConfirm({ ...CARD, status: 'done', result: 'Added', html: '<b>x</b>' });
  expect(loose.status).toBe('ready');
  expect(loose.result).toBe('');
  expect(loose.html).toBeUndefined();
});

test.each([
  ['nothing', null],
  ['a string', TOKEN],
  ['no token', { ...CARD, token: '' }],
  ['a token that is not a signed token', { ...CARD, token: 'javascript:alert(1)' }],
  ['a token with markup', { ...CARD, token: `${TOKEN}<script>` }],
  ['an oversized token', { ...CARD, token: `a.b.${'c'.repeat(5000)}` }],
  ['no title', { ...CARD, title: ' ' }],
  ['no lines', { ...CARD, lines: [] }],
  ['lines that are not text', { ...CARD, lines: [{ a: 1 }, 5] }],
])('makes no card from %s', (_name, raw) => {
  expect(normalizeTaraPortfolioConfirm(raw)).toBeNull();
});

test('long text is bounded', () => {
  const card = normalizeTaraPortfolioConfirm({ ...CARD, title: 'T'.repeat(500), lines: Array(9).fill('L'.repeat(500)) });
  expect(card.title).toHaveLength(140);
  expect(card.lines).toHaveLength(4);
  expect(card.lines[0]).toHaveLength(160);
});

test('listed rows keep their positions and only exact setups', () => {
  const row = { symbol: 'AAPL', market: '1', entry_date: '2026-12-01', days_out: 30, years: 10, pe_cycle: 'cons' };
  expect(normalizeTaraListedRows([row, null, { symbol: '<x>' }, { ...row, symbol: 'msft', extra: 1 }]))
    .toEqual([row, null, null, { ...row, symbol: 'MSFT' }]);
  expect(normalizeTaraListedRows('rows')).toEqual([]);
  expect(normalizeTaraListedRows(Array(30).fill(row))).toHaveLength(10);
});

test('the save answer decides what the card shows next', () => {
  expect(taraPortfolioAddOutcome({ ok: true, status: 'saved', saved: true, message: 'Added AAPL to Swing.' }))
    .toEqual({ status: 'done', result: 'Added AAPL to Swing.', saved: true });
  // Already there: finished, but nothing new was saved.
  expect(taraPortfolioAddOutcome({ ok: true, status: 'already_saved', saved: false, message: 'Already in Swing.' }))
    .toEqual({ status: 'done', result: 'Already in Swing.', saved: false });
  // A plan limit or an expired card ends the card; a transient failure can be tried again.
  expect(taraPortfolioAddOutcome({ ok: false, status: 'limit', message: 'Your plan keeps up to 5.' }).status).toBe('failed');
  expect(taraPortfolioAddOutcome({ ok: false, status: 'expired', message: 'That card has expired.' }).status).toBe('failed');
  expect(taraPortfolioAddOutcome({ ok: false, status: 'failed', message: 'Try again.' }).status).toBe('ready');
  expect(taraPortfolioAddOutcome({ ok: false, status: 'busy', message: 'Try again.' }).status).toBe('ready');
  // Anything unreadable is "not saved", never "saved".
  for (const junk of [null, undefined, 'ok', {}, { ok: 'true', saved: true }, { saved: true }]) {
    const outcome = taraPortfolioAddOutcome(junk);
    expect(outcome.saved).toBe(false);
    expect(outcome.status).toBe('failed');
  }
  // With no readable answer the card does not claim that nothing was saved.
  expect(taraPortfolioAddOutcome({}).result).toBe(TARA_SAVE_UNCONFIRMED);
  expect(TARA_SAVE_UNCONFIRMED.toLowerCase()).not.toContain('nothing was saved');
  // "Could not confirm" and "saved in another list" come from the server and end the card.
  expect(taraPortfolioAddOutcome({ ok: false, status: 'unconfirmed', message: 'I could not confirm the save.' }))
    .toEqual({ status: 'failed', result: 'I could not confirm the save.', saved: false });
  expect(taraPortfolioAddOutcome({ ok: true, status: 'saved_elsewhere', saved: true, message: 'Saved AAPL, but in main.' }))
    .toEqual({ status: 'done', result: 'Saved AAPL, but in main.', saved: true });
});

test('the remembered list is replaced, kept under an Add card, and cleared otherwise', () => {
  const row = { symbol: 'AAPL', market: '1', entry_date: '2026-12-01', days_out: 30, years: 10, pe_cycle: 'cons' };
  const old = [row, null];
  const fresh = [{ ...row, symbol: 'MSFT' }];
  expect(nextTaraListedRows(old, fresh, false)).toBe(fresh);
  expect(nextTaraListedRows(old, [], true)).toBe(old);      // the Add card answer
  expect(nextTaraListedRows(old, [], false)).toEqual([]);   // any other answer
  expect(nextTaraListedRows(old, [null, null], false)).toEqual([]);
  expect(nextTaraListedRows(undefined, undefined, true)).toEqual([]);
});
