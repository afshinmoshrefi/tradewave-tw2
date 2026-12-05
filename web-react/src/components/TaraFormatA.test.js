import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';

import Chatbot from './Chatbot';
import TaraFormatA, { validateTaraParts } from './TaraFormatA';
import { UserContext } from './UserContext';

jest.mock('./SeasonalPatternsPopup', () => () => null);

const CL = {
  format: 'A',
  lead: 'CL gained in 11 of the last 20 Decembers (2006–2025). The record is mixed.',
  facts: 'Average winning year: +6.16%. Average losing year: -7.80%. Average of all years: -0.12%.',
  how: 'Read the bars as one December per year.',
  what_if: 'If you had held CL every December, the worst year was -22.80% (2014) and -34.25% (2008).',
  buttons: [
    { kind: 'study', label: 'After a down November', text: 'When CL was down in November, what did CL do in December?' },
    { kind: 'cycle', label: 'Only midterm years', cycle: 'pe2' },
    { kind: 'ask', label: 'Open Trend Chart', prompt: 'open the Trend Chart' },
  ],
  disclaimer: 'Past results, before costs and taxes. Not a forecast.',
};

const renderA = (parts, handlers = {}, extra = {}) => render(
  <TaraFormatA parts={parts} theme="dark" isLoading={false} {...handlers} {...extra} />,
);

test('renders lead, facts, how, what-if lines and the disclaimer', () => {
  renderA(CL, { onStudy: jest.fn() });
  expect(screen.getByText(/CL gained in 11 of the last 20 Decembers/)).toBeInTheDocument();
  expect(screen.getByText(/Average winning year/)).toBeInTheDocument();
  expect(screen.getByText(/Read the bars/)).toBeInTheDocument();
  expect(screen.getByText(/If you had held CL/)).toBeInTheDocument();
  expect(screen.getByText(/Not a forecast/)).toBeInTheDocument();
});

test('signed percentages are bold', () => {
  const { container } = renderA(CL);
  const bolds = [...container.querySelectorAll('b')].map((b) => b.textContent);
  expect(bolds).toEqual(expect.arrayContaining(['+6.16%', '-7.80%', '-0.12%', '-22.80%', '-34.25%']));
});

test('rows show the first 3 and "Show all 10" expands locally', () => {
  const rows = Array.from({ length: 10 }, (_, i) => ({ symbol: `S${i}`, avg: '+14.3%', detail: '47-day window' }));
  renderA({ ...CL, facts: '', rows, rows_shown: 3 });
  expect(screen.getAllByRole('listitem')).toHaveLength(3);
  fireEvent.click(screen.getByRole('button', { name: 'Show all 10' }));
  expect(screen.getAllByRole('listitem')).toHaveLength(10);
  expect(screen.queryByRole('button', { name: 'Show all 10' })).not.toBeInTheDocument();
});

test('each button kind calls the right handler', () => {
  const h = { onStudy: jest.fn(), onCycle: jest.fn(), onAsk: jest.fn(), onPopup: jest.fn() };
  renderA({
    ...CL,
    buttons: [...CL.buttons.slice(0, 2), { kind: 'ask', label: 'Open Trend Chart', prompt: 'open the Trend Chart' }],
  }, h);
  fireEvent.click(screen.getByRole('button', { name: 'After a down November' }));
  expect(h.onStudy).toHaveBeenCalledWith('When CL was down in November, what did CL do in December?');
  fireEvent.click(screen.getByRole('button', { name: 'Only midterm years' }));
  expect(h.onCycle).toHaveBeenCalledWith('pe2');
  fireEvent.click(screen.getByRole('button', { name: 'Open Trend Chart' }));
  expect(h.onAsk).toHaveBeenCalledWith('open the Trend Chart');
});

test('popup buttons only for known ids; study hidden without a handler; disabled while loading', () => {
  const onPopup = jest.fn();
  const parts = {
    ...CL,
    buttons: [
      { kind: 'popup', label: 'Sharpe', popup: 'open-sharpe-popup' },
      { kind: 'popup', label: 'Bogus', popup: 'open-nope-popup' },
      { kind: 'study', label: 'Study it', text: 'x' },
    ],
  };
  const { rerender } = renderA(parts, { onPopup });
  fireEvent.click(screen.getByRole('button', { name: 'Sharpe' }));
  expect(onPopup).toHaveBeenCalledWith('open-sharpe-popup');
  expect(screen.queryByRole('button', { name: 'Bogus' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Study it' })).not.toBeInTheDocument();
  rerender(<TaraFormatA parts={parts} theme="light" isLoading onPopup={onPopup} />);
  expect(screen.getByRole('button', { name: 'Sharpe' })).toBeDisabled();
});

test('text is rendered literally, never as HTML', () => {
  const { container } = renderA({ ...CL, how: 'Look <b>here</b> now' });
  expect(screen.getByText('Look <b>here</b> now')).toBeInTheDocument();
  expect([...container.querySelectorAll('b')].some((b) => b.textContent === 'here')).toBe(false);
});

test('validation rejects malformed parts', () => {
  expect(validateTaraParts(null)).toBeNull();
  expect(validateTaraParts({ ...CL, format: 'B' })).toBeNull();
  expect(validateTaraParts({ ...CL, lead: 5 })).toBeNull();
  expect(validateTaraParts({ ...CL, facts: '' })).toBeNull();
  expect(validateTaraParts({ ...CL, buttons: [{ kind: 'evil', label: 'x' }] }).buttons).toEqual([]);
});

describe('in Chatbot', () => {
  const baseProps = {
    UITheme: 'light', symbol: 'CL', startDate: '2026-12-02', daysOut: 29, seasonalYears: 20,
    PEselected: 'cons', trimYear: 0, selectedSecurity: 'FUTURES',
    securityTypeList: [{ id: '2', value: 'FUTURES' }],
    viewerDataState: { status: 'idle', request_key: '' }, opportunities: [], oppTableLength: 0,
    oppTableYears: 20, tradeDetailData: {}, seasonalBarChartData: [], resourceObj: [],
  };
  const send = async (turn, props = {}) => {
    global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => turn });
    render(
      <UserContext.Provider value={{ token: 't', resourceObj: [] }}>
        <Chatbot {...baseProps} BeginTaraViewAction={jest.fn()} {...props} />
      </UserContext.Provider>,
    );
    fireEvent.change(screen.getByPlaceholderText(/ask tara about/i), { target: { value: 'analyze' } });
    fireEvent.keyDown(screen.getByPlaceholderText(/ask tara about/i), { key: 'Enter', code: 'Enter' });
  };

  test('valid reply_parts render format A; study button opens the study dialog', async () => {
    const open = jest.fn();
    await send({ reply: '<b>HTMLFALLBACK</b>', reply_parts: CL, suggestions: [] }, { OpenStudyQuestion: open });
    expect(await screen.findByTestId('tara-format-a')).toBeInTheDocument();
    expect(screen.queryByText('HTMLFALLBACK')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'After a down November' }));
    expect(open).toHaveBeenCalledWith('When CL was down in November, what did CL do in December?');
  });

  test('invalid reply_parts fall back to the sanitized HTML reply', async () => {
    await send({ reply: '<b>HTMLFALLBACK</b>', reply_parts: { format: 'A', lead: 3 }, suggestions: [] });
    expect(await screen.findByText('HTMLFALLBACK')).toBeInTheDocument();
    expect(screen.queryByTestId('tara-format-a')).not.toBeInTheDocument();
  });
});

// A screen row that carries its own load prompt is one tap to load that exact pattern.
const SCREEN = {
  format: 'A',
  lead: '12 bullish S&P 500 stock patterns start between Dec 5 and Dec 11.',
  rows: [
    { symbol: 'CIEN', avg: '+13.40%', detail: '40-day window · gained in 10 of 10 years',
      prompt: 'Analyze CIEN from Dec 6 to Jan 14 over the last 10 years' },
    { symbol: 'RGLD', avg: '+13.80%', detail: '165-day window · gained in 10 of 10 years' },
  ],
  rows_shown: 2,
  how: 'TradeWave kept patterns that gained in at least 9 of the last 10 years.',
  disclaimer: 'Research ideas, not advice.',
};

test('a row with a prompt asks for that exact pattern when tapped; a row without one is plain text', () => {
  const onAsk = jest.fn();
  render(<TaraFormatA parts={SCREEN} theme="dark" onAsk={onAsk} />);
  const row = screen.getByRole('button', { name: 'Load CIEN' });
  fireEvent.click(row);
  expect(onAsk).toHaveBeenCalledWith('Analyze CIEN from Dec 6 to Jan 14 over the last 10 years');
  expect(screen.queryByRole('button', { name: 'Load RGLD' })).toBeNull();
  expect(screen.getByText('RGLD')).toBeInTheDocument();
});

test('a tappable row does nothing while Tara is answering, and a non-text prompt is refused', () => {
  const onAsk = jest.fn();
  render(<TaraFormatA parts={SCREEN} theme="dark" onAsk={onAsk} isLoading />);
  fireEvent.click(screen.getByRole('button', { name: 'Load CIEN' }));
  expect(onAsk).not.toHaveBeenCalled();
  expect(validateTaraParts({ ...SCREEN, rows: [{ ...SCREEN.rows[0], prompt: { a: 1 } }] })).toBeNull();
});

test('Enter and Space on a tappable row ask for that pattern; other keys do not', () => {
  const onAsk = jest.fn();
  render(<TaraFormatA parts={SCREEN} theme="dark" onAsk={onAsk} />);
  const row = screen.getByRole('button', { name: 'Load CIEN' });
  expect(row).toHaveAttribute('tabindex', '0');
  fireEvent.keyDown(row, { key: 'Tab' });
  expect(onAsk).not.toHaveBeenCalled();
  fireEvent.keyDown(row, { key: 'Enter' });
  fireEvent.keyDown(row, { key: ' ' });
  expect(onAsk).toHaveBeenCalledTimes(2);
  expect(onAsk).toHaveBeenLastCalledWith('Analyze CIEN from Dec 6 to Jan 14 over the last 10 years');
});
