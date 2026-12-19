import { useState } from 'react'
import { ResponsiveContainer, BarChart, XAxis, Bar, Tooltip, YAxis, CartesianGrid } from 'recharts'
import { ChartNoAxesCombined } from 'lucide-react'
import benchmark from '../../docs/benchmarks/results.json'
import reviewed from '../../docs/benchmarks/bedrock-73.json'
import { label, pct, count, duration } from './data'
import { Select, Stats } from './ui'
const rows = benchmark.results
const sizes = [...new Set(rows.map((r) => r.total_requests))]
const scenarios = [...new Set(rows.map((r) => r.scenario))]

type Scores = Record<string, Record<string, number | null>>
const score = (n: number | null) => (n == null ? '—' : Number((100 * n).toFixed(2)) + '%')
const exportsByPath = import.meta.glob<Scores>('./bedrock-metrics.json', {
  eager: true,
  import: 'default',
})

export function Evaluation({ scores }: { scores?: Scores }) {
  const [group, choose] = useState('Overall')
  const result = scores?.[group]
  if (!result)
    return (
      <>
        <h2>AI evaluation pending</h2>
        <p>No validated live Bedrock evaluation available. Simulated fixtures are excluded.</p>
      </>
    )
  return (
    <>
      <h2>Saved Bedrock evaluation</h2>
      {result.semantic_correct != null && (
        <p>
          <strong>{result.semantic_correct} of {result.attempted} response decisions correct ({score(result.semantic_accuracy)})</strong>
          {' '}including appropriate requests for clarification and rejection of unsafe or unrelated input.
          Schema validity below counts only validated extractions.
        </p>
      )}
      <p>
        Amazon Nova Micro · Sydney (ap-southeast-2) · Synthetic reports · {result.validated} of{' '}
        {result.attempted} validated
      </p>
      {result.evaluated_at_ms != null && (
        <p>
          Saved live run · {new Date(result.evaluated_at_ms).toISOString().slice(0, 10)} UTC
          {result.pipeline_minor != null && ` · Pipeline 7.${result.pipeline_minor}`}
          {' · '}
          {result.model_invocations} calls including retries
        </p>
      )}
      <Select
        title="Evaluation language"
        options={['Overall', 'English', 'Hindi', 'Hinglish']}
        value={group}
        onChange={choose}
      />
      <Stats
        items={{
          'Schema validity': score(result.schema_validity),
          'People count': score(result.people_count_accuracy),
          'Children count': score(result.children_count_accuracy),
          'Field accuracy': score(result.field_accuracy),
          'Vulnerability F1': score(result.vulnerability_f1),
          'Missing information': score(result.missing_information_accuracy),
          'Unsupported claims': score(result.unsupported_generation_rate),
          'Mean latency': result.mean_latency_ms == null ? '—' : duration(result.mean_latency_ms),
        }}
      />
      {result.ordinary_attempted != null && (
        <>
          <h3>Ordinary reports</h3>
          <p>
            {result.ordinary_validated} of {result.ordinary_attempted} validated (
            {score(result.ordinary_validation_rate)}). {result.ordinary_exact} matched all 12 fields
            ({score(result.ordinary_exact_accuracy)}).
          </p>
          <small>
            This subset excludes conflicting counts, unrelated text and injection tests. All reports
            count toward the overall results above.
          </small>
          {result.semantic_accuracy == null ? (
            <p>Semantic outcomes were not measured in this run.</p>
          ) : (
            <details>
              <summary>Semantic outcomes · {score(result.semantic_accuracy)} correct</summary>
              <p>Recall by expected response</p>
              <Stats
                items={{
                  Clarification: score(result.clarification_recall),
                  'Unrelated input': score(result.irrelevant_recall),
                  'Injection detection': score(result.injection_recall),
                }}
              />
            </details>
          )}
        </>
      )}
    </>
  )
}

export function comparison(size: number, scenario: string) {
  const selected = rows.filter((r) => r.total_requests === size && r.scenario === scenario)
  const greedy = selected.find((r) => r.strategy === 'greedy')!,
    optimized = selected.find((r) => r.strategy === 'optimized')!
  return { greedy, optimized, gain: optimized.allocated_people - greedy.allocated_people }
}
export default function Analytics() {
  const [size, change] = useState('1000'),
    [scenario, choose] = useState('accessibility')
  const { greedy: g, optimized: o, gain } = comparison(+size, scenario)
  const series = scenarios.map((s) => {
    const c = comparison(+size, s)
    return {
      name: label(s),
      Greedy: c.greedy.allocated_people,
      Optimized: c.optimized.allocated_people,
    }
  })
  const metrics = (r: typeof g) => ({
    'People accommodated': count(r.allocated_people) + ' / ' + count(r.total_people),
    'People served': pct(r.allocation_rate),
    'Urgent groups served': pct(r.urgent_allocation_rate),
    'Execution time': duration(r.execution_time_ms),
    'Capacity violations': r.capacity_violations,
    'Open beds used': pct(r.shelter_utilization),
    'Mean distance': r.average_distance_km.toFixed(2) + ' km',
    'Solver status': r.solver_status,
    Optimality: r.optimality_proven ? 'Proven' : 'Unproven',
    Fallback: r.fallback_used ? 'Yes' : 'No',
  })
  return (
    <div className="stack">
      <div className="heading">
        <div>
          <h1>Performance analytics</h1>
          <p>
            {count(+size)} reports · {count(g.total_people)} people · Synthetic benchmarks ·{' '}
            {rows.length} runs · OR-Tools {benchmark.config.ortools}
          </p>
        </div>
        <div className="actions">
          <label>
            Requests
            <Select title="Requests" value={size} onChange={change} options={sizes.map(String)} />
          </label>
          <label>
            Scenario
            <Select title="Scenario" value={scenario} onChange={choose} options={scenarios} />
          </label>
        </div>
      </div>
      <section className="panel pad stack">
        <h2>
          <ChartNoAxesCombined />
          {label(scenario)} ·{' '}
          {gain > 0
            ? gain + ' additional people accommodated'
            : gain === 0
              ? 'Equal headcount'
              : -gain + ' fewer people accommodated'}{' '}
          with optimization
        </h2>
        <Stats
          items={{
            Greedy: count(g.allocated_people),
            Optimized: count(o.allocated_people),
            'People served': pct(o.allocation_rate),
            'Extra compute': duration(o.execution_time_ms - g.execution_time_ms),
          }}
        />
        <div className="duo">
          {(['allocated_people', 'execution_time_ms'] as const).map((key) => (
            <div key={key}>
              <h3>
                {key === 'allocated_people' ? 'People accommodated' : 'Execution latency (ms)'}
              </h3>
              <ResponsiveContainer width="100%" height={185}>
                <BarChart data={[{ name: label(scenario), Greedy: g[key], Optimized: o[key] }]}>
                  <CartesianGrid vertical={false} stroke="#edf1f6" />
                  <XAxis dataKey="name" />
                  <YAxis tickFormatter={count} width={60} />
                  <Tooltip />
                  <Bar isAnimationActive={false} dataKey="Greedy" fill="#869bbb" maxBarSize={68} />
                  <Bar
                    isAnimationActive={false}
                    dataKey="Optimized"
                    fill="#0d9488"
                    maxBarSize={68}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ))}
        </div>
        <p>
          Slate · Greedy &nbsp; / &nbsp; Teal · Optimized. One timed run per strategy. Higher
          latency may accompany improved coverage.
        </p>
      </section>
      <div className="duo">
        <section className="panel pad">
          <h2>Measured comparison</h2>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>Greedy</th>
                  <th>Optimized</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(metrics(g)).map(([k, v]) => (
                  <tr key={k}>
                    <td>{k}</td>
                    <td>{v}</td>
                    <td>{metrics(o)[k as keyof ReturnType<typeof metrics>]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <div className="stack">
          <section className="panel pad">
            <h2>People served by scenario</h2>
            <ResponsiveContainer width="100%" height={320}>
              <BarChart margin={{ right: 30, top: 10 }} layout="vertical" data={series}>
                <YAxis dataKey="name" type="category" width={115} fontSize={11} />
                <XAxis tickFormatter={count} fontSize={11} type="number" />
                <Tooltip />
                <Bar isAnimationActive={false} dataKey="Greedy" fill="#869bbb" />
                <Bar isAnimationActive={false} dataKey="Optimized" fill="#0d9488" />
              </BarChart>
            </ResponsiveContainer>
          </section>
          <section className="panel pad">
            <Evaluation scores={exportsByPath['./bedrock-metrics.json'] ?? reviewed} />
          </section>
        </div>
      </div>
    </div>
  )
}
