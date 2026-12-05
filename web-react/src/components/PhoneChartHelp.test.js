import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import PhoneChartHelp from './PhoneChartHelp';
import { PHONE_HELP } from './phoneHelpContent';
import { MOBILE_SLIDES_WITH_AI } from './bottomSlides';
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

test('help copy has no em-dashes and no advice words', () => {
  const text = JSON.stringify(PHONE_HELP);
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
