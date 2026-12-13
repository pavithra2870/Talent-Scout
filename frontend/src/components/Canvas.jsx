import { useState } from 'react'
import Audit from './Audit.jsx'
import Brief from './Brief.jsx'
import History from './History.jsx'

const VIEWS = [['formatted', 'Formatted brief'], ['markdown', 'Markdown'], ['json', 'Raw JSON'], ['audit', 'Audit']]

export default function Canvas({ run, history, onOpen, onHome }) {
  const [view, setView] = useState('formatted')

  if (run.status === 'error') {
    return (
      <>
        <div className="notice error" role="alert"><h2>The run stopped</h2><p>{run.error}</p></div>
        {run.threadId && <Audit runId={run.threadId} />}
        <History runs={history} onOpen={onOpen} />
      </>
    )
  }
  if (run.status === 'idle') {
    return (
      <>
        <div className="notice"><h2>Market brief</h2><p className="muted">Enter a role and location to generate a market brief.</p></div>
        <History runs={history} onOpen={onOpen} />
      </>
    )
  }
  if (!run.result) {
    const text = {
      paused: 'Finish the step on the left to continue.',
      running: 'Building the brief. This usually takes about a minute.',
    }[run.status]
    return <div className="notice"><h2>Market brief</h2><p className="muted">{text}</p></div>
  }

  const { brief, markdown } = run.result
  const raw = view === 'json' ? JSON.stringify(brief, null, 2) : markdown

  function download() {
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([raw]))
    link.download = view === 'json' ? 'brief.json' : 'brief.md'
    link.click()
    URL.revokeObjectURL(link.href)
  }

  return (
    <>
      <div className="tabs" role="tablist">
        <button className="home" onClick={onHome}>← All runs</button>
        {VIEWS.map(([id, label]) => (
          <button key={id} role="tab" aria-selected={view === id} onClick={() => setView(id)}>{label}</button>
        ))}
        {(view === 'markdown' || view === 'json') && <button className="action" onClick={download}>Download</button>}
      </div>
      {view === 'formatted' && <Brief key={run.threadId} brief={brief} runId={run.threadId} />}
      {(view === 'markdown' || view === 'json') && <pre className="raw">{raw}</pre>}
      {view === 'audit' && <Audit runId={run.threadId} />}
    </>
  )
}
