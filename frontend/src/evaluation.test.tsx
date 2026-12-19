import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { Evaluation } from './Analytics'
import reviewed from '../../docs/benchmarks/bedrock.json'
import latest from '../../docs/benchmarks/bedrock-73.json'

it('distinguishes response decisions from validated extractions in the latest run', () => {
  render(<Evaluation scores={latest} />)
  expect(screen.getByText(/25 of 30 response decisions correct/)).toHaveTextContent('83.33%')
  expect(screen.getByText(/17 of 30 validated/)).toBeVisible()
  expect(screen.getByText(/Pipeline 7.3/)).toHaveTextContent('37 calls')
  fireEvent.change(screen.getByLabelText('Evaluation language'), { target: { value: 'Hinglish' } })
  expect(screen.getByText(/7 of 10 response decisions correct/)).toBeVisible()
})

it('keeps the reviewed live run distinct from semantic scoring and the ordinary subset', () => {
  render(<Evaluation scores={reviewed} />)
  expect(screen.getByText(/19 of 30 validated/)).toBeVisible()
  expect(screen.getByText(/Pipeline 7.2/)).toHaveTextContent('38 calls')
  expect(screen.getByText(/19 of 21 validated/)).toHaveTextContent('18 matched all 12 fields')
  expect(screen.getByText(/Semantic outcomes were not measured/)).toBeVisible()
  fireEvent.change(screen.getByLabelText('Evaluation language'), {
    target: { value: 'Hinglish' },
  })
  expect(screen.getByText(/6 of 10 validated/)).toBeVisible()
  expect(screen.getByText(/6 of 7 validated/)).toHaveTextContent('5 matched all 12 fields')
  expect(screen.getByText('59.17%')).toBeVisible()
})

it('shows supplementary recall only for a run with semantic outcomes', () => {
  render(
    <Evaluation
      scores={{
        Overall: {
          ordinary_attempted: 7,
          semantic_accuracy: 0.8,
          injection_recall: 0.5,
        },
      }}
    />,
  )
  fireEvent.click(screen.getByText(/Semantic outcomes · 80% correct/))
  expect(screen.getByText('50%')).toBeVisible()
})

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
