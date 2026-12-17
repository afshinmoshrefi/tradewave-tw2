// Text for the "i" on the desktop Cumulative Return chart (owner 2026-12-17). It says
// how the lines are built, from the code that builds them: cumulativeReturn() in
// Common.js (each year's bar-chart result compounded, short patterns sign-flipped, the
// empty placeholder bar skipped) and the S&P 500 comparison request in
// SeasonalBarChart.js (SPX from Jan 1 for a full year, same years). History only.
export const CUMULATIVE_RETURN_INFO = [
  'What this pattern added up to over the years shown. Each point is one year: that year\'s result for this date window (the bar on the bar chart), compounded on top of all the years before it, starting from 0%.',
  'For a short pattern, a fall in price counts as a gain. The empty bar of a window that has not opened yet is left out.',
  'The S&P 500 Buy & Hold line does the same with the S&P 500\'s full-year change (Jan 1 to Dec 31) over the same years. Both lines use one scale.',
  'These are past results only.',
]
