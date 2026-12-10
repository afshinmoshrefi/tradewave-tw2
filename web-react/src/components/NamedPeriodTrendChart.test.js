import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { UserContext } from './UserContext';
import { NamedPeriodTrendChart, TrendChartSlot } from './NamedPeriodTrendChart';
import NamedPeriodBanner from './NamedPeriodBanner';

const mockLine = jest.fn();
jest.mock('react-chartjs-2', () => ({
  Line: (props) => { mockLine(props); return <div data-testid="named-line" />; },
}));
jest.mock('./SeasonalChart', () => () => <div data-testid="seasonal-chart" />);
jest.mock('@tippyjs/react', () => ({ children }) => children);

const context = {
  rdd: { isMobile: false, isTablet: false }, browserH: 900, browserW: 1400,
  infoTextSize: '14px', loggedinUser: '1', globalTextSize: '14px',
};
const wrap = (ui) => render(<UserContext.Provider value={context}>{ui}</UserContext.Provider>);

const period = {
  id: 'santa_claus_rally', name: 'Santa Claus Rally', source: "Yale and Jeffrey Hirsch, Stock Trader's Almanac",
  definition: 'The last 5 trading days of December and the first 2 trading days of January, 7 trading days in all.',
  entry: '2026-12-24', exit: '2027-01-05', status: 'upcoming', today: '2026-12-10',
};
const namedPeriodData = {
  period,
  trend: {
    base: 'prior_close', days: 8,
    average: [0, 0.21, 0.35, 0.5, 0.61, 0.8, 1.02, 1.3],
    years: { 2023: [0, 1, 2, 3, 4, 5, 6, 7], 2024: [0, -1, -2, -1, 0, 1, 2, 3] },
  },
};

beforeEach(() => mockLine.mockClear());

test('draws one average line labelled Day 0 .. Day 7 by trading day', () => {
  wrap(<NamedPeriodTrendChart UITheme="dark" symbol="SPX" namedPeriod={{ id: 'santa_claus_rally' }} namedPeriodData={namedPeriodData} chartTo={() => {}} />);
  expect(screen.getByTestId('named-line')).toBeInTheDocument();
  const { data } = mockLine.mock.calls[mockLine.mock.calls.length - 1][0];
  expect(data.labels).toEqual(['Day 0', 'Day 1', 'Day 2', 'Day 3', 'Day 4', 'Day 5', 'Day 6', 'Day 7']);
  expect(data.datasets).toHaveLength(1);
  expect(data.datasets[0].data).toEqual(namedPeriodData.trend.average);
  expect(screen.getByText('Santa Claus Rally: average move by trading day')).toBeInTheDocument();
});

test('the trend slot swaps charts only in named mode', () => {
  const { rerender } = wrap(<TrendChartSlot UITheme="light" namedPeriod={null} chartData={[]} />);
  expect(screen.getByTestId('seasonal-chart')).toBeInTheDocument();
  rerender(
    <UserContext.Provider value={context}>
      <TrendChartSlot UITheme="light" symbol="SPX" namedPeriod={{ id: 'santa_claus_rally' }} namedPeriodData={namedPeriodData} />
    </UserContext.Provider>
  );
  expect(screen.queryByTestId('seasonal-chart')).toBeNull();
  expect(screen.getByTestId('named-line')).toBeInTheDocument();
});

test('banner shows name, status, definition with source, and Exit', () => {
  const onExit = jest.fn();
  render(<NamedPeriodBanner namedPeriod={{ id: 'santa_claus_rally' }} namedPeriodData={namedPeriodData} UITheme="dark" onExit={onExit} />);
  expect(screen.getByText('Santa Claus Rally')).toBeInTheDocument();
  expect(screen.getByText('Next: Dec 24 – Jan 5 (starts in 14 days)')).toBeInTheDocument();
  expect(screen.getByText(/Stock Trader's Almanac\)$/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Exit Santa Claus Rally' }));
  expect(onExit).toHaveBeenCalledTimes(1);
});

test('banner renders nothing outside named mode', () => {
  const { container } = render(<NamedPeriodBanner namedPeriod={null} namedPeriodData={namedPeriodData} onExit={() => {}} />);
  expect(container.firstChild).toBeNull();
});
