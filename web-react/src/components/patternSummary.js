// One-line, past-tense summary of the loaded pattern for the phone title bar.
// Engine numbers only (ChartData4 stats); returns null when anything is missing,
// so the line never shows a guessed value.
// "N yrs" is the engine's own sample (Num Winners + Num Losers): every COMPLETED year
// in the statistics. That can be one more than the years setting, because a window that
// has already finished this year is counted too (the Pattern Stats "Lookback" row says
// so in the same number, phonePatternStats.phoneLookbackLabel).
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const parseDate = (iso) => {
  const m = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return null;
  return new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
};

const label = (d) => `${MONTHS[d.getUTCMonth()]} ${d.getUTCDate()}`;

// ONE way to write a date range on the phone: "Dec 8 – Jan 6", a spaced en-dash. It is
// the house format (tw_dateformat.format_date_range: spaced because "Dec 8" itself has
// a space), which is also what Tara's list rows show. The title summary, the Pattern
// Details "Date Range" row and Tara now read the same.
export const phoneDateRange = (startLabel, endLabel) => `${startLabel} \u2013 ${endLabel}`;

const pct = (value) => {
  const n = parseFloat(String(value ?? '').replace('%', ''));
  return Number.isFinite(n) ? n : null;
};

export const patternSummary = ({ symbol, startDate, daysOut, stats }) => {
  if (!stats || !symbol) return null;
  const start = parseDate(startDate);
  const days = Number(daysOut);
  const winners = Number(stats['Num Winners']);
  const losers = Number(stats['Num Losers']);
  const median = pct(stats['Median Profit']);
  if (!start || !Number.isInteger(days) || days < 1) return null;
  if (!Number.isInteger(winners) || !Number.isInteger(losers) || winners + losers < 1 || median === null) return null;
  const end = new Date(start.getTime() + (days - 1) * 86400000);
  const range = phoneDateRange(label(start), label(end));
  const direction = stats['Trade Dir'] === 'short' ? 'short' : 'long';
  const years = winners + losers;
  const medianText = `${median > 0 ? '+' : ''}${median.toFixed(2)}%`;
  const text = `${range} ${direction}: ${winners} of ${years} yrs, median ${medianText}`;
  return {
    text,
    // The same numbers in fewer characters, longest first, for a bar too narrow for the
    // full line. The direction and the word "median" are never dropped: the sign of the
    // result only means something with its direction, and it is a median, not an average.
    variants: [
      text,
      `${range} ${direction}: ${winners}/${years} yrs, median ${medianText}`,
      `${range} ${direction} ${winners}/${years}, median ${medianText}`,
    ],
    spoken: `${symbol} ${direction} pattern ${label(start)} to ${label(end)} finished in its direction in ${winners} of ${years} past years. Median result ${medianText}.`,
  };
};
