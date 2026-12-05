import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

import Chatbot, { taraActionConfirmation, taraActionsRedrawBarChart, taraAnswerScrollTop } from './Chatbot';
import { UserContext } from './UserContext';

jest.mock('./SeasonalPatternsPopup', () => () => null);

const loadTurn = {
  reply: '<b>AAPL</b> loaded.',
  actions: [{ type: 'set_view', spec: { market: '2', symbol: 'AAPL', entry_date: '2026-08-17', days_out: 30 } }],
  suggestions: [],
  turn_id: 'turn-1',
};

const baseProps = {
  UITheme: 'dark', symbol: 'AAPL', startDate: '2026-08-17', daysOut: 30, seasonalYears: 10,
  PEselected: 'cons', trimYear: 0, selectedSecurity: 'S&P 500 STOCKS',
  securityTypeList: [{ id: '2', value: 'S&P 500 STOCKS' }],
  viewerDataState: { status: 'idle', request_key: '' }, opportunities: [], oppTableLength: 0,
  oppTableYears: 10, tradeDetailData: {}, seasonalBarChartData: [], resourceObj: [],
};

const renderTara = (props) => render(
  <UserContext.Provider value={{ token: 'test-token', resourceObj: [] }}>
    <Chatbot {...baseProps} {...props} />
  </UserContext.Provider>,
);

const ask = (text) => {
  fireEvent.change(screen.getByRole('textbox'), { target: { value: text } });
  fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Enter', code: 'Enter' });
};

const sentBody = () => JSON.parse(global.fetch.mock.calls[0][1].body);

beforeEach(() => {
  window.localStorage.clear();
  global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => loadTurn });
});
afterEach(() => jest.restoreAllMocks());

test('phone: tells the server the user is on a phone, with phone-sized text', async () => {
  renderTara({ compact: true, BeginTaraViewAction: jest.fn().mockResolvedValue({ ok: true }), chartTo: jest.fn() });
  const input = screen.getByRole('textbox');
  expect(input).toHaveAttribute('placeholder', 'Ask Tara...');
  expect(input.style.fontSize).toBe('16px'); // below 16px iOS zooms the page on focus
  ask('Show me AAPL');
  await waitFor(() => expect(global.fetch).toHaveBeenCalled());
  expect(sentBody().screen_context.device).toBe('phone');
});

test('desktop: device stays desktop', async () => {
  renderTara({ BeginTaraViewAction: jest.fn().mockResolvedValue({ ok: true }) });
  ask('Show me AAPL');
  await waitFor(() => expect(global.fetch).toHaveBeenCalled());
  expect(sentBody().screen_context.device).toBe('desktop');
});

test('phone: a pattern load brings the bar chart into view', async () => {
  const chartTo = jest.fn();
  renderTara({ compact: true, BeginTaraViewAction: jest.fn().mockResolvedValue({ ok: true }), chartTo });
  ask('Show me AAPL');
  await waitFor(() => expect(chartTo).toHaveBeenCalledWith('bar_chart'));
});

test('phone: a panel request is left to the layout, not forced to the bar chart', async () => {
  global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => ({
    ...loadTurn, actions: [{ type: 'set_view', spec: { bottom_slide: 'price_chart' } }],
  }) });
  const chartTo = jest.fn();
  const begin = jest.fn().mockResolvedValue({ ok: true });
  renderTara({ compact: true, BeginTaraViewAction: begin, chartTo });
  ask('Show the price chart');
  await waitFor(() => expect(begin).toHaveBeenCalled());
  expect(chartTo).not.toHaveBeenCalled();
});

// ---- Phone surface: the answer is shaped for a phone, and every action shows its result ----

const actionTurn = (spec, extra = {}) => ({
  reply: 'Done.', suggestions: [], turn_id: 'turn-1', ...extra,
  actions: spec ? [{ type: 'set_view', spec }] : [],
});
const serverReplies = (body) => {
  global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => body });
};
const transaction = { action_ids: ['a1'], action_proofs: [], request_key: 'k' };
const BAR_CHART_GUIDE = 'The Year-by-Year Bar Chart';   // BarChartPopup's title

test('phone: sends surface "phone" and the page the user is looking at', async () => {
  renderTara({
    compact: true, hasAIScores: true, swiper: { activeIndex: 2 }, chartTo: jest.fn(),
    BeginTaraViewAction: jest.fn().mockResolvedValue({ ok: true }),
  });
  ask('What am I looking at?');
  await waitFor(() => expect(global.fetch).toHaveBeenCalled());
  const body = sentBody();
  expect(body.surface).toBe('phone');
  expect(body.screen_context).toMatchObject({
    device: 'phone', phone_page: 'trade_detail', active_bottom_slide: 'wave_stats',
    ai_scores_available: true, opportunity_table_visible: false,
  });
});

test('desktop: the request carries no surface and no phone fields', async () => {
  renderTara({ hasAIScores: true, swiper: { activeIndex: 2 }, BeginTaraViewAction: jest.fn().mockResolvedValue({ ok: true }) });
  ask('What am I looking at?');
  await waitFor(() => expect(global.fetch).toHaveBeenCalled());
  const body = sentBody();
  expect(body).not.toHaveProperty('surface');
  expect(body.screen_context).not.toHaveProperty('phone_page');
  // Desktop on a scored market: four lower panels, AI Scores is index 2.
  expect(body.screen_context.ai_scores_available).toBe(true);
  expect(body.screen_context.active_bottom_slide).toBe('ai_scores');
  expect(body.screen_context.opportunity_table_visible).toBe(true);
});

test.each([
  ['a days change', { days_out: 45, entry_date: '2026-08-17' }],
  ['a years change', { years: 20 }],
  ['a cycle change', { pe_cycle: 'pe2' }],
  ['MFE on', { show_mfe: true }],
  ['MAE off', { show_mae: false }],
])('phone: %s brings the bar chart into view', async (_name, spec) => {
  serverReplies(actionTurn(spec));
  const chartTo = jest.fn();
  renderTara({ compact: true, chartTo, BeginTaraViewAction: jest.fn().mockResolvedValue({ ok: true }) });
  ask('change it');
  await waitFor(() => expect(chartTo).toHaveBeenCalledWith('bar_chart'));
});

test.each([
  ['a market switch', { market: '1' }],
  ['a list selection', { market: '2', published_list: 'Magnificent 7' }],
  ['a tooltip switch', { show_tooltips: true }],
])('phone: %s changes no chart, so the page the user is on stays put', async (_name, spec) => {
  serverReplies(actionTurn(spec));
  const chartTo = jest.fn();
  const begin = jest.fn().mockResolvedValue({ ok: true });
  renderTara({ compact: true, chartTo, BeginTaraViewAction: begin });
  ask('do it');
  await waitFor(() => expect(begin).toHaveBeenCalled());
  expect(chartTo).not.toHaveBeenCalled();
});

test('desktop: a "bar chart" question no longer opens the guide by itself (owner 2026-12-05)', async () => {
  serverReplies(actionTurn(null, { reply: 'Each bar is one year.' }));
  renderTara({});
  ask('show me the bar chart');
  expect(await screen.findByText('Each bar is one year.')).toBeInTheDocument();
  expect(screen.queryByText(BAR_CHART_GUIDE)).toBeNull();
});

test('phone: "show the bar chart" swipes to that page and opens no help window', async () => {
  serverReplies(actionTurn(null, { reply: '<b>Showing the bar chart.</b>', phone_page: 'bar_chart' }));
  const chartTo = jest.fn();
  renderTara({ compact: true, chartTo });
  ask('show me the bar chart');
  await waitFor(() => expect(chartTo).toHaveBeenCalledWith('bar_chart'));
  expect(await screen.findByText('Showing the bar chart.')).toBeInTheDocument();
  // "bar chart" is also a help-guide keyword; a page move must not cover the chart.
  expect(screen.queryByText(BAR_CHART_GUIDE)).toBeNull();
});

test('phone: a guide never opens by itself over the answer; its link opens it on a tap', async () => {
  // The answer carries the guide link AND the hidden trigger, exactly as the desktop prompt asks.
  const guideReply = 'Each bar is one year. Bar Chart guide: '
    + '<a href="#" data-action="open-barchart-popup">[open guide]</a>'
    + '<span data-action="open-barchart-popup" style="display:none"></span>';
  serverReplies(actionTurn(null, { reply: guideReply }));
  renderTara({ compact: true, chartTo: jest.fn() });
  ask('what is the bar chart?');            // also a help-guide keyword
  const link = await screen.findByText('[open guide]');
  expect(screen.queryByText(BAR_CHART_GUIDE)).toBeNull();
  fireEvent.click(link);
  expect(await screen.findByText(BAR_CHART_GUIDE)).toBeInTheDocument();
});

test('desktop: a guide opens only when its link is clicked (owner 2026-12-05)', async () => {
  serverReplies(actionTurn(null, { reply: 'Each bar is one year. <a href="#" data-action="open-barchart-popup">Open the Bar Chart guide</a>'
    + '<span data-action="open-barchart-popup" style="display:none"></span>' }));
  renderTara({});
  ask('explain this');
  const link = await screen.findByText('Open the Bar Chart guide');
  expect(screen.queryByText(BAR_CHART_GUIDE)).toBeNull();
  fireEvent.click(link);
  expect(await screen.findByText(BAR_CHART_GUIDE)).toBeInTheDocument();
});

test('phone: an unknown page name from the server is ignored', async () => {
  serverReplies(actionTurn(null, { reply: 'ok', phone_page: 'left_panel' }));
  const chartTo = jest.fn();
  renderTara({ compact: true, chartTo });
  ask('hello there');
  expect(await screen.findByText('ok')).toBeInTheDocument();
  expect(chartTo).not.toHaveBeenCalled();
});

test('desktop: a phone page in the answer does nothing', async () => {
  serverReplies(actionTurn(null, { reply: 'ok', phone_page: 'bar_chart' }));
  const chartTo = jest.fn();
  renderTara({ chartTo });
  ask('hello there');
  expect(await screen.findByText('ok')).toBeInTheDocument();
  expect(chartTo).not.toHaveBeenCalled();
});

test('phone: after a market switch Tara offers the table her sheet is covering', async () => {
  serverReplies(actionTurn({ market: '1' }, { reply: 'NASDAQ 100 is in the table.' }));
  const close = jest.fn();
  const props = {
    compact: true, chartTo: jest.fn(), SetTaraSheetOpen: close,
    BeginTaraViewAction: jest.fn().mockResolvedValue({ ok: true, transaction }),
  };
  const view = renderTara(props);
  ask('show the nasdaq 100');
  await waitFor(() => expect(props.BeginTaraViewAction).toHaveBeenCalled());
  view.rerender(
    <UserContext.Provider value={{ token: 'test-token', resourceObj: [] }}>
      <Chatbot {...baseProps} {...props} taraActionState={{
        action_ids: ['a1'], status: 'succeeded', requires_chart_data: false,
        requested_spec: { market: '1' }, target: { market: '1', symbol: '' },
      }} />
    </UserContext.Provider>,
  );
  expect(await screen.findByText(/Market switched\. The table is under this chat\./)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Show the table' }));
  expect(close).toHaveBeenCalledWith(false);
});

test('desktop: a market switch keeps its text and gets no table button', async () => {
  serverReplies(actionTurn({ market: '1' }, { reply: 'NASDAQ 100 is in the table.' }));
  const props = {
    SetTaraSheetOpen: jest.fn(),
    BeginTaraViewAction: jest.fn().mockResolvedValue({ ok: true, transaction }),
  };
  const view = renderTara(props);
  ask('show the nasdaq 100');
  await waitFor(() => expect(props.BeginTaraViewAction).toHaveBeenCalled());
  view.rerender(
    <UserContext.Provider value={{ token: 'test-token', resourceObj: [] }}>
      <Chatbot {...baseProps} {...props} taraActionState={{
        action_ids: ['a1'], status: 'succeeded', requires_chart_data: false,
        requested_spec: { market: '1' }, target: { market: '1', symbol: '' },
      }} />
    </UserContext.Provider>,
  );
  expect(await screen.findByText(/Market selection updated\./)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Show the table' })).toBeNull();
});

test('confirmation words on a sideways phone never say above or under (side panel)', () => {
  const loaded = { requires_chart_data: true, target: { symbol: 'AAPL' }, requested_spec: { symbol: 'AAPL' } };
  expect(taraActionConfirmation(loaded, true, true)).toBe('<b>AAPL</b> is on the chart.');
  expect(taraActionConfirmation({ requires_chart_data: true }, true, true)).toBe('It is on the chart.');
  expect(taraActionConfirmation({ requires_chart_data: false, requested_spec: { bottom_slide: 'price_chart' } }, true, true)).toBe('The chart is updated.');
  expect(taraActionConfirmation({ requires_chart_data: false, requested_spec: { market: '2', published_list: 'Mag 7' } }, true, true)).toBe('List selected in the table.');
  expect(taraActionConfirmation({ requires_chart_data: false, requested_spec: { market: '1' } }, true, true)).toBe('Market switched in the table.');
  // The side-panel flag means nothing on desktop.
  expect(taraActionConfirmation(loaded, false, true)).toBe('<b>AAPL</b> pattern and seasonal graph loaded in the Wave Viewer.');
});

test('confirmation words: phone points at the chart above, desktop text is unchanged', () => {
  const loaded = { requires_chart_data: true, target: { symbol: 'AAPL' }, requested_spec: { symbol: 'AAPL' } };
  expect(taraActionConfirmation(loaded, true)).toBe('<b>AAPL</b> is on the chart above.');
  expect(taraActionConfirmation(loaded, false)).toBe('<b>AAPL</b> pattern and seasonal graph loaded in the Wave Viewer.');
  const panel = { requires_chart_data: false, requested_spec: { bottom_slide: 'price_chart' } };
  expect(taraActionConfirmation(panel, true)).toBe('The chart above is updated.');
  expect(taraActionConfirmation(panel, false)).toBe('View settings updated.');
  const list = { requires_chart_data: false, requested_spec: { market: '2', published_list: 'Mag 7' } };
  expect(taraActionConfirmation(list, true)).toBe('List selected. The table is under this chat.');
  expect(taraActionConfirmation(list, false)).toBe('Securities list selected in the dropdown.');
  expect(taraActionConfirmation({ requires_chart_data: false, requested_spec: { market: '1' } }, false)).toBe('Market selection updated.');
});

test('only chart-redrawing actions count as bar chart changes', () => {
  expect(taraActionsRedrawBarChart([{ spec: { symbol: 'AAPL' } }])).toBe(true);
  expect(taraActionsRedrawBarChart([{ spec: { market: '1' } }, { spec: { show_mae: true } }])).toBe(true);
  expect(taraActionsRedrawBarChart([{ spec: { market: '1' } }])).toBe(false);
  expect(taraActionsRedrawBarChart([{ spec: { bottom_slide: 'price_chart' } }])).toBe(false);
  expect(taraActionsRedrawBarChart([{}, null])).toBe(false);
  expect(taraActionsRedrawBarChart(undefined)).toBe(false);
});

test('phone: suggestion cards wrap so none is cut off at the edge', async () => {
  serverReplies(actionTurn(null, { reply: 'ok', suggestions: [
    { label: 'Find seasonal ETFs', prompt: 'Show me bullish ETF patterns this time of year' },
    { label: 'Find seasonal stocks', prompt: 'Show me bullish S&P 500 stock patterns this time of year' },
  ] }));
  renderTara({ compact: true, chartTo: jest.fn() });
  ask('hello there');
  const cards = await screen.findByLabelText('Suggested questions for Tara');
  expect(cards.style.flexWrap).toBe('wrap');
  expect(cards.style.overflowX).toBe('');
  const card = screen.getByRole('button', { name: 'Find seasonal ETFs' });
  expect(card.style.whiteSpace).toBe('nowrap');
  expect(card.style.maxWidth).toBe('100%');
});

test('phone: a new answer is scrolled to its start, not past it', () => {
  // The answer starts 300px below the top of a chat box that is scrolled 120px down.
  expect(taraAnswerScrollTop(120, 500, 800)).toBe(414);
  // Already above the fold: scroll back up to it.
  expect(taraAnswerScrollTop(400, 500, 380)).toBe(274);
  expect(taraAnswerScrollTop(0, 500, 500)).toBe(0);
  expect(taraAnswerScrollTop(undefined, undefined, undefined)).toBe(0);
});

// ---- Phone lists: rows that load their exact pattern, and cards that fit the list ----

const ROW = { symbol: 'BRF-PA', market: '13', entry_date: '2026-12-06', days_out: 44, years: 10, pe_cycle: 'cons' };
const ROW_PROMPT = 'Analyze BRF-PA from Dec 6 to Jan 18 over the last 10 years';
const LIST_REPLY = 'Top setups entering now.<br>'
  + '<div class="tara-row tara-row-tap" data-tara-row="1" data-symbol="BRF-PA" data-market="13" '
  + 'data-entry="2026-12-06" data-days="44" data-pe="cons" data-years="10" '
  + `data-prompt="${ROW_PROMPT}" role="button" tabindex="0">`
  + '<span class="tara-row-top"><b>1. BRF-PA</b> long · Dec 6 – Jan 18 (44 days)</span>'
  + '<span class="tara-row-stats">10/10 yrs · avg +7.0% · Sharpe 4.31</span>'
  + '<span class="tara-row-market">Toronto Stocks</span></div>'
  + '<div class="tara-row-hint">Tap a row to load it on the chart above.</div>';
const LIST_TURN = {
  reply: LIST_REPLY, actions: [], turn_id: 'turn-1', suggestions_exact: true,
  suggestions: [
    { label: 'Load #1', prompt: ROW_PROMPT, row: ROW },
    { label: 'Compare top 3', prompt: 'Compare BRF-PA, FTS-PK and RGLD' },
    { label: 'Short setups', prompt: 'Show the best short setups entering now' },
  ],
};
const lastBody = () => JSON.parse(global.fetch.mock.calls[global.fetch.mock.calls.length - 1][1].body);

test('phone: tapping a list row sends its exact setup back to the server, not to the chart', async () => {
  serverReplies(LIST_TURN);
  const setters = { SetSymbol: jest.fn(), SetStartDate: jest.fn(), SetDaysOut: jest.fn(), SetSelectedSecurity: jest.fn() };
  const begin = jest.fn();
  renderTara({ compact: true, chartTo: jest.fn(), BeginTaraViewAction: begin, ...setters });
  ask("what's best today?");
  const stats = await screen.findByText('10/10 yrs · avg +7.0% · Sharpe 4.31');
  expect(screen.getByText('Tap a row to load it on the chart above.')).toBeInTheDocument();
  expect(lastBody()).not.toHaveProperty('row_load');
  fireEvent.click(stats);                                   // anywhere inside the row
  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
  const body = lastBody();
  expect(body.message).toBe(ROW_PROMPT);
  expect(body.row_load).toEqual(ROW);
  expect(body.surface).toBe('phone');
  // The tap itself changes nothing: only the server's signed action may load the chart.
  expect(begin).not.toHaveBeenCalled();
  Object.values(setters).forEach(setter => expect(setter).not.toHaveBeenCalled());
});

test('phone: list cards replace the "Study <loaded symbol>" card and "Load #1" carries its row', async () => {
  serverReplies(LIST_TURN);
  renderTara({ compact: true, chartTo: jest.fn() });
  ask("what's best today?");
  const load = await screen.findByRole('button', { name: 'Load #1' });
  expect(screen.getByRole('button', { name: 'Compare top 3' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Short setups' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Study AAPL' })).toBeNull();
  fireEvent.click(load);
  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
  expect(lastBody().row_load).toEqual(ROW);
  expect(lastBody().message).toBe(ROW_PROMPT);
});

test('a card without a row, and an ordinary answer, behave as before', async () => {
  serverReplies({ ...LIST_TURN, suggestions_exact: undefined, reply: 'ok' });
  renderTara({ compact: true, chartTo: jest.fn() });
  ask('hello there');
  // Without the exact flag the loaded symbol's Study card still comes first.
  expect(await screen.findByRole('button', { name: 'Study AAPL' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Compare top 3' }));
  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
  expect(lastBody()).not.toHaveProperty('row_load');
  expect(lastBody().message).toBe('Compare BRF-PA, FTS-PK and RGLD');
});

test('a malformed row on a card is dropped, the card still works as a plain question', async () => {
  serverReplies({ ...LIST_TURN, suggestions: [{ label: 'Load #1', prompt: ROW_PROMPT, row: { ...ROW, market: '99' } }] });
  renderTara({ compact: true, chartTo: jest.fn() });
  ask("what's best today?");
  fireEvent.click(await screen.findByRole('button', { name: 'Load #1' }));
  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
  expect(lastBody()).not.toHaveProperty('row_load');
  expect(lastBody().message).toBe(ROW_PROMPT);
});

// ---- Tables in a reply are for reading: a table row can never load the chart ----

test('a reply table renders as a table, and a row carrying chart data loads nothing', async () => {
  serverReplies({
    reply: '<b>Months for AAPL.</b><br>'
      + '<table><thead><tr><th>Month</th><th>Rose</th></tr></thead><tbody>'
      + '<tr data-rid="2" data-date="2026-01-05" data-tcsd="2025-12-20" data-symbol="EVIL" data-days="30" data-years="10" '
      + 'data-tara-row="1" data-market="2" data-entry="2026-01-05" data-pe="cons" data-prompt="Load EVIL" onclick="alert(1)">'
      + '<td data-rid="2" data-symbol="EVIL">Jul</td><td>18 of 21</td></tr></tbody></table>',
    actions: [], suggestions: [], turn_id: 'turn-1',
  });
  const setters = {
    SetSymbol: jest.fn(), SetStartDate: jest.fn(), SetDaysOut: jest.fn(), SetSelectedSecurity: jest.fn(),
    SetSeasonalYears: jest.fn(), SetTrendChartStartDate: jest.fn(), SetConsolidatedSeasonalData: jest.fn(),
    SetMonthsAndQtrs: jest.fn(), SetReportsDashVisible: jest.fn(), SetOpportunities: jest.fn(),
  };
  const begin = jest.fn();
  const chartTo = jest.fn();
  renderTara({ compact: true, chartTo, BeginTaraViewAction: begin, ...setters });
  ask('best month for AAPL?');
  const cell = await screen.findByText('18 of 21');
  const row = cell.closest('tr');
  expect(cell.closest('table')).not.toBeNull();
  expect(row.attributes).toHaveLength(0);                    // no data-*, no handler survived
  expect(screen.getByText('Jul').attributes).toHaveLength(0);
  fireEvent.click(cell);
  fireEvent.click(row);
  await new Promise(resolve => setTimeout(resolve, 50));
  expect(global.fetch).toHaveBeenCalledTimes(1);             // only the question itself
  expect(begin).not.toHaveBeenCalled();
  expect(chartTo).not.toHaveBeenCalled();
  Object.values(setters).forEach(setter => expect(setter).not.toHaveBeenCalled());
});

// ---- P2: history text, and keyboard activation of a list row ----

test('the history sent with the next question keeps list rows apart', async () => {
  serverReplies({ ...LIST_TURN, reply: LIST_REPLY
    + '<div class="tara-row"><span class="tara-row-top"><b>2. FTS-PK</b> long · Dec 5 – Jan 23 (50 days)</span>'
    + '<span class="tara-row-stats">10/10 yrs · avg +5.3% · Sharpe 4.20</span></div>' });
  renderTara({ compact: true, chartTo: jest.fn() });
  ask("what's best today?");
  await screen.findByText('10/10 yrs · avg +7.0% · Sharpe 4.31');
  ask('load the second one');
  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
  const previous = lastBody().history.find(turn => turn.role === 'assistant').content;
  expect(previous).toContain('1. BRF-PA long · Dec 6 – Jan 18 (44 days) 10/10 yrs · avg +7.0% · Sharpe 4.31 Toronto Stocks');
  expect(previous).toContain('\n2. FTS-PK long · Dec 5 – Jan 23 (50 days) 10/10 yrs · avg +5.3% · Sharpe 4.20');
  expect(previous).not.toMatch(/4\.31\d|days\)\d/);
  expect(previous).not.toMatch(/<[a-z]/i);
});

test.each([['Enter', 'Enter'], ['Space', ' ']])('phone: %s on a focused list row loads it like a tap', async (_name, key) => {
  serverReplies(LIST_TURN);
  renderTara({ compact: true, chartTo: jest.fn() });
  ask("what's best today?");
  await screen.findByText('10/10 yrs · avg +7.0% · Sharpe 4.31');
  const row = document.querySelector('[data-tara-row="1"]');
  expect(row).toHaveAttribute('role', 'button');
  expect(row).toHaveAttribute('tabindex', '0');
  fireEvent.keyDown(row, { key });
  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
  expect(lastBody().row_load).toEqual(ROW);
  expect(lastBody().message).toBe(ROW_PROMPT);
});

test('other keys on a list row, and Enter elsewhere in the chat, do nothing', async () => {
  serverReplies(LIST_TURN);
  renderTara({ compact: true, chartTo: jest.fn() });
  ask("what's best today?");
  const stats = await screen.findByText('10/10 yrs · avg +7.0% · Sharpe 4.31');
  const row = document.querySelector('[data-tara-row="1"]');
  fireEvent.keyDown(row, { key: 'Tab' });
  fireEvent.keyDown(row, { key: 'a' });
  fireEvent.keyDown(screen.getByText('Tap a row to load it on the chart above.'), { key: 'Enter' });
  expect(stats).toBeInTheDocument();
  expect(global.fetch).toHaveBeenCalledTimes(1);
});

// ---- Rotation: the page reloads, the conversation comes back (taraRotationHandoff.js) ----

describe('phone: conversation across a rotation reload', () => {
  const { holdRestoredTaraChat, consumeRestoredTaraChat, saveTaraForReload, takeTaraAfterReload } = require('./taraRotationHandoff');
  const storage = () => {
    const data = {};
    return { getItem: k => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); }, removeItem: (k) => { delete data[k]; } };
  };
  afterEach(() => { consumeRestoredTaraChat(); });

  test('the conversation on screen is what gets handed across, and it is shown again without a new greeting', async () => {
    serverReplies(actionTurn(null, { reply: 'AAPL finished up in 8 of 10 years.' }));
    const first = renderTara({ compact: true, chartTo: jest.fn() });
    ask('How strong is AAPL?');
    expect(await screen.findByText('AAPL finished up in 8 of 10 years.')).toBeInTheDocument();

    const store = storage();
    expect(saveTaraForReload({ userId: 'u-1', open: true }, store, 1000)).toBe(true);
    first.unmount();                                           // the page reloads

    const back = takeTaraAfterReload('u-1', store, 3000);
    expect(back.open).toBe(true);
    expect(back.chat.messages.map(m => m.role)).toEqual(['bot', 'user', 'bot']);
    expect(back.chat.history).toHaveLength(2);
    holdRestoredTaraChat(back.chat);

    global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => actionTurn(null, { reply: 'Second answer.' }) });
    renderTara({ compact: true, chartTo: jest.fn() });
    expect(screen.getByText('How strong is AAPL?')).toBeInTheDocument();
    expect(screen.getByText('AAPL finished up in 8 of 10 years.')).toBeInTheDocument();
    expect(screen.getAllByText(/Ask me anything/)).toHaveLength(1);   // one greeting, the old one
    // The next question carries the earlier turns, so Tara still knows the conversation.
    ask('And in election years?');
    await waitFor(() => expect(global.fetch).toHaveBeenCalled());
    const sent = JSON.parse(global.fetch.mock.calls[0][1].body);
    expect(JSON.stringify(sent)).toContain('How strong is AAPL?');
  });

  test('the pattern coming back from the URL does not wipe the restored conversation', () => {
    holdRestoredTaraChat({
      messages: [{ role: 'bot', text: 'Hi' }, { role: 'user', text: 'kept question' }, { role: 'bot', text: 'kept answer' }],
      history: [{ role: 'user', content: 'kept question' }, { role: 'assistant', content: 'kept answer' }],
      guided: [], patternKey: 'whatever-it-was',
    });
    // The reloaded app mounts with nothing loaded, then the market and the pattern arrive.
    const view = renderTara({ compact: true, symbol: '', startDate: '', chartTo: jest.fn() });
    const again = (props) => view.rerender(
      <UserContext.Provider value={{ token: 'test-token', resourceObj: [] }}>
        <Chatbot {...baseProps} compact chartTo={jest.fn()} {...props} />
      </UserContext.Provider>);
    again({ symbol: 'MSFT' });
    again({ symbol: 'AAPL' });
    expect(screen.getByText('kept question')).toBeInTheDocument();
    expect(screen.getByText('kept answer')).toBeInTheDocument();
  });

  test('desktop never takes a phone conversation', () => {
    holdRestoredTaraChat({ messages: [{ role: 'bot', text: 'phone only' }], history: [], guided: [], patternKey: '' });
    renderTara({});
    expect(screen.queryByText('phone only')).toBeNull();
    expect(consumeRestoredTaraChat()).not.toBeNull();          // still waiting for the phone sheet
  });
});

