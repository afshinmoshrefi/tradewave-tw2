// Phone help, one entry per swipe page (keys = bottomSlides.js MOBILE_SLIDES).
// Plain language for a phone screen: what you are looking at, why it helps, how to use it.
// Historical data only - never advice, never a forecast. No em-dashes.

export const PHONE_HELP = Object.freeze({
  bar_chart: {
    title: 'Profit Bar Chart',
    what: [
      'Each bar is one past year. It shows how the price moved between your start date and your end date in that year.',
      'Green bars are years the price went up. Red bars are years it went down. A green year is a win for a long pattern. A red year is a win for a short pattern.',
      'With MFE and MAE on, the light cap above a bar is the best point reached inside the window. The pink part below zero is the worst drop along the way.',
    ],
    why: 'A pattern is not one number. Here you see at a glance if it held in most years or rests on one big year, and how deep the losing years went.',
    how: [
      'Tap the down triangle at the top to change the start date, ticker, days, years or cycle.',
      'Swipe left for the Trend Chart, Pattern Stats and more.',
    ],
  },
  seasonal_chart: {
    title: 'Trend Chart',
    what: [
      'The line is the typical path of this symbol through the year, built from every year in the sample.',
      'The dashed window is your pattern. Its left edge is the start date and its right edge is the end date.',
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
      'The numbers behind the pattern for the years you chose.',
    ],
    terms: [
      ['Winners and Losers', 'How many years the pattern finished in its direction, and how many did not.'],
      ['% Profitable', 'Winning years as a share of all years in the sample.'],
      ['Avg Gain and Avg Loss', 'The average result of the winning years and of the losing years.'],
      ['Median Gain', 'The middle year. One huge year cannot distort it.'],
      ['Cumulative', 'The result of using only this window every year, compounded.'],
      ['S&P 500 B/H', 'Buy and hold of the S&P 500 over the same years, the benchmark to beat.'],
      ['Sharpe Ratio', 'Return compared with how bumpy the results were. Higher is smoother.'],
      ['TWR', 'TradeWave Ratio. Like Sharpe, but it also counts the best point reached inside each year.'],
      ['Alignment', 'Whether the last one to two weeks of movement agree with the pattern direction. Context, not a forecast.'],
    ],
    why: 'Charts help you see. These numbers help you measure. A pattern earns its place when its cumulative return beats simply holding the market.',
    how: [
      'Few years make any number fragile. Check the sample size before trusting a high win rate.',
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
      'Compare the AI Win Probability with the historical win rate on Pattern Stats. They measure different things.',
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
      'The second line is the S&P 500 over the same years, for comparison.',
    ],
    why: 'It shows the long run effect of the pattern in one line, and whether it beat simply holding the market.',
    how: [
      'Change the years with the down triangle at the top to test a longer or shorter history.',
    ],
  },
});

export const phoneHelpFor = (slide) => PHONE_HELP[slide] || null;
