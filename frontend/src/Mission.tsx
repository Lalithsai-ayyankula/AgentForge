import { useEffect, useRef, useState } from 'react'

export type Event = { seq: number; status: string; at: string; data: Record<string, unknown> }
export const words = (value: string) => value.replaceAll('_', ' ')
export const stamp = (value: string) => new Date(value).toLocaleTimeString([], { hour12: false })
export function Logo({ compact = false }: { compact?: boolean }) {
  return <span className="wordmark"><img src="/assets/forge.svg" alt="" />{!compact && <span>agentforge<span>.</span></span>}</span>
}

const stages = [
  { name: 'Repository', icon: 'repository', phases: ['spec_queued', 'spec_running'] },
  { name: 'Specification', icon: 'create', phases: ['awaiting_specification'] },
  { name: 'Spec approval', icon: 'check', phases: ['approved'] },
  { name: 'Adaptive router', icon: 'canvas', phases: ['workflow_routing', 'workflow_escalation', 'workflow_escalation_result'] },
  { name: 'Planning', icon: 'create', phases: ['implementation_plan'] },
  { name: 'Coding', icon: 'studio', phases: ['coding', 'source_changes'] },
  { name: 'Verification', icon: 'check', phases: ['verification_started', 'verification', 'verified_checkpoint'] },
  { name: 'Review', icon: 'search', phases: ['review_context', 'review', 'checkpoint_recovery', 'checkpoint_review'] },
  { name: 'Artifact approval', icon: 'check', phases: ['awaiting_final_approval', 'verified'] },
  { name: 'Draft pull request', icon: 'repository', phases: ['publish_queued', 'published', 'publish_failed'] },
] as const

const icons: Record<string, string> = {
  overview: 'M3 11V3h8v8H3Zm10 0V3h8v8h-8ZM3 21v-8h8v8H3Zm10 0v-8h8v8h-8Z',
  repository: 'M5 5h5l2 3h7v11H5z M5 8h7',
  create: 'M12 5v14M5 12h14',
  canvas: 'M5 5h4v4H5zm10 0h4v4h-4zM10 16h4v4h-4zm-3-7v4h10V9m-5 4v3',
  studio: 'm8 6-6 6 6 6m8-12 6 6-6 6m-2-15-4 18',
  lab: 'M4 20h16M7 16V9m5 7V4m5 12v-5',
  pulse: 'M2 12h5l3-7 4 14 3-7h5',
  learning: 'M8 6a4 4 0 0 1 8 0c0 3-2 3-2 6h-4c0-3-2-3-2-6Zm2 9h4m-4 3h4',
  settings: 'M4 7h16M4 17h16M9 4v6m6 4v6',
  search: 'M15.5 15.5 21 21M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z',
  check: 'm5 12 4 4 10-10',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  bell: 'M6 16h12l-2-3V9a4 4 0 0 0-8 0v4zm4 3h4',
}
const pythonTokens = /(#.*$|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b(?:async|await|class|def|else|for|from|if|import|in|None|return|True|False|with|yield)\b|\b\d+(?:\.\d+)?\b)/g

function CodeLine({ line, className = '' }: { line?: string; className?: string }) {
  return <code className={className}>{line?.split(pythonTokens).map((part, index) => index % 2 ?
    <i key={index} className={part.startsWith('#') ? 'code-comment' : /^['"]/.test(part) ? 'code-string' : 'code-token'}>{part}</i> : part)}</code>
}
export function Icon({ name, size = 17 }: { name: string; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={icons[name] || icons.pulse} /></svg>
}
export function Json({ data }: { data: unknown }) { return <pre>{JSON.stringify(data, null, 2)}</pre> }

export function Canvas({ events, status, studio }: { events: Event[]; status: string; studio: () => void }) {
  const [focus, setFocus] = useState(0)
  const [zoom, setZoom] = useState(1)
  const [offset, setOffset] = useState({ x: 0, y: 0 })
  const viewport = useRef<HTMLDivElement>(null)
  function fit() {
    if (viewport.current) setZoom(Math.min(1, Math.max(.35, viewport.current.clientWidth / 935)))
    setOffset({ x: 0, y: 0 })
  }
  useEffect(fit, [])
  const routing = events.findLast(event => event.status === 'workflow_routing')
  const escalated = events.some(event => event.status === 'workflow_escalation')
  const active = ['spec_running', 'executing', 'reviewing', 'publishing'].includes(status)
  const relevant = (index: number) => events.filter(event => (stages[index].phases as readonly string[]).includes(event.status)
    || event.status === 'model_call' && ({ analysis: 0, specification: 1, planning: 4, coding: 5, review: 7 } as Record<string, number>)[String(event.data.stage)] === index)
  const latest = stages.reduce((last, _, index) => Math.max(last, relevant(index).at(-1)?.seq ?? 0), 0)
  const skipped = (index: number) => !!routing && !escalated &&
    (index === 4 && ['fast', 'selective_review'].includes(String(routing.data.workflow)) || index === 7 && routing.data.workflow === 'fast')
  const position = (index: number) => ({ x: 28 + index % 5 * 182, y: index < 5 ? 34 : 177 })
  const stageEvents = relevant(focus)
  return <div className="canvas-layout">
    <section className="canvas-panel">
      <div className="panel-heading"><div><p className="eyebrow">EXECUTION GRAPH</p><h2>{routing ? words(String(routing.data.workflow)) : 'Workflow stages'}</h2></div>
        <div className="canvas-controls"><button aria-label="Zoom out" onClick={() => setZoom(z => Math.max(.35, z - .15))}>−</button><span>{Math.round(zoom * 100)}%</span><button aria-label="Zoom in" onClick={() => setZoom(z => Math.min(2, z + .15))}>+</button><button onClick={fit}>Fit</button></div>
      </div>
      <div className="canvas-scroll" ref={viewport} aria-label="Workflow graph. Use arrow keys to pan." tabIndex={0}
        onKeyDown={event => {
          const directions: Record<string, [number, number]> = { ArrowLeft: [30, 0], ArrowRight: [-30, 0], ArrowUp: [0, 30], ArrowDown: [0, -30] }
          if (event.target !== event.currentTarget || !directions[event.key]) return
          event.preventDefault()
          const [x, y] = directions[event.key]
          setOffset(old => ({ x: old.x + x, y: old.y + y }))
        }}
        onPointerDown={event => {
          if ((event.target as Element).closest('button')) return
          event.currentTarget.setPointerCapture(event.pointerId)
        }}
        onPointerMove={event => {
          if (event.currentTarget.hasPointerCapture(event.pointerId)) setOffset(old => ({ x: old.x + event.movementX, y: old.y + event.movementY }))
        }}>
        <div className="graph" style={{ transform: `translate(${offset.x}px,${offset.y}px) scale(${zoom})` }}>
          <svg className="edges" width="935" height="310" aria-hidden="true">{stages.slice(1).map((stage, index) => {
            const from = position(index), to = position(index + 1)
            const path = index === 4 ? `M${from.x + 80},${from.y + 90} v25 H${to.x + 80} V${to.y}` : `M${from.x + 160},${from.y + 43} H${to.x}`
            return <path key={stage.name} d={path} className={active && relevant(index + 1).at(-1)?.seq === latest ? 'edge-active' : ''} />
          })}</svg>
          {stages.map((stage, index) => {
            const trace = relevant(index), last = trace.at(-1), model = trace.findLast(event => event.data.model)
            const passed = trace.some(event => event.status === 'verification' && Array.isArray(event.data.checks) && event.data.checks.length > 0 && event.data.checks.every(check => check.status === 'passed'))
            const running = active && last?.seq === latest
            const text = skipped(index) ? 'Skipped by routing' : running ? 'Active' : passed ? 'Checks passed' : last ? words(last.status) : 'No event yet'
            return <button key={stage.name} className={`node ${focus === index ? 'chosen' : ''} ${running ? 'running' : ''} ${passed ? 'passed' : ''}`}
              style={{ left: position(index).x, top: position(index).y }} onClick={() => setFocus(index)} aria-pressed={focus === index}>
              <Icon name={stage.icon} /><strong>{stage.name}</strong><small>{text}</small>{model && <small>{String(model.data.model)}
                {typeof model.data.duration_seconds === 'number' && ' · ' + model.data.duration_seconds.toFixed(2) + 's'}</small>}
            </button>
          })}
        </div>
      </div>
      <div className="graph-footer"><span>Drag to pan · Arrow keys to move</span><div aria-label="Stage minimap" className="minimap">{stages.map((stage, index) => <button key={stage.name} title={stage.name} aria-label={'Inspect ' + stage.name} className={focus === index ? 'active' : ''} onClick={() => setFocus(index)} />)}</div></div>
    </section>
    <section className="panel inspector"><p className="eyebrow">STAGE INSPECTOR</p><h2>{stages[focus].name}</h2>
      {stageEvents.length ? stageEvents.map(event => <details key={event.seq}
        open={event.status === 'verification' || event === stageEvents.at(-1) && event.status !== 'verified_checkpoint'}>
        <summary>{words(event.status)} <time>{stamp(event.at)}</time></summary>
        {event.status === 'verification' && Array.isArray(event.data.checks) ? <Evidence checks={event.data.checks} /> : <Json data={event.data} />}
      </details>) : <p className="muted">{skipped(focus) ? 'Routing skipped this stage.' : 'No evidence recorded for this stage.'}</p>}
      <button onClick={studio}>Open Forge Studio <Icon name="arrow" /></button>
    </section>
  </div>
}

type Check = { command?: unknown; status?: string; duration_seconds?: number; exit_code?: number; stdout?: string; stderr?: string }
export function Evidence({ checks }: { checks: Check[] }) {
  return <div className="checks">{checks.map((check, index) => <details key={index}>
    <summary><span className={check.status === 'passed' ? 'verified-text' : ''}>{words(check.status ?? 'Unknown')}</span>
      <code>{Array.isArray(check.command) ? check.command.join(' ') : String(check.command ?? '')}</code>
      {check.duration_seconds != null && <time>{check.duration_seconds.toFixed(2)}s</time>}</summary>
    <p>Exit code {check.exit_code ?? 'unavailable'}</p>
    {(check.stdout || check.stderr) && <pre>{[check.stdout, check.stderr].filter(Boolean).join('\n')}</pre>}
    <details><summary>Full verification evidence</summary><Json data={check} /></details>
  </details>)}</div>
}

export function Diff({ patch }: { patch: string }) {
  const [file, setFile] = useState('')
  const [mode, setMode] = useState('Unified')
  const files = patch.split(/(?=^--- a\/)/m).filter(Boolean)
  const labels = files.map((part, index) => part.match(/^--- a\/(.+)/)?.[1] || `Patch ${index + 1}`)
  const current = Math.max(0, labels.indexOf(file))
  let oldLine = 0, newLine = 0
  const lines = (files[current] ?? '').split('\n').map(line => {
    const range = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)?/)
    if (range) { oldLine = Number(range[1]); newLine = Number(range[2]); return { line } }
    if (line.startsWith('--- ') || line.startsWith('+++ ') || !line) return { line }
    const removed = line[0] === '-', added = line[0] === '+'
    return { line, removed, added, old: added ? undefined : oldLine++, next: removed ? undefined : newLine++ }
  })
  const split: [typeof lines[number] | undefined, typeof lines[number] | undefined][] = []
  for (let index = 0; index < lines.length;) {
    const row = lines[index]
    if (!row.added && !row.removed) {
      split.push([row, row.next == null ? undefined : row])
      index++
      continue
    }
    const removed: typeof lines = [], added: typeof lines = []
    while (lines[index]?.added || lines[index]?.removed) {
      const changed = lines[index++]
      if (changed.removed) removed.push(changed)
      else added.push(changed)
    }
    for (let pair = 0; pair < Math.max(removed.length, added.length); pair++) split.push([removed[pair], added[pair]])
  }
  return <div className="editor"><div className="file-tree"><p className="eyebrow">CHANGED FILES</p>{labels.map(label => <button key={label} onClick={() => setFile(label)} className={labels[current] === label ? 'active' : ''}><Icon name="studio" />{label}</button>)}</div>
    <div className="diff-editor"><div className="panel-heading"><code>{labels[current]}</code><div className="segmented">{['Unified', 'Split'].map(value => <button key={value} aria-pressed={value === mode} onClick={() => setMode(value)}>{value}</button>)}</div></div>
      <div className={'diff-lines ' + (mode === 'Split' ? 'side-diff' : '')} tabIndex={0} aria-label="Code diff">
        {mode === 'Unified' ? lines.map((row, index) =>
          <div className={row.added ? 'added' : row.removed ? 'removed' : ''} key={index}><span>{row.old ?? ''}</span><span>{row.next ?? ''}</span><CodeLine line={row.line} /></div>) :
          split.map(([before, after], index) => <div key={index}><span>{before?.old ?? ''}</span><CodeLine className={before?.removed ? 'removed' : ''} line={before?.line} /><span>{after?.next ?? ''}</span><CodeLine className={after?.added ? 'added' : ''} line={after?.line} /></div>)}
      </div>
    </div>
  </div>
}
