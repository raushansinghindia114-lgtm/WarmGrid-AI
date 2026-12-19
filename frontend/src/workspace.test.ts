import { it, expect, vi } from 'vitest'
import { all, api, retryKey, queue, type Person, type Incident, type Site, type City } from './data'
import { filterRows, paginate } from './Directory'
import { overviewData } from './Overview'
import { markers } from './Map'
import { providerLabel, validate } from './Report'
import { comparison } from './Analytics'
const point = { latitude: 28.6, longitude: 77.2 }
const shelter: Site = {
  ...point,
  id: 's1',
  name: 'Simulated Test',
  address: 'North',
  total_capacity: 20,
  available_capacity: 3,
  reserved_capacity: 0,
  facilities: ['water'],
  accessibility: ['step-free'],
  status: 'OPEN',
  data_source: 'SIMULATED',
  last_updated: '2026-01-01T00:00:00Z',
}
const request: Incident = {
  ...point,
  id: 'r1',
  description: 'Simulation',
  people_count: 2,
  priority: 'HIGH',
  status: 'PENDING',
  required_accessibility: [],
  required_facilities: [],
  vulnerability_factors: [],
  assigned_shelter_id: null,
  assigned_volunteer_id: null,
  allocation_id: null,
  created_at: shelter.last_updated,
  updated_at: shelter.last_updated,
}
const volunteer: Person = {
  ...point,
  id: 'v1',
  name: 'Test',
  availability: true,
  active_assignments: 1,
  max_assignments: 1,
}
const city: City = {
  shelters: [shelter],
  requests: [request, { ...request, status: 'CANCELLED', id: 'r2' }],
  volunteers: [volunteer],
  allocations: [],
  summary: {
    occupied_capacity: 17,
    unavailable_capacity: 0,
    reserved_capacity: 0,
    total_capacity: 20,
    available_capacity: 3,
    available_volunteers: 0,
    total_volunteers: 1,
    total_requests: 2,
    requests_by_status: { PENDING: 1, CANCELLED: 1 },
    total_shelters: 1,
  },
}
it('counts only open incidents in urgent totals and all states in the distribution', () => {
  expect(overviewData(city)).toMatchObject({
    rows: [request],
    urgent: 1,
    used: 17,
    status: [
      { name: 'Pending', value: 1 },
      { name: 'Cancelled', value: 1 },
    ],
  })
})
it('orders critical groups first and excludes resolved requests', () => {
  expect(
    queue([request, { ...request, priority: 'CRITICAL' }, { ...request, status: 'COMPLETED' }]).map(
      (x) => x.priority,
    ),
  ).toEqual(['CRITICAL', 'HIGH'])
})
it('transforms actual coordinates and capacity into distinct marker types', () => {
  const pins = markers(city)
  expect(pins[0]).toMatchObject({
    point: [28.6, 77.2],
    type: 'shelters',
    state: 'Limited',
    title: 'Test',
  })
  expect(pins[1]).toMatchObject({ type: 'requests', state: 'HIGH' })
  expect(pins[3].details[0]).toBe('Unavailable')
})
it('filters shelter availability, access and addresses together', () => {
  expect(
    filterRows([shelter, { ...shelter, status: 'CLOSED' }], 'north', 'Limited', 'step-free', 'Name'),
  ).toEqual([shelter])
  expect(filterRows([shelter], '', '', 'stairs', 'Name')).toEqual([])
})
it('filters volunteers at their assignment limit', () => {
  expect(
    filterRows([volunteer, { ...volunteer, active_assignments: 0 }], 'v1', 'Unavailable', '', 'Name'),
  ).toEqual([volunteer])
})
it('paginates filtered lists without repeats', () => {
  const rows = Array.from({ length: 11 }, (_, i) => i)
  expect(paginate(rows, 2)).toEqual([10])
  expect(paginate(rows, 1)).toHaveLength(10)
})
it('follows every encoded API cursor', async () => {
  const mock = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ items: [1], next_cursor: 'a+b' }))
    .mockResolvedValueOnce(Response.json({ items: [2], next_cursor: null }))
  vi.stubGlobal('fetch', mock)
  expect(await all('requests')).toEqual([1, 2])
  expect(mock.mock.calls[1][0]).toContain('cursor=a%2Bb')
})
it('aborts malformed cursor loops instead of publishing totals', async () => {
  vi.stubGlobal('fetch', async () => Response.json({ items: [], next_cursor: 'same' }))
  await expect(all('requests')).rejects.toThrow('Invalid directory')
})
it('maps network failure to a safe message', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('private detail')))
  const message = import.meta.env.VITE_API_BASE_URL?.startsWith('https://')
    ? 'Cannot reach the API. Please retry.'
    : 'Cannot reach the local API. Check the server and retry.'
  await expect(api('health')).rejects.toThrow(message)
})
it('preserves conflict status and idempotency headers', async () => {
  const mock = vi
    .fn()
    .mockResolvedValue(Response.json({ error: { message: 'Expired' } }, { status: 409 }))
  vi.stubGlobal('fetch', mock)
  await expect(api('allocations/confirm', {}, 'key')).rejects.toMatchObject({
    status: 409,
    message: 'Expired',
  })
  expect(mock.mock.calls[0][1].headers['Idempotency-Key']).toBe('key')
})
it('keeps the key on retry and changes it for a new proposal', () => {
  const key = retryKey('confirm', { proposal_id: 1 })
  expect(retryKey('confirm', { proposal_id: 1 })).toBe(key)
  expect(retryKey('confirm', { proposal_id: 2 })).not.toBe(key)
})
it('requires a landmark and group size, preserving unknown counts', () => {
  expect(validate({})).toBeTruthy()
  expect(validate({ people_count: 2, location_text: 'Gate', children_count: null })).toBe('')
})
it('blocks conflicting human corrections', () => {
  const facts = { people_count: 2, location_text: 'Gate' }
  expect(validate({ ...facts, children_count: 3 })).toBeTruthy()
  expect(validate({ ...facts, children_count: 0, vulnerability_factors: ['children'] })).toBeTruthy()
  expect(validate({ ...facts, people_count: 1.5 })).toBeTruthy()
})
it('calculates the recorded accessibility result and trade-off', () => {
  const result = comparison(1000, 'accessibility')
  expect(result.gain).toBe(177)
  expect(result.optimized.capacity_violations).toBe(0)
  expect(result.optimized.execution_time_ms).toBeGreaterThan(result.greedy.execution_time_ms)
})
it('distinguishes verified live results, simulation and failed calls', () => {
  expect(providerLabel('bedrock', false)).toBe('Live Amazon Bedrock')
  expect(providerLabel('bedrock', true)).toBe('Manual fallback')
  expect(providerLabel('mock', false)).toBe('Simulated extraction')
})
