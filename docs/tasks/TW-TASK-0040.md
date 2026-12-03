# TW-TASK-0040: Desktop Wave Stats redesign - Pattern Stats and Pattern Details tables

- Status: in-progress
- Priority: P2 - presentation change to the desktop Wave Stats view
- First observed / last updated: 2026-12-03
- Executor/session/claim time: Claude Code, 2026-12-03
- Authorization: Afshin, 2026-12-03: design from `screenshots/ss.png` (mock-up numbers are made up, the design matters); Avg Gain = winning years only (1A); desktop now, phone later (2A); "go". Dev only.

## Goal, Scope and Acceptance

Replace the six desktop boxes (Wave Detail, Wave Profit Loss, Wave Stats, Wave Info, General + chart) with one row: two plain grid tables and the Cumulative Return chart.

- Pattern Stats: Lookback, Num Winners, Num Losers, % Winners, % Loser, Avg Gain, Avg Loss, Std Dev.
- Pattern Details: Seasonal Bias (Bullish/Bearish), Date Range, Calendar Days Hold, Sharpe Ratio, TradeWave Ratio (entitled users only, unchanged gate), Trend Alignment (info popup + arrow kept), Cumulative Return, S&P Buy & Hold.
- Removed from desktop: Symbol, Median Gain, Securities Group, Last Price, TradeWave.AI label, the second Avg Gain value.
- % Loser = 100 - server Percent Profitable (2 decimals). All other values come from the appserver unchanged.
- Out of scope: phone layout (`TradeDetailMobile.js`), CSV export, Tara knowledge text that names the old boxes (follow-up).

## Implementation and Handoff

- `web-react/src/components/patternStatsRows.js` (+ test): row builders.
- `PatternTable.js` + `styles/PatternTable.css`: the grid table.
- `useStockLastPrice.js`: last-price fetch moved out of `VisualTableDesc.js`, so `lastPrice` (Tara context, trend tooltips) still loads after the General box left the desktop view.
- `TradeDetail.js`, `styles/TradeDetail.css`: new one-row layout.
- Branch `claude/stats-table-redesign-20261203`. SHAs: pending.

## Environment Verification

Dev: pending. Staging: not checked. Production: not checked.

## History

- 2026-12-03, Claude Code: claimed, implemented, unit tests pass (patternStatsRows, BottomPanelTabs).
