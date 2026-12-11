import { AI_COLUMNS } from './opportunityAIScores'

export const DEFAULT_OPPORTUNITY_SORT = Object.freeze({
  column: 'sharpe_ratio',
  direction: 'd',
})

// This is intentionally independent of column visibility. The Sort by control
// can use any available field without making the table wider.
export const OPPORTUNITY_SORT_FIELDS = Object.freeze([
  Object.freeze({
    column: 'sharpe_ratio',
    shortLabel: 'Sharpe Ratio',
    label: 'Sharpe Ratio',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
  }),
  Object.freeze({
    column: 'symbol',
    shortLabel: 'Ticker',
    label: 'Ticker',
    ascendingLabel: 'A to Z',
    descendingLabel: 'Z to A',
    ascendingMark: 'A-Z',
    descendingMark: 'Z-A',
    preferredDirection: 'a',
  }),
  Object.freeze({
    column: 'date',
    shortLabel: 'Start Date',
    label: 'Start Date',
    ascendingLabel: 'Earliest first',
    descendingLabel: 'Latest first',
    preferredDirection: 'a',
  }),
  Object.freeze({
    column: 'daysOut',
    shortLabel: 'Days',
    label: 'Pattern Length',
    ascendingLabel: 'Shortest first',
    descendingLabel: 'Longest first',
    preferredDirection: 'a',
  }),
  Object.freeze({
    column: 'lOrS',
    shortLabel: 'Direction',
    label: 'Direction',
    ascendingLabel: 'Long first',
    descendingLabel: 'Short first',
    ascendingMark: 'Long',
    descendingMark: 'Short',
    preferredDirection: 'a',
  }),
  Object.freeze({
    column: 'avg_profit',
    shortLabel: 'Avg Profit',
    label: 'Average Profit',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
  }),
  Object.freeze({
    column: 'avg_profit2',
    shortLabel: 'TW Average',
    label: 'TradeWave Average',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
    requiresSR2: true,
  }),
  Object.freeze({
    column: 'sharpe_ratio2',
    shortLabel: 'TW Ratio',
    label: 'TradeWave Ratio',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
    requiresSR2: true,
  }),
  Object.freeze({
    column: 'TL',
    shortLabel: 'Trend Long',
    label: 'Trend Long',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
  }),
  Object.freeze({
    column: 'price',
    shortLabel: 'Price',
    label: 'Price',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
  }),
  Object.freeze({
    column: 'ml_score',
    shortLabel: 'AI Score',
    label: 'AI Score',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
    requiresAI: true,
  }),
  Object.freeze({
    column: 'win_prob',
    shortLabel: 'AI Win%',
    label: 'AI Win%',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
    requiresAI: true,
  }),
  Object.freeze({
    column: 'pred_return',
    shortLabel: 'Pred. Return',
    label: 'Predicted Ending Return',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
    requiresAI: true,
  }),
  Object.freeze({
    column: 'pred_mfe',
    shortLabel: 'Est. Best Move',
    label: 'Estimated Best Move',
    ascendingLabel: 'Lowest first',
    descendingLabel: 'Highest first',
    preferredDirection: 'd',
    requiresAI: true,
  }),
])

const OPPORTUNITY_SORT_COLUMNS = new Set(OPPORTUNITY_SORT_FIELDS.map(field => field.column))

export const opportunitySortValue = (column, direction) => `${column}:${direction}`

export const parseOpportunitySortValue = value => {
  const [column, direction, extra] = String(value || '').split(':')
  if (extra !== undefined || !OPPORTUNITY_SORT_COLUMNS.has(column)) return null
  if (direction !== 'a' && direction !== 'd') return null
  return { column, direction }
}

export const opportunitySortUsesAI = sort => {
  const column = typeof sort === 'string' ? sort : sort && sort.column
  return AI_COLUMNS.includes(column)
}

export const selectOpportunitySortFields = ({
  hasAI = false,
  mlEnabled = false,
  marketEligible = true,
  showSR2 = false,
} = {}) => {
  const allowAI = Boolean(hasAI && mlEnabled && marketEligible)
  return OPPORTUNITY_SORT_FIELDS.filter(field => {
    if (field.requiresAI && !allowAI) return false
    if (field.requiresSR2 && !showSR2) return false
    return true
  })
}

// The Sort by box shows a short label so the control row stays narrow (owner
// 2026-12-11). The arrow matches the table header: up = highest/latest/longest first.
export const opportunitySortShortLabel = (field, direction) => {
  const mark = direction === 'a'
    ? (field.ascendingMark || '\u25BC')
    : (field.descendingMark || '\u25B2')
  return `${field.shortLabel || field.label} ${mark}`
}

export const buildOpportunitySortOptions = availability => (
  selectOpportunitySortFields(availability).flatMap(field => {
    const directions = field.preferredDirection === 'a' ? ['a', 'd'] : ['d', 'a']
    return directions.map(direction => ({
      value: opportunitySortValue(field.column, direction),
      column: field.column,
      direction,
      fieldLabel: field.label,
      directionLabel: direction === 'a' ? field.ascendingLabel : field.descendingLabel,
      label: `${field.label}: ${direction === 'a' ? field.ascendingLabel : field.descendingLabel}`,
      shortLabel: opportunitySortShortLabel(field, direction),
      isAI: Boolean(field.requiresAI),
    }))
  })
)
