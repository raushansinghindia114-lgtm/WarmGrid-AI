import { useState, useEffect, useRef } from 'react'
import { useSearchParams, Link } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { Play, Clock3 } from 'lucide-react'
import {
  type City,
  type Proposal,
  type Booking,
  short,
  name,
  needs,
  pct,
  api,
  APIError,
  useOperation,
  retryKey,
  when,
  nearby,
  age,
  duration,
  label,
  openBeds,
} from './data'
import { CityMap } from './Map'
import { Badge, ErrorBox, Dialog, Stats, Empty, Select } from './ui'
const reviewer = { reviewer_id: '00000000-0000-4000-8000-000000000501', human_approved: true }
type Action = { kind: 'approve'; plan: Proposal; ids: string[] } | { kind: 'cancel'; booking: Booking }
export type Change = {
  request_id: string
  people_count: number
  previous_shelter_id: string
  previous_distance_km: number
  previous_available: number | null
  suggested_shelter_id: string | null
  updated_distance_km: number | null
  available_capacity: number | null
  explanation: string
  conflict_reason: string
}
type Comparison = {
  previous_proposal_id: string
  replacement_proposal_id: string | null
  proposal: Proposal
  changes: Change[]
  replanning_ms: number
}
function validPlan(p: Proposal) {
  return (
    !!p?.proposal_id &&
    Number.isFinite(Date.parse(p.expires_at)) &&
    Number.isFinite(p.average_distance_km) &&
    Number.isFinite(p.execution_time_ms) &&
    Array.isArray(p.assignments) &&
    p.assignments.every(
      (a) =>
        a?.request_id &&
        a.shelter_id &&
        Number.isFinite(a.distance_km) &&
        Number.isInteger(p.remaining_capacities?.[a.shelter_id]),
    ) &&
    Array.isArray(p.unallocated_requests) &&
    p.unallocated_requests.every((r) => r?.request_id && Array.isArray(r.reasons))
  )
}
export function ComparisonPanel({ changes, city }: { changes: Change[]; city: City }) {
  const site = (id: string) => name(city.shelters.find((s) => s.id === id))
  return (
    <div className="stack">
      {changes.map((c) => {
        const delta =
          c.updated_distance_km === null ? null : c.updated_distance_km - c.previous_distance_km
        return (
          <article className="comparison" key={c.request_id}>
            <h3>
              #{short(c.request_id)} · Group of {c.people_count}
            </h3>
            <div className="duo">
              <div>
                <small>Previous recommendation</small>
                <b>{site(c.previous_shelter_id)}</b>
                <p>
                  {c.previous_distance_km.toFixed(2)} km · {c.previous_available ?? 'Unknown'} available
                  now
                </p>
                <p>{c.explanation}</p>
              </div>
              <div>
                <small>Updated recommendation</small>
                {c.suggested_shelter_id && delta !== null ? (
                  <>
                    <b>{site(c.suggested_shelter_id)}</b>
                    <p>
                      {c.updated_distance_km!.toFixed(2)} km ({delta >= 0 ? '+' : ''}
                      {delta.toFixed(2)} km) · {c.available_capacity} available
                    </p>
                    {c.suggested_shelter_id === c.previous_shelter_id && (
                      <p>Same site, eligibility rechecked.</p>
                    )}
                  </>
                ) : (
                  <b>
                    {c.conflict_reason === 'ALREADY_ALLOCATED'
                      ? 'Existing reservation preserved'
                      : 'No eligible alternative · Coordinator review required'}
                  </b>
                )}
              </div>
            </div>
          </article>
        )
      })}
    </div>
  )
}
export function countdown(ms: number) {
  const seconds = Math.max(0, Math.ceil(ms / 1000))
  return Math.floor(seconds / 60) + 'm ' + String(seconds % 60).padStart(2, '0') + 's left'
}
export default function Engine({ city }: { city: City }) {
  const [params] = useSearchParams(),
    client = useQueryClient(),
    op = useOperation()
  const eligible = city.requests.filter((r) => r.status === 'REVIEWED')
  const [ids, select] = useState(() =>
    params.get('id') ? [params.get('id')!] : eligible.map((r) => r.id),
  )
  const [method, setMethod] = useState('optimized'),
    [plans, setPlans] = useState<Proposal[]>([]),
    [index, tab] = useState(0)
  const [action, ask] = useState<Action>(),
    [now, tick] = useState(Date.now)
  const selected = eligible.filter((r) => ids.includes(r.id)),
    plan = plans[index]
  const active = city.allocations
    .filter((a) => a.status === 'APPROVED')
    .sort((a, b) => Number(b.id === params.get('booking')) - Number(a.id === params.get('booking')))
  const expired = plan && Date.parse(plan.expires_at) <= now
  const conflict = op.error instanceof APIError && op.error.status === 409
  useEffect(() => {
    if (plan) {
      const id = setInterval(() => tick(Date.now()), 1000)
      return () => clearInterval(id)
    }
  }, [plan])
  const [comparison, compare] = useState<Comparison>(),
    [reviewed, review] = useState(false)
  const [failure, failed] = useState<string[]>(),
    [recovering, recover] = useState('')
  const sequence = useRef(0),
    attempted = useRef('')
  function show(next: Proposal[]) {
    sequence.current++
    setPlans(next)
    compare(undefined)
    review(false)
    failed(undefined)
    recover('')
  }
  useEffect(() => {
    if (
      !plan ||
      op.pending ||
      (!failure && !expired) ||
      attempted.current === plan.proposal_id ||
      action?.kind === 'cancel'
    )
      return
    // Never chain expiring replacements. A fresh failed approval is a new event.
    if (comparison && !failure) return
    const prior = plan.assignments.filter((a) => !failure || failure.includes(a.request_id))
    if (!prior.length || prior.length > 20) return
    attempted.current = plan.proposal_id
    const version = ++sequence.current
    const body = {
      previous_proposal_id: plan.proposal_id,
      previous: prior.map(({ request_id, shelter_id, distance_km }) => ({
        request_id,
        shelter_id,
        distance_km,
      })),
    }
    compare(undefined)
    ask(undefined)
    select(prior.map((a) => a.request_id))
    review(false)
    recover(expired ? 'Proposal expired.' : 'Reservation declined.')
    op.run(async () => {
      const result = await api<Comparison>('allocations/replan', body, retryKey('replan', body))
      if (version !== sequence.current) return
      if (
        result.previous_proposal_id !== plan.proposal_id ||
        !Array.isArray(result.changes) ||
        result.changes.length !== prior.length ||
        !Number.isFinite(result.replanning_ms) ||
        !validPlan(result.proposal) ||
        result.proposal.proposal_id === plan.proposal_id ||
        result.replacement_proposal_id !==
          (result.proposal.assignments.length ? result.proposal.proposal_id : null) ||
        prior.some((a) => {
          const change = result.changes.find((c) => c?.request_id === a.request_id)
          const next = result.proposal.assignments.find((n) => n.request_id === a.request_id)
          return (
            !change ||
            change.previous_shelter_id !== a.shelter_id ||
            !Number.isFinite(change.previous_distance_km) ||
            change.suggested_shelter_id !== (next?.shelter_id ?? null) ||
            change.updated_distance_km !== (next?.distance_km ?? null)
          )
        }) ||
        result.proposal.assignments.some((a) => !prior.some((p) => p.request_id === a.request_id))
      )
        throw new Error('Unable to verify the updated proposal. Recompute to retry.')
      setPlans([result.proposal])
      tab(0)
      compare(result)
      tick(Date.now())
      failed(undefined)
      await client.invalidateQueries({ queryKey: ['city'] })
    })
  }, [plan, expired, op.pending, failure, comparison, action])
  function generate(refresh = false) {
    op.run(async () => {
      show([])
      tab(0)
      if (refresh) await client.invalidateQueries({ queryKey: ['city'] }, { throwOnError: true })
      const rows = client.getQueryData<City>(['city'])?.requests || city.requests
      const request_ids = rows
        .filter((r) => r.status === 'REVIEWED' && ids.includes(r.id))
        .map((r) => r.id)
      if (!request_ids.length)
        throw new Error('No selected requests are still eligible. Review the updated list.')
      const options = method === 'compare' ? ['optimized', 'greedy'] : [method]
      const out = await Promise.all(
        options.map((strategy) => api<Proposal>('allocations/preview', { strategy, request_ids })),
      )
      if (!out.every(validPlan)) throw new Error('Invalid proposal. Refresh and recompute.')
      tick(Date.now())
      show(out)
    })
  }
  function approve(ids: string[]) {
    op.clear()
    ask({ kind: 'approve', plan, ids })
  }
  function commit(a: Action) {
    const path = a.kind === 'approve' ? 'allocations/confirm' : 'allocations/' + a.booking.id + '/cancel'
    const body =
      a.kind === 'approve'
        ? { ...reviewer, proposal_id: a.plan.proposal_id, request_ids: a.ids }
        : reviewer
    op.run(
      async () => {
        try {
          const result = await api<{ allocations: Booking[] }>(path, body, retryKey(path, body))
          if (
            !Array.isArray(result.allocations) ||
            result.allocations.length !== (a.kind === 'approve' ? a.ids.length : 1) ||
            result.allocations.some((item) =>
              a.kind === 'approve'
                ? item.status !== 'APPROVED' || !a.ids.includes(item.request_id)
                : item.status !== 'CANCELLED' || item.id !== a.booking.id,
            )
          )
            throw new Error('Confirmation unavailable. Refresh inventory before retrying.')
        } catch (error) {
          if (
            a.kind === 'approve' &&
            error instanceof APIError &&
            error.status === 409 &&
            ['conflict', 'stale_proposal', 'capacity', 'ineligible', 'already_allocated'].includes(
              error.code || '',
            )
          ) {
            ask(undefined)
            failed(a.ids)
          }
          throw error
        }
        ask(undefined)
        show([])
        if (a.kind === 'approve') select(ids.filter((id) => !a.ids.includes(id)))
      },
      a.kind === 'approve' ? 'Reservation confirmed' : 'Reservation cancelled · beds released',
    )
  }
  const bad = expired || !!failure || (conflict && !!plan) || (!!comparison && !reviewed)
  const waiting = !!recovering && !comparison
  return (
    <div className="stack">
      <div className="heading">
        <div>
          <h1>Allocation engine</h1>
          <p>Keep families together · preview first · approve explicitly</p>
        </div>
        <div className="actions">
          <Link to="/analytics" className="btn">Compare strategies</Link>
          <Link to="/demo" className="btn">Open Demo Lab</Link>
        </div>
      </div>
      <section className="panel pad stack">
        <div className="bar bare">
          <h2>{eligible.length} eligible requests</h2>
          <button
            onClick={() => {
              select(selected.length === eligible.length ? [] : eligible.map((x) => x.id))
              show([])
            }}
            disabled={op.pending}
          >
            {selected.length === eligible.length ? 'Clear selection' : 'Select all'}
          </button>
        </div>
        <div className="choices">
          {eligible.map((r) => (
            <label className="check" key={r.id}>
              <input
                type="checkbox"
                disabled={op.pending}
                checked={ids.includes(r.id)}
                onChange={(e) => {
                  select(e.target.checked ? [...ids, r.id] : ids.filter((x) => x !== r.id))
                  show([])
                }}
              />
              <span>
                <b>{nearby(r, city.shelters)}</b>
                <small>
                  #{short(r.id)} · {r.people_count} {r.people_count === 1 ? 'person' : 'people'} ·{' '}
                  {age(r.created_at)}
                </small>
              </span>
              <Badge value={r.priority} />
            </label>
          ))}
        </div>
        {!eligible.length && <Empty>Review a request before planning.</Empty>}
        <div className="actions">
          <Select
            disabled={op.pending}
            title="Strategy"
            value={method}
            options={['optimized', 'greedy', 'compare']}
            onChange={(m) => {
              setMethod(m)
              show([])
            }}
          />
          <button
            className="primary"
            disabled={!selected.length || op.pending}
            onClick={() => generate()}
          >
            <Play />
            {op.pending ? 'Working…' : 'Generate preview'}
          </button>
          <span>{selected.length} selected · server policy applies</span>
        </div>
      </section>
      {!action && <ErrorBox error={op.error} />}
      {recovering && (
        <section className="warning stack" role="status">
          <h2>
            {recovering}{' '}
            {waiting
              ? op.pending
                ? 'Checking current shelter availability…'
                : 'Recompute to check current availability.'
              : expired && comparison?.proposal.assignments.length
                ? 'Replacement expired. Recompute to continue.'
                : comparison?.proposal.assignments.length
                  ? 'Updated recommendation ready'
                  : 'No eligible alternative'}
          </h2>
          {comparison && (
            <>
              <p>
                Replanned in {duration(comparison.replanning_ms)} · No new beds held · Human approval
                required
              </p>
              <ComparisonPanel changes={comparison.changes} city={city} />
            </>
          )}
          <div className="actions">
            {comparison && !!plan.assignments.length && !reviewed && !expired && (
              <button
                className="primary"
                disabled={op.pending}
                onClick={() => {
                  review(true)
                  document.getElementById('updated-plan')?.scrollIntoView?.({ block: 'start' })
                }}
              >
                Review alternative
              </button>
            )}
            <button disabled={op.pending || !selected.length} onClick={() => generate(true)}>
              Recompute
            </button>
            <button
              disabled={op.pending}
              onClick={() => {
                show([])
                op.clear()
              }}
            >
              Dismiss
            </button>
          </div>
        </section>
      )}
      {!recovering && (expired || (conflict && plan)) && (
        <div className="notice">
          {expired ? 'Proposal expired.' : 'Inventory or selection changed.'}{' '}
          <button disabled={op.pending || !selected.length} onClick={() => generate(true)}>
            Refresh & recompute
          </button>
        </div>
      )}
      {plan && !waiting && (
        <>
          <div className="actions">
            {plans.map((p, i) => (
              <button
                disabled={op.pending}
                className={i === index ? 'primary' : ''}
                key={p.strategy}
                onClick={() => tab(i)}
              >
                {p.strategy} · {p.allocated_people}/{p.total_people} people ·{' '}
                {duration(p.execution_time_ms)}
              </button>
            ))}
          </div>
          <section id="updated-plan" className="panel stack pad">
            <div className="bar bare">
              <h2>Proposed placements</h2>
              <span className="flexrow">
                <Clock3 />
                {expired ? 'Expired' : countdown(Date.parse(plan.expires_at) - now)} · No beds held
              </span>
            </div>
            <Stats
              items={{
                'People accommodated': plan.allocated_people,
                'People awaiting placement': plan.unallocated_people,
                'People served': pct(plan.allocation_rate),
                'Mean distance': plan.average_distance_km.toFixed(2) + ' km',
              }}
            />
            <details>
              <summary>Solver details</summary>
              <Stats
                items={{
                  'Execution time': duration(plan.execution_time_ms),
                  Solver: plan.solver_status,
                  Optimal: plan.optimality_proven ? 'Proven' : 'Unproven',
                  Fallback: plan.fallback_used ? 'Yes' : 'No',
                }}
              />
            </details>
            {!!plan.assignments.length && (
              <>
                <CityMap small city={city} pairs={plan.assignments} />
                {plan.assignments.length > 1 && (
                  <button
                    className="primary"
                    disabled={bad || op.pending || plan.assignments.length > 20}
                    onClick={() => approve(plan.assignments.map((a) => a.request_id))}
                  >
                    Approve all ({plan.assignments.length})
                  </button>
                )}
                {plan.assignments.length > 20 && (
                  <small>Approve individually or select up to 20 groups per transaction.</small>
                )}
              </>
            )}
            {plan.assignments.map((a) => {
              const s = city.shelters.find((x) => x.id === a.shelter_id),
                r = city.requests.find((x) => x.id === a.request_id)
              return (
                <article className="item" key={a.request_id}>
                  <div>
                    <h2>{name(s)}</h2>
                    <p>
                      #{short(a.request_id)} · Group of {a.people_count} · {a.distance_km.toFixed(2)} km
                    </p>
                    <b>
                      {s ? openBeds(s) : 'Unknown'} available now ·{' '}
                      {plan.remaining_capacities[a.shelter_id]} remaining in plan
                    </b>
                    <small>
                      {r && needs(r)} · {a.explanation}
                    </small>
                  </div>
                  <button
                    className="primary"
                    disabled={bad || op.pending}
                    onClick={() => approve([a.request_id])}
                  >
                    {comparison && reviewed ? 'Approve alternative' : 'Approve'}
                  </button>
                </article>
              )
            })}
            {plan.unallocated_requests.map((r) => (
              <div className="notice" key={r.request_id}>
                #{short(r.request_id)} unallocated · {r.reasons.map(label).join(' · ')}
              </div>
            ))}
          </section>
        </>
      )}
      <section className="panel pad stack">
        <h2>Confirmed reservations ({active.length})</h2>
        {active.map((a) => (
          <div className="item" key={a.id}>
            <div>
              <b>
                #{short(a.request_id)} · {name(city.shelters.find((s) => s.id === a.shelter_id))}
              </b>
              <p>
                {a.reserved_people} {a.reserved_people === 1 ? 'bed' : 'beds'} · {when(a.created_at)}
              </p>
            </div>
            <button
              onClick={() => {
                op.clear()
                ask({ kind: 'cancel', booking: a })
              }}
              disabled={op.pending || !a.reserved_people}
            >
              Cancel reservation
            </button>
          </div>
        ))}
        {!active.length && <Empty>No active reservations.</Empty>}
      </section>
      {action && (
        <Dialog
          title={action.kind === 'approve' ? 'Approve proposed allocation?' : 'Cancel reservation?'}
          busy={op.pending && !conflict}
          close={() => ask(undefined)}
        >
          <small>Simulated coordinator · Check the group and shelter before confirming.</small>
          {action.kind === 'approve' ? (
            action.plan.assignments
              .filter((pair) => action.ids.includes(pair.request_id))
              .map((pair) => (
                <p key={pair.request_id}>
                  #{short(pair.request_id)} · Reserve {pair.people_count}{' '}
                  {pair.people_count === 1 ? 'bed' : 'beds'} at{' '}
                  {name(city.shelters.find((s) => s.id === pair.shelter_id))}.
                </p>
              ))
          ) : (
            <p>
              Release {action.booking.reserved_people}{' '}
              {action.booking.reserved_people === 1 ? 'bed' : 'beds'} at{' '}
              {name(city.shelters.find((s) => s.id === action.booking.shelter_id))} and cancel request #
              {short(action.booking.request_id)}.
            </p>
          )}
          <ErrorBox error={op.error} />
          {conflict || (action.kind === 'approve' && expired) ? (
            <button onClick={() => ask(undefined)}>Close and review updated inventory</button>
          ) : (
            <button className="primary" disabled={op.pending} onClick={() => commit(action)}>
              {action.kind === 'approve' ? 'Confirm reservation' : 'Confirm cancellation'}
            </button>
          )}
        </Dialog>
      )}
    </div>
  )
}
