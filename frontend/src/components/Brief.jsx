import { useState } from 'react'
import { postJson } from '../api.js'
import Remembered from './Remembered.jsx'
import { clientId, useMemory } from '../memory.js'

const TONE = {
  High: 'good', Favourable: 'good',
  Medium: 'warn', Competitive: 'warn',
  Low: 'bad', 'Hard to fill': 'bad',
}
const SECTIONS = [
  ['overview', 'Overview'],
  ['pay', 'Pay'],
  ['demand', 'Demand'],
  ['skills', 'Requirements'],
  ['post', 'Job post'],
  ['notes', 'Run notes'],
]
const number = (value) => value.toLocaleString('en-US')
const isLink = (url) => /^https?:\/\//.test(url)

function Tag({ value }) {
  return <span className={`tag ${TONE[value]}`}>{value}</span>
}

function Stat({ label, value, note, color = 'wheat' }) {
  return (
    <div className={`stat ${color}`}>
      <dt>{label}</dt>
      <dd className="num">{value}</dd>
      {note && <dd className="note">{note}</dd>}
    </div>
  )
}

const kind = (pay) => (pay.period === 'month' ? 'stipend' : 'pay')

// The web figure that belongs beside the ad figure; none if too few companies reported.
function webFigure(market) {
  const web = market.web_stipend || market.web_salary
  return web?.median ? web : null
}

function Overview({ brief }) {
  const { market: { demand, pay }, recommendations: rec } = brief
  const web = webFigure(brief.market)

  return (
    <>
      <p className="summary">{brief.summary}</p>
      <dl className={web ? 'stats' : 'stats three'}>
        <Stat
          color="navy"
          label={`Median ${kind(pay)} a ${pay.period}, job ads`}
          value={pay.median ? `${pay.currency} ${number(pay.median)}` : '–'}
          note={`${pay.disclosed} ads; ${pay.disclosed_pct}% state pay`}
        />
        {web && (
          <Stat
            color="brown"
            label={`Median ${kind(pay)} a ${pay.period}, web reports`}
            value={`${web.currency} ${number(web.median)}`}
            note={`${web.companies} companies`}
          />
        )}
        <Stat color="maroon" label="Relevant postings" value={number(demand.relevant)} />
        <Stat label="Posted in 14 days" value={`${demand.fresh_pct}%`} />
      </dl>
      <div className="recommend">
        <h3>What to do</h3>
        <dl className="facts">
          <dt>Job title</dt><dd>{rec.job_title}</dd>
          <dt>Salary band</dt><dd className="num">{rec.salary_band}</dd>
          <dt>Lead with</dt>
          <dd>
            {rec.lead_skills.length
              ? <ul className="chips">{rec.lead_skills.map((skill) => <li key={skill}>{skill}</li>)}</ul>
              : 'Not enough evidence'}
          </dd>
        </dl>
      </div>
    </>
  )
}

// The ads behind a finding.
function Evidence({ insight, evidence, onBack }) {
  const postings = insight.posting_ids.map((id) => evidence[id]).filter(Boolean)
  return (
    <>
      <button className="back" onClick={onBack}>Back</button>
      <p className="selected">{insight.finding}</p>
      <ul className="evidence">
        {postings.map((posting, index) => (
          <li key={index}>
            {isLink(posting.url)
              ? <a href={posting.url} target="_blank" rel="noreferrer">{posting.title}</a>
              : posting.title}
            <span className="muted"> {[posting.company, posting.location].filter(Boolean).join(' · ')}</span>
          </li>
        ))}
      </ul>
    </>
  )
}

// How well a figure is backed, and by how many ads or companies.
function Backing({ insight, unit = 'ads' }) {
  if (!insight) return null
  return <span className="backing"><Tag value={insight.confidence} /> <span className="num">{insight.postings} {unit}</span></span>
}

function verdict(offer, figures) {
  if (!offer || !figures.median) return null
  if (offer < figures.p25) return ['bad', 'Your offer is below the middle half']
  if (offer > figures.p75) return ['good', 'Your offer is above the middle half']
  return ['warn', 'Your offer is inside the middle half']
}

function Spread({ label, backing, figures, scale, color, offer }) {
  const at = (value) => `${(100 * value) / scale}%`
  const result = verdict(offer, figures)
  return (
    <div className="pay-row">
      <p className="row-label"><span>{label}</span>{backing}</p>
      {figures.median
        ? (
          <>
            <p className="num spread">
              {figures.currency} {number(figures.median)} median · middle half {number(figures.p25)} – {number(figures.p75)}
            </p>
            <div className={`range ${color}`} aria-hidden="true">
              <span className="iqr" style={{ left: at(figures.p25), width: at(figures.p75 - figures.p25) }} />
              <span className="median" style={{ left: at(figures.median) }} />
              {offer > 0 && <span className="offer" style={{ left: at(Math.min(offer, scale)) }} />}
            </div>
            {result && <p className={`verdict ${result[0]}`}>{result[1]}</p>}
          </>
        )
        : <p className="muted">Too few companies for a range.</p>}
    </div>
  )
}

// Briefs saved earlier did not keep each ad's amount, so they list the ads alone.
function adRows(pay, insight, evidence) {
  if (!pay.median) return []
  if (pay.rows) return pay.rows
  return (insight?.posting_ids || []).map((id) => evidence[id]).filter(Boolean)
}

// Every pay figure's source, one list at a time.
function Sources({ lists }) {
  const [picked, setPicked] = useState(0)
  const list = lists[picked] || lists[0]
  const amounts = list.rows.some((row) => row.low)
  const range = (r) => (r.low === r.high ? number(r.low) : `${number(r.low)} – ${number(r.high)}`)
  const site = (url) => new URL(url).hostname.replace(/^www\./, '')

  return (
    <>
      <div className="switch">
        {lists.map((item, index) => (
          <button key={item.label} aria-pressed={item === list} onClick={() => setPicked(index)}>
            {item.label} ({item.rows.length})
          </button>
        ))}
      </div>
      <div className="scroll">
        <table>
          <thead><tr><th>Company</th>{amounts && <th>{list.currency}, a {list.period}</th>}<th>Source</th></tr></thead>
          <tbody>
            {list.rows.map((row, index) => (
              <tr key={index}>
                <td>{row.company || 'Not named'}</td>
                {amounts && <td className="num">{range(row)}</td>}
                <td>{isLink(row.url) && <a href={row.url} target="_blank" rel="noreferrer" title={row.title}>{site(row.url)}</a>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function Pay({ market, insights, evidence, offer, onOffer }) {
  const { pay, fulltime } = market
  const web = market.web_stipend || market.web_salary
  const found = insights.filter((i) => i.dimension === 'Compensation')
  const webInsight = found.find((i) => i.finding.startsWith('Web reports'))
  const adInsight = found.find((i) => i !== webInsight)
  const amount = Number(offer) || 0
  const scale = 1.1 * Math.max(pay.p75 || 0, web?.p75 || 0, amount)
  const later = fulltime ? [['Job ads', fulltime.ads, 'brown'], ['Web reports', fulltime.web, 'maroon']].filter(([, f]) => f) : []
  const laterScale = 1.1 * Math.max(0, ...later.map(([, f]) => f.p75 || 0))

  const lists = [
    { label: 'Job ads', currency: pay.currency, period: pay.period, rows: adRows(pay, adInsight, evidence) },
    web && { label: 'Web reports', currency: web.currency, period: web.period, rows: web.reports },
    fulltime?.ads && { label: 'Full-time ads', currency: fulltime.ads.currency, period: 'year', rows: fulltime.ads.reports },
    fulltime?.web && { label: 'Full-time web', currency: fulltime.web.currency, period: 'year', rows: fulltime.web.reports },
  ].filter((list) => list && list.rows.length)

  return (
    <div className="columns">
      <section>
        <div className="bar-title brown offer-head">
          <h3>{pay.period === 'month' ? 'Stipend, a month' : 'Salary, a year'}</h3>
          <label>
            Check my offer ({pay.currency})
            <input inputMode="numeric" value={offer} placeholder={pay.period === 'month' ? '25000' : '900000'}
              onChange={(e) => onOffer(e.target.value.replace(/\D/g, '').slice(0, 9))} />
          </label>
        </div>
        {pay.median
          ? <Spread label={`Job ads (${pay.disclosed_pct}% state pay)`} backing={<Backing insight={adInsight} />}
              figures={pay} scale={scale} color="brown" offer={amount} />
          : <p className="muted">No job ad disclosed usable pay.</p>}
        {web && <Spread label="Web reports" backing={<Backing insight={webInsight} unit="companies" />}
          figures={web} scale={scale} color="maroon" offer={amount} />}
        {later.length > 0 && (
          <>
            <h3 className="bar-title navy">Full-time afterwards, a year</h3>
            {later.map(([label, figures, color]) => (
              <Spread key={label} label={`${label}, ${figures.companies} companies`} figures={figures}
                scale={laterScale} color={color} />
            ))}
          </>
        )}
        {fulltime?.experienced_skipped > 0 && (
          <p className="muted">
            {fulltime.experienced_skipped} salaried {fulltime.experienced_skipped === 1 ? 'ad was' : 'ads were'} left
            out for asking more than 1 year of experience.
          </p>
        )}
      </section>
      <section>
        <h3 className="bar-title maroon">Where the figures come from</h3>
        {lists.length ? <Sources lists={lists} /> : <p className="muted">No source stated pay.</p>}
      </section>
    </div>
  )
}

// The ads behind an employer's count, taken from the postings the brief already holds.
function AdLinks({ company, evidence }) {
  const links = Object.values(evidence)
    .filter((p) => p.company === company && isLink(p.url))
  return links.map((posting, index) => (
    <a key={posting.url} className="ad-link" href={posting.url} target="_blank" rel="noreferrer" title={posting.title}>
      {links.length > 1 ? `ad ${index + 1}` : 'ad'}
    </a>
  ))
}

function Demand({ demand, titles, insights, evidence }) {
  const [selected, setSelected] = useState(null)
  const [counts, employers] = insights.filter((i) => i.dimension === 'Demand')

  if (selected) return <Evidence insight={selected} evidence={evidence} onBack={() => setSelected(null)} />

  return (
    <>
      <dl className="stats">
        <Stat color="navy" label="Search matches, main title" value={number(demand.total_reported)} />
        <Stat color="maroon" label="Relevant postings" value={number(demand.relevant)} />
        <Stat label="Posted in 14 days" value={`${demand.fresh_pct}%`} />
        <Stat label="Median ad age" value={demand.median_age_days == null ? '–' : `${demand.median_age_days} d`} />
      </dl>
      {counts && (
        <p className="row-label">
          <Backing insight={counts} />
          <button className="link" onClick={() => setSelected(counts)}>Show postings</button>
        </p>
      )}
      <div className="columns demand">
        {demand.top_employers.length > 0 && (
          <table>
            <thead>
              <tr><th>Top employers <Backing insight={employers} /></th><th className="numeric">Postings</th></tr>
            </thead>
            <tbody>
              {demand.top_employers.map((e) => (
                <tr key={e.name}>
                  <td>{e.name} <AdLinks company={e.name} evidence={evidence} /></td>
                  <td className="numeric num">{e.postings}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {titles && <Titles rows={titles} />}
      </div>
    </>
  )
}

function Titles({ rows }) {
  return (
    <div className="scroll">
      <table>
        <thead><tr><th>Job title searched</th><th className="numeric">Ads</th><th>Median pay in ads</th></tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.title}>
              <td>{row.title}</td>
              <td className="numeric num">{row.ads}</td>
              <td className="num">
                {row.median
                  ? `${row.currency} ${number(row.median)} a ${row.period} (${row.paid_ads} ${row.paid_ads === 1 ? 'ad' : 'ads'})`
                  : '–'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// What the ads ask of applicants.
function Asks({ asks }) {
  if (!asks) return <p className="muted">Not recorded for this run.</p>
  const block = (title, stated, items) => (
    <div className="ask">
      <h3>{title} <span className="muted">stated by {stated} of {asks.total} ads</span></h3>
      {stated > 0 && (
        <table className="skills">
          <tbody>
            {items.map((item) => (
              <tr key={item.label}>
                <td>{item.label}</td>
                <td className="bar-cell"><span className="bar" style={{ width: `${(100 * item.ads) / stated}%` }} /></td>
                <td className="numeric num">{item.ads}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
  return (
    <>
      {block('Experience asked', asks.experience.stated, asks.experience.bands)}
      {block('Where the work happens', asks.work_mode.stated, asks.work_mode.modes)}
    </>
  )
}

const MODE_LABELS = { onsite: 'Office', hybrid: 'Hybrid', remote: 'Remote' }

function JobPost({ runId, post, onPost, offer, pay }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const [details, setDetails] = useState({ company: '', how_to_apply: '', work_mode: '' })
  const [memory, forget] = useMemory(post?.post ? 'drafted' : 'new')
  const set = (name) => (event) => setDetails({ ...details, [name]: event.target.value })
  const saved = Object.entries(memory.company)
  const unused = saved.some(([name, value]) => details[name] !== value)

  async function draft() {
    setBusy(true)
    setError('')
    setCopied(false)
    try {
      onPost(await postJson(`/api/briefs/${runId}/post`, { ...details, client_id: clientId, offer: Number(offer) || null }))
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  async function copy() {
    await navigator.clipboard.writeText(post.post)
    setCopied(true)
  }

  return (
    <>
      <div className="post-details">
        <input aria-label="Company name" placeholder="Company name" maxLength={80}
          value={details.company} onChange={set('company')} />
        <input aria-label="How to apply" placeholder="How to apply" maxLength={200}
          value={details.how_to_apply} onChange={set('how_to_apply')} />
        <select aria-label="Work mode" value={details.work_mode} onChange={set('work_mode')}>
          <option value="">Work mode</option>
          <option value="onsite">Office</option>
          <option value="hybrid">Hybrid</option>
          <option value="remote">Remote</option>
        </select>
      </div>
      {saved.length > 0 && unused && (
        <Remembered onUse={() => setDetails({ ...details, ...memory.company })} onForget={() => forget('company')}>
          Last time you used: {saved.map(([name, value]) => (name === 'work_mode' ? MODE_LABELS[value] : value)).join(' · ')}
        </Remembered>
      )}
      <div className="post-actions">
        <button className="back" onClick={draft} disabled={busy || !runId}>
          {busy ? 'Writing…' : post ? 'Draft again' : 'Draft job post'}
        </button>
        {post && <button className="back" onClick={copy}>{copied ? 'Copied' : 'Copy'}</button>}
        <span className="muted">
          {post ? `Pay line: ${post.pay_source}. Edit before publishing.`
            : offer ? `Will use your offer of ${pay.currency} ${number(Number(offer))}.`
              : 'Built from this brief. Enter an offer on the Pay tab to use your own figure.'}
        </span>
      </div>
      {error && <p className="muted">{error}</p>}
      {post && (
        <textarea className="post" aria-label="Draft job post" value={post.post}
          onChange={(e) => { setCopied(false); onPost({ ...post, post: e.target.value }) }} />
      )}
    </>
  )
}

const chips = (names) => <ul className="chips">{names.map((name) => <li key={name}>{name}</li>)}</ul>
const SHOWN = 5

function OtherSkills({ names }) {
  if (!names.length) return null
  return (
    <div className="others">
      <h3>Also asked, by one employer each</h3>
      {chips(names.slice(0, SHOWN))}
      {names.length > SHOWN && (
        <details>
          <summary>{names.length - SHOWN} more</summary>
          {chips(names.slice(SHOWN))}
        </details>
      )}
    </div>
  )
}

function Skills({ skills, total, insights, evidence }) {
  const [selected, setSelected] = useState(null)

  if (selected) return <Evidence insight={selected} evidence={evidence} onBack={() => setSelected(null)} />
  if (!skills.length) {
    return <p>Not enough evidence to rank skills.</p>
  }
  const max = skills[0].postings
  const backed = (skill) => insights.find((i) => i.dimension === 'Skills' && i.finding.startsWith(`${skill} appears in `))
  return (
    <>
      <table className="skills">
        <thead>
          <tr><th>Skill</th><th aria-label="Share" /><th className="numeric">Postings</th><th>Confidence</th></tr>
        </thead>
        <tbody>
          {skills.map((item) => {
            const insight = backed(item.skill)
            return (
              <tr key={item.skill}>
                <td>{item.skill}</td>
                <td className="bar-cell"><span className="bar" style={{ width: `${(100 * item.postings) / max}%` }} /></td>
                <td className="numeric num">{item.postings}</td>
                <td className="backed">
                  {insight && (
                    <>
                      <Tag value={insight.confidence} />
                      <button className="link" onClick={() => setSelected(insight)}>Show ads</button>
                    </>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <p className="muted">
        Out of {total} postings. Not every ad could be read in full, so these counts are minimums.
      </p>
    </>
  )
}

function Notes({ notes }) {
  return (
    <div className="columns notes">
      <section>
        <h3 className="bar-title navy">This run</h3>
        <dl className="stats three">
          <Stat label="Fetched" value={notes.postings_fetched} />
          <Stat label="Analysed" value={notes.postings_analysed} />
          <Stat label="Search retries" value={notes.search_retries} />
        </dl>
        {notes.questions_and_answers.length > 0 && (
          <dl className="qa">
            {notes.questions_and_answers.map((qa) => (
              <div key={qa.question}><dt>{qa.question}</dt><dd>{qa.answer || '(no answer)'}</dd></div>
            ))}
          </dl>
        )}
      </section>
      <section>
        <h3 className="bar-title maroon">Read with care</h3>
        <ul className="caveats">
          {notes.assumptions.map((note) => <li key={note}>{note}</li>)}
          <li>
            The High, Medium and Low tags show how many ads back a finding: 30 or more, 10 to 29, or under 10. A tag
            drops one step when few ads state pay or the figures vary widely.
          </li>
          <li>The hiring outlook only measures how many employers are hiring. Ads cannot show how many candidates exist.</li>
        </ul>
      </section>
    </div>
  )
}

export default function Brief({ brief, runId }) {
  const [section, setSection] = useState('overview')
  // Held here so switching tabs keeps them.
  const [offer, setOffer] = useState('')
  const [post, setPost] = useState(null)
  const { market, insights, evidence } = brief
  const { demand, skills } = market

  return (
    <article className="brief">
      <header className="brief-head">
        <h2>{brief.role}, {brief.location}</h2>
        <p><Tag value={brief.outlook} /> {brief.outlook_reason}</p>
      </header>

      <div className="sections" role="tablist" aria-label="Brief sections">
        {SECTIONS.map(([id, label]) => (
          <button key={id} role="tab" aria-selected={section === id} onClick={() => setSection(id)}>{label}</button>
        ))}
      </div>

      <div className="panel" role="tabpanel">
        {section === 'overview' && <Overview brief={brief} />}
        {section === 'pay' && (
          <Pay market={market} insights={insights} evidence={evidence} offer={offer} onOffer={setOffer} />
        )}
        {section === 'demand' && (
          <Demand demand={demand} titles={market.titles} insights={insights} evidence={evidence} />
        )}
        {section === 'skills' && (
          <div className="columns requirements">
            <section>
              <Skills skills={skills} total={demand.relevant} insights={insights} evidence={evidence} />
            </section>
            <section>
              <Asks asks={market.asks} />
              <OtherSkills names={market.other_skills || []} />
            </section>
          </div>
        )}
        {section === 'post' && <JobPost runId={runId} post={post} onPost={setPost} offer={offer} pay={market.pay} />}
        {section === 'notes' && <Notes notes={brief.run_notes} />}
      </div>

      <footer>
        Source: <a href="https://www.adzuna.com/" target="_blank" rel="noreferrer">The Adzuna API</a>
        {brief.market.extra_sources?.length > 0 && `; also ${brief.market.extra_sources.join(' and ')}`}
      </footer>
    </article>
  )
}
