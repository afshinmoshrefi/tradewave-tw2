import {
  allAvailableYearsProjectionLabel,
  allAvailableYearsProjectionShortLabel,
  isProjectionLegendLabel,
  selectedWindowProjectionLabel,
  selectedWindowProjectionShortLabel,
  shouldShowAllYearsProjectionControl,
} from './projectionLabels'

describe('projection labels', () => {
  test('describes the selected lookback window', () => {
    expect(selectedWindowProjectionLabel('30')).toBe(
      'Seasonal Projection (Based on Selected Window, 30 years)'
    )
  })

  test('describes all available history', () => {
    expect(allAvailableYearsProjectionLabel(39)).toBe(
      'Seasonal Projection (All Available Years, 39 years)'
    )
  })

  test('uses the singular form for one year', () => {
    expect(selectedWindowProjectionLabel(1)).toContain('1 year)')
  })

  test('phone legend labels are short and keep the year counts', () => {
    expect(selectedWindowProjectionShortLabel('20')).toBe('Seasonal (20 yrs)')
    expect(allAvailableYearsProjectionShortLabel(45)).toBe('Seasonal (all 45 yrs)')
    expect(selectedWindowProjectionShortLabel(1)).toBe('Seasonal (1 yr)')
    expect(selectedWindowProjectionShortLabel(0)).toBe('Seasonal (selected yrs)')
    expect(allAvailableYearsProjectionShortLabel(undefined)).toBe('Seasonal (all yrs)')
  })

  test('the legend keeps the projection lines in both wordings and nothing else', () => {
    expect(isProjectionLegendLabel(selectedWindowProjectionLabel(20))).toBe(true)
    expect(isProjectionLegendLabel(allAvailableYearsProjectionLabel(45))).toBe(true)
    expect(isProjectionLegendLabel(selectedWindowProjectionShortLabel(20))).toBe(true)
    expect(isProjectionLegendLabel(allAvailableYearsProjectionShortLabel(45))).toBe(true)
    expect(isProjectionLegendLabel('Volume')).toBe(false)
    expect(isProjectionLegendLabel('BB Lower')).toBe(false)
    expect(isProjectionLegendLabel(undefined)).toBe(false)
  })

  test('keeps the all-years control visible before its data has loaded', () => {
    expect(shouldShowAllYearsProjectionControl({
      projectionCapable: true,
      isMobile: false,
      selectedYears: 10,
      maxAvailableYears: 39,
    })).toBe(true)
  })

  test('hides the all-years control when both projections would be identical', () => {
    expect(shouldShowAllYearsProjectionControl({
      projectionCapable: true,
      isMobile: false,
      selectedYears: 39,
      maxAvailableYears: 39,
    })).toBe(false)
  })
})
