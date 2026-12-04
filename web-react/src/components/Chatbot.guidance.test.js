import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

import Chatbot from './Chatbot';
import { UserContext } from './UserContext';

jest.mock('./SeasonalPatternsPopup', () => () => null);

const serverTurn = {
  reply: '<b>AAPL</b> historical evidence request.',
  actions: [{
    type: 'set_view',
    spec: {
      market: '2',
      symbol: 'AAPL',
      entry_date: '2026-08-17',
      days_out: 30,
    },
  }],
  suggestions: [{
    label: 'Judge reliability',
    prompt: "How reliable is AAPL's current seasonal pattern?",
  }],
  turn_id: 'turn-1',
};

const baseProps = {
  UITheme: 'light',
  symbol: 'AAPL',
  startDate: '2026-08-17',
  daysOut: 30,
  seasonalYears: 10,
  PEselected: 'cons',
  trimYear: 0,
  selectedSecurity: 'S&P 500 STOCKS',
  securityTypeList: [{ id: '2', value: 'S&P 500 STOCKS' }],
  viewerDataState: { status: 'idle', request_key: '' },
  opportunities: [],
  oppTableLength: 0,
  oppTableYears: 10,
  tradeDetailData: {},
  seasonalBarChartData: [],
  resourceObj: [],
};

const renderTara = (beginAction) => {
  const props = { ...baseProps, BeginTaraViewAction: beginAction };
  const view = render(
    <UserContext.Provider value={{ token: 'test-token', resourceObj: [] }}>
      <Chatbot {...props} />
    </UserContext.Provider>,
  );
  return {
    ...view,
    rerenderWithAction: (taraActionState) => view.rerender(
      <UserContext.Provider value={{ token: 'test-token', resourceObj: [] }}>
        <Chatbot {...props} taraActionState={taraActionState} />
      </UserContext.Provider>,
    ),
  };
};

beforeEach(() => {
  window.localStorage.clear();
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    json: async () => serverTurn,
  });
});
afterEach(() => {
  jest.restoreAllMocks();
});

test('guided questions stay closed until their button opens them, and the choice is remembered', () => {
  const view = renderTara(jest.fn());
  const ideas = screen.getByRole('button', { name: /show guided questions/i });
  expect(ideas).toHaveAttribute('aria-expanded', 'false');
  expect(screen.queryByTitle("Analyze AAPL's current seasonal pattern")).not.toBeInTheDocument();
  expect(screen.getByPlaceholderText(/ask tara about aapl/i)).toBeInTheDocument();

  fireEvent.click(ideas);
  expect(screen.getByRole('button', { name: /hide guided questions/i })).toHaveAttribute('aria-expanded', 'true');
  expect(screen.getByTitle("Analyze AAPL's current seasonal pattern")).toBeInTheDocument();

  view.unmount();
  renderTara(jest.fn());
  expect(screen.getByRole('button', { name: /hide guided questions/i })).toHaveAttribute('aria-expanded', 'true');
});

test('reveals server guidance only after the requested graph is verified', async () => {
  const beginAction = jest.fn().mockReturnValue({
    ok: true,
    transaction: {
      action_ids: ['action-1'],
      action_proofs: [],
      request_key: 'requested-view',
    },
  });
  const view = renderTara(beginAction);

  fireEvent.click(screen.getByRole('button', { name: /show guided questions/i }));
  fireEvent.click(screen.getByTitle("Analyze AAPL's current seasonal pattern"));
  await waitFor(() => expect(beginAction).toHaveBeenCalledTimes(1));

  expect(screen.queryByText('Judge reliability')).not.toBeInTheDocument();
  expect(screen.getByText('Tara is thinking...')).toBeInTheDocument();

  view.rerenderWithAction({
    action_ids: ['action-1'],
    status: 'succeeded',
    requested_spec: serverTurn.actions[0].spec,
    target: { symbol: 'AAPL' },
    requires_chart_data: true,
    observed_view: serverTurn.actions[0].spec,
    data_points: 20,
  });

  // A tapped card closes the panel (owner 2026-12-03); the new cards mark the button.
  fireEvent.click(await screen.findByRole('button', { name: /show new guided questions/i }));
  expect(await screen.findByText('Judge reliability')).toBeInTheDocument();
  expect(screen.getByText(/pattern and seasonal graph loaded/i)).toBeInTheDocument();
});

test('a tapped card closes the panel and new questions mark the button', async () => {
  const beginAction = jest.fn().mockReturnValue({
    ok: true,
    transaction: { action_ids: ['action-3'], action_proofs: [], request_key: 'requested-view' },
  });
  const view = renderTara(beginAction);
  fireEvent.click(screen.getByRole('button', { name: /show guided questions/i }));
  fireEvent.click(screen.getByTitle("Analyze AAPL's current seasonal pattern"));
  expect(screen.queryByRole('button', { name: /hide guided questions/i })).not.toBeInTheDocument();
  await waitFor(() => expect(beginAction).toHaveBeenCalledTimes(1));
  view.rerenderWithAction({
    action_ids: ['action-3'],
    status: 'succeeded',
    requested_spec: serverTurn.actions[0].spec,
    target: { symbol: 'AAPL' },
    requires_chart_data: true,
    observed_view: serverTurn.actions[0].spec,
    data_points: 20,
  });
  expect(await screen.findByRole('button', { name: /show new guided questions/i })).toBeInTheDocument();
  expect(screen.queryByText('Judge reliability')).not.toBeInTheDocument();
});

test('a failed graph load offers retry guidance instead of advancing', async () => {
  const beginAction = jest.fn().mockReturnValue({
    ok: true,
    transaction: {
      action_ids: ['action-2'],
      action_proofs: [],
      request_key: 'requested-view',
    },
  });
  const view = renderTara(beginAction);

  fireEvent.click(screen.getByRole('button', { name: /show guided questions/i }));
  fireEvent.click(screen.getByTitle("Analyze AAPL's current seasonal pattern"));
  await waitFor(() => expect(beginAction).toHaveBeenCalledTimes(1));

  view.rerenderWithAction({
    action_ids: ['action-2'],
    status: 'failed',
    reason: 'chart_load_timeout',
    requested_spec: serverTurn.actions[0].spec,
    target: { symbol: 'AAPL' },
    requires_chart_data: true,
    data_points: 0,
  });

  fireEvent.click(await screen.findByRole('button', { name: /show new guided questions/i }));
  expect(await screen.findByText('Try the question again')).toBeInTheDocument();
  expect(screen.queryByText('Judge reliability')).not.toBeInTheDocument();
  expect(screen.getByText(/I have not marked it as loaded/i)).toBeInTheDocument();
});

test('a green What-if button next to Send opens Ask a Question', () => {
  const open = jest.fn();
  render(
    <UserContext.Provider value={{ token: 'test-token', resourceObj: [] }}>
      <Chatbot {...baseProps} BeginTaraViewAction={jest.fn()} OpenStudyQuestion={open} />
    </UserContext.Provider>,
  );
  const button = screen.getByRole('button', { name: /Test a what-if/ });
  expect(button).toHaveTextContent('What-if');
  expect(button).toHaveStyle({ backgroundColor: '#6b3fc4', color: '#ffffff' });
  fireEvent.click(button);
  expect(open).toHaveBeenCalledWith('');
});

test('an answer with no suggestions keeps the starter cards, including Study SYMBOL', async () => {
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ reply: '<div>AAPL gained in 8 of the last 10 years.</div>', actions: [], turn_id: 'turn-9' }),
  });
  renderTara(jest.fn());
  fireEvent.click(screen.getByRole('button', { name: /show guided questions/i }));
  fireEvent.click(screen.getByTitle('When crude oil was down in November, what did XOM do in December?'));
  expect(await screen.findByText(/gained in 8 of the last 10 years/i)).toBeInTheDocument();
  // Same cards as before, so no "new ideas" dot.
  const ideas = screen.getByRole('button', { name: /^show guided questions/i });
  fireEvent.click(ideas);
  expect(screen.getByTitle("Analyze AAPL's current seasonal pattern")).toBeInTheDocument();
});

test('an answer with no chart loaded does not crash the cards', async () => {
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    json: async () => ({
      reply: '<b>I can help you:</b><br>&bull; Find opportunities',
      actions: [],
      turn_id: 'turn-null',
      suggestions: [{ label: 'Is this year normal?', prompt: 'Is this year normal for the S&P 500?' }],
    }),
  });
  render(
    <UserContext.Provider value={{ token: 'test-token', resourceObj: [] }}>
      <Chatbot {...baseProps} symbol="" BeginTaraViewAction={jest.fn()} />
    </UserContext.Provider>,
  );
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'what should I ask?' } });
  fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Enter', code: 'Enter' });
  expect(await screen.findByText(/I can help you/i)).toBeInTheDocument();
  expect(screen.queryByText(/Cannot read properties of null/i)).not.toBeInTheDocument();
});
