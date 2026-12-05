import React from 'react';
import { render, screen, act } from '@testing-library/react';
import TaraLoadingSteps from './TaraLoadingSteps';

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

test('step line moves forward on the timer and stays on the last step', () => {
  render(<TaraLoadingSteps color="#888" />);
  expect(screen.getByRole('status')).toHaveTextContent('Reading your question...');
  act(() => { jest.advanceTimersByTime(2000); });
  expect(screen.getByRole('status')).toHaveTextContent('Checking the market history...');
  act(() => { jest.advanceTimersByTime(3000); });
  expect(screen.getByRole('status')).toHaveTextContent('Writing your answer...');
  act(() => { jest.advanceTimersByTime(7000); });
  expect(screen.getByRole('status')).toHaveTextContent('Still working, almost done...');
  act(() => { jest.advanceTimersByTime(60000); });
  expect(screen.getByRole('status')).toHaveTextContent('Still working, almost done...');
});

test('unmount clears the timers', () => {
  const { unmount } = render(<TaraLoadingSteps />);
  unmount();
  expect(jest.getTimerCount()).toBe(0);
});
