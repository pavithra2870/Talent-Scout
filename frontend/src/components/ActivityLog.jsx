import { useEffect, useRef } from 'react'

export default function ActivityLog({ entries, running }) {
  const list = useRef(null)

  // Keep the newest step in view.
  useEffect(() => {
    list.current.scrollTop = list.current.scrollHeight
  }, [entries.length, running])

  return (
    <div className="block activity">
      <h2>What the agent did</h2>
      <ol ref={list} className="log" aria-live="polite">
        {entries.map((entry, index) => <li key={index}>{entry}</li>)}
        {running && <li className="muted">Working…</li>}
      </ol>
    </div>
  )
}
