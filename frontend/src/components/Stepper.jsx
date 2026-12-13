const STEPS = [
  ['intake', 'Intake'],
  ['clarify', 'Clarify'],
  ['search', 'Search & Dedupe'],
  ['analyze', 'Analyze'],
  ['brief', 'Brief'],
]

export default function Stepper({ stage, askedUser, status }) {
  const current = stage === 'done' ? STEPS.length : STEPS.findIndex(([id]) => id === stage)

  function stateOf(id, index) {
    if (index === current) return status === 'error' ? 'failed' : 'active'
    if (index > current) return 'waiting'
    return id === 'clarify' && !askedUser ? 'skipped' : 'done'
  }

  return (
    <ol className="stepper" aria-label="Progress">
      {STEPS.map(([id, label], index) => (
        <li key={id} className={stateOf(id, index)} aria-current={index === current ? 'step' : undefined}>
          {label}
          {stateOf(id, index) === 'skipped' && <small>skipped</small>}
        </li>
      ))}
    </ol>
  )
}
