import React from 'react';
import { render } from '@testing-library/react';

import { taraPanelRequestIsPending, useTaraPhonePanelRequest } from './taraPhonePanel';

const TURN = 'a'.repeat(32);
const liveSwiper = () => ({ slideTo: jest.fn(), params: {}, destroyed: false });

const Harness = (props) => {
  useTaraPhonePanelRequest(props);
  return null;
};

const request = (slide, turn = TURN) => ({ turn_id: turn, slide });

test.each([
  ['trend_chart', 1],
  ['wave_stats', 2],
  ['ai_scores', 3],
  ['price_chart', 4],
])('Tara panel %s moves the phone carousel to page %i and reports it', (slide, index) => {
  const swiper = liveSwiper();
  const onApplied = jest.fn();
  render(<Harness request={request(slide)} pending swiper={swiper} hasAIScores onApplied={onApplied} />);
  expect(swiper.slideTo).toHaveBeenCalledTimes(1);
  expect(swiper.slideTo).toHaveBeenCalledWith(index);
  // Tara is told her own panel name, which is what her signed action carries.
  expect(onApplied).toHaveBeenCalledWith(TURN, slide);
});

test('the price chart is one page earlier on a market with no AI Scores page', () => {
  const swiper = liveSwiper();
  render(<Harness request={request('price_chart')} pending swiper={swiper} hasAIScores={false} onApplied={jest.fn()} />);
  expect(swiper.slideTo).toHaveBeenCalledWith(3);
});

test('a request waits for the carousel, then applies exactly once', () => {
  const onApplied = jest.fn();
  const props = { request: request('wave_stats'), pending: true, hasAIScores: true, onApplied };
  // A rotation leaves a destroyed Swiper in App state until the new one reports in.
  const { rerender } = render(<Harness {...props} swiper={{ destroyed: true }} />);
  expect(onApplied).not.toHaveBeenCalled();
  const swiper = liveSwiper();
  rerender(<Harness {...props} swiper={swiper} />);
  expect(swiper.slideTo).toHaveBeenCalledWith(2);
  rerender(<Harness {...props} swiper={swiper} hasAIScores={false} />);
  rerender(<Harness {...props} swiper={swiper} hasAIScores />);
  expect(swiper.slideTo).toHaveBeenCalledTimes(1);
  expect(onApplied).toHaveBeenCalledTimes(1);
});

test('AI Scores applies once a market switch in the same action adds the AI page', () => {
  const swiper = liveSwiper();
  const onApplied = jest.fn();
  const props = { request: request('ai_scores'), pending: true, swiper, onApplied };
  const { rerender } = render(<Harness {...props} hasAIScores={false} />);
  expect(swiper.slideTo).not.toHaveBeenCalled();
  expect(onApplied).not.toHaveBeenCalled();     // never reports a page that is not shown
  rerender(<Harness {...props} hasAIScores />);
  expect(swiper.slideTo).toHaveBeenCalledWith(3);
  expect(onApplied).toHaveBeenCalledWith(TURN, 'ai_scores');
});

test('a finished or timed-out request is never replayed later', () => {
  const swiper = liveSwiper();
  const props = { request: request('ai_scores'), swiper, onApplied: jest.fn() };
  const { rerender } = render(<Harness {...props} pending={false} hasAIScores={false} />);
  // The user changes to an AI market by hand long after Tara's action ended.
  rerender(<Harness {...props} pending={false} hasAIScores />);
  expect(swiper.slideTo).not.toHaveBeenCalled();
});

test('a new turn moves the carousel again; malformed requests are ignored', () => {
  const swiper = liveSwiper();
  const props = { pending: true, swiper, hasAIScores: true, onApplied: jest.fn() };
  const { rerender } = render(<Harness {...props} request={request('wave_stats')} />);
  rerender(<Harness {...props} request={request('price_chart', 'b'.repeat(32))} />);
  expect(swiper.slideTo.mock.calls).toEqual([[2], [4]]);
  rerender(<Harness {...props} request={{ turn_id: 'c'.repeat(32), slide: 'bar_chart' }} />);
  rerender(<Harness {...props} request={{ slide: 'price_chart' }} />);
  rerender(<Harness {...props} request={null} />);
  expect(swiper.slideTo).toHaveBeenCalledTimes(2);
});

test('pending means the same Tara action is still loading', () => {
  const req = request('price_chart');
  expect(taraPanelRequestIsPending(req, { status: 'loading', turn_id: TURN })).toBe(true);
  expect(taraPanelRequestIsPending(req, { status: 'succeeded', turn_id: TURN })).toBe(false);
  expect(taraPanelRequestIsPending(req, { status: 'loading', turn_id: 'b'.repeat(32) })).toBe(false);
  expect(taraPanelRequestIsPending(req, null)).toBe(false);
  expect(taraPanelRequestIsPending(null, { status: 'loading', turn_id: TURN })).toBe(false);
});
