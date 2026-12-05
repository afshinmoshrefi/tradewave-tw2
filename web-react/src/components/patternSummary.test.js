import { patternSummary } from './patternSummary';

const stats = { 'Trade Dir': 'short', 'Num Winners': '13', 'Num Losers': '7', 'Median Profit': '2.46%' };

test('summarises the loaded pattern from engine stats', () => {
  const s = patternSummary({ symbol: 'AAPL', startDate: '2026-12-08', daysOut: 30, stats });
  expect(s.text).toBe('Dec 8 – Jan 6 short: 13 of 20 yrs, median +2.46%');
  expect(s.spoken).toMatch(/AAPL short pattern Dec 8 to Jan 6 finished in its direction in 13 of 20 past years/);
});

test('long direction and negative median keep their signs', () => {
  const s = patternSummary({ symbol: 'X', startDate: '2026-03-02', daysOut: 1, stats: { ...stats, 'Trade Dir': 'long', 'Median Profit': '-1.5%' } });
  expect(s.text).toBe('Mar 2 – Mar 2 long: 13 of 20 yrs, median -1.50%');
});

test('missing or malformed numbers give no summary', () => {
  expect(patternSummary({ symbol: 'X', startDate: '2026-03-02', daysOut: 30, stats: {} })).toBeNull();
  expect(patternSummary({ symbol: 'X', startDate: 'bad', daysOut: 30, stats })).toBeNull();
  expect(patternSummary({ symbol: 'X', startDate: '2026-03-02', daysOut: 30, stats: { ...stats, 'Median Profit': 'n/a' } })).toBeNull();
  expect(patternSummary({ symbol: '', startDate: '2026-03-02', daysOut: 30, stats })).toBeNull();
});

test('no em-dash in the summary', () => {
  const s = patternSummary({ symbol: 'AAPL', startDate: '2026-12-08', daysOut: 30, stats });
  expect(s.text + s.spoken).not.toMatch(/—/);
});

test('shorter wordings keep every number, the direction and the word median', () => {
  const s = patternSummary({ symbol: 'AAPL', startDate: '2026-12-08', daysOut: 30, stats });
  expect(s.variants).toEqual([
    'Dec 8 – Jan 6 short: 13 of 20 yrs, median +2.46%',
    'Dec 8 – Jan 6 short: 13/20 yrs, median +2.46%',
    'Dec 8 – Jan 6 short 13/20, median +2.46%',
  ]);
  expect(s.variants[0]).toBe(s.text);
  s.variants.forEach((v, i) => { if (i) expect(v.length).toBeLessThan(s.variants[i - 1].length); });
});
