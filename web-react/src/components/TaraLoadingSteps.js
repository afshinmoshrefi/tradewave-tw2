import React, { useEffect, useState } from 'react';

// Steps shown while Tara works. They move on a timer, so each line must be true
// for every kind of question (a scan, one symbol, a chart action, a short reply).
export const TARA_LOADING_STEPS = [
  { at: 0, text: 'Reading your question' },
  { at: 2000, text: 'Checking the market history' },
  { at: 5000, text: 'Writing your answer' },
  { at: 12000, text: 'Still working, almost done' },
];

const TaraLoadingSteps = ({ color }) => {
  const [step, setStep] = useState(0);

  useEffect(() => {
    const timers = TARA_LOADING_STEPS.slice(1).map((s, i) =>
      setTimeout(() => setStep(i + 1), s.at));
    return () => timers.forEach(clearTimeout);
  }, []);

  return (
    <div className="tara-loading" role="status" aria-live="polite" style={{ color }}>
      <span className="tara-loading-spinner" aria-hidden="true" />
      <span className="tara-loading-text">{TARA_LOADING_STEPS[step].text}...</span>
    </div>
  );
};

export default TaraLoadingSteps;
