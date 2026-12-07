// "Explain This Pattern" (owner 2026-12-07; reviewed by Fable, Astra and Carbon): a short
// plain-English article for an absolute beginner about the pattern loaded in the Wave
// Viewer. A fixed template filled ONLY with the engine's own values (ChartData4 rows and
// stats, the same ones the screen shows), so it cannot invent a number. Rules from the panel:
//   - counts, never a bare percent headline ("10 of 11 years", not "91%");
//   - the losing years are always named, and a weak price trend goes in the headline plus
//     a warning box;
//   - past tense, no advice words, history only;
//   - the S&P buy-and-hold figure is shown with what makes it a different kind of result.
// Engine rules mirrored for wording only: a long year wins when its return is >= 0, a short
// year when it is < 0; "Avg Profit" is the average of the WINNING years, "Avg Profit - All"
// and "Median Profit" cover every year; the trend label uses trendAlignmentLabel.

import { trendAlignmentLabel, hasUsableTrendScore } from './trendScoreState'

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
  'September', 'October', 'November', 'December']

const isNum = value => typeof value === 'number' && Number.isFinite(value)
const signed = value => `${value > 0 ? '+' : ''}${value.toFixed(2)}%`
const yearsWord = n => (n === 1 ? 'year' : 'years')

const longDate = (iso) => {
  const [, m, d] = String(iso || '').split('-').map(Number)
  return m >= 1 && m <= 12 && d ? `${MONTHS[m - 1]} ${d}` : ''
}
const addDays = (iso, days) => {
  const d = new Date(`${iso}T00:00:00Z`)
  if (Number.isNaN(d.getTime())) return ''
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

// One ChartData4 row -> { year, ret, mfe, mae, completed } or null.
export const parseYearRow = (row) => {
  const parts = String(row?.pct || '').split(',').map(Number)
  if (parts.length < 3 || !parts.every(isNum) || !Number.isInteger(Number(row?.year))) return null
  return { year: Number(row.year), ret: parts[0], mfe: parts[1], mae: parts[2], completed: row.completed !== false }
}

const listYears = items => (items.length <= 1 ? items.join('')
  : `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`)

// The article, or null when there is not enough engine data to write it.
export const buildPatternArticle = ({ symbol, company, startDate, daysOut, rows, stats, benchmarkReturn }) => {
  if (!stats || !Array.isArray(rows) || !symbol || !startDate) return null
  const years = rows.map(parseYearRow).filter(row => row && row.completed)
  const winners = Number(stats['Num Winners'])
  const losers = Number(stats['Num Losers'])
  const sample = winners + losers
  if (!Number.isInteger(winners) || !Number.isInteger(losers) || sample < 1 || years.length !== sample) return null

  const short = stats['Trade Dir'] === 'short'
  const won = row => (short ? row.ret < 0 : row.ret >= 0)
  const losing = years.filter(row => !won(row))
  if (losing.length !== losers) return null   // never name years the engine did not count

  const sym = String(symbol).toUpperCase()
  const who = company ? `${company} (${sym})` : sym
  const days = Number(daysOut)
  const from = longDate(startDate)
  const to = longDate(addDays(startDate, days - 1))
  const first = years[0].year
  const last = years[years.length - 1].year
  const moved = short ? 'fell' : 'rose'

  // Price trend (Trend Long for a long pattern, Trend Short for a short one).
  const trendKey = short ? 'Trend Short' : 'Trend Long'
  const trendOk = hasUsableTrendScore(stats, short ? 'short' : 'long')
  const trendScore = trendOk ? Number(stats[trendKey]) : null
  const trendLabel = trendOk ? trendAlignmentLabel(trendScore) : 'Unavailable'

  const headTrend = trendLabel === 'Against' ? ', With the Price Trend Against It'
    : trendLabel === 'Neutral' ? ', With a Neutral Price Trend' : ''
  const headline = `${who} From ${from} to ${to}: ${short ? 'Fell' : 'Rose'} in ${winners} of ${sample} Years${headTrend}`

  let alert = null
  if (trendLabel === 'Against' || trendLabel === 'Neutral') {
    alert = {
      level: trendLabel === 'Against' ? 'against' : 'neutral',
      text: `Price trend: ${trendLabel} (${trendScore} out of 100). ${trendLabel === 'Against'
        ? `Recent price movement runs against this pattern, so the charts and the current trend do not agree.`
        : `Recent price movement gives no clear confirmation of this pattern.`} TradeWave's method acts only when the bars, the trend chart and the stats agree.`,
    }
  }

  // Year by year.
  const yearLines = [`${sym} ${moved} in ${winners} of these ${sample} windows.`]
  if (losing.length === 0) {
    yearLines.push(`It did so in every one of these years. A record with no misses still covers only ${sample} ${yearsWord(sample)}.`)
  } else if (losing.length <= 3) {
    const named = losing.map(row => `${row.year} (${signed(row.ret)})`)
    yearLines.push(`The ${losing.length === 1 ? 'year that did not' : `${losing.length} years that did not`} ${short ? 'fall' : 'rise'}: ${listYears(named)}.`)
  } else {
    const worst = losing.reduce((a, b) => (short ? (b.ret > a.ret ? b : a) : (b.ret < a.ret ? b : a)))
    yearLines.push(`${losing.length} years went the other way. The worst was ${worst.year}, at ${signed(worst.ret)}.`)
  }
  const best = years.reduce((a, b) => (short ? (b.ret < a.ret ? b : a) : (b.ret > a.ret ? b : a)))
  yearLines.push(`The ${short ? 'biggest drop' : 'best year'} was ${best.year}, at ${signed(best.ret)}.`)

  // The numbers.
  const numberLines = []
  const avgWin = stats['Avg Profit']
  const avgLoss = stats['Avg Loss']
  if (avgWin) {
    numberLines.push(`In the ${winners} winning ${yearsWord(winners)}, the average gain${short ? ' for a short position' : ''} was ${avgWin}.`
      + (losers === 1 && avgLoss ? ` The losing year finished at ${avgLoss}.`
        : losers > 1 && avgLoss ? ` In the ${losers} losing years, the average loss was ${avgLoss}.` : ''))
  }
  if (stats['Avg Profit - All'] && stats['Median Profit']) {
    numberLines.push(`Across all ${sample} years, the average result was ${stats['Avg Profit - All']} and the middle result (the median) was ${stats['Median Profit']}.`)
  }
  if (!short) {
    const dip = years.reduce((a, b) => (b.mae < a.mae ? b : a))
    if (dip.mae < 0) numberLines.push(`Inside the window, the deepest dip in any year was ${signed(dip.mae)} (${dip.year}). A year that finished up could still fall first.`)
  }
  if (stats['Sharpe Ratio'] !== undefined && stats['Sharpe Ratio'] !== null && stats['Sharpe Ratio'] !== '') {
    numberLines.push(`The Sharpe ratio was ${stats['Sharpe Ratio']}. It compares the average result with how much the results varied from year to year; higher means steadier.`)
  }
  if (stats['Cumulative Return']) {
    numberLines.push(`Taking only this ${days}-day window each year, the results compounded to ${stats['Cumulative Return']} over the ${sample} years.`
      + (benchmarkReturn ? ` The S&P Buy & Hold figure on the same screen is ${benchmarkReturn}. That is for holding the market all year, every year, so it is a different kind of result.` : ''))
  }

  const sections = [
    {
      id: 'what',
      heading: "What You're Looking At",
      paragraphs: [
        'A seasonal pattern compares the same calendar window across many years, to see how often a stock moved the same way at the same time of year.',
        `This one is ${who} from ${from} to ${to}, a ${days}-day window, over ${sample} completed ${yearsWord(sample)} (${first} to ${last}).`,
      ],
    },
    { id: 'bars', heading: 'Year by Year', image: 'bar', paragraphs: [yearLines.join(' ')] },
    {
      id: 'trend',
      heading: 'The Typical Path',
      image: 'trend',
      paragraphs: [`The trend chart shows the average path of ${sym} through the calendar in these years, with the window shaded. It shows the shape the past years took on average, not a promise for this year.`],
    },
    { id: 'numbers', heading: 'The Numbers in Plain Words', paragraphs: numberLines },
    {
      id: 'method',
      heading: 'How TradeWave Reads It',
      paragraphs: [
        'TradeWave reads the bars first, then the trend chart, then the stats, and acts only when all three agree. Seasonality sets the bias, not the trigger. The exit and the stop are set before any entry.',
        trendOk
          ? `Today the price trend is ${trendLabel} (${trendScore} out of 100).`
          : 'Today there is no current price trend score for this symbol.',
      ],
    },
  ]
  const footer = `History only, not a forecast or a recommendation.${stats.last_trade_date ? ` Prices as of ${stats.last_trade_date}.` : ''} Source: TradeWave.ai`
  return { headline, alert, sections, footer }
}

// The same article as plain text, for Copy.
export const patternArticleText = article => [
  article.headline,
  article.alert ? article.alert.text : null,
  ...article.sections.flatMap(section => [section.heading, ...section.paragraphs]),
  article.footer,
].filter(Boolean).join('\n\n')

// Words a history-only explainer never uses (lint for the template and for tests).
export const ADVICE_WORDS = /\b(buy|sell|should|will|expect|expected|target|forecasted|guarantee|guaranteed|recommend|recommended|predict|predicted)\b/i
export const adviceWordsIn = text => String(text).replace(/S&P Buy & Hold|buy-and-hold|buy and hold/gi, '')
  .replace(/not a forecast or a recommendation/gi, '').match(new RegExp(ADVICE_WORDS, 'gi')) || []
