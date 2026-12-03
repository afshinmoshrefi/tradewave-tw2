# TW-TASK-0040: Desktop Wave Stats redesign - Pattern Stats and Pattern Details tables

- Status: verified on dev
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
- Branch `claude/stats-table-redesign-20261203`. Source SHA 79294997a577ff1ee6e2b939b66e791581edc5a2 (frontend artifact `web-react/releases/build-79294997a577ff1ee6e2b939b66e791581edc5a2`). Rollback: `cd /home/flask/web-react && sudo -u flask ln -sfn releases/build-e5d74c5a2001eda09814a7b61e5b99b7d2bc76f8 build`. Backend unchanged.
- Follow-ups: phone layout (owner chose later); Tara knowledge text (`appserver/appserver/chatbot_knowledge.txt`, methodology KB) still names the old desktop boxes; `tools/ui_capture/capture.js` looks for `.bottom-panel-tabs`, which is not on main, so tradeDetail captures fail there (a one-off copy `capture_tw40.js` switches the swiper and closes the getting-started video).

## Environment Verification

Dev: verified 2026-12-03 by Claude Code. Frontend pointer switched to build-79294997, `python -m web.react_build` preflight OK, `/healthz` frontend=ok. Rendered Puppeteer capture of AAPL Dec 2 +16d, 24 years, light and dark at 1920x1080: both tables and the chart in one row, TradeWave Ratio shown for the entitled capture user, Trend Alignment colored with arrow. Evidence: `/home/flask/tools/ui_capture/out/tw40/`. Staging: not checked. Production: not checked.

## History

- 2026-12-03, Claude Code: live on dev and verified (see above).
- 2026-12-03, Claude Code: claimed, implemented, unit tests pass (patternStatsRows, BottomPanelTabs).
