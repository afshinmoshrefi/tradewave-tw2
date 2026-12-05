import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

import Chatbot from './Chatbot';
import { UserContext } from './UserContext';
import { TARA_SAVE_CANCELLED, TARA_SAVE_UNCONFIRMED } from './taraPortfolioConfirm';

jest.mock('./SeasonalPatternsPopup', () => () => null);

const TOKEN = 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1In0.c2lnbmF0dXJl';
const CARD = { token: TOKEN, title: 'Add to Swing', lines: ['AAPL long · Dec 8 – Jan 6, 2027 (30 days)', '10 years · NASDAQ 100 Stocks'], expires_at: 1796485323 };
const ROWS = [
  { symbol: 'AAPL', market: '1', entry_date: '2026-12-01', days_out: 30, years: 10, pe_cycle: 'cons' },
  { symbol: 'MSFT', market: '1', entry_date: '2026-12-04', days_out: 20, years: 10, pe_cycle: 'cons' },
];

const baseProps = {
  UITheme: 'dark', symbol: 'AAPL', startDate: '2026-12-08', daysOut: 30, seasonalYears: 10,
  PEselected: 'cons', trimYear: 0, selectedSecurity: 'NASDAQ 100 STOCKS',
  securityTypeList: [{ id: '1', value: 'NASDAQ 100 STOCKS' }],
  viewerDataState: { status: 'idle', request_key: '' }, opportunities: [], oppTableLength: 0,
  oppTableYears: 10, tradeDetailData: {}, seasonalBarChartData: [], resourceObj: [],
  selectedPortfolio: 'Swing', numReportsCreated: 3,
};

const renderTara = (props) => render(
  <UserContext.Provider value={{ token: 'session-token', resourceObj: [] }}>
    <Chatbot {...baseProps} {...props} />
  </UserContext.Provider>,
);

const ask = (text) => {
  fireEvent.change(screen.getByRole('textbox'), { target: { value: text } });
  fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Enter', code: 'Enter' });
};

const answers = (...bodies) => {
  const fetchMock = jest.fn();
  bodies.forEach(body => fetchMock.mockResolvedValueOnce({ ok: true, json: async () => body }));
  global.fetch = fetchMock;
  return fetchMock;
};
const callsTo = (path) => global.fetch.mock.calls.filter(call => String(call[0]).endsWith(path));
const bodyOf = (call) => JSON.parse(call[1].body);

const cardTurn = {
  reply: 'Here is the exact pattern. Press <b>Add</b> to save it to <b>Swing</b>. Nothing is saved until you do.',
  actions: [], suggestions: [], suggestions_exact: true, turn_id: 'turn-1', portfolio_confirm: CARD,
};

beforeEach(() => { window.localStorage.clear(); });
afterEach(() => jest.restoreAllMocks());

test('the chat sends the current portfolio, and no listed rows before a list was shown', async () => {
  answers(cardTurn);
  renderTara();
  ask('save this');
  await waitFor(() => expect(callsTo('/chatbot/chat')).toHaveLength(1));
  const sent = bodyOf(callsTo('/chatbot/chat')[0]);
  expect(sent.current_portfolio).toBe('Swing');
  expect(sent.listed_rows).toBeUndefined();
});

test('the Add card shows the exact pattern and saves nothing until Add is pressed', async () => {
  const setCount = jest.fn();
  const setReports = jest.fn();
  answers(cardTurn, { ok: true, status: 'saved', saved: true, message: 'Added AAPL long, Dec 8 to Jan 6 (30 days, 10 years) to Swing.' });
  renderTara({ SetNumReportsCreated: setCount, SetReportsList: setReports });
  ask('save this');
  const card = await screen.findByRole('group', { name: 'Add to Swing' });
  expect(card).toHaveTextContent('AAPL long · Dec 8 – Jan 6, 2027 (30 days)');
  expect(card).toHaveTextContent('10 years · NASDAQ 100 Stocks');
  // Showing the card called nothing but the chat.
  expect(callsTo('/chatbot/portfolio_add')).toHaveLength(0);
  expect(setCount).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole('button', { name: 'Add' }));
  await waitFor(() => expect(callsTo('/chatbot/portfolio_add')).toHaveLength(1));
  // Only the session token and the signed confirm go back: no pattern fields.
  expect(bodyOf(callsTo('/chatbot/portfolio_add')[0])).toEqual({ token: 'session-token', confirm: TOKEN });
  expect(await screen.findByText(/Added AAPL long, Dec 8 to Jan 6/)).toBeInTheDocument();
  // Finished: the buttons are gone, and the app's saved count and list follow the save.
  expect(screen.queryByRole('button', { name: 'Add' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument();
  expect(setCount).toHaveBeenCalledWith(4);
  expect(setReports).toHaveBeenCalledWith([]);
});

test('Cancel saves nothing and spends the card on the server', async () => {
  const setCount = jest.fn();
  answers(cardTurn, { ok: true, status: 'cancelled', saved: false, message: 'Cancelled. Nothing was saved.' });
  renderTara({ SetNumReportsCreated: setCount });
  ask('save this');
  await screen.findByRole('group', { name: 'Add to Swing' });
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
  expect(await screen.findByText(TARA_SAVE_CANCELLED)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Add' })).not.toBeInTheDocument();
  // One call, and it is a cancel: the signed confirm is spent, nothing is saved.
  await waitFor(() => expect(callsTo('/chatbot/portfolio_add')).toHaveLength(1));
  expect(bodyOf(callsTo('/chatbot/portfolio_add')[0])).toEqual({ token: 'session-token', confirm: TOKEN, cancel: true });
  expect(setCount).not.toHaveBeenCalled();
});

test('Cancel still shows cancelled when the server cannot be reached', async () => {
  const fetchMock = answers(cardTurn);
  fetchMock.mockRejectedValueOnce(new Error('offline'));
  renderTara();
  ask('save this');
  await screen.findByRole('group', { name: 'Add to Swing' });
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
  expect(await screen.findByText(TARA_SAVE_CANCELLED)).toBeInTheDocument();
  expect(screen.queryByText(TARA_SAVE_UNCONFIRMED)).not.toBeInTheDocument();
});

test('a plan limit is shown as not saved and the count does not move', async () => {
  const setCount = jest.fn();
  answers(cardTurn, { ok: false, status: 'limit', message: 'Your plan keeps up to 5 saved patterns and you have 5, so nothing was added.' });
  renderTara({ SetNumReportsCreated: setCount });
  ask('save this');
  await screen.findByRole('group', { name: 'Add to Swing' });
  fireEvent.click(screen.getByRole('button', { name: 'Add' }));
  expect(await screen.findByText(/Your plan keeps up to 5 saved patterns/)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Add' })).not.toBeInTheDocument();
  expect(setCount).not.toHaveBeenCalled();
});

test('a request with no answer never says that nothing was saved', async () => {
  const fetchMock = answers(cardTurn);
  fetchMock.mockRejectedValueOnce(new Error('offline'));
  renderTara();
  ask('save this');
  await screen.findByRole('group', { name: 'Add to Swing' });
  fireEvent.click(screen.getByRole('button', { name: 'Add' }));
  expect(await screen.findByText(TARA_SAVE_UNCONFIRMED)).toBeInTheDocument();
  expect(screen.queryByText(/nothing was saved/i)).not.toBeInTheDocument();
  // A second tap is safe (the server never writes a second copy), so the card stays open.
  expect(screen.getByRole('button', { name: 'Add' })).toBeEnabled();
});

test('a server "could not confirm" closes the card with that message', async () => {
  const setCount = jest.fn();
  answers(cardTurn, { ok: false, status: 'unconfirmed', message: TARA_SAVE_UNCONFIRMED });
  renderTara({ SetNumReportsCreated: setCount });
  ask('save this');
  await screen.findByRole('group', { name: 'Add to Swing' });
  fireEvent.click(screen.getByRole('button', { name: 'Add' }));
  expect(await screen.findByText(TARA_SAVE_UNCONFIRMED)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Add' })).not.toBeInTheDocument();
  expect(setCount).not.toHaveBeenCalled();
});

test('reply markup alone can neither draw an Add card nor start a save', async () => {
  answers({
    reply: 'Saved! <div class="tara-confirm" data-tara-save="' + TOKEN + '" data-confirm="' + TOKEN + '">'
      + '<button class="tara-confirm-add" onclick="fetch(\'/chatbot/portfolio_add\')">Add</button>'
      + '<a href="/chatbot/portfolio_add" data-action="portfolio_add">Add</a>'
      + '<img src=x onerror="fetch(\'/chatbot/portfolio_add\')"></div>',
    actions: [], suggestions: [], turn_id: 'turn-2',
  });
  renderTara();
  ask('save this');
  await screen.findByText(/Saved!/);
  expect(screen.queryByRole('group', { name: /Add to/ })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Add' })).not.toBeInTheDocument();
  expect(document.querySelector('#chatbox button.tara-confirm-add')).toBeNull();
  expect(document.querySelector('#chatbox img')).toBeNull();
  // Clicking whatever text survived starts nothing.
  document.querySelectorAll('#chatbox .tara-message-body *').forEach(node => fireEvent.click(node));
  expect(callsTo('/chatbot/portfolio_add')).toHaveLength(0);
});

test('a malformed card from the server is not drawn', async () => {
  answers({ ...cardTurn, portfolio_confirm: { ...CARD, token: 'not a token' } });
  renderTara();
  ask('save this');
  await screen.findByText(/Here is the exact pattern/);
  expect(screen.queryByRole('button', { name: 'Add' })).not.toBeInTheDocument();
});

test('the rows of the last list go back with the next message', async () => {
  answers(
    { reply: '<b>Swing</b>: 2 saved patterns.<br>1. <b>AAPL</b> long<br>2. <b>MSFT</b> short', actions: [], suggestions: [], turn_id: 't1', listed_rows: ROWS },
    cardTurn,
  );
  renderTara();
  ask("what's in my Swing list?");
  await screen.findByText(/2 saved patterns/);
  ask('add the second one to my main list');
  await waitFor(() => expect(callsTo('/chatbot/chat')).toHaveLength(2));
  expect(bodyOf(callsTo('/chatbot/chat')[1]).listed_rows).toEqual(ROWS);
});

test('the remembered list survives an Add card and is cleared by any other answer', async () => {
  answers(
    { reply: '<b>Swing</b>: 2 saved patterns.', actions: [], suggestions: [], turn_id: 't1', listed_rows: ROWS },
    cardTurn,                                                   // "add the second one": keeps the list
    { reply: 'AAPL rose in 8 of 10 years.', actions: [], suggestions: [], turn_id: 't3' },   // unrelated
    { reply: 'I do not have a list to pick from here.', actions: [], suggestions: [], turn_id: 't4' },
    { reply: 'ok', actions: [], suggestions: [], turn_id: 't5' },
  );
  renderTara();
  ask("what's in my Swing list?");
  await screen.findByText(/2 saved patterns/);
  ask('add the second one to my main list');
  await screen.findByRole('group', { name: 'Add to Swing' });
  ask('how did AAPL do?');
  await screen.findByText(/AAPL rose in 8 of 10 years/);
  expect(bodyOf(callsTo('/chatbot/chat')[2]).listed_rows).toEqual(ROWS);     // still there after the card
  ask('add the third one');
  await screen.findByText(/I do not have a list to pick from here/);
  expect(bodyOf(callsTo('/chatbot/chat')[3]).listed_rows).toBeUndefined();   // cleared by the AAPL answer
});

test('phone: the same card, with the surface flag on the request', async () => {
  answers(cardTurn);
  renderTara({ compact: true, chartTo: jest.fn() });
  ask('save this');
  const card = await screen.findByRole('group', { name: 'Add to Swing' });
  expect(card).toHaveClass('tara-confirm-phone');
  expect(bodyOf(callsTo('/chatbot/chat')[0]).surface).toBe('phone');
  expect(screen.getByRole('button', { name: 'Add' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
});
