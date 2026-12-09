import React from 'react'
import { render, screen } from '@testing-library/react'
import PublishExportDialog from './PublishExportDialog'

test('download is blocked when no chart is loaded', () => {
  render(<PublishExportDialog UITheme="dark" busy={false} ready={false} status="" onDownload={() => {}} onClose={() => {}} />)
  expect(screen.getByRole('alert')).toHaveTextContent('Load a pattern first')
  expect(screen.queryByRole('button', { name: /Download/ })).toBeNull()
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect(screen.getByRole('button', { name: 'OK' })).toBeEnabled()
})

test('download is allowed when a chart is loaded', () => {
  render(<PublishExportDialog UITheme="dark" busy={false} ready status="" onDownload={() => {}} onClose={() => {}} />)
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByRole('button', { name: /Download/ })).toBeEnabled()
})
