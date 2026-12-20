import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, CircleCheck, FlaskConical, RotateCcw, Users, House } from 'lucide-react'
import {
  duration,
  type Proposal,
  api,
  type Plan,
  type Site,
  pct,
  label,
  short,
  useOperation,
} from './data'
import { type Analysis, languages, samples, Workflow } from './Report'
import { Stats, ErrorBox, Empty } from './ui'
type PairPlans = { greedy: Plan; optimized: Plan }
type Race = {
  attempts: { request_id: string; shelter_id: string; result: string }[]
  shelters: Site[]
  confirmed: number
  original: Proposal | null
  revised: Proposal | null
  replanning_ms: number
}
function Diagram({ plan, title }: { plan?: Plan; title: string }) {
  const ids = plan ? Object.keys(plan.remaining_capacities).sort() : []
  return (
    <section className="panel pad stack">
      <div className="bar bare">
        <h2>{title}</h2>
        {plan && <span className="tag reviewed">{pct(plan.allocation_rate)} served</span>}
      </div>
      <div className="diagram">
        <div>
          {[2, 4].map((n, i) => (
            <div
              className={
                'node ' +
                (plan
                  ? plan.assignments.some((a) => a.people_count === n)
                    ? 'matched'
                    : 'unmatched'
                  : '')
              }
              key={n}
            >
              <Users />
              <strong>Group {i + 1}</strong>
              {n} people
              {plan && !plan.assignments.some((a) => a.people_count === n) && (
                <b>{n === 4 ? 'Family awaiting beds' : 'Awaiting beds'}</b>
              )}
            </div>
          ))}
        </div>
        <svg
          viewBox="0 0 180 200"
          preserveAspectRatio="none"
          aria-label="Proposed group connections"
        >
          {plan?.assignments.map((a) => {
            const y = a.people_count === 2 ? 45 : 155,
              end = ids.indexOf(a.shelter_id) === 0 ? 45 : 155
            return (
              <path
                className="flow"
                key={a.request_id}
                d={'M0 ' + y + ' C85 ' + y + ' 95 ' + end + ' 180 ' + end}
                fill="none"
                stroke={a.people_count === 2 ? '#2563eb' : '#0d9488'}
                strokeWidth={4}
                pathLength="1"
                style={{ animationDelay: y === 45 ? '0s' : '.45s' }}
              />
            )
          })}
        </svg>
        <div>
          {[4, 2].map((n, i) => (
            <div className="node" key={n}>
              <House />
              <strong>Shelter {i ? 'B' : 'A'}</strong>
              <div className="beds">
                {Array.from({ length: n }, (_, j) => (
                  <i
                    key={j}
                    className={plan && j < n - plan.remaining_capacities[ids[i]] ? 'taken' : ''}
                  />
                ))}
              </div>
              <b>
                {plan ? plan.remaining_capacities[ids[i]] : n} of {n} free
              </b>
            </div>
          ))}
        </div>
      </div>
      {plan ? (
        <>
          <Stats
            items={{
              Accommodated: (
                <strong className="served">
                  {plan.allocated_people + ' / ' + plan.total_people}
                </strong>
              ),
              Unplaced: plan.unallocated_people,
            }}
          />
          <small>
            {plan.solver_status} · {duration(plan.execution_time_ms)} · {plan.capacity_violations}{' '}
            capacity violations
          </small>
        </>
      ) : (
        <Empty>Ready to simulate</Empty>
      )}
    </section>
  )
}
function Compare() {
  const [results, set] = useState<Partial<PairPlans>>({}),
    op = useOperation()
  function run(which: string) {
    op.run(async () => {
      const pair = await api<PairPlans>('benchmarks/run', {})
      set(which === 'both' ? pair : { ...results, [which]: pair[which as keyof PairPlans] })
    })
  }
  return (
    <div className="stack">
      <h2>Can the family stay together?</h2>
      <p>
        Group 1 is closest to Shelter A. Group 2 needs four beds together. Compare nearest-first
        placement with whole-group optimization.
      </p>
      <div className="actions">
        <button disabled={op.pending} onClick={() => run('greedy')}>
          Run Greedy
        </button>
        <button disabled={op.pending} onClick={() => run('optimized')}>
          Run Optimized
        </button>
        <button className="primary" disabled={op.pending} onClick={() => run('both')}>
          Compare Both
        </button>
        <button
          disabled={op.pending}
          onClick={() => {
            set({})
            op.clear()
          }}
        >
          <RotateCcw />
          Reset Simulation
        </button>
      </div>
      <ErrorBox error={op.error} />
      <div className="duo">
        <Diagram
          key={results.greedy?.execution_time_ms + 'g'}
          title="Greedy"
          plan={results.greedy}
        />
        <Diagram
          key={results.optimized?.execution_time_ms + 'o'}
          title="Optimized"
          plan={results.optimized}
        />
      </div>
      {results.greedy && results.optimized && (
        <div className="notice">
          <strong>
            {results.optimized.allocated_people - results.greedy.allocated_people} additional people
            accommodated
          </strong>{' '}
          · {pct(results.greedy.allocation_rate)} → {pct(results.optimized.allocation_rate)}. No
          inventory changed.
        </div>
      )}
    </div>
  )
}
function AllocationPreview({ plan }: { plan: Plan }) {
  const card = useRef<HTMLElement>(null)
  useEffect(() => {
    card.current?.scrollIntoView({ block: 'nearest' })
  }, [])

  // The isolated demo plans one group against one initially empty shelter.
  const match = plan.assignments[0]
  const fits = match && match.people_count === plan.total_people && !plan.capacity_violations
  const remaining = match
    ? plan.remaining_capacities[match.shelter_id]
    : Object.values(plan.remaining_capacities)[0]
  return (
    <section className="panel pad stack allocationPreview" ref={card} aria-label="Allocation preview" aria-live="polite">
      <div className="heading">
        <h2>
          {fits ? <CircleCheck /> : <House />}
          {fits ? 'Allocation preview ready' : 'No suitable placement'}
        </h2>
        <span className="tag">Simulation</span>
      </div>
      {fits ? (
        <>
          <Stats
            items={{
              'Recommended shelter': 'Demo Shelter',
              'People accommodated': match.people_count + ' / ' + plan.total_people,
              'Beds left after placement':
                remaining == null ? 'Unknown' : remaining + ' / ' + (remaining + match.people_count),
              Distance: match.distance_km === 0
                ? 'Same simulated location'
                : match.distance_km.toFixed(2) + ' km in a straight line',
            }}
          />
          <div className="notice">
            <strong>Why this shelter?</strong>
            <p>
              {match.people_count === 1
                ? 'It has an open bed and meets the required conditions.'
                : 'It can keep the whole group together and meets the required conditions.'}
            </p>
          </div>
        </>
      ) : (
        <p>
          {!match && plan.total_people > remaining
            ? `The demo shelter has only ${remaining} beds for ${plan.total_people} people. The group was not split.`
            : plan.unallocated_requests[0]?.explanation || 'No placement could be verified.'}
        </p>
      )}
      <small>Preview only. No beds have been reserved.</small>
      <div className="actions">
        <Link className="btn" to="/allocation">Explore Allocation Engine <ArrowRight /></Link>
      </div>
    </section>
  )
}
function Languages() {
  const [i, choose] = useState(0),
    [analysis, setAnalysis] = useState<Analysis>(),
    [preview, setPreview] = useState<Analysis>(),
    [count, change] = useState(''),
    op = useOperation()
  const result = preview ?? analysis
  function run(review = false) {
    op.run(async () => {
      setPreview(undefined)
      const response = await api<Analysis>('demo/analyze-report', {
        scenario: 'ABC'[i],
        ...(review
          ? {
              coordinates: { latitude: 28.6, longitude: 77.2, confirmed: true },
              citizen_confirmed: true,
              human_approved: true,
              ...(i === 2 ? { people_count: Number(count) } : {}),
            }
          : {}),
      })
      if (review) setPreview(response)
      else setAnalysis(response)
    })
  }
  return (
    <div className="duo">
      <div className="panel pad stack">
        <h2>Simulated multilingual report</h2>
        <div className="actions">
          {languages.map((l, j) => (
            <button
              key={l}
              disabled={op.pending}
              className={i === j ? 'primary' : ''}
              onClick={() => {
                choose(j)
                setAnalysis(undefined)
                setPreview(undefined)
                change('')
                op.clear()
              }}
            >
              {l}
            </button>
          ))}
        </div>
        <p>{samples[i]}</p>
        <button onClick={() => run()} disabled={op.pending}>
          Extract details
        </button>
        {result && (
          <>
            <Stats
              items={{
                Group: result.extraction.people_count ?? 'Unknown',
                Location: result.extraction.location_text ?? 'Unknown',
                Children: result.extraction.children_count ?? 'Unknown',
                Priority: result.suggested_priority,
              }}
            />
            {result.clarification_questions.map((q) => (
              <p key={q}>{q}</p>
            ))}
            {i === 2 && (
              <label>
                Corrected count
                <input
                  type="number"
                  min="1"
                  max="10000"
                  disabled={op.pending}
                  value={count}
                  onChange={(e) => {
                    setPreview(undefined)
                    op.clear()
                    change(e.target.value)
                  }}
                />
              </label>
            )}
            <p>
              Simulate citizen confirmation and coordinator approval at 28.6, 77.2 in Delhi. No
              records are saved.
            </p>
            <button
              className="primary"
              disabled={
                op.pending ||
                (i === 2 && (!Number.isInteger(+count) || +count < 1 || +count > 10000))
              }
              onClick={() => run(true)}
            >
              Approve demo & preview
            </button>
          </>
        )}
        <ErrorBox error={op.error} />
      </div>
      {result && (
        <div className="stack">
          {result.allocation_preview && <AllocationPreview plan={result.allocation_preview} />}
          <section className="panel pad stack">
            <Workflow result={result} />
          </section>
        </div>
      )}
    </div>
  )
}
function Transaction({ stale }: { stale: boolean }) {
  const [data, set] = useState<Race>(),
    op = useOperation()
  async function respond(action: 'approve' | 'reset') {
    const proposal_id = data?.revised?.proposal_id
    if (!proposal_id) {
      set(undefined)
      op.clear()
      return
    }
    await op.run(async () => {
      const result = await api<Pick<Race, 'shelters' | 'confirmed'>>('demo/transactions/stale', {
        action,
        proposal_id,
        ...(action === 'approve' ? { human_approved: true } : {}),
      })
      if (action === 'approve' && data) {
        if (result.confirmed !== 1 || !Array.isArray(result.shelters))
          throw new Error('Could not verify the demonstration. Run it again.')
        set({ ...data, ...result })
      } else set(undefined)
    })
  }
  const site = (id: string) => data?.shelters.find((s) => s.id === id)
  return (
    <section className="panel pad stack">
      <h2>{stale ? 'A shelter closes after preview' : 'Two groups, one remaining bed'}</h2>
      <p>
        {stale
          ? 'Preview a placement, close the recommended shelter, try to approve the outdated plan and recalculate.'
          : 'Two independent sessions will try to reserve the same last bed at the same time.'}
      </p>
      <div className="actions">
        <button
          className="primary"
          disabled={op.pending}
          onClick={() =>
            op.run(async () => {
              set(undefined)
              set(await api<Race>('demo/transactions/' + (stale ? 'stale' : 'last-bed'), {}))
            })
          }
        >
          {op.pending
            ? 'Running transactions…'
            : stale
              ? 'Run stale proposal'
              : 'Race for last bed'}
        </button>
        <button disabled={op.pending} onClick={() => respond('reset')}>
          Reset Simulation
        </button>
      </div>
      <ErrorBox error={op.error} />
      {data && (
        <>
          {stale && data.original && data.revised && (
            <ol className="timeline">
              <li>
                Initial preview
                <b>
                  {site(data.attempts[0].shelter_id)?.name} ·{' '}
                  {data.original.assignments[0].people_count} bed
                </b>
              </li>
              <li>
                Inventory changed
                <b>
                  {site(data.attempts[0].shelter_id)?.status} ·{' '}
                  {site(data.attempts[0].shelter_id)?.available_capacity} available
                </b>
              </li>
              <li>
                Approval attempt<b>{label(data.attempts[0].result)}</b>
              </li>
              <li>
                Replanned<b>{duration(data.replanning_ms)}</b>
              </li>
              <li>
                Human review
                <b>
                  {data.confirmed
                    ? 'Approved'
                    : data.revised.assignments.length
                      ? 'Awaiting approval'
                      : 'No eligible shelter'}
                </b>
              </li>
            </ol>
          )}

          <div className="duo">
            {data.attempts.map((a, i) => (
              <div key={a.request_id} className="node">
                <b>
                  Request {i + 1} · #{short(a.request_id)}
                </b>
                <p>Original proposal → {site(a.shelter_id)?.name}</p>
                <b className={'tag ' + (a.result === 'APPROVED' ? 'open' : 'critical')}>
                  {label(a.result)}
                </b>
              </div>
            ))}
            {data.revised && (
              <div className="node">
                <b>Recalculated recommendation</b>
                <p>
                  {data.revised.assignments[0]
                    ? site(data.revised.assignments[0].shelter_id)?.name
                    : 'No alternative available'}
                </p>
              </div>
            )}
          </div>
          <Stats
            items={{
              Reservations: data.confirmed,
              ...Object.fromEntries(
                data.shelters.map((s) => [
                  s.name + ' · ' + s.status,
                  s.available_capacity + (s.available_capacity === 1 ? ' bed left' : ' beds left'),
                ]),
              ),
            }}
          />
          {stale &&
            !!data.revised?.assignments.length &&
            (data.confirmed ? (
              <div className="notice">
                <b>Replacement confirmed</b> · {site(data.revised.assignments[0].shelter_id)?.name}{' '}
                · Isolated simulation
              </div>
            ) : (
              <div className="actions">
                <button
                  className="primary"
                  disabled={op.pending}
                  onClick={() => respond('approve')}
                >
                  Approve alternative
                </button>
                <small>
                  Reserve one bed at {site(data.revised.assignments[0].shelter_id)?.name} in this
                  simulation only.
                </small>
              </div>
            ))}
          {!stale && data.confirmed === 1 && data.shelters[0].available_capacity === 0 && (
            <div className="notice">One reservation committed. No double booking.</div>
          )}
        </>
      )}
    </section>
  )
}
export default function Demo({ readOnly, enabled, report }: { readOnly?: boolean; enabled?: boolean; report?: boolean }) {
  const [tab, set] = useState(0)
  if (enabled === false) return <p>Sample reports and Demo Lab are disabled on this server.</p>
  if (readOnly && report)
    return (
      <div className="stack">
        <div className="heading">
          <div>
            <h1>AI Report</h1>
            <p>Try a fixed example with simulated AI. The preview does not change the directory.</p>
          </div>
          <Link className="btn" to="/demo">Demo Lab</Link>
        </div>
        <Languages />
      </div>
    )
  if (readOnly)
    return (
      <div className="stack">
        <div className="heading">
          <div>
            <h1>Demo Lab</h1>
            <p>Explore reporting, placement and benchmarks using synthetic data.</p>
          </div>
        </div>
        <section className="panel">
          <div className="bar">
            <div>
              <h2>1. Check a report</h2>
              <p>Choose English to see how simulated AI handles a missing group size.</p>
            </div>
            <Link to="/report">Try sample report</Link>
          </div>
          <div className="bar">
            <div>
              <h2>2. Review proposed placements</h2>
              <p>Review group sizes, shelter availability and the proposed matches on the map.</p>
            </div>
            <Link to="/allocation">Open Allocation Engine</Link>
          </div>
          <div className="bar">
            <div>
              <h2>3. Compare the results</h2>
              <p>Change the scenario in Analytics to compare greedy and optimized placement.</p>
            </div>
            <Link to="/analytics">Compare strategies</Link>
          </div>
        </section>
        <p>Last-bed races and replanning are available in the local workspace.</p>
      </div>
    )
  return (
    <div className="stack">
      <div className="heading">
        <div>
          <h1>Demo Lab</h1>
          <p>Isolated simulations · real solver and local transactions · no operational writes</p>
        </div>
        <span className="tag reviewed">
          <FlaskConical />
          Sandbox
        </span>
      </div>
      <div className="actions">
        {['Optimization', 'Multilingual report', 'Last bed', 'Stale proposal'].map((t, i) => (
          <button className={tab === i ? 'primary' : ''} key={t} onClick={() => set(i)}>
            0{i + 1} · {t}
          </button>
        ))}
      </div>
      {!tab ? <Compare /> : tab === 1 ? <Languages /> : <Transaction key={tab} stale={tab === 3} />}
    </div>
  )
}
