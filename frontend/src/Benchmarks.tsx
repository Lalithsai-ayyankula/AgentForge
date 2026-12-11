import { useEffect, useState } from 'react'

type Metrics = {
  runs: number; successful: number; distinct_tasks_solved: number
  task_success_rate: number | null; average_seconds: number | null
  average_estimated_usd: number | null; priced_runs: number; retry_rate: number | null
  functional_success_rate: number | null; provider_retry_rate: number | null
  first_attempt_success_rate?: number | null; human_intervention_rate?: number | null
  latency_distribution?: { median_seconds: number; p90_seconds: number } | null
  failure_distribution?: Record<string, number>
  pricing_coverage: number | null; review_findings: {
    confirmed: number | null; contradicted: number | null; unverified: number | null
  } | null
}
type Run = {
  run_id: string; task: string; provider: string; model: string; status: string
  duration_seconds: number; estimated_cost_usd: number | null
  provider_retries: number; correction_retries: number; failure_reason: string | null
  failure_stage?: string
  pipeline?: string; prompt_version?: string; functional_success?: boolean; pricing_status?: string
}
type Report = {
  task_count: number; aggregate: Metrics; runs: Run[]; options: Record<string, string[]>
  groups: Record<'task' | 'difficulty' | 'category' | 'pipeline' | 'prompt_version' | 'origin', Record<string, Metrics>>
  comparison?: {
    planned_cells: number; matched_cells: { task: string; trial: number }[]; groups: Record<string, Metrics>
    model_exercised_cells: number
  }
}
type Artifacts = { patch?: string; verification?: unknown; review?: unknown; checkpoints?: unknown }
const filters = [
  ['suite', 'Suite', 'suite'],
  ['task', 'Task', 'task'], ['provider', 'Provider', 'provider'], ['model', 'Model', 'model'],
  ['difficulty', 'Difficulty', 'difficulty'], ['workflow', 'Workflow version', 'prompt_version'],
  ['status', 'Status', 'status'],
  ['strategy', 'Strategy', 'pipeline'], ['origin', 'Task origin', 'origin'],
] as const

async function read<T>(token: string, suffix: string, signal: AbortSignal): Promise<T> {
  const response = await fetch('/api/benchmarks/results' + suffix, {
    signal, headers: { Authorization: 'Bearer ' + token },
  })
  if (!response.ok) throw new Error(response.status === 404 ? 'Detailed artifacts are unavailable for this archived summary.' : 'Could not load benchmark evidence.')
  return response.json() as Promise<T>
}

const percent = (n: number | null) => n == null ? '—' : (n * 100).toFixed(0) + '%'

export function Benchmarks({ token }: { token: string }) {
  const [query, setQuery] = useState<Record<string, string>>({})
  const [report, setReport] = useState<Report>()
  const [selected, setSelected] = useState<Run>()
  const [artifacts, setArtifacts] = useState<Artifacts>()
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    const ctrl = new AbortController()
    const params = new URLSearchParams(Object.entries(query).filter(([, value]) => value))
    read<Report>(token, '?' + params.toString(), ctrl.signal)
      .then(data => { setReport(data); setError('') })
      .catch(error => { if (!ctrl.signal.aborted) setError(error.message) })
    return () => ctrl.abort()
  }, [token, query, refresh])

  useEffect(() => {
    setArtifacts(undefined)
    if (!selected) return
    const ctrl = new AbortController()
    read<Artifacts>(token, '/' + selected.run_id, ctrl.signal).then(setArtifacts)
      .catch(error => { if (!ctrl.signal.aborted) setError(error.message) })
    return () => ctrl.abort()
  }, [token, selected])

  return <div className="sections">
    {error && <p className="notice" role="alert">{error}</p>}
    {!report && !error && <p role="status" className="muted">Loading benchmark results…</p>}
    {report && <>
      <section className="benchmark-filters panel" aria-label="Benchmark filters">
        {filters.map(([key, label, optionKey]) => <label key={key}>{label}
          <select value={query[key] ?? ''} onChange={event => {
            setSelected(undefined)
            setQuery({ ...query, [key]: event.target.value })
          }}>
            <option value="">All</option>
            {report.options[optionKey]?.map(value => <option value={value} key={value}>{value}</option>)}
          </select>
        </label>)}
        <button onClick={() => setRefresh(value => value + 1)}>Refresh</button>
      </section>
      <p className="muted">{query.suite ? 'Selected suite evidence. Cost estimates do not report provider billing.' :
        'Archive totals include multiple experiments. Select a suite for a matched strategy comparison.'}</p>
      <section className="metrics" aria-label="Benchmark summary">
        {[
          ['Distinct tasks', report.task_count], ['Distinct solved', report.aggregate.distinct_tasks_solved],
          ['Live executions', report.aggregate.runs], ['Success rate', percent(report.aggregate.task_success_rate)],
          ['Median latency', report.aggregate.latency_distribution ? report.aggregate.latency_distribution.median_seconds.toFixed(2) + ' s' : undefined],
          ['First-attempt success', percent(report.aggregate.first_attempt_success_rate ?? null)],
          ['Human intervention', percent(report.aggregate.human_intervention_rate ?? null)],
          ['Average estimated cost', report.aggregate.average_estimated_usd == null ? '—' :
            '$' + report.aggregate.average_estimated_usd.toFixed(5)],
          ['Runs with retries', percent(report.aggregate.retry_rate)],
          ['Functional success', percent(report.aggregate.functional_success_rate)],
          ['Pricing coverage', percent(report.aggregate.pricing_coverage)],
        ].map(([name, value]) => <div className="metric" key={name}><span>{name}</span><strong>{value ?? "—"}</strong></div>)}
      </section>
      <section className="panel"><h2>Performance breakdown</h2>
        {!!report.comparison?.planned_cells && <details open>
          <summary>Matched strategy results</summary>
          <p className="muted">{report.comparison.matched_cells.length} of {report.comparison.planned_cells} task comparisons have all three observations.</p>
          <p className="muted">{report.comparison.model_exercised_cells} matched task comparisons sent requests in all three strategies.</p>
          <p className="muted"><span className="orange">Workflow pass</span> · <span className="verified-text">Independent verification</span></p>
          <div className="comparison-chart">{Object.entries(report.comparison.groups).map(([name, metrics]) =>
            <div className="chart-row" key={name}><strong>{name.replaceAll('-', ' ')}</strong>
              <div className="chart-tracks" aria-label={`${metrics.successful} of ${metrics.runs} workflow passed, ${percent(metrics.functional_success_rate)} independent verification`}>
                <i style={{ width: percent(metrics.task_success_rate ?? 0) }} /><i style={{ width: percent(metrics.functional_success_rate ?? 0) }} />
              </div><small title={`P90 ${metrics.latency_distribution?.p90_seconds.toFixed(2) ?? '—'} seconds`}>
                {metrics.successful}/{metrics.runs} · {metrics.latency_distribution?.median_seconds.toFixed(2) ?? '—'}s
              </small></div>)}</div>
        </details>}
        {(['pipeline', 'prompt_version', 'task', 'difficulty', 'category', 'origin'] as const).map(group =>
          <details key={group}><summary>By {group === 'pipeline' ? 'strategy' : group === 'prompt_version' ? 'workflow version' : group}</summary>
            {Object.entries(report.groups[group] ?? {}).map(([name, metrics]) =>
              <div className="row" key={name}><span>{name}</span>
                <span><strong>{metrics.successful}/{metrics.runs} workflow passed</strong>
                  <small>{percent(metrics.functional_success_rate)} functional · {percent(metrics.provider_retry_rate)} provider retries · {percent(metrics.pricing_coverage)} priced</small>
                  {metrics.review_findings?.confirmed != null && <small>{metrics.review_findings.confirmed} confirmed · {metrics.review_findings.contradicted} contradicted · {metrics.review_findings.unverified} unverified findings</small>}
                </span></div>)}
          </details>)}
      </section>
      {Object.keys(report.aggregate.failure_distribution ?? {}).length > 0 && <section className="panel"><h2>Recorded failure categories</h2>
        {Object.entries(report.aggregate.failure_distribution ?? {}).map(([name, count]) =>
          <div key={name} className="system-line"><span>{name.replaceAll('_', ' ')}</span><strong>{count}</strong></div>)}
      </section>}
      <section className="panel"><h2>Recorded runs</h2>
        {!report.runs.length && <p className="muted">No recorded runs match these filters.</p>}
        {report.runs.map(run => <button className="row" key={run.run_id} onClick={() => setSelected(run)}>
          <span><strong>{run.task}</strong><small>{run.provider} / {run.model}{run.pipeline ? ' · ' + run.pipeline : ''}</small></span>
          <span>{run.status}<small>{run.duration_seconds.toFixed(2)} s</small></span>
        </button>)}
      </section>
    </>}
    {selected && <section className="panel" aria-label="Selected run evidence">
      <h2>{selected.task} evidence</h2>
      <p className="muted">{selected.run_id} · {selected.status} · {selected.provider_retries} provider retries · {selected.correction_retries} corrections</p>
      <p className="muted">{selected.functional_success == null ? 'Functional result unavailable' :
        selected.functional_success ? 'A candidate passed verification' : 'No candidate passed verification'}
        {selected.pricing_status ? ' · ' + selected.pricing_status + ' usage pricing' : ''}</p>
      {selected.failure_reason && <p className="notice">{selected.failure_stage ? selected.failure_stage + ' · ' : ''}{selected.failure_reason}</p>}
      {!artifacts && !error && <p role="status" className="muted">Loading evidence…</p>}
      {artifacts && <>
        <details><summary>Generated patch</summary>
          {artifacts.patch ? <pre>{artifacts.patch}</pre> : <p className="muted">No patch recorded.</p>}
        </details>
        <details><summary>Verification</summary><pre>{JSON.stringify(artifacts.verification ?? null, null, 2)}</pre></details>
        <details><summary>Review</summary><pre>{JSON.stringify(artifacts.review ?? null, null, 2)}</pre></details>
        {Array.isArray(artifacts.checkpoints) && artifacts.checkpoints.length > 0 &&
          <details><summary>Verified checkpoints</summary><pre>{JSON.stringify(artifacts.checkpoints, null, 2)}</pre></details>}
      </>}
    </section>}
  </div>
}

