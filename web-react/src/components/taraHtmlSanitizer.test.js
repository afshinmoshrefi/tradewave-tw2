import { sanitizeBotHtml } from './taraHtmlSanitizer';

const render = (html) => {
  const host = document.createElement('div');
  host.innerHTML = sanitizeBotHtml(html);
  return host;
};

// Every way a handler, style or script could survive in the parsed result.
const expectInert = (host) => {
  host.querySelectorAll('*').forEach((el) => {
    Array.from(el.attributes).forEach((attr) => {
      expect(attr.name.startsWith('on')).toBe(false);
      expect(attr.name).not.toBe('style');
      expect(attr.name).not.toBe('srcdoc');
      expect(attr.name).not.toBe('id');
      // eslint-disable-next-line no-script-url
      expect(attr.value.replace(/\s+/g, '').toLowerCase()).not.toContain('javascript:');
    });
  });
  expect(host.querySelector('script, style, iframe, img, svg, object, embed, form, input, link, meta, base')).toBeNull();
};

describe('sanitizeBotHtml: Tara answer tables', () => {
  const monthTable = '<b>For AAPL, July has been the strongest month.</b><br>'
    + '<table><thead><tr><th>Month</th><th>Rose</th><th>Average</th><th>Worst year</th></tr></thead>'
    + '<tbody><tr><td>Jul</td><td>18 of 21</td><td>+6.38%</td><td>2008 (-9.0%)</td></tr>'
    + '<tr><td>Apr</td><td>16 of 21</td><td>+3.93%</td><td>2016 (-14.9%)</td></tr></tbody></table>'
    + '<br><small>Past results, not a forecast.</small>';

  test('the month ranking keeps its rows and cells instead of one run-on string', () => {
    const host = render(monthTable);
    expect(host.querySelectorAll('table')).toHaveLength(1);
    expect(Array.from(host.querySelectorAll('thead th')).map(th => th.textContent))
      .toEqual(['Month', 'Rose', 'Average', 'Worst year']);
    const rows = host.querySelectorAll('tbody tr');
    expect(rows).toHaveLength(2);
    expect(Array.from(rows[0].children).map(td => td.textContent))
      .toEqual(['Jul', '18 of 21', '+6.38%', '2008 (-9.0%)']);
    expect(host.querySelector('small').textContent).toBe('Past results, not a forecast.');
    expect(host.querySelector('b').textContent).toContain('July has been the strongest month');
  });

  test('table tags keep only a plain class and a numeric colspan/rowspan', () => {
    const host = render(
      '<table class="tara-table x<y" id="t" border="1" style="position:fixed" onclick="alert(1)" data-rid="7">'
      + '<tr class="row" data-rid="3" onmouseover="alert(2)" bgcolor="red">'
      + '<td colspan="2" rowspan="3" width="900" background="javascript:alert(3)">A</td>'
      + '<td colspan="9999">B</td><td colspan="2;x">C</td></tr></table>'
    );
    const table = host.querySelector('table');
    expect(Array.from(table.attributes).map(a => `${a.name}=${a.value}`)).toEqual(['class=tara-table']);
    const tr = host.querySelector('tr');
    expect(Array.from(tr.attributes).map(a => `${a.name}=${a.value}`)).toEqual(['class=row']);
    const cells = host.querySelectorAll('td');
    expect(Array.from(cells[0].attributes).map(a => `${a.name}=${a.value}`)).toEqual(['colspan=2', 'rowspan=3']);
    expect(cells[1].attributes).toHaveLength(0);
    expect(cells[2].attributes).toHaveLength(0);
    expectInert(host);
  });
});

describe('sanitizeBotHtml: hostile markup', () => {
  const payloads = [
    '<table><tr><td onclick="alert(1)">x</td></tr></table>',
    '<table/onclick=alert(1)><tr/onmouseover=alert(1)><td/onpointerenter=alert(1)>x</td></tr></table>',
    '<td style="background:url(javascript:alert(1))">x</td>',
    '<table><tr><td><img src=x onerror=alert(1)></td></tr></table>',
    '<table><tr><td><script>alert(1)</script></td></tr></table>',
    '<scr<script></script>ipt>alert(1)</scr<script></script>ipt>',
    '<table><svg onload=alert(1)><td>x</td></svg></table>',
    '<td title="><img src=x onerror=alert(1)>">x</td>',
    '<th class="a" onfocus=alert(1) autofocus tabindex=0>x</th>',
    '<div/onclick=alert(1)>x</div>',
    '<div\nonclick\n=\nalert(1)>x</div>',
    '<span/style=position:fixed/onmouseover=alert(1)>x</span>',
    '<a href="javascript:alert(1)">x</a>',
    '<a href=" jAvA\tsCript:alert(1)">x</a>',
    '<a href="jav&#x61;script:alert(1)">x</a>',
    '<a href="&#106;avascript&colon;alert(1)">x</a>',
    '<a href="data:text/html,<script>alert(1)</script>">x</a>',
    '<a href=vbscript:msgbox(1)>x</a>',
    '<a href="https://tradewave.ai" onclick="alert(1)" style="color:red" id="chatbox">x</a>',
    '<iframe srcdoc="<script>alert(1)</script>"></iframe>',
    '<div><!-- --><scr<!-- -->ipt>alert(1)</script></div>',
    '<form action="https://evil.example"><input name="password"><button>Go</button></form>',
    '<base href="https://evil.example/"><link rel="stylesheet" href="https://evil.example/x.css">',
    '<math><mtext><table><mglyph><style><img src=x onerror=alert(1)>',
    '<div onclick="alert(1)"',
    '<<div onclick=alert(1)>x',
  ];

  test.each(payloads)('is inert: %s', (payload) => {
    const safe = sanitizeBotHtml(payload);
    expect(safe).not.toMatch(/<\s*(script|style|iframe|img|svg|object|embed|form|input|link|meta|base)\b/i);
    expectInert(render(payload));
  });

  test('an unsafe link is neutralised, a normal one is kept', () => {
    // eslint-disable-next-line no-script-url
    expect(render('<a href="javascript:alert(1)">x</a>').querySelector('a').getAttribute('href')).toBe('#');
    const ok = render('<a href="https://tradewave.ai/app/?o=abc&amp;x=1" target="_blank">open</a>').querySelector('a');
    expect(ok.getAttribute('href')).toBe('https://tradewave.ai/app/?o=abc&x=1');
    expect(ok.getAttribute('target')).toBe('_blank');
    expect(ok.getAttribute('rel')).toBe('noopener noreferrer');
    expect(render('<a href="/app/?o=abc">open</a>').querySelector('a').getAttribute('href')).toBe('/app/?o=abc');
  });

  test('non-strings give an empty string', () => {
    expect(sanitizeBotHtml(undefined)).toBe('');
    expect(sanitizeBotHtml(null)).toBe('');
    expect(sanitizeBotHtml({})).toBe('');
  });
});

describe('sanitizeBotHtml: the existing Tara vocabulary still renders', () => {
  test('analysis sections, action links and plain formatting survive', () => {
    const host = render(
      '<div class="tara-analysis"><div class="tara-analysis-section tara-analysis-lead"><b>Verdict</b>'
      + '<span class="tara-fa-good">8 of 10</span><br/><i>note</i></div>'
      + '<a href="#" data-action="open-twr-popup" data-cycle="pe2" style="color:red">TWR</a>'
      + '<a href="https://tradewave.ai/x" target="_blank" rel="noopener">link</a></div>'
    );
    expect(host.querySelector('.tara-analysis .tara-analysis-section.tara-analysis-lead b').textContent).toBe('Verdict');
    expect(host.querySelector('span.tara-fa-good').textContent).toBe('8 of 10');
    expect(host.querySelectorAll('br')).toHaveLength(1);
    const action = host.querySelector('[data-action]');
    expect(action.dataset.action).toBe('open-twr-popup');
    expect(action.dataset.cycle).toBe('pe2');
    expect(action.hasAttribute('style')).toBe(false);
    expect(host.querySelector('a[target="_blank"]').getAttribute('rel')).toBe('noopener');
  });

  test('a tappable list row keeps its setup, its role and its focus stop', () => {
    // The exact shape tara_phone_surface.phone_row_html writes.
    const host = render(
      '<div class="tara-row tara-row-tap" data-tara-row="1" data-symbol="NVDA" data-market="2" data-entry="2026-12-08" '
      + 'data-days="30" data-pe="cons" data-years="15" data-prompt="Load NVDA long Dec 8, 30 days, 15 years &quot;as listed&quot;" '
      + 'role="button" tabindex="0" onclick="alert(1)" style="position:fixed">'
      + '<span class="tara-row-top"><b>NVDA</b> long</span><span class="tara-row-stats">12 of 15</span></div>'
      + '<div tabindex="5">x</div>'
    );
    const row = host.querySelector('[data-tara-row]');
    expect(row.dataset).toMatchObject({
      taraRow: '1', symbol: 'NVDA', market: '2', entry: '2026-12-08', days: '30', pe: 'cons', years: '15',
      prompt: 'Load NVDA long Dec 8, 30 days, 15 years "as listed"',
    });
    expect(row.getAttribute('role')).toBe('button');
    expect(row.getAttribute('tabindex')).toBe('0');
    expect(row.className).toBe('tara-row tara-row-tap');
    expect(row.querySelector('.tara-row-top b').textContent).toBe('NVDA');
    expect(host.querySelector('[tabindex="5"]')).toBeNull();
    expectInert(host);
  });

  test('unknown tags are dropped but their text stays; a stray "<" is shown as text', () => {
    expect(sanitizeBotHtml('<p>Here it is</p><h1>Big</h1>')).toBe('Here it isBig');
    const host = render('Sharpe < 1 and <b>TWR</b> > 1.5');
    expect(host.textContent).toBe('Sharpe < 1 and TWR > 1.5');
    expect(host.querySelector('b').textContent).toBe('TWR');
  });
});
