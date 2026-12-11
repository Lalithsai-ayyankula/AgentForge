import React, { FormEvent, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Benchmarks } from './Benchmarks'
import { Canvas, Diff, Evidence, Icon, Json, Logo, stamp } from './Mission'
import './style.css'

type Data = Record<string, unknown>
type Repository = { id: string; files: string[]; branch?: string }
type Issue = { number: number; title: string; body: string | null }
type Task = {
  id: string; repository: string; title: string; status: string; description: string
  updated: string; run_id?: string; error?: string; specification?: Data
  spec_digest?: string; artifact_digest?: string; artifact?: { diff: string; review: Data; verification: Data[] }
  verified_checkpoint?: { diff: string; review: Data | null; verification: Data[]; digest: string }
  pull_request?: { html_url: string; number: number }
}
type Event = { seq: number; status: string; at: string; data: Data }
type LearningProposal = { id: string; digest: string; status: string; proposal: Data; validation?: string }
type SecurityEvidence = { events: Record<string, number>; sandbox_failures: number; gateway_configured: boolean;
  gateway_request_cap_supported: boolean; gateway_strict_required: boolean;
  validation: { prompt_injection?: string }; learning_proposals: LearningProposal[] }
type Overview = { average_execution_seconds?: number; statuses?: Record<string, number>; total: number; pending_approvals: number; verified_artifacts: number; failed: number; published: number }
const destinations = {
  Overview: ['Mission Control', 'overview'], Repositories: ['Repositories', 'repository'],
  'New task': ['Create Task', 'create'], Canvas: ['Intelligence Canvas', 'canvas'],
  Execution: ['Forge Studio', 'studio'], Benchmarks: ['Intelligence Lab', 'lab'],
  Observability: ['Neural Telemetry', 'pulse'], Learning: ['Failure Learning', 'learning'], Settings: ['Settings', 'settings'],
} as const
type Tab = keyof typeof destinations
const tabs = Object.keys(destinations) as Tab[]
const label = (name: string) => name.replaceAll('_', ' ')

function App() {
  const [token, setToken] = useState(sessionStorage.getItem('agentforge-token') || '')
  const [tab, setTab] = useState<Tab>('Overview')
  const [tasks, setTasks] = useState<Task[]>([])
  const [repositories, setRepositories] = useState<Repository[]>([])
  const [overview, setOverview] = useState<Overview>()
  const [selected, setSelected] = useState<Task>()
  const [events, setEvents] = useState<Event[]>([])
  const [models, setModels] = useState<Data[]>([])
  const [costs, setCosts] = useState<Data>()
  const [security, setSecurity] = useState<SecurityEvidence>()
  const [learningEvidence, setLearningEvidence] = useState<Record<string, string>>({})
  const [repo, setRepo] = useState('demo')
  const [issues, setIssues] = useState<Issue[]>([])
  const [issue, setIssue] = useState<number>()
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [spec, setSpec] = useState('')
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [connected, setConnected] = useState(false)
  const [palette, setPalette] = useState(false)
  const [search, setSearch] = useState('')
  const [notifications, setNotifications] = useState(false)
  const [theme, setTheme] = useState(localStorage.getItem('agentforge-theme') || 'dark')
  const [incident, setIncident] = useState('')
  const [modelFilter, setModelFilter] = useState('')
  const [recentEvents, setRecentEvents] = useState<Event[]>([])
  const [feedbackMessage, setFeedbackMessage] = useState('')
  const [confirmation, setConfirmation] = useState<{ title: string; message: string; execute: () => void }>()
  const commandDialog = useRef<HTMLDialogElement>(null)
  const confirmDialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('agentforge-theme', theme)
  }, [theme])
  useEffect(() => {
    const activate = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && token) {
        event.preventDefault()
        setSearch('')
        setPalette(value => !value)
      }
    }
    window.addEventListener('keydown', activate)
    return () => window.removeEventListener('keydown', activate)
  }, [token])
  useEffect(() => {
    if (palette && !commandDialog.current?.open) commandDialog.current?.showModal()
    else if (!palette && commandDialog.current?.open) commandDialog.current.close()
  }, [palette])
  useEffect(() => {
    if (confirmation && !confirmDialog.current?.open) confirmDialog.current?.showModal()
    else if (!confirmation && confirmDialog.current?.open) confirmDialog.current.close()
  }, [confirmation])
  useEffect(() => {
    if (!feedbackMessage) return
    const timeout = window.setTimeout(() => setFeedbackMessage(''), 3400)
    return () => window.clearTimeout(timeout)
  }, [feedbackMessage])


  async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
    const response = await fetch('/api' + path, {
      ...options, headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json', ...options.headers },
    })
    const body = await response.json()
    if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail))
    return body as T
  }

  async function refresh() {
    const [nextTasks, nextRepos, nextOverview] = await Promise.all([
      request<Task[]>('/tasks'), request<Repository[]>('/repositories'), request<Overview>('/analytics/overview'),
    ])
    setTasks(nextTasks)
    setRepositories(nextRepos)
    setOverview(nextOverview)
    setConnected(true)
    const run = nextTasks.find(task => task.run_id)?.run_id
    if (run) {
      const history = await request<Event[]>('/runs/' + run + '/logs').catch(() => null)
      if (history) setRecentEvents(history)
    } else setRecentEvents([])
  }

  async function perform(work: () => Promise<void>) {
    setBusy(true)
    setError('')
    try { await work() }
    catch (failure) { setError(String(failure)) }
    finally { setBusy(false) }
  }

  useEffect(() => {
    if (!token) return
    void perform(refresh)
    const timer = window.setInterval(() => { void refresh().catch(() => setConnected(false)) }, 8000)
    return () => window.clearInterval(timer)
  }, [token])

  useEffect(() => {
    if (!token || tab !== 'New task') return
    let current = true
    setIssues([])
    request<Issue[]>('/repositories/' + repo + '/issues').then(list => {
      if (current) setIssues(list)
    }).catch(failure => { if (current) setError(String(failure)) })
    return () => { current = false }
  }, [repo, tab, token])

  useEffect(() => {
    if (!['Overview', 'Observability', 'Learning', 'Settings'].includes(tab) || !token) return
    void perform(async () => {
      const [records, totals, securityData] = await Promise.all([
        request<Data[]>('/analytics/models'), request<Data>('/analytics/costs'),
        request<SecurityEvidence>('/analytics/security'),
      ])
      setModels(records)
      setCosts(totals)
      setSecurity(securityData)
    })
  }, [tab, token])

  const taskId = selected?.id
  useEffect(() => {
    if (!taskId || !token) return
    const controller = new AbortController()
    setEvents([])
    async function watch() {
      const response = await fetch('/api/tasks/' + taskId + '/events', {
        headers: { Authorization: 'Bearer ' + token }, signal: controller.signal,
      })
      if (!response.ok || !response.body) throw new Error('Unable to connect to execution updates.')
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
      let buffer = ''
      try {
        while (true) {
          const { value, done } = await reader.read()
          if (done) break
          buffer += value
          const blocks = buffer.split('\n\n')
          buffer = blocks.pop() ?? ''
          const updates = blocks.flatMap(block => {
            const data = block.split('\n').find(line => line.startsWith('data: '))
            return data ? [JSON.parse(data.slice(6)) as Event] : []
          })
          if (updates.length && !controller.signal.aborted) {
            setEvents(existing => [...existing, ...updates])
            const fresh = await request<Task>('/tasks/' + taskId, { signal: controller.signal })
            if (!controller.signal.aborted) setSelected(fresh)
          }
        }
        if (!controller.signal.aborted) setError('Execution updates disconnected. Reopen the task to reconnect.')
      } finally { reader.releaseLock() }
    }
    watch().catch(failure => { if (!controller.signal.aborted) setError(String(failure)) })
    return () => controller.abort()
  }, [taskId, token])

  useEffect(() => {
    setSpec(selected?.specification ? JSON.stringify(selected.specification, null, 2) : '')
  }, [taskId, selected?.spec_digest])

  function open(task: Task) {
    setError('')
    setFeedbackMessage('')
    setFeedback('')
    setSelected(task)
    setTab('Execution')
  }

  function action(path: string, body?: Data) {
    return perform(async () => {
      const updated = await request<Task>(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined })
      setSelected(updated)
      setFeedbackMessage('Task updated: ' + label(updated.status))
    })
  }

  function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = String(new FormData(event.currentTarget).get('token'))
    sessionStorage.setItem('agentforge-token', value)
    setToken(value)
  }

  function addRepo(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void perform(async () => {
      await request('/auth/github/connect', { method: 'POST', body: JSON.stringify({
        name: data.get('name'), files: String(data.get('scope')).split(/[\n,]/).map(file => file.trim()).filter(Boolean),
      }) })
      await refresh()
    })
  }

  function createTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void perform(async () => {
      open(await request<Task>('/tasks', { method: 'POST', body: JSON.stringify({
        repository: repo, title, description, issue, max_retries: Number(data.get('retries')),
      }) }))
      setTitle('')
      setDescription('')
      setIssue(undefined)
    })
  }

  function changeTab(next: Tab) {
    setError('')
    setFeedbackMessage('')
    setTab(next)
    if (next === 'Overview' || next === 'Repositories') void perform(refresh)
  }

  if (!token) return <main className="signin">
    <div className="entry-art" aria-hidden="true"><div className="orbit orbit-a" /><div className="orbit orbit-b" /><div className="orbit orbit-c" /><Logo compact /></div>
    <form className="entry-form" onSubmit={login}>
      <Logo /><p className="eyebrow orange">ENGINEERING WORKSPACE</p>
      <h1>Engineering at the speed of intelligence.</h1>
      <p className="entry-subtitle">Autonomous execution. Verified intelligence. Human control.</p>
      <label>Operator token<input type="password" name="token" autoComplete="current-password" required /></label>
      <button className="primary">Connect <Icon name="arrow" /></button>
      {location.port === '8010' && <small>Local demo address. Use the temporary operator token from your terminal.</small>}
    </form>
  </main>

  const path = '/tasks/' + selected?.id
  const runPath = '/runs/' + selected?.run_id
  const pending = tasks.filter(task => ['awaiting_specification', 'awaiting_final_approval', 'verified_awaiting_review'].includes(task.status))
  const matchingTabs = tabs.filter(item => destinations[item][0].toLowerCase().includes(search.toLowerCase()))
  const matchingTasks = tasks.filter(task => task.title.toLowerCase().includes(search.toLowerCase())).slice(0, 5)
  const gated = (title: string, message: string, execute: () => void) => setConfirmation({ title, message, execute })
  return <div className="layout">
    <aside className="rail">
      <Logo />
      <label className="workspace-picker"><span>Repository workspace</span><select aria-label="Repository workspace" value={repo} onChange={event => { setRepo(event.target.value); setIssue(undefined) }}>
        {repositories.length ? repositories.map(item => <option key={item.id} value={item.id}>{item.id}</option>) : <option value="demo">demo</option>}
      </select></label>
      <nav aria-label="Workspace">{tabs.map((item, index) =>
        <React.Fragment key={item}>{(index === 0 || index === 3 || index === 5 || index === 8) && <small className="nav-group">{({ 0: 'Workspace', 3: 'Execution', 5: 'Operations', 8: 'Preferences' } as Record<number, string>)[index]}</small>}
          <button className={item === tab ? 'active' : ''} aria-current={item === tab ? 'page' : undefined} onClick={() => changeTab(item)}><Icon name={destinations[item][1]} /><span>{destinations[item][0]}</span></button>
        </React.Fragment>)}</nav>
      <div className="rail-bottom"><span className="operator-icon">OP</span><span><strong>Operator</strong><small>{connected ? 'Connected' : 'Awaiting connection'}</small></span></div>
    </aside>
    <div className="app-body">
    <div className="topbar">
      <div className="breadcrumb"><span>Workspace</span><span>/</span><strong>{destinations[tab][0]}</strong></div>
      <div className="top-actions"><button className="command-trigger" aria-label="Search workspace (Control or Command K)" onClick={() => { setSearch(''); setPalette(true) }}><Icon name="search" /><span>Search workspace</span><kbd>Ctrl K</kbd></button>
        <button aria-label="Notifications" aria-expanded={notifications} onClick={() => setNotifications(value => !value)}><Icon name="bell" />{pending.length > 0 && <span>{pending.length}</span>}</button>
      </div>
      {notifications && <section className="notifications panel"><h2>Pending approvals and review</h2>{!pending.length && <p className="muted">No tasks currently awaiting action.</p>}{pending.map(task => <button className="row" key={task.id} onClick={() => { setNotifications(false); open(task) }}>{task.title}<Status value={task.status} /></button>)}</section>}
    </div>
    <dialog ref={commandDialog} onClose={() => setPalette(false)} onCancel={() => setPalette(false)}
      onKeyDown={event => { if (event.key === 'Escape') { event.preventDefault(); setPalette(false) } }}
      aria-label="Command palette" className="command-dialog">
      <div className="command-input"><Icon name="search" /><input autoFocus aria-label="Search tasks or destinations" placeholder="Type a command or search tasks..." value={search} onChange={event => setSearch(event.target.value)}
        onKeyDown={event => {
          if (event.key === 'ArrowDown') { event.preventDefault(); commandDialog.current?.querySelector<HTMLButtonElement>('.command-results button')?.focus() }
          if (event.key === 'Enter') { if (matchingTabs[0]) changeTab(matchingTabs[0]); else if (matchingTasks[0]) open(matchingTasks[0]); setPalette(false) }
        }} /><button aria-label="Close command palette" onClick={() => setPalette(false)}><kbd>Esc</kbd></button></div>
      <div className="command-results" onKeyDown={event => {
        const buttons = Array.from(event.currentTarget.querySelectorAll('button'))
        const index = buttons.indexOf(document.activeElement as HTMLButtonElement)
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
          event.preventDefault()
          const next = index + (event.key === 'ArrowDown' ? 1 : -1)
          if (next < 0) commandDialog.current?.querySelector('input')?.focus()
          else buttons[next]?.focus()
        }
      }}>
        {matchingTabs.map(item => <button key={item} onClick={() => { changeTab(item); setPalette(false) }}><Icon name={destinations[item][1]} />{destinations[item][0]}</button>)}
        {matchingTasks.map(task => <button key={task.id} onClick={() => { open(task); setPalette(false) }}><Icon name="studio" />{task.title}</button>)}
        {!matchingTabs.length && !matchingTasks.length && <p className="muted">No matching tasks or destinations.</p>}
      </div>
    </dialog>
    <dialog ref={confirmDialog} onClose={() => setConfirmation(undefined)} className="confirm-dialog" aria-labelledby="confirmation-title">
      {confirmation && <><p className="eyebrow orange">OPERATOR CONFIRMATION</p><h2 id="confirmation-title">{confirmation.title}</h2><p>{confirmation.message}</p><div className="actions">
        <button autoFocus onClick={() => setConfirmation(undefined)}>Go back</button><button className="primary" disabled={busy} onClick={() => { confirmation.execute(); setConfirmation(undefined) }}>Confirm</button>
      </div></>}
    </dialog>
    <main className="content" key={tab}>
      {tab !== 'Overview' && <header><div><p className="eyebrow">AGENTFORGE / {destinations[tab][0].toUpperCase()}</p><h1>{['Execution', 'Canvas'].includes(tab) && selected ? selected.title : destinations[tab][0]}</h1></div>
        {selected && ['Execution', 'Canvas'].includes(tab) && <div className="segmented"><button aria-pressed={tab === 'Canvas'} onClick={() => changeTab('Canvas')}>Canvas</button><button aria-pressed={tab === 'Execution'} onClick={() => changeTab('Execution')}>Studio</button></div>}
      </header>}
      {error && <div className="notice" role="alert">{error}</div>}
      {feedbackMessage && <div role="status" className="toast">{feedbackMessage}<button aria-label="Dismiss message" onClick={() => setFeedbackMessage('')}>×</button></div>}
      {busy && <div className="loading-line" role="status" aria-label="Updating workspace" />}
      {tab === 'Overview' && <>
        <section className="mission-hero">
          <div className="mission-copy"><p className="eyebrow orange"><span className="signal" /> WORKSPACE / MISSION CONTROL</p><h1>Your engineering<br /> command centre<span>.</span></h1>
            <p>Autonomous execution. Verified intelligence. Human control.</p>
            <form className="composer" onSubmit={event => { event.preventDefault(); setIssue(undefined); changeTab('New task') }}>
              <input aria-label="Describe a task" placeholder="Describe what you want to build, fix or improve..." value={description} onChange={event => setDescription(event.target.value)} />
              <button className="primary">Compose task <Icon name="arrow" /></button>
            </form>
            <small><Icon name="repository" /> {repo === 'demo' ? 'Local demo repository' : repo}</small>
          </div>
          <div className="hero-graphic" aria-hidden="true"><svg viewBox="0 0 400 320" fill="none">
            <path d="M200 34 350 112v96l-150 78-150-78v-96L200 34Z M200 78l107 55v54l-107 55-107-55v-54L200 78Z M200 112l65 32v32l-65 32-65-32v-32l65-32Z" />
            <path d="m50 112 150 78 150-78M50 208l150-78 150 78M200 34v252M0 160h400M200 34V12m0 274v22" className="geometry-axis" />
            <path d="m200 112 65 32-65 34-65-34 65-32Zm-65 32v32l65 32 65-32v-32m-65 34v30" className="geometry-core"/>
            <circle cx="200" cy="112" r="4"/><circle cx="135" cy="144" r="3"/><circle cx="265" cy="144" r="3"/><circle cx="200" cy="208" r="4"/><circle cx="50" cy="208" r="3"/><circle cx="350" cy="112" r="3"/>
          </svg></div>
        </section>
        <section className="ops-strip" aria-label="Workspace metrics">
          {([['Verified candidates', overview?.verified_artifacts, 'check'], ['Pending approvals', overview?.pending_approvals, 'learning'],
             ['Published drafts', overview?.published, 'repository'], ['Average execution', overview?.average_execution_seconds == null ? undefined : overview.average_execution_seconds.toFixed(1) + 's', 'pulse']] as const)
            .map(([name, value, icon]) => <div key={name}><Icon name={icon} /><strong>{value ?? '—'}</strong><span>{name}</span></div>)}
        </section>
        <div className="overview-grid">
          <section className="panel activity"><div className="panel-heading"><div><p className="eyebrow">WORKSPACE HISTORY</p><h2>Recent activity</h2></div><button onClick={() => changeTab('New task')}>Create task <Icon name="arrow" /></button></div>
            {!tasks.length && <p className="muted">Tasks appear here after submission.</p>}
            {tasks.map(task => <button className="row activity-row" key={task.id} onClick={() => open(task)}><span className="row-icon"><Icon name="studio" /></span><span><strong>{task.title}</strong><small>{task.repository} · {stamp(task.updated)}</small></span><Status value={task.status} /></button>)}
          </section>
          <section className="panel ops-panel"><p className="eyebrow">SYSTEM CONNECTION</p><h2>{connected ? 'Workspace connected' : 'Connection pending'}</h2>
            <div className="system-line"><span>Repository scope</span><strong>{repo === 'demo' ? 'Local demo' : repo}</strong></div>
            <div className="system-line"><span>Latest model request</span><strong>{models.length ? label(String(models[0].status)) : 'No recorded calls'}</strong></div>
            <div className="system-line"><span>Known estimated usage</span><strong>{costs?.estimated_usd == null ? 'Unavailable' : '$' + Number(costs.estimated_usd).toFixed(5)}</strong></div>
            {recentEvents.length > 0 && <div className="activity-events">
              <p className="eyebrow">LATEST EXECUTION EVENTS</p>
              {recentEvents.filter(event => ['approved', 'workflow_routing', 'coding', 'verification', 'review', 'verified', 'published'].includes(event.status)).slice(-4).reverse().map(event =>
                <div key={event.seq} className="system-line"><span>{label(event.status)}</span><time>{stamp(event.at)}</time></div>)}
            </div>}
            <button onClick={() => changeTab('Observability')}>Open telemetry <Icon name="arrow" /></button>
          </section>
        </div>
      </>}
      {tab === 'Canvas' && <>{selected ? <Canvas key={selected.id} events={events} status={selected.status} studio={() => changeTab('Execution')} /> : <section className="panel empty"><Icon name="canvas" size={30} /><h2>Select an execution</h2><p className="muted">Open a task to inspect its recorded workflow stages.</p>{tasks.map(task => <button className="row" key={task.id} onClick={() => { open(task); setTab('Canvas') }}>{task.title}<Status value={task.status} /></button>)}</section>}</>}
      {tab === 'Repositories' && <div className="split">
        <section className="panel"><h2>Connected repositories</h2>
          {repositories.map(item => <div className="row" key={item.id}>
            <span><strong>{item.id}</strong><small>{item.files.join(', ')}</small></span>
            <Status value={item.branch || 'local demo'} />
          </div>)}
        </section>
        <form className="panel" onSubmit={addRepo}><h2>Connect GitHub repository</h2>
          <label>Repository<input name="name" placeholder="owner/repository" required /></label>
          <label>Editable Python files<textarea name="scope" placeholder="src/inventory.py" required /></label>
          <button className="primary" disabled={busy}>Connect repository</button>
        </form>
      </div>}
      {tab === 'New task' && <form className="panel form" onSubmit={createTask}>
        <label>Repository<select value={repo} onChange={event => { setRepo(event.target.value); setIssue(undefined) }}>
          {repositories.map(item => <option value={item.id} key={item.id}>{item.id}</option>)}
        </select></label>
        <label>Ticket source<select value={issue ?? ''} onChange={event => {
          const found = issues.find(item => item.number === Number(event.target.value))
          setIssue(found?.number)
          setTitle(found?.title ?? '')
          setDescription(found?.body ?? '')
        }}>
          <option value="">Manual ticket</option>
          {issues.map(item => <option key={item.number} value={item.number}>#{item.number} {item.title}</option>)}
        </select></label>
        <label>Title<input value={title} onChange={event => setTitle(event.target.value)} minLength={4} maxLength={160} required /></label>
        <label>Description<textarea value={description} onChange={event => setDescription(event.target.value)}
          rows={6} minLength={10} maxLength={8000} required /></label>
        <label>Correction attempts<input type="number" name="retries" min="0" max="3" defaultValue="3" required /></label>
        <button className="primary" disabled={busy || !repositories.length}>Generate specification</button>
      </form>}
      {tab === 'Execution' && (!selected ? <p className="muted">Select a task from Overview.</p> : <>
        <div className="summary"><Status value={selected.status} /><span>{selected.repository}</span>
          {selected.run_id && <code>{selected.run_id}</code>}</div>
        {selected.error && <p className="notice">{selected.error}</p>}
        <div className="split studio-layout">
          <div className="sections">
            <section className="panel"><h2>Ticket</h2><p className="description">{selected.description}</p></section>
            {events.filter(event => event.status === 'workflow_routing').slice(-1).map(event =>
              <section className="panel" key={event.seq}><h2>Workflow routing</h2>
                <p>{label(String(event.data.workflow))} · {String(event.data.complexity)} complexity ? {String(event.data.risk)} risk</p>
                {Array.isArray(event.data.reasons) && <ul>{event.data.reasons.map(reason =>
                  <li key={String(reason)}>{String(reason)}</li>)}</ul>}
              </section>)}
            {selected.specification && <section className="panel"><h2>Specification</h2>
              {selected.status === 'awaiting_specification' || selected.status === 'approved' ? <>
                <label>Specification JSON<textarea className="mono" value={spec} rows={15} onChange={e => setSpec(e.target.value)} /></label>
                <div className="actions">
                  {selected.status === 'awaiting_specification' && <button className="primary"
                    disabled={busy || spec !== JSON.stringify(selected.specification, null, 2)}
                    onClick={() => gated('Approve specification', 'Confirm the approved scope and acceptance criteria. ' + selected.spec_digest, () => void action(path + '/specification/approve', { digest: selected.spec_digest }))}>Approve specification</button>}
                  <button disabled={busy} onClick={() => {
                    void perform(async () => setSelected(await request<Task>(path + '/specification/revise', {
                      method: 'POST', body: JSON.stringify({ specification: JSON.parse(spec) }),
                    })))
                  }}>Save revision</button>
                  <button disabled={busy} onClick={() => action(path + '/specification/reject')}>Reject</button>
                </div>
                <label>Revision feedback<input value={feedback} onChange={e => setFeedback(e.target.value)} /></label>
                <button disabled={busy || !feedback.trim()}
                  onClick={() => action(path + '/specification/revise', { feedback })}>Request revision</button>
              </> : <Json data={selected.specification} />}
            </section>}
            {!selected.artifact && selected.verified_checkpoint && <section className="panel"><h2>Verified checkpoint</h2>
              <p className="muted">The candidate passed verification. Review must be resolved before publication.</p>
              <pre>{selected.verified_checkpoint.diff}</pre>
              <details><summary>Checkpoint review and checks</summary><Json data={selected.verified_checkpoint} /></details>
            </section>}
            {selected.artifact && <section className="panel"><div className="panel-heading"><h2>Verified changes</h2>{selected.artifact_digest && <button onClick={() => {
                void navigator.clipboard.writeText(selected.artifact_digest ?? '').then(
                  () => setFeedbackMessage('Artifact digest copied'), () => setFeedbackMessage('Clipboard unavailable'))
              }}>Copy digest</button>}</div>
              <Diff patch={selected.artifact.diff} />
              <details open><summary>Verification results</summary><Evidence checks={selected.artifact.verification} /></details>
              <details><summary>Independent review</summary><Json data={selected.artifact.review} /></details>
              <a download="agentforge.patch" href={'data:text/plain;charset=utf-8,' + encodeURIComponent(selected.artifact.diff + '\n')}>Download patch</a>
            </section>}
            <div className="actions">
              {selected.status === 'approved' && <button className="primary" disabled={busy}
                onClick={() => action(path + '/execute')}>Start execution</button>}
              {selected.status === 'awaiting_final_approval' && <button className="primary" disabled={busy}
                onClick={() => gated('Approve verified changes', 'Approve the exact verified artifact. ' + selected.artifact_digest, () => void action(runPath + '/approve', { digest: selected.artifact_digest }))}>Approve verified changes</button>}
              {['verified', 'publish_failed'].includes(selected.status) && selected.repository !== 'demo' &&
                <button className="primary" disabled={busy} onClick={() => gated('Create draft pull request', 'Publish the approved artifact as a GitHub draft in ' + selected.repository + '.', () => void action(runPath + '/pull-request'))}>Create draft pull request</button>}
              {selected.status === 'verified_awaiting_review' && <button className="primary" disabled={busy}
                onClick={() => action(path + '/resume-review')}>Resume required review</button>}
              {selected.status === 'failed' && <button disabled={busy} onClick={() => action(path + '/retry')}>Retry</button>}
              {['spec_queued', 'spec_running', 'awaiting_specification', 'approved', 'execution_queued', 'executing',
                'awaiting_final_approval', 'publish_queued', 'verified_awaiting_review', 'review_queued', 'reviewing'].includes(selected.status) &&
                <button disabled={busy} onClick={() => action(path + '/cancel')}>Cancel task</button>}
              {selected.pull_request && <a href={selected.pull_request.html_url} target="_blank" rel="noreferrer">
                Open pull request #{selected.pull_request.number}</a>}
            </div>
          </div>
          <section className="panel timeline"><h2>Execution timeline</h2>
            {!events.length && <p className="muted">Waiting for events…</p>}
            {events.map(event => <details key={event.seq}>
              <summary><strong>{label(event.status)}</strong><small>{new Date(event.at).toLocaleTimeString()}</small></summary>
              <Json data={event.data} />
            </details>)}
          </section>
        </div>
      </>)}
      {tab === 'Benchmarks' && <Benchmarks token={token} />}
      {tab === 'Observability' && <div className="sections">
        <div className="overview-grid"><section className="panel"><p className="eyebrow">BUDGET ACCOUNTING</p><h2>Estimated usage</h2>
          <strong className="display-number">{costs?.estimated_usd == null ? '—' : '$' + Number(costs.estimated_usd).toFixed(5)}</strong>
          <p className="muted">{costs ? String(costs.priced_calls) + ' of ' + String(costs.total_model_calls) + ' requests priced' : 'Awaiting usage evidence'}</p>
          {costs?.partial_estimated_usd != null && <p>Partial estimates ${Number(costs.partial_estimated_usd).toFixed(5)}</p>}
        </section><section className="panel"><p className="eyebrow">INTEGRATION</p><h2>Gateway budget enforcement</h2>
          <p>{security?.gateway_configured ? 'Gateway configured' : 'No configured Gateway reported'}</p>
          <p className="muted">{security?.gateway_request_cap_supported ? 'Strict budget receipt observed' : 'No strict budget receipt in local history'}</p>
          <div className="system-line"><span>Checkpoint recovery attempts</span><strong>{security?.events.checkpoint_recovery ?? '—'}</strong></div>
        </section></div>
        <section className="panel"><div className="panel-heading"><div><p className="eyebrow">RECORDED MODEL REQUESTS</p><h2>Request latency</h2></div><input aria-label="Filter requests" placeholder="Filter provider or stage" value={modelFilter} onChange={event => setModelFilter(event.target.value)} /></div>
          {!models.length && <p className="muted">Model calls appear here after a worker reaches a provider.</p>}
          {models.filter(model => [model.stage, model.model, model.provider, model.status].some(value => String(value).toLowerCase().includes(modelFilter.toLowerCase()))).map((model, index) => <details key={index}>
            <summary className="request-row"><span>{String(model.stage)} · {String(model.model ?? model.provider)}</span><span className="request-track"><i style={{ width: Math.min(100, (Number(model.duration_seconds) || 0) / Math.max(1, ...models.map(item => Number(item.duration_seconds) || 0)) * 100) + '%' }} /></span><span>{model.duration_seconds == null ? '—' : Number(model.duration_seconds).toFixed(2) + 's'}</span><Status value={String(model.status)} /></summary>
            <Json data={model} />
          </details>)}
        </section>
      </div>}
      {tab === 'Learning' && <div className="split">
        <section className="panel"><p className="eyebrow">INCIDENT QUEUE</p><h2>Recorded proposals</h2>
          {!security?.learning_proposals.length && <p className="muted">Failure proposals appear when a task records qualifying evidence.</p>}
          {security?.learning_proposals.map(item => <button className={'row ' + (incident === item.id ? 'active' : '')} key={item.id} onClick={() => setIncident(item.id)}><span>{label(String((item.proposal.evidence as Data).classification))}</span><Status value={item.status} /></button>)}
        </section>
        <section className="panel"><p className="eyebrow">INCIDENT INSPECTOR</p>{security?.learning_proposals.filter(item => item.id === (incident || security.learning_proposals[0]?.id)).map(item => <div key={item.id}>
          <h2>{label(String((item.proposal.evidence as Data).classification))}</h2><Json data={item.proposal} />
          {item.validation && <p>{item.validation}</p>}{item.status === 'pending' && <>
            <label>Validation evidence<input value={learningEvidence[item.id] || ''} onChange={event => setLearningEvidence({ ...learningEvidence, [item.id]: event.target.value })} /></label>
            <div className="actions">{['approve', 'reject'].map(decision => <button key={decision}
              disabled={busy || (decision === 'approve' && !learningEvidence[item.id]?.trim())}
              onClick={() => gated(label(decision) + ' proposal', 'This records the operator decision and validation evidence.', () => void perform(async () => {
                await request('/learning/' + item.id + '/' + decision, { method: 'POST', body: JSON.stringify({ digest: item.digest, validation: learningEvidence[item.id] || '' }) })
                setSecurity(await request<SecurityEvidence>('/analytics/security'))
              }))}>{label(decision)}</button>)}</div>
          </>}
        </div>)}{!security?.learning_proposals.length && <p className="muted">No incident evidence available.</p>}</section>
      </div>}
      {tab === 'Settings' && <div className="split"><section className="panel"><h2>Appearance</h2><label>Theme<select value={theme} onChange={event => setTheme(event.target.value)}><option value="dark">Obsidian</option><option value="light">Light</option></select></label><p className="muted">Motion follows the system reduced-motion preference.</p></section>
        <section className="panel"><h2>Operator session</h2><p>{connected ? 'Authenticated and connected' : 'Connection not established'}</p><button onClick={() => {
          sessionStorage.removeItem('agentforge-token')
          setToken(''); setConnected(false); setTasks([]); setRepositories([]); setOverview(undefined); setSelected(undefined)
          setEvents([]); setModels([]); setCosts(undefined); setSecurity(undefined); setNotifications(false); setTab('Overview'); setFeedbackMessage(''); setRecentEvents([])
        }}>Disconnect</button></section></div>}
    </main>
    </div>
  </div>
}

function Status({ value }: { value: string }) {
  const style = value.includes('failed') || value === 'rejected' ? 'bad'
    : value === 'verified' || value === 'published' || value === 'completed' ? 'good'
      : value.startsWith('awaiting') || value === 'verified_awaiting_review' || value === 'review_required' ? 'waiting' : ''
  return <span className={'status ' + style}>{label(value)}</span>
}

createRoot(document.getElementById('root')!).render(<App />)


