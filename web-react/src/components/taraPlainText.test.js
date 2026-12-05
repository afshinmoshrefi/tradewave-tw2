import { botHtmlToPlainText } from './taraPlainText';

const row = (rank, symbol, top, stats, market) => (
  `<div class="tara-row tara-row-tap" data-tara-row="${rank}" data-symbol="${symbol}" role="button" tabindex="0">`
  + `<span class="tara-row-top"><b>${rank}. ${symbol}</b> ${top}</span>`
  + `<span class="tara-row-stats">${stats}</span>`
  + (market ? `<span class="tara-row-market">${market}</span>` : '')
  + '</div>'
);
const PHONE_LIST = 'Top 3 setups entering now.<br>'
  + row(1, 'BRF-PA', 'long · Dec 6 – Jan 18 (44 days)', '10/10 yrs · avg +7.0% · Sharpe 4.31', 'Toronto Stocks')
  + row(2, 'FTS-PK', 'long · Dec 5 – Jan 23 (50 days)', '10/10 yrs · avg +5.3% · Sharpe 4.20', 'Toronto Stocks')
  + '<div class="tara-row-hint">Tap a row to load it on the chart above.</div>';

test('a phone list keeps one row per line and never glues two numbers together', () => {
  const text = botHtmlToPlainText(PHONE_LIST);
  expect(text.split('\n')).toEqual([
    'Top 3 setups entering now.',
    '1. BRF-PA long · Dec 6 – Jan 18 (44 days) 10/10 yrs · avg +7.0% · Sharpe 4.31 Toronto Stocks',
    '2. FTS-PK long · Dec 5 – Jan 23 (50 days) 10/10 yrs · avg +5.3% · Sharpe 4.20 Toronto Stocks',
    'Tap a row to load it on the chart above.',
  ]);
  // The exact defects: "Sharpe 4.312. FTS-PK" and "(44 days)10/10 yrs".
  expect(text).not.toMatch(/4\.312\./);
  expect(text).not.toMatch(/days\)\d/);
});

test('desktop engine rows separated by <br> stay one per line', () => {
  const text = botHtmlToPlainText(
    'Ranked by Sharpe:<br>1. <b>BRF-PA</b> long - Dec 6 to Jan 18 (44 days); Sharpe 4.31'
    + '<br>2. <b>FTS-PK</b> long - Dec 5 to Jan 23 (50 days); Sharpe 4.20<br><br>Want me to pull one up?');
  expect(text).toBe(
    'Ranked by Sharpe:\n1. BRF-PA long - Dec 6 to Jan 18 (44 days); Sharpe 4.31'
    + '\n2. FTS-PK long - Dec 5 to Jan 23 (50 days); Sharpe 4.20\n\nWant me to pull one up?');
});

test('table rows become lines and cells are spaced', () => {
  const text = botHtmlToPlainText(
    '<table><thead><tr><th>Year</th><th>Return</th></tr></thead>'
    + '<tbody><tr><td>2024</td><td>+4.1%</td></tr><tr><td>2025</td><td>-2.0%</td></tr></tbody></table>Done.');
  expect(text.split('\n').filter(Boolean)).toEqual(['Year Return', '2024 +4.1%', '2025 -2.0%', 'Done.']);
});

test('format-A fallback blocks read as separate lines, with entities decoded', () => {
  const text = botHtmlToPlainText(
    '<div class="tara-a"><div class="tara-a-lead"><b>S&amp;P 500 rose in 57 of 76 Decembers.</b></div>'
    + '<div class="tara-a-facts">Average +1.5%.</div></div>');
  expect(text).toBe('S&P 500 rose in 57 of 76 Decembers.\nAverage +1.5%.');
});

test('inline formatting inside a sentence adds no space, and markup never survives', () => {
  expect(botHtmlToPlainText('<b>AAPL</b> rose in <span>8</span> of 10 years.')).toBe('AAPL rose in 8 of 10 years.');
  expect(botHtmlToPlainText('ok<script>alert(1)</script><img src=x onerror=alert(1)>')).toBe('ok');
  expect(botHtmlToPlainText(undefined)).toBe('');
});
