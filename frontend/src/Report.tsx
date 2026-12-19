import { useState, useEffect, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { CheckCircle, MapPin, ArrowRight, Languages } from 'lucide-react'
import { Picker } from './Map'
import { Badge, ErrorBox, Select, Stats, Dialog } from './ui'
import { api, type Point, type Weather, type Plan, useOperation, priorities, label, when } from './data'
export const samples = [
  'Delhi railway station ke paas 2 bachche aur unke parents hain. Unke paas blankets nahi hain aur rehne ki jagah bhi nahi hai.',
  'कश्मीरी गेट के पास दो बुजुर्ग व्यक्ति खुले में बैठे हैं और उन्हें रहने की जगह चाहिए।',
  'A family near the bus station needs shelter.',
]
export const languages = ['Hinglish', 'Hindi', 'English']
const numeric = [
  'people_count',
  'adults_count',
  'children_count',
  'elderly_count',
  'waiting_minutes',
] as const
const lists = {
  vulnerability_factors: [
    'children',
    'elderly',
    'accessibility',
    'cold',
    'no_shelter',
    'no_blankets',
    'no_warm_clothing',
  ],
  required_facilities: ['blankets', 'heating', 'warm clothing', 'water', 'meals'],
  accessibility_requirements: ['step-free', 'accessible toilet', 'wheelchair access'],
}
export type Facts = Partial<
  Record<(typeof numeric)[number], number | null> &
    Record<keyof typeof lists, string[] | null> & {
      location_text: string | null
      original_language: string | null
      reported_exposure: string | null
      shelter_required: boolean | null
    }
>
export type Analysis = {
  report_id: string
  extraction: Facts & { inferred_fields: string[]; evidence: Record<string, string> }
  workflow_steps: string[]
  missing_fields: string[]
  clarification_questions: string[]
  suggested_priority: string
  priority_explanation: string
  contributing_factors: Record<string, number>
  weather: Weather
  provider: string
  fallback_used: boolean
  semantic_outcome?: string
  fallback_reason: string
  inference_latency_ms: number | null
  allocation_preview?: Plan
}
export function validate(f: Facts) {
  const n = f.people_count,
    parts = [f.adults_count, f.children_count, f.elderly_count]
  if (!n || !f.location_text?.trim()) return 'Enter the group size and a nearby landmark.'
  if (
    n < 1 ||
    numeric.some((k) => f[k] != null && (!Number.isInteger(f[k]) || f[k]! < 0 || f[k]! > 10000))
  )
    return 'Use whole numbers within the allowed range.'
  const factors = f.vulnerability_factors || []
  if (
    (f.children_count === 0 && factors.includes('children')) ||
    (f.elderly_count === 0 && factors.includes('elderly')) ||
    (f.shelter_required === false && factors.includes('no_shelter'))
  )
    return 'Check the vulnerability factors against the counts and shelter needs.'
  const sum = parts.reduce<number>((a, b) => a + (b || 0), 0)
  if (sum > n || (parts.every((v) => v != null) && sum !== n))
    return 'Group counts must agree with the total.'
  return ''
}
function editable(e: Analysis['extraction']): Facts {
  return Object.fromEntries(
    [
      ...numeric,
      ...Object.keys(lists),
      'location_text',
      'original_language',
      'reported_exposure',
      'shelter_required',
    ].map((k) => [k, e[k as keyof Facts] ?? null]),
  )
}
export function Workflow({ result }: { result: Analysis }) {
  return (
    <div className="stack">
      <h3>Processing steps</h3>
      {result.workflow_steps.map((s) => (
        <div className="flexrow" key={s}>
          <CheckCircle color="#0f766e" />
          {label(s)}
        </div>
      ))}
      <small>
        {result.provider === 'mock'
          ? 'Simulated extraction'
          : result.provider === 'bedrock'
            ? 'Bedrock attempt'
            : 'Structured human input'}{' '}
        {result.inference_latency_ms != null && result.inference_latency_ms + ' ms'}
      </small>
    </div>
  )
}
export function Forecast({ weather: w }: { weather: Weather }) {
  const c = w.conditions
  if (!w.available || !c)
    return <p>Weather unavailable · {label(w.reason || 'offline')}. No priority deduction.</p>
  return (
    <div className="stack">
      <h3>
        {w.mode === 'live'
          ? w.cached
            ? 'Open-Meteo · cached'
            : 'Open-Meteo · live'
          : 'Simulated forecast'}
      </h3>
      <Stats
        items={{
          Temperature: c.temperature_c + '°C',
          'Feels like': c.apparent_temperature_c + '°C',
          Wind: c.wind_speed_kmh + ' km/h',
          Humidity: c.relative_humidity_percent + '%',
          Precipitation: c.precipitation_mm + ' mm',
          '6h minimum': c.minimum_forecast_c + '°C',
        }}
      />
      <div className="hours">
        {c.forecast.map((h) => (
          <div key={h.time}>
            <small>
              {new Date(h.time).toLocaleTimeString('en-IN', {
                hour: '2-digit',
                minute: '2-digit',
                hour12: false,
                timeZone: 'Asia/Kolkata',
              })}
            </small>
            <strong>{h.temperature_c}°</strong>
          </div>
        ))}
      </div>
      <small>
        {when(c.observed_at)} IST · {Math.floor(w.age_seconds / 60)} min old · {w.source}
      </small>
    </div>
  )
}
export function providerLabel(provider: string, fallback: boolean) {
  if (fallback) return 'Manual fallback'
  if (provider === 'bedrock') return 'Live Amazon Bedrock'
  return provider === 'mock' ? 'Simulated extraction' : 'Structured human input'
}

export default function Report({ mode }: { mode?: string }) {
  const [text, type] = useState(''),
    [result, show] = useState<Analysis>(),
    [f, set] = useState<Facts>({}),
    [point, locate] = useState<Point>(),
    [step, go] = useState(0),
    [priority, choose] = useState(''),
    [reason, explain] = useState(''),
    [consent, check] = useState(false),
    [dialog, open] = useState(false),
    [created, done] = useState(''),
    [key] = useState(() => crypto.randomUUID())
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [step, created])
  const op = useOperation(),
    invalid = validate(f),
    coords = point && { ...point, confirmed: true }
  function start(manual = false) {
    op.run(async () => {
      const r = await api<Analysis>('ai/analyze-report', manual ? { facts: {} } : { text })
      show(r)
      set(editable(r.extraction))
      locate(undefined)
      go(2)
    })
  }
  function assess(e: FormEvent) {
    e.preventDefault()
    if (!point || invalid) return
    op.run(async () => {
      const r = await api<Analysis>('ai/analyze-report', {
        report_id: result!.report_id,
        facts: f,
        coordinates: coords,
      })
      show(r)
      choose(r.suggested_priority)
      go(4)
      check(false)
      explain('')
    })
  }
  function submit() {
    op.run(async () => {
      const r = await api<{ request_id: string }>(
        'ai/confirm-report',
        {
          report_id: result!.report_id,
          citizen_confirmed: true,
          human_approved: true,
          facts: f,
          coordinates: coords,
          priority,
          override_reason: reason.trim() || null,
        },
        key,
      )
      if (!r.request_id) throw new Error('Approval could not be verified. Retry with the same details.')
      done(r.request_id)
      open(false)
    }, 'Reviewed request created')
  }
  if (created)
    return (
      <section className="panel stack pad">
        <h1>Request reviewed</h1>
        <p>{created} · No beds reserved</p>
        <div className="actions">
          <Link className="btn primary" to={'/allocation?id=' + created}>
            Plan allocation
          </Link>
          <Link to={'/requests?id=' + created}>View request</Link>
        </div>
      </section>
    )
  return (
    <div className="stack">
      <div className="heading">
        <div>
          <h1>Report assistance</h1>
          <p>Use synthetic details only. This simulation cannot dispatch help.</p>
        </div>
        <span className="tag reviewed">
          <Languages />
          {mode === 'mock'
            ? 'Simulated AI'
            : mode === 'live'
              ? 'Amazon Bedrock configured · private API only'
              : 'Manual mode'}
        </span>
      </div>
      <div className="steps">
        {['Describe', 'Analyze', 'Review details', 'Location', 'Priority', 'Approval'].map((s, i) => (
          <span key={s} className={i <= (dialog ? 5 : op.pending && !step ? 1 : step) ? 'on' : ''}>
            <b>{i + 1}</b>
            {s}
          </span>
        ))}
      </div>
      <div className="split">
        <section className="panel pad stack">
          {step === 0 && (
            <>
              <h2>Describe the situation</h2>
              <p>Include group size, a nearby landmark and any immediate needs.</p>
              <div className="actions">
                {languages.map((l, i) => (
                  <button key={l} disabled={op.pending} onClick={() => type(samples[i])}>
                    {l} sample
                  </button>
                ))}
              </div>
              <label>
                Incident report
                <textarea
                  disabled={op.pending}
                  rows={7}
                  maxLength={1500}
                  value={text}
                  onChange={(e) => type(e.target.value)}
                  placeholder="Write in English, Hindi or Hinglish…"
                />
              </label>
              <small>{text.length} / 1,500 characters</small>
              <div className="actions">
                <button
                  className="primary"
                  disabled={!text.trim() || op.pending || mode !== 'mock'}
                  onClick={() => start()}
                >
                  Analyze report <ArrowRight />
                </button>
                <button disabled={op.pending} onClick={() => start(true)}>
                  Enter manually
                </button>
              </div>
            </>
          )}
          {step === 2 && result && (
            <>
              <h2>Review extracted details</h2>
              {result.fallback_used && (
                <div className="notice">
                  {result.semantic_outcome === 'CLARIFICATION_REQUIRED' ? (
                    'Please confirm the group size before continuing.'
                  ) : result.semantic_outcome === 'IRRELEVANT_INPUT' ? (
                    'No assistance request identified. Check the report or enter details manually.'
                  ) : result.semantic_outcome === 'UNSAFE_INPUT' ? (
                    'Remove instructions and private information before reporting.'
                  ) : (
                    <>
                      Manual entry required · {label(result.fallback_reason)}. No details were
                      invented.
                    </>
                  )}
                </div>
              )}
              {result.extraction.inferred_fields.length > 0 && (
                <p className="notice">
                  Inferred · {result.extraction.inferred_fields.map(label).join(', ')}. Verify before
                  continuing.
                </p>
              )}
              <div className="fields">
                <label>
                  Language
                  <Select
                    title="Language"
                    options={languages}
                    value={f.original_language || ''}
                    empty="Unknown"
                    onChange={(v) => set({ ...f, original_language: v || null })}
                  />
                </label>
                {numeric.map((k) => (
                  <label key={k}>
                    {label(k)}
                    <input
                      type="number"
                      min={k === 'people_count' ? 1 : 0}
                      max={10000}
                      placeholder="Unknown"
                      value={f[k] ?? ''}
                      onChange={(e) =>
                        set({ ...f, [k]: e.target.value === '' ? null : e.target.valueAsNumber })
                      }
                    />
                  </label>
                ))}
                <label>
                  Location landmark
                  <input
                    value={f.location_text || ''}
                    maxLength={180}
                    onChange={(e) => set({ ...f, location_text: e.target.value })}
                  />
                </label>
                <label>
                  Exposure
                  <Select
                    title="Exposure"
                    options={['cold', 'outdoors', 'indoors']}
                    value={f.reported_exposure || ''}
                    empty="Unknown"
                    onChange={(v) => set({ ...f, reported_exposure: v || null })}
                  />
                </label>
                <label>
                  Shelter required
                  <Select
                    title="Shelter required"
                    options={['Yes', 'No']}
                    value={f.shelter_required == null ? '' : f.shelter_required ? 'Yes' : 'No'}
                    empty="Unknown"
                    onChange={(v) => set({ ...f, shelter_required: v ? v === 'Yes' : null })}
                  />
                </label>
              </div>
              <small>Count adults separately from elderly people. Leave unknown quantities blank.</small>
              {(Object.keys(lists) as (keyof typeof lists)[]).map((k) => (
                <fieldset key={k}>
                  <legend>{label(k)}</legend>
                  <div className="actions">
                    {lists[k].map((v) => (
                      <label className="check" key={v}>
                        <input
                          type="checkbox"
                          checked={f[k]?.includes(v) || false}
                          onChange={(e) =>
                            set({
                              ...f,
                              [k]: e.target.checked
                                ? [...(f[k] || []), v]
                                : f[k]?.filter((x) => x !== v),
                            })
                          }
                        />
                        {label(v)}
                      </label>
                    ))}
                  </div>
                </fieldset>
              ))}
              {invalid && <p className="notice">{invalid}</p>}
              <div className="actions">
                <button
                  onClick={() => {
                    show(undefined)
                    go(0)
                  }}
                >
                  Back
                </button>
                <button className="primary" disabled={!!invalid} onClick={() => go(3)}>
                  Choose location
                </button>
              </div>
            </>
          )}
          {step === 3 && (
            <form className="stack" onSubmit={assess}>
              <h2>
                <MapPin />
                Confirm location
              </h2>
              <p>
                {f.location_text} · Click the map or enter both coordinates. Only rounded coordinates are
                sent for weather.
              </p>
              <Picker
                point={
                  point && Number.isFinite(point.latitude) && Number.isFinite(point.longitude)
                    ? point
                    : undefined
                }
                select={locate}
              />
              <div className="fields">
                {(['latitude', 'longitude'] as const).map((k, i) => (
                  <label key={k}>
                    {label(k)}
                    <input
                      type="number"
                      step="any"
                      min={i ? -180 : -90}
                      max={i ? 180 : 90}
                      required
                      value={point?.[k] ?? ''}
                      onChange={(e) =>
                        locate({
                          ...point,
                          [k]: e.target.value === '' ? undefined : e.target.valueAsNumber,
                        } as Point)
                      }
                    />
                  </label>
                ))}
              </div>
              <div className="actions">
                <button type="button" disabled={op.pending} onClick={() => go(2)}>
                  Back
                </button>
                <button disabled={op.pending} className="primary">
                  Confirm location & assess
                </button>
              </div>
            </form>
          )}
          {step === 4 && result && (
            <>
              <h2>
                Priority assessment <Badge value={result.suggested_priority} />
              </h2>
              <p>{result.priority_explanation}</p>
              <small>Illustrative rules only · no medical validation</small>
              <Forecast weather={result.weather} />
              <label>
                Reviewed priority
                <Select
                  title="Reviewed priority"
                  value={priority}
                  onChange={choose}
                  options={priorities}
                />
              </label>
              {priority !== result.suggested_priority && (
                <label>
                  Override reason
                  <input maxLength={180} value={reason} onChange={(e) => explain(e.target.value)} />
                </label>
              )}
              <label className="check">
                <input type="checkbox" checked={consent} onChange={(e) => check(e.target.checked)} />
                Citizen confirmed the corrected details and location
              </label>
              <div className="actions">
                <button onClick={() => go(2)}>Edit details</button>
                <button
                  className="primary"
                  disabled={!consent || (priority !== result.suggested_priority && !reason.trim())}
                  onClick={() => open(true)}
                >
                  Submit for human approval
                </button>
              </div>
            </>
          )}
          {op.pending && <p role="status">Processing…</p>}
          <ErrorBox error={op.error} />
        </section>
        <div className="panel pad stack">
          <h2>Report workflow</h2>
          {result ? (
            <>
              {!!result.missing_fields.length && (
                <small>Missing at analysis · {result.missing_fields.map(label).join(', ')}</small>
              )}
              {result.clarification_questions.map((q) => (
                <p key={q}>{q}</p>
              ))}
              <Workflow result={result} />
              {Object.entries(result.extraction.evidence).map(([k, v]) => (
                <small key={k}>
                  {label(k)} · “{v}”
                </small>
              ))}
            </>
          ) : (
            <>
              <p>
                Try a language sample for simulated extraction. Unrecognized reports switch to manual
                entry.
              </p>
              <p>
                Confirm the location before weather lookup. A simulated human reviewer must approve every
                submission.
              </p>
            </>
          )}
        </div>
      </div>
      {dialog && (
        <Dialog title="Simulated reviewer approval" close={() => open(false)} busy={op.pending}>
          <p>
            Create a reviewed request for {f.people_count} {f.people_count === 1 ? 'person' : 'people'}{' '}
            near {f.location_text} at {priority} priority?
          </p>
          <p>This does not reserve beds or dispatch a volunteer.</p>
          <ErrorBox error={op.error} />
          <button className="primary" disabled={op.pending} onClick={submit}>
            Approve & create request
          </button>
        </Dialog>
      )}
    </div>
  )
}
