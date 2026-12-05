// Front-end feature switches. Flip a value to false and rebuild to roll a feature back.
// Each entry names its owner decision so the switch can be removed once it is settled.
export const FEATURES = Object.freeze({
  // 2026-12-05 overnight phone pass: one-line plain-language pattern summary under the
  // company name on phones ("Dec 8–Jan 6 short: 13 of 20 years, median +2.46%").
  phonePatternSummary: true,
});
