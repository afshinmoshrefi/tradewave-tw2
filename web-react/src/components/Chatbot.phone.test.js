import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

import Chatbot from './Chatbot';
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
