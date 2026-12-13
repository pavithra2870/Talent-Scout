const TONE = { Favourable: 'good', Competitive: 'warn', 'Hard to fill': 'bad' }
const COLORS = ['navy', 'maroon', 'brown']

export default function History({ runs, onOpen }) {
  if (!runs.length) return null

  return (
    <div className="history">
      <h2>Previous runs</h2>
      <ul>
        {runs.map((run, index) => (
          <li key={run.id}>
            <button className={COLORS[index % COLORS.length]} onClick={() => onOpen(run.id)}>
              <strong>{run.role}</strong>
              <span>{run.location}</span>
              <span className={`tag ${TONE[run.outlook]}`}>{run.outlook}</span>
              <small>
                {run.postings} postings · {new Date(run.created_at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}
              </small>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
