import {
  normalizeTaraGuidedQuestions,
  taraRetryQuestions,
  taraStarterQuestions,
} from './taraGuidedQuestions';

test('normalizes and caps server-provided guided questions', () => {
  expect(normalizeTaraGuidedQuestions([
    { label: ' First ', prompt: ' Ask one ' },
    { label: 'Duplicate', prompt: 'ask one' },
    { label: 'Second', prompt: 'Ask two' },
    null,
    { label: 'Third', prompt: 'Ask three' },
    { label: 'Fourth', prompt: 'Ask four' },
  ])).toEqual([
    { label: 'First', prompt: 'Ask one' },
    { label: 'Second', prompt: 'Ask two' },
    { label: 'Third', prompt: 'Ask three' },
  ]);
});

test('starter questions are Study SYMBOL plus belief checks', () => {
  const questions = taraStarterQuestions('aapl');

  expect(questions).toHaveLength(3);
  expect(questions[0]).toEqual({ label: 'Study AAPL', prompt: "Analyze AAPL's current seasonal pattern" });
  expect(questions[1]).toEqual({ label: 'Is this year normal?', prompt: 'Is this year normal for AAPL?' });
  expect(questions[2].label).toBe('Does Exxon follow oil?');
  expect(questions[2].prompt).toBe('When crude oil was down in November, what did XOM do in December?');
});

test('with no chart the starter cards are three beliefs', () => {
  const questions = taraStarterQuestions('');
  expect(questions.map(q => q.label)).toEqual(['Is this year normal?', 'Does Exxon follow oil?', 'As January goes, so goes the year?']);
  expect(questions[0].prompt).toBe('Is this year normal for the S&P 500?');
});

test('starter questions never interpolate an invalid symbol', () => {
  const questions = taraStarterQuestions('AAPL<script>');

  expect(questions[0].label).toBe('Is this year normal?');
  expect(questions.some(q => /script/i.test(q.prompt))).toBe(false);
});

test('retry questions preserve the failed question and provide a safe next path', () => {
  expect(taraRetryQuestions('SPY', 'Load the graph')).toEqual([
    { label: 'Try the question again', prompt: 'Load the graph' },
    { label: 'Retry SPY', prompt: "Load SPY's seasonal pattern again" },
    { label: 'Choose another path', prompt: 'What can I research with Tara right now?' },
  ]);
});

test('Study SYMBOL stays the first of at most three cards', () => {
  const { withStudyCard } = require('./taraGuidedQuestions');
  const cards = withStudyCard([
    { label: 'Judge reliability', prompt: 'How reliable?' },
    { label: 'Find weak dates', prompt: 'Weak dates?' },
    { label: 'Study long-term holding', prompt: 'Hold?' },
  ], 'cien');
  expect(cards.map((c) => c.label)).toEqual(['Study CIEN', 'Judge reliability', 'Find weak dates']);
  expect(withStudyCard([{ label: 'Study CIEN', prompt: "Analyze CIEN's current seasonal pattern" }], 'CIEN'))
    .toHaveLength(1);
  expect(withStudyCard([{ label: 'A', prompt: 'B' }], '')).toEqual([{ label: 'A', prompt: 'B' }]);
});
