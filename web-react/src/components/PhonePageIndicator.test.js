import React from 'react'
import { render, screen, fireEvent } from '@testing-library/react'
import PhonePageIndicator, { PHONE_PAGE_NAMES, phonePageLabel } from './PhonePageIndicator'
import { MOBILE_SLIDES, MOBILE_SLIDES_WITH_AI, LANDSCAPE_SLIDES_WITH_AI } from './bottomSlides'
import { PHONE_HELP } from './phoneHelpContent'

test('every phone page has a short name', () => {
  for (const slide of MOBILE_SLIDES_WITH_AI) expect(PHONE_PAGE_NAMES[slide]).toMatch(/\S/)
  expect(MOBILE_SLIDES_WITH_AI.map(slide => PHONE_PAGE_NAMES[slide])).toEqual(
    ['Bar Chart', 'Trend Chart', 'Pattern Stats', 'AI Scores', 'Price Chart', 'Cumulative Return'])
})

test('page names agree with the help titles', () => {
  for (const slide of MOBILE_SLIDES_WITH_AI) {
    // The help may carry the longer name ("Gain-Loss Bar Chart"); it must end with the short one.
    expect(PHONE_HELP[slide].title.endsWith(PHONE_PAGE_NAMES[slide])).toBe(true)
  }
})

test('label counts the pages that exist on this market', () => {
  expect(phonePageLabel(MOBILE_SLIDES_WITH_AI, 1)).toBe('2/6 Trend Chart')
  expect(phonePageLabel(MOBILE_SLIDES_WITH_AI, 3)).toBe('4/6 AI Scores')
  expect(phonePageLabel(MOBILE_SLIDES, 3)).toBe('4/5 Price Chart')
  expect(phonePageLabel(MOBILE_SLIDES, 9)).toBe('')
})

test('shows the current page and jumps on a dot tap', () => {
  const onJump = jest.fn()
  const { rerender } = render(<PhonePageIndicator slides={MOBILE_SLIDES_WITH_AI} activeIndex={1} onJump={onJump} />)
  expect(screen.getByText('2/6 Trend Chart')).toBeInTheDocument()
  expect(screen.getAllByRole('button')).toHaveLength(6)
  expect(screen.getByRole('button', { name: 'Trend Chart, page 2 of 6' })).toHaveAttribute('aria-current', 'page')
  fireEvent.click(screen.getByRole('button', { name: 'Cumulative Return, page 6 of 6' }))
  expect(onJump).toHaveBeenCalledWith('cumulative_return')

  // The AI page leaves with the market: five dots, and an index past the end is clamped.
  rerender(<PhonePageIndicator slides={MOBILE_SLIDES} activeIndex={5} onJump={onJump} />)
  expect(screen.getAllByRole('button')).toHaveLength(5)
  expect(screen.getByText('5/5 Cumulative Return')).toBeInTheDocument()
})

test('hidden while no pattern is loaded, without changing its height', () => {
  const { container } = render(<PhonePageIndicator slides={MOBILE_SLIDES} activeIndex={0} onJump={() => {}} hidden />)
  const nav = container.querySelector('[data-phone-page-indicator]')
  expect(nav).toHaveClass('phone-page-indicator--hidden')
  nav.querySelectorAll('button').forEach(button => expect(button).toHaveAttribute('tabindex', '-1'))
  expect(nav).toHaveAttribute('aria-hidden', 'true')
})

test('phone landscape adds the table as page 1 and names it', () => {
  for (const slide of LANDSCAPE_SLIDES_WITH_AI) {
    expect(PHONE_PAGE_NAMES[slide]).toMatch(/\S/)
    expect(PHONE_HELP[slide].title.endsWith(PHONE_PAGE_NAMES[slide])).toBe(true)
  }
  expect(phonePageLabel(LANDSCAPE_SLIDES_WITH_AI, 0)).toBe('1/7 Opportunity Table')
  expect(phonePageLabel(LANDSCAPE_SLIDES_WITH_AI, 2)).toBe('3/7 Trend Chart')
})

