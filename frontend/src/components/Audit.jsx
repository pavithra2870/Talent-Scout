import { useEffect, useState } from 'react'
import { getJson } from '../api.js'

// In the order a run happens.
const GROUPS = [
  ['user', 'What you asked and answered'],
  ['check', 'Checks on your input'],
  ['search', 'Job searches'],
  ['ads', 'Ads kept and dropped'],
  ['web', 'Web searches and pages read'],
  ['pay', 'Pay figures found on the web'],
  ['skills', 'Skills read from the ads'],
  ['model', 'What the model was asked and replied'],
  ['error', 'Problems'],
]

function Value({ value }) {
  if (value === null || value === undefined || value === '') return <span className="muted">–</span>
  if (typeof value === 'boolean') return value ? 'yes' : 'no'
  if (typeof value === 'number') return <span className="num">{value}</span>
  if (typeof value === 'string') {
    if (/^https?:\/\/\S+$/.test(value)) {
      return <a href={value} target="_blank" rel="noreferrer">open</a>
    }
    return value.length > 160 ? <div className="long">{value}</div> : value
  }
  if (Array.isArray(value)) {
    if (!value.length) return <span className="muted">none</span>
    if (typeof value[0] !== 'object') return value.join(', ')
    const columns = [...new Set(value.flatMap(Object.keys))]
    return (
      <div className="wide">
        <table>
          <thead><tr>{columns.map((c) => <th key={c}>{c.replaceAll('_', ' ')}</th>)}</tr></thead>
          <tbody>
            {value.map((row, index) => (
              <tr key={index}>{columns.map((c) => <td key={c}><Value value={row[c]} /></td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  }
  return (
    <dl className="pairs">
      {Object.entries(value).map(([key, item]) => (
        <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd><Value value={item} /></dd></div>
      ))}
    </dl>
  )
}

function Step({ step }) {
  const [open, setOpen] = useState(false)
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>
        <span className="num muted">{new Date(step.at).toLocaleTimeString('en-GB')}</span> {step.title}
      </summary>
      {open && <Value value={step.data} />}
    </details>
  )
}

export default function Audit({ runId }) {
  const [steps, setSteps] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    getJson(`/api/runs/${runId}/audit`).then(setSteps).catch((e) => setError(e.message))
  }, [runId])

  if (error) return <div className="audit"><p>{error}</p></div>
  if (!steps) return <div className="audit"><p className="muted">Loading…</p></div>
  if (!steps.length) return <div className="audit"><p>This run was made before auditing was added.</p></div>

  return (
    <div className="audit">
      {GROUPS.map(([kind, label]) => {
        const group = steps.filter((step) => step.kind === kind)
        if (!group.length) return null
        return (
          <section key={kind}>
            <h3>{label} <span className="num">({group.length})</span></h3>
            {group.map((step, index) => <Step key={index} step={step} />)}
          </section>
        )
      })}
    </div>
  )
}
