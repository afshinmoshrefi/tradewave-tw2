// Phone help, one entry per swipe page (keys = bottomSlides.js MOBILE_SLIDES).
// Plain language for a phone screen: what you are looking at, why it helps, how to use it.
// Historical data only - never advice, never a forecast. No em-dashes.
// Titles and terms use the SAME words as the page on screen: the bar chart is the
// "Gain-Loss Bar Chart" (Common.js brand name), and the Pattern Stats terms are the row
// labels of the two lists (patternStatsRows.js). PhoneChartHelp.test.js enforces the latter.

export const PHONE_HELP = Object.freeze({
  bar_chart: {
    title: 'Gain-Loss Bar Chart',
    what: [
      'Each bar is one past year. It shows how the price moved between your start date and your end date in that year.',
      'Green bars are years the price went up. Red bars are years it went down. A green year is a win for a long pattern. A red year is a win for a short pattern.',
      'With MFE and MAE on, the light cap above a bar is the best point reached inside the window. The pink part below zero is the worst drop along the way.',
      'The line under the name sums the pattern up: its dates, its direction, how many past years it finished in that direction, and the median result.',
      'Median is the middle year, not the average, so one huge year cannot distort it. The AvgP column in the table and Tara\'s "avg" are averages, so they can differ from it.',
    ],
    why: 'A pattern is not one number. Here you see at a glance if it held in most years or rests on one big year, and how deep the losing years went.',
    how: [
      'Tap the down triangle at the top to change the start date, ticker, days, years or cycle.',
      'Swipe left for the Trend Chart, Pattern Stats and more.',
      'The dots under the chart show which page you are on. Tap a dot to jump to that page.',
    ],
  },
  seasonal_chart: {
    title: 'Trend Chart',
    what: [
      'The line is the typical path of this symbol through the year, built from every year in the sample.',
      'The dashed window is your pattern. Its left edge is the start date and its right edge is the end date.',
    ],
    terms: [
      ['SR', 'Sharpe Ratio: return compared with how bumpy the results were. With TradeWave Ratio turned on, it follows after a slash.'],
      ['Avg Gain (Avg)', 'The average result of the winning years.'],
      ['% Wins (Wins)', 'Winning years as a share of all years in the sample.'],
      ['Cum Ret (Cum)', 'Cumulative return: the result of using only this window every year, compounded.'],
    ],
    why: 'It shows the path, not only the ending. You see where the move usually starts, where it pauses and where seasonal strength fades. That helps you judge timing and avoid being surprised by a normal pullback.',
    how: [
      'Drag the left handle to move the start date.',
      'Drag the right handle to make the pattern longer or shorter.',
      'The numbers under the chart and every other page update to the new window.',
      'Tick Jan-Dec to see the calendar year from January.',
    ],
    note: 'The Trend Chart is history, not a forecast.',
  },
  trade_detail: {
    title: 'Pattern Stats',
    what: [
      'The numbers behind the pattern for the years you chose, in two lists: Pattern Stats first, then Pattern Details. Scroll down to see the second list.',
    ],
    terms: [
      ['Lookback', 'How many past years are in the sample. With an election cycle filter on, it counts only that kind of year. When this year\'s window has already finished it is counted too, so the sample can be one more than your years setting. The line under the name uses the same count.'],
      ['Num Winners and Num Losers', 'How many years the pattern finished in its direction, and how many did not.'],
      ['% Winners', 'Winning years as a share of all years in the sample.'],
      ['Avg Gain and Avg Loss', 'The average result of the winning years, and of the losing years.'],
      ['Median Gain', 'The middle year of all years. One huge year cannot distort it.'],
      ['Std Dev', 'How much the result changed from year to year. Lower means steadier.'],
      ['Seasonal Bias', 'Bullish means the pattern is measured as a long. Bearish means it is measured as a short.'],
      ['Date Range and Calendar Days Hold', 'The first and last day of the window, and how many calendar days it lasts.'],
      ['Sharpe Ratio', 'Return compared with how bumpy the results were. Higher is smoother.'],
      ['TradeWave Ratio', 'Like Sharpe, but it also counts the best point reached inside each year. Shown when your plan includes it and it is turned on in Settings.'],
      ['Trend Alignment', 'Whether the last one to two weeks of movement agree with the pattern direction. Context, not a forecast.'],
      ['Cumulative Return', 'The result of using only this window every year, compounded.'],
      ['S&P Buy & Hold', 'Buy and hold of the S&P 500 over the same years, the benchmark to compare with.'],
    ],
    why: 'Charts help you see. These numbers help you measure. A pattern earns its place when its cumulative return beats simply holding the market.',
    how: [
      'Few years make any number fragile. Check Lookback before trusting a high % Winners.',
      'Tap the i beside Trend Alignment to see how that score is built.',
    ],
  },
  ai_scores: {
    title: 'AI Scores',
    what: [
      'A machine learning model reads current market inputs for this pattern and gives model estimates.',
    ],
    terms: [
      ['AI Return Rank', 'Where the predicted return sits among the model reference, from 0 to 100. It is not a probability of profit.'],
      ['AI Win Probability', 'The model estimate that the move goes in the pattern direction over its horizon.'],
      ['Predicted Return and MFE', 'The model estimate of the return, and of the best point reached, over its horizon.'],
    ],
    why: 'History tells you what usually happened. The AI Scores add a second, current view, so you can see when today looks stronger or weaker than the usual year.',
    how: [
      'Compare the AI Win Probability with % Winners on Pattern Stats. They measure different things.',
    ],
    note: 'Model output, not a recommendation.',
  },
  price_chart: {
    title: 'Price Chart',
    what: [
      'The real recent price of this symbol, with its 50 day average.',
      'The dotted lines show where the price would go if it followed its seasonal pattern: one from your selected window and years, one from all available years.',
      'E marks past earnings dates. Est marks the next expected earnings date.',
    ],
    why: 'It puts the pattern in today\'s context. You see where the price is now, how it got there, and whether an earnings date falls inside your window.',
    how: [
      'Swipe right to go back to the pattern pages.',
    ],
    note: 'The seasonal lines are history laid over today, not a forecast.',
  },
  cumulative_return: {
    title: 'Cumulative Return',
    what: [
      'The growth from using only this window every year, compounded year after year.',
      'The second line is S&P Buy & Hold: the S&P 500 held over the same years, for comparison.',
      'Both lines share one scale, so a small pattern next to a large market looks exactly that small.',
    ],
    why: 'It shows the long run effect of the pattern in one line, and whether it beat simply holding the market.',
    how: [
      'Tap S&P Buy & Hold above the chart to hide that line and see the pattern line in detail. Tap again to bring it back.',
      'Change the years with the down triangle at the top to test a longer or shorter history.',
    ],
  },
});

export const phoneHelpFor = (slide) => PHONE_HELP[slide] || null;
