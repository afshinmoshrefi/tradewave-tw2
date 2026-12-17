import React from 'react'
import { render, screen, fireEvent } from '@testing-library/react'
import ProjectionButton from './ProjectionButton'

test('shows the saved length and opens the 7 choices', () => {
  render(<ProjectionButton show={true} period="30" onChange={() => {}} />)
  const button = screen.getByRole('button', { name: /Price chart projection: 1 month/ })
  fireEvent.click(button)
  expect(screen.getAllByRole('menuitemradio')).toHaveLength(7)
  expect(screen.getByRole('menuitemradio', { name: /1 month/ })).toHaveAttribute('aria-checked', 'true')
})

test('Off turns the line off; a length turns it on with that length', () => {
  const onChange = jest.fn()
  render(<ProjectionButton show={true} period="30" onChange={onChange} />)
  fireEvent.click(screen.getByRole('button', { name: /Price chart projection/ }))
  fireEvent.click(screen.getByRole('menuitemradio', { name: /^Off/ }))
  expect(onChange).toHaveBeenLastCalledWith({ show: false })
  fireEvent.click(screen.getByRole('button', { name: /Price chart projection/ }))
  fireEvent.click(screen.getByRole('menuitemradio', { name: /Year end/ }))
  expect(onChange).toHaveBeenLastCalledWith({ show: true, period: 'ye' })
})

test('phone variant uses the phone pill and the tall menu', () => {
  render(<ProjectionButton show={false} period="14" onChange={() => {}} phone />)
  const button = screen.getByRole('button', { name: 'Price chart projection: Off' })
  expect(button).toHaveClass('phone-price-proj')
  fireEvent.click(button)
  expect(screen.getByRole('menu')).toHaveClass('tw-projection-menu--phone')
})
