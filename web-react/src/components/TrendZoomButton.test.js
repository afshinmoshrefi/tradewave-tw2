import React from 'react'
import { render, screen, fireEvent } from '@testing-library/react'
import TrendZoomButton from './TrendZoomButton'

test('only the icon shows until it is tapped', () => {
  render(<TrendZoomButton value={0} onChange={() => {}} />)
  expect(screen.queryByRole('combobox')).toBeNull()
  expect(screen.queryByRole('menu')).toBeNull()
  expect(screen.getByRole('button', { name: 'Trend chart zoom: Full' })).toBeInTheDocument()
})

test('tap opens the choices and a pick changes the zoom and closes them', () => {
  const onChange = jest.fn()
  render(<TrendZoomButton value={0} onChange={onChange} />)
  fireEvent.click(screen.getByRole('button', { name: /Trend chart zoom/ }))
  expect(screen.getAllByRole('menuitemradio')).toHaveLength(5)
  fireEvent.click(screen.getByRole('menuitemradio', { name: /± 1 month/ }))
  expect(onChange).toHaveBeenCalledWith(30)
  expect(screen.queryByRole('menu')).toBeNull()
})

test('a zoomed chart marks the icon and its choice', () => {
  render(<TrendZoomButton value={14} onChange={() => {}} />)
  const button = screen.getByRole('button', { name: 'Trend chart zoom: ± 2 weeks' })
  expect(button).toHaveClass('is-zoomed')
  fireEvent.click(button)
  expect(screen.getByRole('menuitemradio', { name: /± 2 weeks/ })).toHaveAttribute('aria-checked', 'true')
})
