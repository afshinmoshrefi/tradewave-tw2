const yearCount = (value) => {
  const years = parseInt(value, 10)
  if (!Number.isFinite(years) || years <= 0) return 'available history'
  return `${years} ${years === 1 ? 'year' : 'years'}`
}

export const selectedWindowProjectionLabel = (selectedYears) =>
  `Seasonal Projection (Based on Selected Window, ${yearCount(selectedYears)})`

export const allAvailableYearsProjectionLabel = (maxAvailableYears) =>
  `Seasonal Projection (All Available Years, ${yearCount(maxAvailableYears)})`

// Phone legend: the full labels above are three lines tall and still clipped on a
// 320-430px screen. Same two lines, short enough to share one or two legend rows.
const shortYearCount = (value) => {
  const years = parseInt(value, 10)
  if (!Number.isFinite(years) || years <= 0) return null
  return `${years} ${years === 1 ? 'yr' : 'yrs'}`
}

export const selectedWindowProjectionShortLabel = (selectedYears) => {
  const years = shortYearCount(selectedYears)
  return years ? `Seasonal (${years})` : 'Seasonal (selected yrs)'
}

export const allAvailableYearsProjectionShortLabel = (maxAvailableYears) => {
  const years = shortYearCount(maxAvailableYears)
  return years ? `Seasonal (all ${years})` : 'Seasonal (all yrs)'
}

// Legend entries the price chart keeps: both projection lines, in either wording.
export const isProjectionLegendLabel = (text) =>
  typeof text === 'string' && (text.startsWith('Seasonal Projection') || text.startsWith('Seasonal ('))

// The control must not depend on the projection data already being loaded.
// When the line is off, turning it on is what starts that fetch.
export const shouldShowAllYearsProjectionControl = ({
  projectionCapable,
  isMobile,
  selectedYears,
  maxAvailableYears,
}) => {
  const selected = parseInt(selectedYears, 10)
  const maximum = parseInt(maxAvailableYears, 10)
  return projectionCapable === true
    && isMobile !== true
    && Number.isFinite(maximum)
    && maximum > 0
    && selected !== maximum
}
