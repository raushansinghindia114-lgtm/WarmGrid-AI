import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { Evaluation } from './Analytics'

it('keeps live evaluation pending when no aggregate was imported', () => {
  render(<Evaluation />)
  expect(screen.getByText('AI evaluation pending')).toBeVisible()
  expect(screen.queryByText(/%/)).toBeNull()
})

it('switches language groups and leaves undefined rates blank', () => {
  render(
    <Evaluation
      scores={{
        Overall: { validated: 24, attempted: 30, schema_validity: 0.8 },
        Hindi: { validated: 7, attempted: 10, schema_validity: 0.7, vulnerability_f1: null },
      }}
    />,
  )
  expect(screen.getByText('80%')).toBeVisible()
  fireEvent.change(screen.getByLabelText('Evaluation language'), { target: { value: 'Hindi' } })
  expect(screen.getByText('70%')).toBeVisible()
  expect(screen.getByText(/7 of 10 validated/)).toBeVisible()
  expect(screen.queryByText('0%')).toBeNull()
})
