// Phone landscape layout (MobileLayoutL): same pages, order, help, indicator, summary and
// Tara as phone portrait, with the opportunity table as the first carousel page. The
// charts themselves are stubbed; this file guards the layout's own wiring.
import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import MobileLayoutL, { LANDSCAPE_EMPTY_PROMPT } from './MobileLayoutL';
import { UserContext } from './UserContext';

const mockState = { swiper: null };

jest.mock('swiper/core', () => ({ __esModule: true, default: { use: () => {} }, Pagination: {}, Navigation: {}, Virtual: {} }));
jest.mock('swiper/react', () => {
  const React = require('react');
  const Swiper = ({ children, onSwiper, onSlideChange }) => {
    const ref = React.useRef(null);
    const changed = React.useRef(onSlideChange);
    changed.current = onSlideChange;
    React.useLayoutEffect(() => {
      const swiper = {
        params: {},
        destroyed: false,
        activeIndex: 0,
        get slides() { return Array.from(ref.current.querySelectorAll('[data-phone-slide]')); },
        on: () => {},
        update: jest.fn(),
      };
      swiper.slideTo = jest.fn((index) => { swiper.activeIndex = index; changed.current(swiper); });
      mockState.swiper = swiper;
      onSwiper(swiper);
    }, []); // eslint-disable-line react-hooks/exhaustive-deps
    return <div ref={ref} className="swiper-container">{children}</div>;
  };
  const SwiperSlide = ({ children, ...rest }) => <div className="swiper-slide" {...rest}>{children}</div>;
  return { Swiper, SwiperSlide };
});

jest.mock('./OppTable', () => (props) => (
  <div data-testid="table">
    <button type="button" onClick={() => props.onOpportunityRowTap(3)}>tap a row</button>
    <button type="button" onClick={() => props.SetVideosBoxVisible(true)}>table help</button>
    <button type="button" onClick={() => props.chartTo(1)}>table forward</button>
  </div>
));
jest.mock('./SeasonalBarChart', () => (props) => (
  <div data-testid="bar">
    <button type="button" onClick={() => props.chartTo(0)}>bar back</button>
    <button type="button" onClick={() => props.chartTo(2)}>bar to price</button>
    <button type="button" onClick={() => props.chartTo(5)}>bar to trend</button>
    <button type="button" onClick={() => props.SetVideosBoxVisible(true)}>bar help</button>
    <span data-testid="bar-controls-host">{String(typeof props.SetPhoneControlsOpen)}</span>
  </div>
));
jest.mock('./SeasonalChart', () => () => <div data-testid="trend" />);
jest.mock('./StockLineChart', () => () => <div data-testid="price" />);
jest.mock('./TradeDetailMobile', () => (props) => <div data-testid="stats">{props.emptyPrompt}</div>);
jest.mock('./AIScorePanel', () => (props) => <div data-testid="ai">{JSON.stringify(props.patternRecord)}</div>);
jest.mock('./GenericLineChart', () => (props) => (
  <div data-testid="cumulative">{JSON.stringify({ pattern: props.chartData, labels: props.chartLabels, benchmark: props.chartDataCompare })}</div>
));
jest.mock('./Chatbot', () => ({
  __esModule: true,
  default: (props) => (
    <div data-testid="chatbot" data-side={String(props.sidePanel)} data-compact={String(props.compact)}>
      <button type="button" onClick={() => props.SetTaraSheetOpen(false)}>Show the table</button>
      <button type="button" onClick={() => props.chartTo('seasonal_chart')}>tara to trend</button>
    </div>
  ),
}));
jest.mock('./HelpPanelPopup', () => () => <div data-testid="desktop-help" />);
jest.mock('./InfoPopup', () => () => null);
jest.mock('./ReportsDashboard', () => () => null);
jest.mock('./PortfolioSettings', () => () => null);
jest.mock('./WatchlistSettings', () => () => null);
jest.mock('./OppNote', () => () => null);
jest.mock('./Settings', () => () => null);
jest.mock('./PopulatePortfolio', () => () => null);
jest.mock('./TradeInstrument', () => () => null);
jest.mock('./PublishArticle', () => () => null);
jest.mock('./AutoTrade', () => () => null);
jest.mock('./PortfolioTradeReport', () => () => null);
jest.mock('./AddGC', () => () => null);

const STATS = { 'Num Winners': 13, 'Num Losers': 7, 'Median Profit': '2.46%', 'Trade Dir': 'long' };
const BARS = [{ year: '2024', pct: '10,12,-2' }, { year: '2025', pct: '-5,1,-6' }];
const BENCH = [{ year: '2024', pct: '20,22,-1' }, { year: '2025', pct: '10,11,-3' }];

const baseProps = (named = {}) => ({
  UITheme: 'dark', symbol: 'AAPL', company: 'Apple Inc.', startDate: '2026-12-08', daysOut: '30', seasonalYears: '20',
  selectedSecurity: 'S&P 500 STOCKS', tradeDetailData: STATS, seasonalBarChartData: BARS, compareSecurityBarChartData: BENCH,
  barChartLongOrShort: 'long', compareSecurityLongOrShort: 'long', consolidatedSeasonalData: [], chatbotEnabled: true,
  taraSheetOpen: false, selectedPortfolio: 'p', googleCalendarDict: {}, opportunityAIState: {}, tooltipSW: true,
  SetTaraSheetOpen: jest.fn(), SetVideosBoxVisible: jest.fn(), SetShowWatchlistSettings: jest.fn(),
  SetRowIndexClicked: jest.fn(), ReportTaraBottomSlideApplied: jest.fn(),
  ...named,
});

const context = { seasonalAppDivH2: 390, debug: true, loggedinUser: '5', browserH: 390, browserW: 844, rdd: { isMobile: true, isTablet: false } };

// App owns the Swiper instance; this stands in for it. `restorePage` plays App's page
// memory: the page that was on screen before the rotation is put back as the Swiper
// registers, and setSwiper reports that it did.
const Harness = ({ restorePage, ...props }) => {
  const [swiper, setSwiperInstance] = React.useState(null);
  const setSwiper = (instance) => {
    setSwiperInstance(instance);
    if (!restorePage) return false;
    const index = instance.slides.findIndex(el => el.getAttribute('data-phone-slide') === restorePage);
    if (index >= 0 && index !== instance.activeIndex) instance.slideTo(index, 0);
    return index >= 0;
  };
  return (
    <UserContext.Provider value={context}>
      <MobileLayoutL {...props} swiper={swiper} setSwiper={setSwiper} />
    </UserContext.Provider>
  );
};

const pages = (container) => Array.from(container.querySelectorAll('[data-phone-slide]')).map(el => el.getAttribute('data-phone-slide'));
const lastSlide = () => mockState.swiper.slideTo.mock.calls[mockState.swiper.slideTo.mock.calls.length - 1];

let fakeTimers = false;
beforeEach(() => { jest.useFakeTimers(); fakeTimers = true; mockState.swiper = null; });
afterEach(() => { if (fakeTimers) act(() => { jest.runOnlyPendingTimers(); }); jest.useRealTimers(); });

test('pages are the table, then the portrait pages in the portrait order', () => {
  const { container } = render(<Harness {...baseProps()} />);
  expect(pages(container)).toEqual(['opp_table', 'bar_chart', 'seasonal_chart', 'trade_detail', 'ai_scores', 'price_chart', 'cumulative_return']);
  // AI Scores carries the loaded pattern's own record, like portrait (TW-R14-03).
  expect(screen.getByTestId('ai')).toHaveTextContent('"sampleSize":20');
});

test('no AI Scores page on a market that is not scored', () => {
  const { container } = render(<Harness {...baseProps({ selectedSecurity: 'FOREX ALL' })} />);
  expect(pages(container)).toEqual(['opp_table', 'bar_chart', 'seasonal_chart', 'trade_detail', 'price_chart', 'cumulative_return']);
  expect(screen.queryByTestId('ai')).toBeNull();
});

test('one bar carries the company, the pattern summary, the page indicator and Tara', () => {
  render(<Harness {...baseProps()} />);
  const bar = document.querySelector('[data-phone-landscape-bar]');
  expect(bar).toHaveTextContent('Apple Inc.');
  expect(bar).toHaveTextContent('13 of 20 yrs, median +2.46%');
  // A loaded pattern opens on its bar chart, page 2 of 7.
  expect(bar).toHaveTextContent('2/7 Bar Chart');
  expect(screen.getAllByRole('button', { name: /page \d of 7/ })).toHaveLength(7);
  expect(screen.getByRole('button', { name: 'Open Tara, TradeWave AI guide' })).toHaveClass('tara-phone-launcher');
});

test('nothing loaded: the bar says so and the table page is on screen', () => {
  render(<Harness {...baseProps({ symbol: '', company: '', tradeDetailData: [] })} />);
  const bar = document.querySelector('[data-phone-landscape-bar]');
  expect(bar).toHaveTextContent('Choose a Pattern');
  expect(bar).toHaveTextContent('1/7 Opportunity Table');
  expect(mockState.swiper.slideTo).not.toHaveBeenCalled();
  // The stats page must not point at "the table below": here the table is page 1.
  expect(screen.getByTestId('stats')).toHaveTextContent(LANDSCAPE_EMPTY_PROMPT);
  expect(LANDSCAPE_EMPTY_PROMPT).not.toMatch(/below/);
});

test('a dot jumps to its page by name', () => {
  render(<Harness {...baseProps()} />);
  fireEvent.click(screen.getByRole('button', { name: 'Price Chart, page 6 of 7' }));
  expect(lastSlide()).toEqual([5]);
  expect(document.querySelector('[data-phone-landscape-bar]')).toHaveTextContent('6/7 Price Chart');
});

test('legacy chartTo numbers from shared chart headers land on the page they always meant', () => {
  render(<Harness {...baseProps()} />);
  fireEvent.click(screen.getByText('bar to price'));
  expect(lastSlide()).toEqual([5]);                 // 2 = price chart, now the sixth page
  fireEvent.click(screen.getByText('bar to trend'));
  expect(lastSlide()).toEqual([2]);                 // 5 = trend chart, now the third page
  fireEvent.click(screen.getByText('bar back'));
  expect(lastSlide()).toEqual([0]);                 // 0 = the table
  fireEvent.click(screen.getByText('table forward'));
  expect(lastSlide()).toEqual([1]);                 // 1 = bar chart
});

test('legacy numbers do not shift when there is no AI Scores page', () => {
  render(<Harness {...baseProps({ selectedSecurity: 'FOREX ALL' })} />);
  fireEvent.click(screen.getByText('bar to price'));
  expect(lastSlide()).toEqual([4]);
  fireEvent.click(screen.getByText('bar to trend'));
  expect(lastSlide()).toEqual([2]);
});

test('a row tap shows that pattern on the bar chart, even for the row already loaded', () => {
  render(<Harness {...baseProps()} />);
  fireEvent.click(screen.getByText('bar back'));
  fireEvent.click(screen.getByText('tap a row'));
  expect(lastSlide()).toEqual([1]);
});

test('a new pattern moves on from the table only; a chart page keeps its place', () => {
  const props = baseProps();
  const { rerender } = render(<Harness {...props} />);
  // On the trend chart (a drag there changes the start date): stay on the trend chart.
  act(() => { mockState.swiper.slideTo(2); });
  const calls = mockState.swiper.slideTo.mock.calls.length;
  rerender(<Harness {...props} startDate="2026-12-11" />);
  expect(mockState.swiper.slideTo.mock.calls.length).toBe(calls);
  // On the table (a link, the watchlist, a saved report loads a pattern): show its chart.
  act(() => { mockState.swiper.slideTo(0); });
  rerender(<Harness {...props} startDate="2026-12-11" symbol="MSFT" />);
  expect(lastSlide()).toEqual([1]);
});

describe('first page after a rotation', () => {
  const barText = () => document.querySelector('[data-phone-landscape-bar]').textContent;
  afterEach(() => { window.history.replaceState({}, '', '/'); });

  test('the page from before the rotation stays on screen', () => {
    render(<Harness {...baseProps()} restorePage="seasonal_chart" />);
    expect(barText()).toContain('3/7 Trend Chart');
    expect(lastSlide()).toEqual([2, 0]);
  });

  test('after the rotation reload the page waits for its pattern instead of falling back to the table', () => {
    // The reload restarts the app: the pattern comes back from ?o= a moment later.
    window.history.replaceState({}, '', '/?o=abc');
    const props = baseProps({ symbol: '', company: '', tradeDetailData: [] });
    const { rerender } = render(<Harness {...props} restorePage="price_chart" />);
    expect(barText()).toContain('6/7 Price Chart');
    rerender(<Harness {...baseProps()} restorePage="price_chart" />);
    expect(barText()).toContain('6/7 Price Chart');
    expect(lastSlide()).toEqual([5, 0]);
  });

  test('the table before the rotation is still the table after its pattern reloads', () => {
    window.history.replaceState({}, '', '/?o=abc');
    const props = baseProps({ symbol: '', company: '', tradeDetailData: [] });
    const { rerender } = render(<Harness {...props} restorePage="opp_table" />);
    rerender(<Harness {...baseProps()} restorePage="opp_table" />);
    expect(barText()).toContain('1/7 Opportunity Table');
    // Only that one reload is held: the next pattern picked from the table opens its chart.
    rerender(<Harness {...baseProps({ symbol: 'MSFT' })} restorePage="opp_table" />);
    expect(barText()).toContain('2/7 Bar Chart');
  });

  test('a link opened sideways shows the table until its pattern arrives, then the bar chart', () => {
    window.history.replaceState({}, '', '/?o=abc');
    const props = baseProps({ symbol: '', company: '', tradeDetailData: [] });
    const { rerender } = render(<Harness {...props} />);
    expect(barText()).toContain('1/7 Opportunity Table');
    rerender(<Harness {...baseProps()} />);
    expect(barText()).toContain('2/7 Bar Chart');
  });

  test('a restored chart page with nothing loaded and nothing coming gives way to the table', () => {
    render(<Harness {...baseProps({ symbol: '', company: '', tradeDetailData: [] })} restorePage="bar_chart" />);
    expect(barText()).toContain('1/7 Opportunity Table');
  });
});

test('every "?" opens phone help for the page on screen, the table included', () => {
  const props = baseProps();
  render(<Harness {...props} />);
  fireEvent.click(screen.getByText('bar help'));
  expect(screen.getByRole('dialog', { name: 'Gain-Loss Bar Chart' })).toBeInTheDocument();
  // Landscape wording: the dots are at the top and there is no down triangle.
  expect(screen.getByText(/dots at the top/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Got It' }));
  fireEvent.click(screen.getByText('bar back'));
  fireEvent.click(screen.getByText('table help'));
  expect(screen.getByRole('dialog', { name: 'Opportunity Table' })).toBeInTheDocument();
  expect(props.SetVideosBoxVisible).not.toHaveBeenCalled();
  expect(screen.queryByTestId('desktop-help')).toBeNull();
  // The two pages with no "?" of their own get one.
  expect(screen.getAllByRole('button', { name: 'What is this page?' })).toHaveLength(2);
});

test('Cumulative Return draws the pattern line and the benchmark line', () => {
  const props = baseProps({ compareSecurityBarChartData: [] });
  const { rerender } = render(<Harness {...props} />);
  expect(JSON.parse(screen.getByTestId('cumulative').textContent).benchmark).toEqual([]);
  // The benchmark arrives after the pattern, with no other prop changing.
  rerender(<Harness {...props} compareSecurityBarChartData={BENCH} />);
  const drawn = JSON.parse(screen.getByTestId('cumulative').textContent);
  expect(drawn.labels).toEqual(['2024', '2025']);
  expect(drawn.pattern).toHaveLength(2);
  expect(drawn.benchmark).toHaveLength(2);
  expect(drawn.benchmark[0]).toBeCloseTo(20);
  expect(drawn.benchmark[1]).toBeCloseTo(32);
});

test('Tara opens from the bar as a side panel and stays mounted once opened', async () => {
  jest.useRealTimers(); // the lazy Chatbot resolves on a real tick
  fakeTimers = false;
  const props = baseProps();
  const { rerender } = render(<Harness {...props} />);
  expect(screen.queryByRole('dialog', { name: 'Tara chat' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Open Tara, TradeWave AI guide' }));
  expect(props.SetTaraSheetOpen).toHaveBeenCalledWith(true);

  rerender(<Harness {...props} taraSheetOpen />);
  const chatbot = await screen.findByTestId('chatbot');
  expect(chatbot).toHaveAttribute('data-side', 'true');
  expect(chatbot).toHaveAttribute('data-compact', 'true');
  const panel = document.querySelector('.tara-phone-sheet');
  expect(panel).toHaveClass('tara-phone-sheet--side');
  expect(panel).toHaveStyle({ display: 'flex' });

  // Tara's page moves use semantic names, so they land on the landscape page.
  fireEvent.click(screen.getByText('tara to trend'));
  expect(lastSlide()).toEqual([2]);

  // "Show the table" closes Tara AND shows the table page (portrait only closes).
  fireEvent.click(screen.getByText('Show the table'));
  expect(props.SetTaraSheetOpen).toHaveBeenLastCalledWith(false);
  expect(lastSlide()).toEqual([0]);

  rerender(<Harness {...props} taraSheetOpen={false} />);
  expect(document.querySelector('.tara-phone-sheet')).toHaveStyle({ display: 'none' });
  expect(screen.getByTestId('chatbot')).toBeInTheDocument();
});

test('no Tara launcher when the chatbot is off', () => {
  render(<Harness {...baseProps({ chatbotEnabled: false })} />);
  expect(screen.queryByRole('button', { name: 'Open Tara, TradeWave AI guide' })).toBeNull();
});

test('the AI Scores page coming or going is left to the page memory: the layout does not re-seat', () => {
  // The layout used to slide back to ITS idea of the page here. After a rotation that idea
  // was stale and overrode the restore (AI Scores came back as the bar chart).
  const props = baseProps();
  const { rerender } = render(<Harness {...props} />);
  act(() => { mockState.swiper.slideTo(5); });               // Price Chart with the AI page
  const calls = mockState.swiper.slideTo.mock.calls.length;
  rerender(<Harness {...props} selectedSecurity="FOREX ALL" />);
  act(() => { jest.runOnlyPendingTimers(); });
  expect(mockState.swiper.slideTo.mock.calls.length).toBe(calls);
  // The indicator still follows the carousel (six pages now).
  expect(screen.getAllByRole('button', { name: /page \d of 6/ })).toHaveLength(6);
});

test('with Tara open the bar and the carousel give her the room, and the charts are told', () => {
  const props = baseProps();
  const { rerender } = render(<Harness {...props} />);
  const root = document.querySelector('.app-container-l');
  expect(root).not.toHaveClass('app-container-l--tara');
  const resized = jest.fn();
  window.addEventListener('resize', resized);
  rerender(<Harness {...props} taraSheetOpen />);
  expect(root).toHaveClass('app-container-l--tara');
  act(() => { jest.runOnlyPendingTimers(); });
  expect(mockState.swiper.update).toHaveBeenCalled();
  expect(resized).toHaveBeenCalled();
  // ...and again when she closes.
  mockState.swiper.update.mockClear();
  resized.mockClear();
  rerender(<Harness {...props} taraSheetOpen={false} />);
  expect(root).not.toHaveClass('app-container-l--tara');
  act(() => { jest.runOnlyPendingTimers(); });
  expect(mockState.swiper.update).toHaveBeenCalled();
  expect(resized).toHaveBeenCalled();
  window.removeEventListener('resize', resized);
});

test('Tara already open when the layout mounts (after a rotation) needs no refit', () => {
  render(<Harness {...baseProps({ taraSheetOpen: true })} />);
  expect(document.querySelector('.app-container-l')).toHaveClass('app-container-l--tara');
  act(() => { jest.runOnlyPendingTimers(); });
  expect(mockState.swiper.update).not.toHaveBeenCalled();
});

test('the bar chart keeps its own controls (no portrait controls host is passed)', () => {
  render(<Harness {...baseProps()} />);
  expect(screen.getByTestId('bar-controls-host')).toHaveTextContent('undefined');
});
