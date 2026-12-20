import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, createContext, useContext } from 'react'

export type Point = { latitude: number; longitude: number }
export type Site = Point & {
  id: string
  name: string
  address: string
  total_capacity: number
  available_capacity: number
  reserved_capacity: number
  accessibility: string[]
  facilities: string[]
  status: string
  last_updated: string
  data_source: string
}
export type Person = Point & {
  id: string
  name: string
  availability: boolean
  active_assignments: number
  max_assignments: number
}
export type Incident = Point & {
  id: string
  description: string
  people_count: number
  priority: string
  status: string
  vulnerability_factors: string[]
  required_facilities: string[]
  required_accessibility: string[]
  assigned_shelter_id: string | null
  assigned_volunteer_id: string | null
  allocation_id: string | null
  created_at: string
  updated_at: string
}
export type Booking = {
  id: string
  status: string
  request_id: string
  shelter_id: string
  reserved_people: number
  distance_km: number
  created_at: string
}
export type Summary = {
  unavailable_capacity: number
  occupied_capacity: number
  reserved_capacity: number
  total_capacity: number
  available_capacity: number
  available_volunteers: number
  total_volunteers: number
  total_requests: number
  requests_by_status: Record<string, number>
  total_shelters: number
}
export type City = {
  requests: Incident[]
  shelters: Site[]
  volunteers: Person[]
  allocations: Booking[]
  summary: Summary
}
export type Pair = {
  request_id: string
  shelter_id: string
  people_count: number
  explanation: string
  distance_km: number
}
export type Plan = {
  capacity_violations: number
  strategy: string
  assignments: Pair[]
  unallocated_requests: { request_id: string; explanation: string; reasons: string[] }[]
  remaining_capacities: Record<string, number>
  total_people: number
  allocated_people: number
  unallocated_people: number
  allocation_rate: number
  average_distance_km: number
  execution_time_ms: number
  solver_status: string
  optimality_proven: boolean
  fallback_used: boolean
}
export type Proposal = Plan & { proposal_id: string; expires_at: string }
export type Weather = {
  cached?: boolean
  mode: string
  source: string
  available: boolean
  age_seconds: number
  reason: string
  conditions: null | {
    temperature_c: number
    apparent_temperature_c: number
    relative_humidity_percent: number
    wind_speed_kmh: number
    precipitation_mm: number
    observed_at: string
    forecast: { time: string; temperature_c: number }[]
    minimum_forecast_c: number
  }
}
export const priorities = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
export const states = [
  'PENDING',
  'REVIEWED',
  'ALLOCATED',
  'IN_PROGRESS',
  'COMPLETED',
  'UNALLOCATED',
  'CANCELLED',
]
export const active = (r: Incident) => !['COMPLETED', 'CANCELLED'].includes(r.status)
export const openBeds = (s: Site) => (s.status === 'OPEN' ? s.available_capacity : 0)
export const count = (n: number) => n.toLocaleString('en-US')
export const duration = (ms: number) =>
  Math.abs(ms) >= 1000 ? (ms / 1000).toFixed(2) + ' s' : ms.toFixed(2) + ' ms'
export const room = (s: Site) =>
  s.status === 'OPEN'
    ? s.available_capacity / s.total_capacity <= 0.2
      ? 'Limited'
      : 'Available'
    : label(s.status)
export const available = (v: Person) => v.availability && v.active_assignments < v.max_assignments
export const label = (s: string) =>
  s
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/^./, (c) => c.toUpperCase())
export const short = (s: string) => s.slice(0, 6).toUpperCase()
export const name = (s?: Site) => s?.name.replace(/^Simulated /, '') || 'Unassigned'
export const pct = (n: number | null) => (n == null ? '—' : Math.round(n * 100) + '%')
export const when = (s: string) =>
  new Date(s).toLocaleString('en-IN', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'Asia/Kolkata',
  })
export const coord = (p: Point) => p.latitude.toFixed(3) + ', ' + p.longitude.toFixed(3)
export const age = (s: string) => {
  const m = Math.max(0, Math.floor((Date.now() - Date.parse(s)) / 60000))
  if (!Number.isFinite(m)) return 'Unknown'
  return m >= 1440
    ? Math.floor(m / 1440) + 'd'
    : m >= 60
      ? Math.floor(m / 60) + 'h ' + (m % 60) + 'm'
      : m + 'm'
}
export const needs = (r: Incident) =>
  [
    ...r.required_accessibility,
    ...r.required_facilities,
    ...r.vulnerability_factors.filter(
      (x) =>
        !(
          (x === 'no_blankets' && r.required_facilities.includes('blankets')) ||
          (x === 'accessibility' && r.required_accessibility.length)
        ),
    ),
  ]
    .map(label)
    .join(', ') || 'No needs specified'
export function nearby(r: Point, sites: Site[]) {
  const closest = sites.reduce<Site | undefined>((a, b) => {
    const d = (p: Point) => Math.hypot(p.latitude - r.latitude, (p.longitude - r.longitude) * 0.88)
    return !a || d(b) < d(a) ? b : a
  }, undefined)
  return closest ? 'Near ' + name(closest).replace(' Winter Centre', '') : coord(r)
}
export function queue(rows: Incident[]) {
  return rows
    .filter(active)
    .sort(
      (a, b) =>
        priorities.indexOf(a.priority) - priorities.indexOf(b.priority) ||
        Date.parse(a.created_at) - Date.parse(b.created_at),
    )
}
export const base = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')
const visitorKey = 'warmgrid.simulation.v1'
function visitorSession() {
  if (import.meta.env.VITE_VISITOR_SESSIONS !== 'true') return
  const now = Math.floor(Date.now() / 1000)
  const saved = localStorage.getItem(visitorKey)
  if (saved && /^\d{10}\.[a-f0-9]{32}$/.test(saved) && now - Number(saved.slice(0, 10)) < 7200)
    return saved
  const token = now + '.' + crypto.randomUUID().replaceAll('-', '')
  localStorage.setItem(visitorKey, token)
  return token
}
const visitor = visitorSession()
export function resetSimulation() {
  if (window.confirm('Start a new simulation? This browser will lose access to its current demo reservations.')) {
    localStorage.removeItem(visitorKey)
    window.location.assign('/')
  }
}
export const interactive = (database?: string) => database === 'local' || database === 'sandbox'
export class APIError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
  ) {
    super(message)
  }
}
export async function api<T>(
  path: string,
  body?: unknown,
  key?: string,
  method = body ? 'POST' : 'GET',
): Promise<T> {
  let res: Response
  try {
    res = await fetch(base + '/' + path, {
      method,
      headers: {
        ...(visitor && !['health', 'weather'].includes(path.split('?')[0])
          ? { 'X-WarmGrid-Session': visitor } : {}),
        ...(body ? { 'Content-Type': 'application/json' } : {}),
        ...(key ? { 'Idempotency-Key': key } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(35000),
    })
  } catch {
    throw new APIError(
      0,
      base.startsWith('/')
        ? 'Cannot reach the local API. Check the server and retry.'
        : 'Cannot reach the API. Please retry.',
    )
  }
  const result = await res.json().catch(() => null)
  if (!res.ok || !result || typeof result !== 'object' || Array.isArray(result))
    throw new APIError(
      res.status,
      result?.error?.message || 'Service unavailable. Please retry.',
      result?.error?.code,
    )
  return result
}
export async function all<T>(path: string) {
  const rows: T[] = []
  let cursor: string | null = null
  const seen = new Set<string>()
  do {
    const page: { items: T[]; next_cursor: string | null } = await api(
      path + '?limit=100' + (cursor ? '&cursor=' + encodeURIComponent(cursor) : ''),
    )
    if (!Array.isArray(page.items) || seen.has(page.next_cursor || ''))
      throw new Error('Invalid directory response')
    rows.push(...page.items)
    cursor = page.next_cursor
    if (cursor) seen.add(cursor)
  } while (cursor)
  return rows
}
export async function loadCity(): Promise<City> {
  const [requests, shelters, volunteers, allocations, summary] = await Promise.all([
    all<Incident>('requests'),
    all<Site>('shelters'),
    all<Person>('volunteers'),
    all<Booking>('allocations'),
    api<Summary>('dashboard/summary'),
  ])
  if (
    !summary.requests_by_status ||
    ![
      summary.occupied_capacity,
      summary.available_capacity,
      summary.unavailable_capacity,
      summary.reserved_capacity,
    ].every((n) => Number.isInteger(n) && n >= 0) ||
    summary.occupied_capacity + summary.available_capacity + summary.unavailable_capacity !==
      summary.total_capacity ||
    summary.reserved_capacity > summary.occupied_capacity
  )
    throw new Error('Inventory could not be verified. Refresh the dashboard.')
  return { requests, shelters, volunteers, allocations, summary }
}
export const useProvider = () =>
  useQuery({
    queryKey: ['provider'],
    queryFn: () =>
      api<{
        mode: string
        weather_mode: string
        database: string
        enable_demo: boolean
        inference_access: string
      }>('ai/status'),
  })
export const Notify = createContext<(s: string) => void>(() => {})
export function useOperation() {
  const notify = useContext(Notify),
    client = useQueryClient(),
    lock = useRef(false)
  const [pending, setPending] = useState(false),
    [error, setError] = useState<Error | null>(null)
  async function run(action: () => Promise<void>, success?: string) {
    if (lock.current) return
    lock.current = true
    setPending(true)
    setError(null)
    try {
      await action()
      if (success) {
        notify(success)
        await client.invalidateQueries({ queryKey: ['city'] })
      }
    } catch (e) {
      setError(e instanceof Error ? e : new Error('Operation failed'))
      if (
        e instanceof APIError &&
        e.status === 409 &&
        !['stale_proposal', 'capacity', 'ineligible', 'already_allocated'].includes(e.code || '')
      )
        await client.invalidateQueries({ queryKey: ['city'] })
    } finally {
      lock.current = false
      setPending(false)
    }
  }
  return { run, pending, error, clear: () => setError(null) }
}
export function retryKey(action: string, body: unknown) {
  const id = 'warmgrid:' + action
  const signature = JSON.stringify(body)
  const stored = sessionStorage.getItem(id)
  if (stored) {
    const [prior, key] = JSON.parse(stored)
    if (prior === signature) return key as string
  }
  const key = crypto.randomUUID()
  sessionStorage.setItem(id, JSON.stringify([signature, key]))
  return key
}
