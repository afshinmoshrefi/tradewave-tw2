import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import PhoneChartHelp from './PhoneChartHelp';
import { PHONE_HELP, PHONE_HELP_LANDSCAPE, PHONE_HELP_LANDSCAPE_WORDS, phoneHelpFor } from './phoneHelpContent';
import { MOBILE_SLIDES_WITH_AI, LANDSCAPE_SLIDES_WITH_AI } from './bottomSlides';
import { phonePatternSections } from './phonePatternStats';

test('every phone swipe page has help with what, why and a title', () => {
  for (const slide of MOBILE_SLIDES_WITH_AI) {
    const h = PHONE_HELP[slide];
    expect(h).toBeTruthy();
    expect(h.title).toMatch(/\S/);
    expect(h.what.length).toBeGreaterThan(0);
    expect(h.why).toMatch(/\S/);
  }
});

test('every phone landscape page has help, the table page included', () => {
  for (const slide of LANDSCAPE_SLIDES_WITH_AI) {
    const h = phoneHelpFor(slide, { landscape: true });
    expect(h).toBeTruthy();
    expect(h.title).toBe(PHONE_HELP[slide].title);
    expect(h.what.length).toBeGreaterThan(0);
    expect(h.why).toMatch(/\S/);
  }
  expect(PHONE_HELP.opp_table.title).toBe('Opportunity Table');
});

test('landscape help never points at things only portrait has', () => {
  // Portrait: a down triangle in the title bar, dots under the chart, stacked stats lists.
  for (const slide of LANDSCAPE_SLIDES_WITH_AI) {
    const text = JSON.stringify(phoneHelpFor(slide, { landscape: true }));
    expect(text).not.toMatch(/down triangle|dots under|Scroll down to see the second list|table below|under the name/i);
  }
  // Portrait wording is untouched by the landscape overrides.
  expect(phoneHelpFor('bar_chart')).toBe(PHONE_HELP.bar_chart);
  expect(phoneHelpFor('bar_chart', { landscape: false }).how[0]).toMatch(/down triangle/);
  // The summary line is beside the name on a sideways phone, under it on an upright one.
  expect(JSON.stringify(phoneHelpFor('bar_chart'))).toMatch(/The line under the name/);
  expect(JSON.stringify(phoneHelpFor('bar_chart', { landscape: true }))).toMatch(/The line beside the name/);
  expect(JSON.stringify(phoneHelpFor('trade_detail', { landscape: true }))).toMatch(/The line beside the name uses the same count/);
  expect(Object.keys(PHONE_HELP_LANDSCAPE).every(slide => PHONE_HELP[slide])).toBe(true);
});

test('sideways trend help explains the symbol buy and hold figure and keeps the portrait terms', () => {
  const portrait = phoneHelpFor('seasonal_chart');
  const landscape = phoneHelpFor('seasonal_chart', { landscape: true });
  expect(landscape.terms.slice(0, portrait.terms.length)).toEqual(portrait.terms);
  expect(landscape.terms).toHaveLength(portrait.terms.length + 1);
  const added = landscape.terms[landscape.terms.length - 1];
  expect(added[0]).toMatch(/B&H/);
  expect(added[1]).toMatch(/this symbol itself/);
  expect(added[1]).toMatch(/not S&P Buy & Hold/);
  expect(JSON.stringify(portrait)).not.toMatch(/Symbol B&H/);
  expect(landscape.extraTerms).toBeUndefined();
});

test('the sheet shows the landscape wording when asked', () => {
  render(<PhoneChartHelp slide="bar_chart" landscape onClose={() => {}} />);
  expect(screen.getByText(/dots at the top/)).toBeInTheDocument();
  expect(screen.queryByText(/down triangle/)).toBeNull();
});

test('help copy has no em-dashes and no advice words', () => {
  const text = JSON.stringify(PHONE_HELP) + JSON.stringify(PHONE_HELP_LANDSCAPE) + JSON.stringify(PHONE_HELP_LANDSCAPE_WORDS);
  expect(text).not.toMatch(/—/);
  expect(text).not.toMatch(/\b(you should buy|you should sell|we recommend|guaranteed)\b/i);
});

test('sheet shows the page help and closes from both buttons', () => {
  const onClose = jest.fn();
  const onOpenVideos = jest.fn();
  render(<PhoneChartHelp slide="seasonal_chart" theme="dark" onClose={onClose} onOpenVideos={onOpenVideos} />);
  expect(screen.getByRole('dialog', { name: 'Trend Chart' })).toBeInTheDocument();
  expect(screen.getByText(/Drag the right handle/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Got It' }));
  fireEvent.click(screen.getByRole('button', { name: 'Close help' }));
  expect(onClose).toHaveBeenCalledTimes(2);
  fireEvent.click(screen.getByRole('button', { name: 'Intro Video' }));
  expect(onOpenVideos).toHaveBeenCalledTimes(1);
});

test('unknown page renders nothing', () => {
  const { container } = render(<PhoneChartHelp slide="nope" onClose={() => {}} />);
  expect(container).toBeEmptyDOMElement();
});

test('Pattern Stats help explains every row the phone page shows, by the same name', () => {
  const sections = phonePatternSections({
    stats: { 'Num Winners': 8, 'Num Losers': 7, 'Trend Long': 50, 'Trend Long1': 50, 'Trend Score Available': true },
    benchmarkStats: { 'Cumulative Return': '1%' }, seasonalYears: '15', peSelected: 'cons',
    direction: 'long', startDate: '2026-12-05', daysOut: 30, showTWR: true,
  });
  const labels = sections.flatMap(section => Object.keys(section.rows));
  expect(labels).toHaveLength(16);
  const explained = PHONE_HELP.trade_detail.terms.flatMap(([term]) => term.split(' and '));
  expect([...explained].sort()).toEqual([...labels].sort());
  expect(PHONE_HELP.trade_detail.title).toBe('Pattern Stats');
  expect(PHONE_HELP.bar_chart.title).toBe('Gain-Loss Bar Chart');
});
