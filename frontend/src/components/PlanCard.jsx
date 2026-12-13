import { useEffect, useRef, useState } from 'react'

const MAX_TITLES = 6

export default function PlanCard({ plan, onApprove }) {
  const [titles, setTitles] = useState(plan.titles)
  const [draft, setDraft] = useState('')
  const card = useRef(null)

  useEffect(() => {
    card.current.scrollIntoView({ block: 'end' })
  }, [titles.length])

  const offered = (plan.suggested || []).filter((s) => !titles.some((t) => t.toLowerCase() === s.toLowerCase()))
  const pending = draft.trim()
  // Includes a title still in the box, so it is not lost if Approve is pressed first.
  const chosen = pending && titles.length < MAX_TITLES ? [...titles, pending] : titles

  function add() {
    setTitles(chosen)
    setDraft('')
  }

  return (
    <form
      ref={card}
      className="block clarify"
      onSubmit={(event) => {
        event.preventDefault()
        onApprove(chosen)
      }}
    >
      <h2>Review the search plan</h2>
      <p className="muted">
        {plan.location}, ads from the last {plan.max_days_old} days, within {plan.distance_km} km.
      </p>
      <ul className="titles">
        {titles.map((title) => (
          <li key={title}>
            <span>
              {title}
              {plan.counts?.[title] !== undefined && <small>{plan.counts[title]} ads</small>}
            </span>
            <button
              type="button"
              aria-label={`Remove ${title}`}
              disabled={titles.length === 1}
              onClick={() => setTitles(titles.filter((t) => t !== title))}
            >
              ×
            </button>
          </li>
        ))}
      </ul>
      {titles.length < MAX_TITLES && offered.length > 0 && (
        <div className="remembered">
          <span>You added these last time:</span>
          {offered.map((title) => (
            <button type="button" className="link" key={title} onClick={() => setTitles([...titles, title])}>
              + {title}
            </button>
          ))}
        </div>
      )}
      {titles.length < MAX_TITLES && (
        <div className="add">
          <input
            aria-label="Add a job title"
            placeholder="Add a title, e.g. APM"
            maxLength={80}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && pending) {
                event.preventDefault()
                add()
              }
            }}
          />
          <button type="button" onClick={add} disabled={!pending}>Add</button>
        </div>
      )}
      <button className="primary">Approve and search</button>
    </form>
  )
}
