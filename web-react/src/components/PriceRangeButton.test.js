import React from 'react'
import { render, screen, fireEvent } from '@testing-library/react'
import PriceRangeButton from './PriceRangeButton'

test('shows the saved range and picks a new one', () => {
  const onChange = jest.fn()
  render(<PriceRangeButton value="1y" onChange={onChange} />)
  const button = screen.getByRole('button', { name: 'Price chart zoom: 1 year' })
  fireEvent.click(button)
  expect(screen.getAllByRole('menuitemradio')).toHaveLength(4)
  fireEvent.click(screen.getByRole('menuitemradio', { name: /3 months/ }))
  expect(onChange).toHaveBeenLastCalledWith('3m')
})

test('unknown value shows 6 months', () => {
  render(<PriceRangeButton value="xx" onChange={() => {}} />)
  expect(screen.getByRole('button', { name: 'Price chart zoom: 6 months' })).toBeInTheDocument()
})
