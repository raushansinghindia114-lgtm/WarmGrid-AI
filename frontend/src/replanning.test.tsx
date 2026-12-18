import { it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Engine, { countdown } from './Engine'
import { age, openBeds, loadCity, type City, type Weather } from './data'
import { Services } from './Workspace'
import Overview from './Overview'
vi.mock('./Map', () => ({ CityMap: () => null }))
vi.mock('recharts', () => ({
  ResponsiveContainer: () => null,
  BarChart: () => null,
  PieChart: () => null,
  Pie: () => null,
  Cell: () => null,
  XAxis: () => null,
  Tooltip: () => null,
  Bar: () => null,
}))
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  sessionStorage.clear()
})
const site = {
  id: 'a',
  name: 'North',
  total_capacity: 9,
  available_capacity: 3,
  status: 'OPEN',
  latitude: 28,
  longitude: 77,
}
const city = {
  shelters: [site, { ...site, name: 'South', id: 'b', status: 'CLOSED' }],
  requests: [
    {
      id: 'r1',
      priority: 'HIGH',
      people_count: 3,
      latitude: 28,
      longitude: 77,
      status: 'REVIEWED',
      created_at: new Date().toISOString(),
      required_facilities: [],
      required_accessibility: [],
      vulnerability_factors: [],
    },
  ],
  allocations: [],
  volunteers: [],
  summary: {
    total_capacity: 18,
    available_capacity: 3,
    unavailable_capacity: 3,
    occupied_capacity: 12,
    reserved_capacity: 2,
    available_volunteers: 0,
    total_volunteers: 0,
    total_requests: 1,
    requests_by_status: { REVIEWED: 1 },
  },
} as unknown as City
it('renders occupied beds inclusive of reservations and excludes closed free beds', () => {
  expect(openBeds(city.shelters[1])).toBe(0)
  render(
    <MemoryRouter>
      <Overview city={city} />
    </MemoryRouter>,
  )
  expect(screen.getByText('Occupied 12 (incl. 2 reserved)')).toBeVisible()
  expect(screen.getByText('Unavailable 3')).toBeVisible()
  expect(screen.getByText('Available 3')).toBeVisible()
})
it('rejects inconsistent categories', async () => {
  vi.stubGlobal('fetch', async (path: string) =>
    Response.json(
      path.endsWith('summary')
        ? { ...city.summary, total_capacity: 500 }
        : { items: [], next_cursor: null },
    ),
  )
  await expect(loadCity()).rejects.toThrow('Inventory could not be verified')
})
it('clamps future timestamps and formats elapsed hours and proposal expiry', () => {
  const time = Date.now()
  expect(age(new Date(time + 9000).toISOString())).toBe('0m')
  expect(age(new Date(time - 75 * 60000).toISOString())).toBe('1h 15m')
  expect(countdown(61500)).toBe('1m 02s left')
  expect(countdown(-500)).toBe('0m 00s left')
})
it.each([
  ['mock', 'Simulated · fixtures'],
  ['manual', 'Manual'],
  ['live', 'Bedrock configured · unverified'],
])('discloses %s separately from connectivity', (mode, text) => {
  render(
    <Services
      online
      mode={mode}
      weather={{ available: true, mode: 'live', cached: true } as Weather}
      database="local"
      sources={['SIMULATED']}
    />,
  )
  fireEvent.click(screen.getByText('Simulation'))
  for (const value of [text, 'Online', 'Cached · Open-Meteo', 'Local', 'Synthetic'])
    expect(screen.getByText(value)).toBeVisible()
})
function setup(noAlternative = false, expired = false, mismatch = false) {
  const pair = {
    request_id: 'r1',
    shelter_id: 'a',
    people_count: 3,
    distance_km: 1,
    explanation: 'Fits',
  }
  const plan = {
    proposal_id: 'first',
    strategy: 'optimized',
    assignments: [pair],
    total_people: 3,
    allocated_people: 3,
    unallocated_people: 0,
    allocation_rate: 1,
    average_distance_km: 1,
    remaining_capacities: { a: 0, b: 0 },
    execution_time_ms: 12,
    expires_at: new Date(Date.now() + (expired ? -6000 : 60000)).toISOString(),
    unallocated_requests: [],
  }
  const replacement = {
    previous_proposal_id: 'first',
    replacement_proposal_id: mismatch ? 'different' : noAlternative ? null : 'second',
    replanning_ms: 5,
    changes: [
      {
        ...pair,
        previous_shelter_id: 'a',
        previous_distance_km: 1,
        previous_available: 0,
        suggested_shelter_id: noAlternative ? null : 'b',
        updated_distance_km: noAlternative ? null : 2,
        available_capacity: 3,
        explanation: 'Closed for inspection',
      },
    ],
    proposal: {
      ...plan,
      proposal_id: 'second',
      assignments: noAlternative ? [] : [{ ...pair, shelter_id: 'b', distance_km: 2 }],
    },
  }
  const calls = vi.fn(async (path: string, options: RequestInit) => {
    if (path.endsWith('preview')) return Response.json(plan)
    if (path.endsWith('replan')) return Response.json(replacement)
    if (JSON.parse(String(options.body)).proposal_id === 'first')
      return Response.json(
        { error: { code: 'stale_proposal', message: 'Inventory changed' } },
        { status: 409 },
      )
    return Response.json({ allocations: [{ request_id: 'r1', id: 'ok', status: 'APPROVED' }] })
  })
  vi.stubGlobal('fetch', calls)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Engine city={city} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  fireEvent.click(screen.getByText('Generate preview'))
  return (suffix: string) => calls.mock.calls.filter(([path]) => path.endsWith(suffix))
}
it('compares before and after once and waits for explicit approval despite double clicks', async () => {
  const calls = setup()
  fireEvent.click(await screen.findByText('Approve'))
  const submit = screen.getByText('Confirm reservation')
  fireEvent.click(submit)
  fireEvent.click(submit)
  const review = await screen.findByText('Review alternative')
  const panel = within(screen.getByRole('status'))
  expect(panel.getByText('North')).toBeVisible()
  expect(panel.getByText('South')).toBeVisible()
  expect(panel.getByText('Closed for inspection')).toBeVisible()
  expect(calls('replan')).toHaveLength(1)
  expect(calls('confirm')).toHaveLength(1)
  fireEvent.click(review)
  fireEvent.click(screen.getByText('Approve alternative'))
  fireEvent.click(screen.getByText('Confirm reservation'))
  await waitFor(() => expect(calls('confirm')).toHaveLength(2))
  expect(JSON.parse(String(calls('confirm')[1][1].body)).proposal_id).toBe('second')
})
it('rejects a mismatched replacement without retrying or allowing approval', async () => {
  const calls = setup(false, false, true)
  fireEvent.click(await screen.findByText('Approve'))
  fireEvent.click(screen.getByText('Confirm reservation'))
  expect(await screen.findByText(/Unable to verify/)).toBeVisible()
  expect(screen.queryByText('Review alternative')).toBeNull()
  expect(calls('replan')).toHaveLength(1)
  expect(calls('confirm')).toHaveLength(1)
})
it('offers coordinator review with no eligible shelter', async () => {
  const calls = setup(true)
  fireEvent.click(await screen.findByText('Approve'))
  fireEvent.click(screen.getByText('Confirm reservation'))
  expect(await screen.findByText(/Coordinator review required/)).toBeVisible()
  expect(screen.queryByText('Approve alternative')).toBeNull()
  fireEvent.click(screen.getByText('Dismiss'))
  expect(calls('confirm')).toHaveLength(1)
})
it('will not loop when an expired proposal is replaced with another expired result', async () => {
  const calls = setup(false, true)
  await screen.findByText('Recompute')
  await screen.findByText('Updated recommendation', { exact: true })
  expect(calls('replan')).toHaveLength(1)
  expect(calls('confirm')).toHaveLength(0)
  expect(screen.queryByText('Review alternative')).toBeNull()
})
