import { useState } from 'react'
import Remembered from './Remembered.jsx'
import { clientId, roleKey, useMemory } from '../memory.js'

const BLANK = { role: '', location: '', seniority: '', work_mode: '', currency: '', review_plan: false, titles: [] }
const SENIORITY = ['Intern', 'Junior', 'Mid-level', 'Senior', 'Lead']
const WORK_MODES = [['remote', 'Remote'], ['hybrid', 'Hybrid'], ['onsite', 'On-site']]
// Suggestions only: any place can still be typed.
const CITIES = ['Bangalore', 'Hyderabad', 'Mumbai', 'Pune', 'Chennai', 'Delhi', 'Gurgaon', 'Noida', 'Kolkata', 'Ahmedabad',
  'Austin', 'Houston', 'New York', 'San Francisco', 'Seattle', 'London', 'Manchester', 'Berlin', 'Toronto', 'Sydney', 'Singapore']
const CURRENCIES = ['USD', 'EUR', 'GBP', 'INR', 'AUD', 'CAD', 'SGD']

export default function RequestForm({ onSubmit, busy }) {
  const [form, setForm] = useState(BLANK)
  const set = (name) => (event) => setForm({ ...form, [name]: event.target.value })

  const [memory, forget] = useMemory(busy)

  const key = roleKey(form.role)
  // Titles accepted for one role are not carried over to another.
  const earlier = memory.roles[key]?.titles || []
  const accepted = form.titles.filter((title) => earlier.includes(title))
  const offered = earlier.filter((title) => !accepted.includes(title))
  const { currency, work_mode: mode } = memory.settings
  const offerCurrency = currency && currency !== form.currency
  const offerMode = mode && mode !== form.work_mode
  const modeLabel = WORK_MODES.find(([value]) => value === mode)?.[1]

  function submit(event) {
    event.preventDefault()
    onSubmit({ ...form, titles: accepted, client_id: clientId, role: form.role.trim(), location: form.location.trim() })
  }

  return (
    <form className="block" onSubmit={submit}>
      <h2>Hiring request</h2>
      <label>
        Role
        <input value={form.role} onChange={set('role')} placeholder="Data Analyst" required minLength={2} maxLength={120} />
      </label>
      {offered.length > 0 && (
        <Remembered onUse={() => setForm({ ...form, titles: earlier })} onForget={() => forget(`role:${key}`)}>
          Last time you also searched: {offered.join(', ')}
        </Remembered>
      )}
      {accepted.length > 0 && (
        <p className="remembered">
          <span>Will also search: {accepted.join(', ')}</span>
          <button type="button" className="link" onClick={() => setForm({ ...form, titles: [] })}>Undo</button>
        </p>
      )}
      <label>
        Location
        <input value={form.location} onChange={set('location')} placeholder="Bangalore" maxLength={120} list="cities" />
        <datalist id="cities">{CITIES.map((city) => <option key={city} value={city} />)}</datalist>
      </label>
      <div className="row">
        <label>
          Seniority
          <select value={form.seniority} onChange={set('seniority')}>
            <option value="">Any</option>
            {SENIORITY.map((level) => <option key={level}>{level}</option>)}
          </select>
        </label>
        <label>
          Work mode
          <select value={form.work_mode} onChange={set('work_mode')}>
            <option value="">Any</option>
            {WORK_MODES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label>
          Currency
          <select value={form.currency} onChange={set('currency')}>
            <option value="">Local</option>
            {CURRENCIES.map((code) => <option key={code}>{code}</option>)}
          </select>
        </label>
      </div>
      {(offerCurrency || offerMode) && (
        <Remembered
          onUse={() => setForm({ ...form, currency: currency || form.currency, work_mode: mode || form.work_mode })}
          onForget={() => forget('settings')}
        >
          Last time you chose {[offerCurrency && currency, offerMode && modeLabel].filter(Boolean).join(' and ')}
        </Remembered>
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={form.review_plan}
          onChange={(event) => setForm({ ...form, review_plan: event.target.checked })}
        />
        Let me review the search plan
      </label>
      <button className="primary" disabled={busy}>{busy ? 'Running…' : 'Run market scan'}</button>
    </form>
  )
}
