import { normalizeTaraRow, taraRowFromElement } from './taraListRows';

const ROW = { symbol: 'BRF-PA', market: '13', entry_date: '2026-12-06', days_out: 44, years: 10, pe_cycle: 'cons' };

test('keeps an exact setup and nothing else', () => {
  expect(normalizeTaraRow({ ...ROW, extra: 'x', direction: 'long' })).toEqual(ROW);
  expect(normalizeTaraRow({ ...ROW, days_out: '44', years: '10', market: 13, symbol: 'brf-pa' })).toEqual(ROW);
  // An election-cycle setup needs no lookback; a consecutive one does.
  expect(normalizeTaraRow({ ...ROW, pe_cycle: 'pe2', years: undefined }))
    .toEqual({ symbol: 'BRF-PA', market: '13', entry_date: '2026-12-06', days_out: 44, pe_cycle: 'pe2' });
  expect(normalizeTaraRow({ ...ROW, years: undefined })).toBeNull();
});

test.each([
  ['a bad symbol', { symbol: 'A B<script>' }],
  ['a removed market', { market: '14' }],
  ['an unknown market', { market: '99' }],
  ['a bad date', { entry_date: 'Dec 6' }],
  ['zero days', { days_out: 0 }],
  ['too many days', { days_out: 400 }],
  ['a fractional lookback', { years: 10.5 }],
  ['an unknown cycle', { pe_cycle: 'pe9' }],
])('rejects %s', (_name, change) => {
  expect(normalizeTaraRow({ ...ROW, ...change })).toBeNull();
});

test('rejects anything that is not a row object', () => {
  for (const value of [null, undefined, 'AAPL', 3, []]) expect(normalizeTaraRow(value)).toBeNull();
});

const rowElement = (attributes) => {
  const node = document.createElement('div');
  Object.entries(attributes).forEach(([name, value]) => node.setAttribute(name, value));
  node.innerHTML = '<span class="tara-row-top"><b>1. BRF-PA</b> long</span>';
  document.body.appendChild(node);
  return node;
};
const ATTRIBUTES = {
  'data-tara-row': '1', 'data-symbol': 'BRF-PA', 'data-market': '13', 'data-entry': '2026-12-06',
  'data-days': '44', 'data-years': '10', 'data-pe': 'cons',
  'data-prompt': 'Analyze BRF-PA from Dec 6 to Jan 18 over the last 10 years',
};

test('reads the row a tap landed in, from any child of it', () => {
  const node = rowElement(ATTRIBUTES);
  const expected = { row: ROW, prompt: 'Analyze BRF-PA from Dec 6 to Jan 18 over the last 10 years' };
  expect(taraRowFromElement(node)).toEqual(expected);
  expect(taraRowFromElement(node.querySelector('b'))).toEqual(expected);
});

test('a row that is not a load row, or is malformed, is not a tap target', () => {
  const { 'data-tara-row': _omit, ...plain } = ATTRIBUTES;
  expect(taraRowFromElement(rowElement(plain))).toBeNull();
  expect(taraRowFromElement(rowElement({ ...ATTRIBUTES, 'data-market': '99' }))).toBeNull();
  expect(taraRowFromElement(rowElement({ ...ATTRIBUTES, 'data-prompt': '' }))).toBeNull();
  expect(taraRowFromElement(null)).toBeNull();
});
