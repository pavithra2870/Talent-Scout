import { useEffect, useRef, useState } from 'react'
import { getJson, streamRun } from './api.js'
import RequestForm from './components/RequestForm.jsx'
import Stepper from './components/Stepper.jsx'
import ClarifyCard from './components/ClarifyCard.jsx'
import PlanCard from './components/PlanCard.jsx'
import ActivityLog from './components/ActivityLog.jsx'
import Canvas from './components/Canvas.jsx'

const EMPTY = {
  status: 'idle', // idle | running | paused | done | error
  stage: 'intake',
  askedUser: false,
  threadId: null,
  questions: [],
  previous: [],
  plan: null,
  log: [],
  result: null,
  error: '',
}

export default function App() {
  const [run, setRun] = useState(EMPTY)
  const controller = useRef(null)
  const [history, setHistory] = useState([])

  // Reload the list whenever a run finishes or the front page is shown.
  useEffect(() => {
    if (run.status === 'idle' || run.status === 'done') {
      getJson('/api/briefs').then(setHistory).catch(() => {})
    }
  }, [run.status])

  async function open(id) {
    try {
      const result = await getJson(`/api/briefs/${id}`)
      setRun({ ...EMPTY, status: 'done', stage: 'done', saved: true, threadId: id, result })
    } catch (error) {
      setRun({ ...EMPTY, status: 'error', error: error.message })
    }
  }

  function handle(type, data) {
    setRun((current) => {
      if (type === 'run') return { ...current, threadId: data.thread_id }
      if (type === 'step') {
        const log = data.message ? [...current.log, data.message] : current.log
        return { ...current, stage: data.stage, log }
      }
      if (type === 'interrupt' && data.type === 'plan') {
        return { ...current, status: 'paused', stage: 'search', plan: data }
      }
      if (type === 'interrupt') {
        return { ...current, status: 'paused', stage: 'clarify', askedUser: true, questions: data.questions, previous: data.previous }
      }
      if (type === 'brief') return { ...current, status: 'done', stage: 'done', result: data }
      if (type === 'error') return { ...current, status: 'error', error: data.message }
      return current
    })
  }

  async function send(path, body) {
    controller.current?.abort()
    const own = new AbortController()
    controller.current = own
    try {
      await streamRun(path, body, handle, own.signal)
    } catch (error) {
      if (own.signal.aborted) return
      const message = error instanceof TypeError ? 'Cannot reach the server.' : error.message
      setRun((current) => ({ ...current, status: 'error', error: message }))
    }
  }

  function start(request) {
    setRun({ ...EMPTY, status: 'running' })
    send('/api/runs', request)
  }

  function resume(answers) {
    setRun((current) => ({ ...current, status: 'running', stage: 'intake', questions: [] }))
    send(`/api/runs/${run.threadId}/resume`, { answers })
  }

  function approve(titles) {
    setRun((current) => ({ ...current, status: 'running', plan: null }))
    send(`/api/runs/${run.threadId}/resume`, { titles })
  }

  return (
    <>
      <header className="topbar">
        <h1>Talent Market Scout</h1>
        <span>Evidence-backed market briefs from live job postings</span>
      </header>
      <main className="workspace">
        <aside className="rail">
          <RequestForm onSubmit={start} busy={run.status === 'running'} />
          {run.status !== 'idle' && !run.saved && <Stepper stage={run.stage} askedUser={run.askedUser} status={run.status} />}
          {run.status === 'paused' && !run.plan && <ClarifyCard questions={run.questions} previous={run.previous} onResume={resume} />}
          {run.status === 'paused' && run.plan && <PlanCard plan={run.plan} onApprove={approve} />}
          {run.log.length > 0 && <ActivityLog entries={run.log} running={run.status === 'running'} />}
        </aside>
        <section className="canvas">
          <Canvas
            key={run.result?.brief.summary}
            run={run}
            history={history}
            onOpen={open}
            onHome={() => setRun(EMPTY)}
          />
        </section>
      </main>
    </>
  )
}
