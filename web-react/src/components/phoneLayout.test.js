// Phone layout guards (audit 2026-12-05): tap targets, the 16px rule that stops iOS
// Safari zooming on focus, the footer exit trap, and the bar tap that used to jump
// to the price chart. Each phone behaviour is paired with its desktop counterpart,
// because none of these may change the desktop app.
import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { UserContext } from './UserContext';
import TextBox from './TextBox';
import SelectBox from './SelectBox';
import OppTable from './OppTable';
import SeasonalBarChart from './SeasonalBarChart';
import { redirectBackFromSeasonals } from './Common';

jest.mock('./twFetch', () => ({ twFetch: () => new Promise(() => {}), registerTwFetchAuth: () => {} }));
jest.mock('./Common', () => ({ ...jest.requireActual('./Common'), redirectBackFromSeasonals: jest.fn() }));
jest.mock('./BarChart', () => ({ barClicked, barLongPressed }) => (
  <>
    <button type="button" data-testid="bar-2025" onClick={() => barClicked('2025')}>bar 2025</button>
    {barLongPressed && <button type="button" data-testid="hold-2025" onClick={() => barLongPressed('2025')}>hold 2025</button>}
  </>
));
jest.mock('./StudyDialog', () => ({ StudyDialog: () => null }));
jest.mock('./BuyHoldAcrossTimeDialog', () => ({ BuyHoldAcrossTimeDialog: () => null }));

const PHONE = { isMobile: true, isTablet: false, isDesktop: false };
const DESKTOP = { isMobile: false, isTablet: false, isDesktop: true };

const context = (rdd, width, height) => ({
  wpUserLevels: ['6'], browserH: height, browserW: width, rdd, token: 'tok', loggedinUser: '5', UITheme: 'dark',
  globalTextSize: '12px', tableTextSize: '12px', tableTitleTextSize: '12px', infoTextSize: '12px', checkboxZoom: '1',
  debug: false, resourceObj: [], seasonalAppDivH2: height, onSecuritiesMenuOpen: () => {},
  SetDialogType: () => {}, SetDialogProp: () => {}, SetInfoBoxVisible: () => {},
});

const paidMarket = { securityTypeList2: [{ label: 'S&P 500 STOCKS', type: 'P' }], selectedSecurity: 'S&P 500 STOCKS' };

const setViewport = (width, height) => { window.innerWidth = width; window.innerHeight = height; };

const withContext = (rdd, width, height, element) => {
  setViewport(width, height);
  return render(<UserContext.Provider value={context(rdd, width, height)}>{element}</UserContext.Provider>);
};

// Every Set*/handler prop the big components call is a no-op unless a test names it.
const noop = () => {};
const viewerProps = (named = {}) => {
  const base = {
    UITheme: 'dark', symbol: 'AAPL', company: 'APPLE INC.', startDate: '2026-12-08', daysOut: '30', seasonalYears: '20',
    PEselected: 'cons', trimYear: 0, selectedSecurity: 'S&P 500 STOCKS', selectedSecurityDisplay: 'S&P 500 STOCKS',
    securityTypeList: [{ id: '2', value: 'S&P 500 STOCKS', label: 'S&P 500 STOCKS' }], securityTypeList2: [], resourceObj: [], qparams: '',
    seasonalBarChartData: [{ year: '2024', pct: '5,7,-2' }, { year: '2025', pct: '-3.456,1,-6' }],
    consolidatedSeasonalData: [['2026-12-08', 1]], tradeDetailData: {}, showMFE: true, showMAE: true,
    barChartLongOrShort: 'long', tooltipSW: true, opportunities: [], activeOpportunities: [], showActiveOpps: false,
    oppTableMonth: 'December', dayOfTheMonth: '5', oppTableYears: '10', oppTablePartialYears: '9', oppTableLength: 296,
    daysOfMonthList: [{ id: 1, value: '5', label: '5' }], yearsMetaData: [], yearsMetaDataPE: [], showPEOpps: false,
    appliedFilter: 'no filter', chatbotEnabled: true, columnVisibility: {}, columnOrder: [], defaultWatchlistItems: [],
    googleCalendarDict: {}, selectedPortfolio: 'p', portfolios: [], viewerDataState: { status: 'idle', request_key: '' },
    rowIndexClicked: null, lineChartYear: 0, leftNavWidthPct: null, watchlists: [], ...named,
  };
  return new Proxy(base, {
    get: (target, key) => (key in target ? target[key]
      : (typeof key === 'string' && /^(Set|set|Save|Get|Report|Begin|selectbox|handle|on)/.test(key) ? noop : undefined)),
  });
};
// A Proxy cannot be spread into JSX, so the component is called with it directly.
const Viewer = ({ component, props }) => component(props);

afterEach(() => { jest.useRealTimers(); });

describe('TextBox on phones', () => {
  test('the start date is the phone date picker and applies a pick without waiting for a blur', () => {
    jest.useFakeTimers();
    const tbBlur = jest.fn();
    withContext(PHONE, 390, 844, <TextBox name="date" text="2026-12-08" width="9" tbBlur={tbBlur} tbEnter={() => {}} {...paidMarket} />);
    const input = document.getElementById('date');
    expect(input).toHaveAttribute('type', 'date');
    expect(input.style.fontSize).toBe('16px'); // below 16px iOS Safari zooms the page on focus
    expect(input.style.height).toBe('40px');

    fireEvent.change(input, { target: { value: '2026-12-15' } });
    expect(tbBlur).not.toHaveBeenCalled();
    act(() => { jest.advanceTimersByTime(800); });
    expect(tbBlur).toHaveBeenCalledTimes(1);
    expect(tbBlur.mock.calls[0][0].target).toEqual({ id: 'date', value: '2026-12-15' });
  });

  test('a cleared picker keeps the current date instead of sending an invalid one', () => {
    jest.useFakeTimers();
    const tbBlur = jest.fn();
    withContext(PHONE, 390, 844, <TextBox name="date" text="2026-12-08" width="9" tbBlur={tbBlur} tbEnter={() => {}} {...paidMarket} />);
    const input = document.getElementById('date');
    fireEvent.change(input, { target: { value: '' } });
    act(() => { jest.advanceTimersByTime(800); });
    expect(tbBlur).not.toHaveBeenCalled();
    expect(input).toHaveValue('2026-12-08');
  });

  test('the ticker box is tap sized and keeps the phone keyboard from rewriting a symbol', () => {
    withContext(PHONE, 390, 844, <TextBox name="symbol" text="AAPL" width="5" tbBlur={() => {}} tbEnter={() => {}} />);
    const input = document.getElementById('symbol');
    expect(input).toHaveAttribute('type', 'text');
    expect(input.style.fontSize).toBe('16px');
    expect(input.style.height).toBe('40px');
    expect(input).toHaveAttribute('autocorrect', 'off');
    expect(input).toHaveAttribute('autocapitalize', 'characters');
  });

  test('desktop keeps the typed text date box', () => {
    const tbBlur = jest.fn();
    withContext(DESKTOP, 1400, 900, <TextBox name="date" text="2026-12-08" width="9" tbBlur={tbBlur} tbEnter={() => {}} {...paidMarket} />);
    const input = document.getElementById('date');
    expect(input).toHaveAttribute('type', 'text');
    expect(input.style.fontSize).toBe('12px');
    expect(input).not.toHaveAttribute('autocorrect');
    fireEvent.blur(input);
    expect(tbBlur).toHaveBeenCalledTimes(1);
  });
});

describe('SelectBox on phones', () => {
  const options = [{ id: 1, value: '10', label: '10' }, { id: 2, value: '20', label: '20' }];

  test('main-screen selects are 16px, tap sized and sized by their content', () => {
    withContext(PHONE, 390, 844, <SelectBox name="years" optionList={options} value="10" suffix=" yrs" sbChanged={() => {}} />);
    const select = document.getElementById('years');
    expect(select.style.fontSize).toBe('16px');
    expect(select.style.height).toBe('36px');
    expect(select.style.width).toBe('auto');
    expect(select.parentElement).toHaveClass('tw-phone-select');
  });

  test('dialog selects keep their box and only gain the 16px text', () => {
    withContext(PHONE, 390, 844, <SelectBox name="portfolios" optionList={options} value="10" suffix="" sbChanged={() => {}} />);
    const select = document.getElementById('portfolios');
    expect(select.style.fontSize).toBe('16px');
    expect(select.style.width).toBe('25vw');
    expect(select.parentElement).not.toHaveClass('tw-phone-select');
  });

  test('desktop is untouched', () => {
    withContext(DESKTOP, 1400, 900, <SelectBox name="years" optionList={options} value="10" suffix=" yrs" sbChanged={() => {}} />);
    const select = document.getElementById('years');
    expect(select.style.fontSize).toBe('12px');
    expect(select.style.width).toBe('4vw');
    expect(select.parentElement.className).toBe('');
  });
});

describe('opportunity table footer on phones', () => {
  test('only the arrow leaves the app; the slot around it and the Tara button do not', () => {
    const SetTaraSheetOpen = jest.fn();
    withContext(PHONE, 390, 844, <Viewer component={OppTable} props={viewerProps({ SetTaraSheetOpen })} />);
    redirectBackFromSeasonals.mockClear();

    fireEvent.click(document.querySelector('.opp-filter-left-space'));
    expect(redirectBackFromSeasonals).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Open Tara/ }));
    expect(SetTaraSheetOpen).toHaveBeenCalledWith(true);
    expect(redirectBackFromSeasonals).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Leave the Wave Viewer/ }));
    expect(redirectBackFromSeasonals).toHaveBeenCalledTimes(1);
  });

  test('the counts never print NaN% when the table is empty', () => {
    withContext(PHONE, 390, 844, <Viewer component={OppTable} props={viewerProps({ oppTableLength: 0 })} />);
    const counts = document.querySelector('.opp-footer-counts');
    expect(counts).toHaveTextContent('0 opps');
    expect(counts).not.toHaveTextContent('NaN');
  });
});

describe('bar tap on the bar chart', () => {
  test('phones: a tap opens the price chart for the year straight away', () => {
    const chartTo = jest.fn();
    const SetLineChartYear = jest.fn();
    withContext(PHONE, 390, 844, <Viewer component={SeasonalBarChart} props={viewerProps({ chartTo, SetLineChartYear })} />);
    fireEvent.click(screen.getByTestId('bar-2025'));
    expect(SetLineChartYear).toHaveBeenCalledWith('2025');
    expect(chartTo).toHaveBeenCalledWith(1);
    expect(document.querySelector('.phone-bar-readout')).toBeNull();
  });

  test('phones: press and hold reads out the year without leaving the bar chart', () => {
    const chartTo = jest.fn();
    const SetLineChartYear = jest.fn();
    withContext(PHONE, 390, 844, <Viewer component={SeasonalBarChart} props={viewerProps({ chartTo, SetLineChartYear })} />);
    fireEvent.click(screen.getByTestId('hold-2025'));
    expect(chartTo).not.toHaveBeenCalled();
    expect(SetLineChartYear).not.toHaveBeenCalled();
    const readout = document.querySelector('.phone-bar-readout');
    expect(readout).toHaveTextContent('2025');
    expect(readout).toHaveTextContent('-3.46%'); // the bar's own value, as drawn

    fireEvent.click(screen.getByRole('button', { name: 'Price Chart' }));
    expect(SetLineChartYear).toHaveBeenCalledWith('2025');
    expect(chartTo).toHaveBeenCalledWith(1);
    expect(document.querySelector('.phone-bar-readout')).toBeNull();
  });

  test('desktop still opens the price chart for the year straight away', () => {
    const chartTo = jest.fn();
    const SetLineChartYear = jest.fn();
    withContext(DESKTOP, 1400, 900, <Viewer component={SeasonalBarChart} props={viewerProps({ chartTo, SetLineChartYear })} />);
    fireEvent.click(screen.getByTestId('bar-2025'));
    expect(SetLineChartYear).toHaveBeenCalledWith('2025');
    expect(chartTo).toHaveBeenCalledWith(2);
    expect(document.querySelector('.phone-bar-readout')).toBeNull();
    expect(screen.queryByTestId('hold-2025')).toBeNull(); // no press-and-hold off phones
  });

  test('the phone controls panel labels every control', () => {
    const host = document.createElement('div');
    document.body.appendChild(host);
    withContext(PHONE, 390, 844, <Viewer component={SeasonalBarChart} props={viewerProps({ chartTo: noop, SetPhoneControlsOpen: noop, phoneControlsOpen: true, phoneControlsHost: host })} />);
    const labels = Array.from(host.querySelectorAll('.second-layer-label')).map((el) => el.textContent);
    expect(labels).toEqual(['Start Date', 'Ticker', 'Days Held', 'Years Analyzed', 'Election Cycle']);
    host.remove();
  });
});
