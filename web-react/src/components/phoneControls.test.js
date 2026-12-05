import { phoneControlsShouldClose, phonePriceChartPastYear } from './phoneControls'

const AAPL = '2|AAPL|2026-12-08|30|20|cons|0'
const MSFT = '2|MSFT|2026-12-08|30|20|cons|0'

test('the panel closes once a change made in it has loaded', () => {
  expect(phoneControlsShouldClose({ open: true, keyAtOpen: AAPL, loadedKey: MSFT })).toBe(true)
  expect(phoneControlsShouldClose({ open: true, keyAtOpen: AAPL, loadedKey: '2|AAPL|2026-12-08|45|20|cons|0' })).toBe(true)
})

test('a reload of the same view, or a closed panel, changes nothing', () => {
  expect(phoneControlsShouldClose({ open: true, keyAtOpen: AAPL, loadedKey: AAPL })).toBe(false)
  expect(phoneControlsShouldClose({ open: false, keyAtOpen: AAPL, loadedKey: MSFT })).toBe(false)
  expect(phoneControlsShouldClose({ open: true, keyAtOpen: AAPL, loadedKey: '' })).toBe(false)
})

const YEARS = [{ year: 2024 }, { year: 2025 }, { year: 2026 }]

test('a phone showing a past year on the Price Chart page gets a way back', () => {
  expect(phonePriceChartPastYear({ isPhone: true, showCurrent: false, lineChartYear: 2015, yearRows: YEARS })).toBe(2015)
  expect(phonePriceChartPastYear({ isPhone: true, showCurrent: false, lineChartYear: '2025', yearRows: YEARS })).toBe(2025)
})

test('nothing to go back from on the current chart, the latest year, or a desktop', () => {
  expect(phonePriceChartPastYear({ isPhone: true, showCurrent: true, lineChartYear: 2015, yearRows: YEARS })).toBeNull()
  expect(phonePriceChartPastYear({ isPhone: true, showCurrent: false, lineChartYear: 2026, yearRows: YEARS })).toBeNull()
  expect(phonePriceChartPastYear({ isPhone: true, showCurrent: false, lineChartYear: 0, yearRows: YEARS })).toBeNull()
  expect(phonePriceChartPastYear({ isPhone: true, showCurrent: false, lineChartYear: 2015, yearRows: [] })).toBeNull()
  expect(phonePriceChartPastYear({ isPhone: false, showCurrent: false, lineChartYear: 2015, yearRows: YEARS })).toBeNull()
})
