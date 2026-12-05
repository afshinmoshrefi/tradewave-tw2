import { normalizeTaraRow } from './taraListRows';

const MAX_GUIDED_QUESTIONS = 3;

const cleanSymbol = (value) => {
  const symbol = String(value || '').trim().toUpperCase();
  return /^[A-Z][A-Z0-9.-]{0,14}$/.test(symbol) ? symbol : '';
};

export const normalizeTaraGuidedQuestions = (value) => {
  if (!Array.isArray(value)) return [];
  const seen = new Set();
  const questions = [];
  for (const item of value) {
    if (!item || typeof item !== 'object') continue;
    const label = typeof item.label === 'string' ? item.label.trim().slice(0, 60) : '';
    const prompt = typeof item.prompt === 'string' ? item.prompt.trim().slice(0, 240) : '';
    const key = prompt.toLowerCase();
    if (!label || !prompt || seen.has(key)) continue;
    seen.add(key);
    // "Load #1": the exact setup of a listed row rides along and is sent back as data.
    const row = item.row == null ? null : normalizeTaraRow(item.row);
    questions.push(row ? { label, prompt, row } : { label, prompt });
    if (questions.length === MAX_GUIDED_QUESTIONS) break;
  }
  return questions;
};

// Starter cards are BELIEFS people already hold (Tara deep dive 2026-12-04): each one
// opens a year-by-year test, not a menu. "Study SYMBOL" stays first while a chart is
// loaded (owner 2026-12-03).
export const BELIEF_CARDS = [
  { label: 'Does Exxon follow oil?', prompt: 'When crude oil was down in November, what did XOM do in December?' },
  { label: 'As January goes, so goes the year?', prompt: 'When SPY was up in January, what did SPY do from February 1 to December 31?' },
];

export const taraStarterQuestions = (currentSymbol) => {
  const symbol = cleanSymbol(currentSymbol);
  return normalizeTaraGuidedQuestions([
    symbol ? {
      label: `Study ${symbol}`,
      prompt: `Analyze ${symbol}'s current seasonal pattern`,
    } : {
      label: 'Find opportunities',
      prompt: 'Show me bullish S&P 500 stock patterns this time of year',
    },
    {
      label: 'Is this year normal?',
      prompt: symbol ? `Is this year normal for ${symbol}?` : 'Is this year normal for the S&P 500?',
    },
    ...BELIEF_CARDS,
  ]);
};

// The only card before the first question (owner 2026-12-04): the capability answer
// then lists every TradeWave feature with its own cards.
export const taraIntroQuestions = () => [{ label: 'What can I ask?', prompt: 'What can I ask?' }];

export const taraRetryQuestions = (currentSymbol, originalPrompt = '') => {
  const symbol = cleanSymbol(currentSymbol);
  const retryPrompt = typeof originalPrompt === 'string'
    ? originalPrompt.trim().slice(0, 240)
    : '';
  return normalizeTaraGuidedQuestions([
    retryPrompt && {
      label: 'Try the question again',
      prompt: retryPrompt,
    },
    symbol && {
      label: `Retry ${symbol}`,
      prompt: `Load ${symbol}'s seasonal pattern again`,
    },
    {
      label: 'Choose another path',
      prompt: 'What can I research with Tara right now?',
    },
  ]);
};

// "Study SYMBOL" stays the first card while a chart is loaded (owner 2026-12-03: Tara's
// follow-up cards replaced it). Still at most MAX_GUIDED_QUESTIONS cards.
export const withStudyCard = (questions, currentSymbol) => {
  const symbol = cleanSymbol(currentSymbol);
  const list = Array.isArray(questions) ? questions : [];
  if (!symbol) return list;
  const study = { label: `Study ${symbol}`, prompt: `Analyze ${symbol}'s current seasonal pattern` };
  const rest = list.filter((q) => q.prompt.toLowerCase() !== study.prompt.toLowerCase()
    && q.label.toLowerCase() !== study.label.toLowerCase());
  return [study, ...rest].slice(0, MAX_GUIDED_QUESTIONS);
};
