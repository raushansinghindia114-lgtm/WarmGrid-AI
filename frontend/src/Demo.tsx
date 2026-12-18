import { useState } from 'react'
import { FlaskConical, RotateCcw, Users, House } from 'lucide-react'
import { api, type Plan, type Site, pct, label, short, useOperation } from './data'
import { type Analysis, languages, samples, Workflow } from './Report'
import { Stats, ErrorBox, Empty } from './ui'
type PairPlans = { greedy: Plan; optimized: Plan }
type Race = {
  attempts: { request_id: string; shelter_id: string; result: string }[]
  shelters: Site[]
  confirmed: number
  revised: Plan | null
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
            <div className="node" key={n}>
              <Users />
              <strong>Group {i + 1}</strong>
              {n} people
            </div>
          ))}
        </div>
        <svg viewBox="0 0 180 200" preserveAspectRatio="none" aria-label="Proposed group connections">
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
              {plan ? plan.remaining_capacities[ids[i]] : n} beds free
            </div>
          ))}
        </div>
      </div>
      {plan ? (
        <>
          <Stats
            items={{
              Accommodated: plan.allocated_people + ' / ' + plan.total_people,
              Unplaced: plan.unallocated_people,
            }}
          />
          <small>
            {plan.solver_status} · {plan.execution_time_ms.toFixed(2)} ms · {plan.capacity_violations}{' '}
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
        <Diagram key={results.greedy?.execution_time_ms + 'g'} title="Greedy" plan={results.greedy} />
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
function Languages() {
  const [i, choose] = useState(0),
    [result, set] = useState<Analysis>(),
    [count, change] = useState(''),
    op = useOperation()
  function run(review = false) {
    op.run(async () => {
      set(
        await api<Analysis>('demo/analyze-report', {
          scenario: 'ABC'[i],
          ...(review
            ? {
                coordinates: { latitude: 28.6, longitude: 77.2, confirmed: true },
                citizen_confirmed: true,
                human_approved: true,
                ...(i === 2 ? { people_count: Number(count) } : {}),
              }
            : {}),
        }),
      )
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
                set(undefined)
                change('')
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
                Location: result.extraction.location_text,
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
                  value={count}
                  onChange={(e) => {
                    change(e.target.value)
                  }}
                />
              </label>
            )}
            <p>
              Simulate citizen confirmation and coordinator approval at 28.6, 77.2 in Delhi. No records
              are saved.
            </p>
            <button
              className="primary"
              disabled={
                op.pending || (i === 2 && (!Number.isInteger(+count) || +count < 1 || +count > 10000))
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
        <section className="panel pad stack">
          <Workflow result={result} />
          {result.allocation_preview && (
            <div className="notice">
              Demo shelter · {result.allocation_preview.allocated_people} people recommended.{' '}
              {result.allocation_preview.assignments[0]?.explanation ||
                result.allocation_preview.unallocated_requests[0]?.explanation}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
function Transaction({ stale }: { stale: boolean }) {
  const [data, set] = useState<Race>(),
    op = useOperation()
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
          {op.pending ? 'Running transactions…' : stale ? 'Run stale proposal' : 'Race for last bed'}
        </button>
        <button
          disabled={op.pending}
          onClick={() => {
            op.clear()
            set(undefined)
          }}
        >
          Reset
        </button>
      </div>
      <ErrorBox error={op.error} />
      {data && (
        <>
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
          {!stale && data.confirmed === 1 && data.shelters[0].available_capacity === 0 && (
            <div className="notice">One reservation committed. No double booking.</div>
          )}
        </>
      )}
    </section>
  )
}
export default function Demo() {
  const [tab, set] = useState(0)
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
