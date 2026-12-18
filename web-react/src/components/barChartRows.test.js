import { visibleBarRows } from './barChartRows'

const done = (year) => ({ year, pct: '1,2,-1', completed: true })

describe('visibleBarRows', () => {
  test('shown by default', () => {
    const rows = [done(2024), done(2025), { year: 2026, pct: '0,0,0', completed: false }]
    expect(visibleBarRows(rows)).toBe(rows)
    expect(visibleBarRows(rows, true)).toBe(rows)
  })
  test('off: the empty placeholder bar is hidden', () => {
    const rows = [done(2024), done(2025), { year: 2026, pct: '0,0,0', completed: false }]
    expect(visibleBarRows(rows, false).map(r => r.year)).toEqual([2024, 2025])
  })
  test('off: the in-progress bar is hidden', () => {
    const rows = [done(2024), done(2025), { year: 2026, pct: '3.1,4,-1', completed: false }]
    expect(visibleBarRows(rows, false).map(r => r.year)).toEqual([2024, 2025])
  })
  test('off: a finished current-year window is hidden too (owner 2026-12-18)', () => {
    const rows = [done(2024), done(2025), done(2026)]
    expect(visibleBarRows(rows, false, 2026).map(r => r.year)).toEqual([2024, 2025])
    expect(visibleBarRows(rows, false, '2026').map(r => r.year)).toEqual([2024, 2025])
    expect(visibleBarRows(rows, true, 2026)).toBe(rows)
  })
  test('off: past years stay when the newest bar is an earlier year', () => {
    const rows = [done(2023), done(2024), done(2025)]
    expect(visibleBarRows(rows, false, 2026)).toBe(rows)
  })
  test('off without a current year: only unfinished bars hide', () => {
    const rows = [done(2024), done(2025), done(2026)]
    expect(visibleBarRows(rows, false)).toBe(rows)
  })
  test('rows without the completed flag are kept', () => {
    const rows = [{ year: 2025, pct: '1,1,1' }]
    expect(visibleBarRows(rows, false)).toBe(rows)
    expect(visibleBarRows(null, false)).toEqual([])
  })
})
