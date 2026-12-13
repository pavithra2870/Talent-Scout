import { useEffect, useState } from 'react'
import { deleteJson, getJson } from './api.js'

// No login: each browser gets a random ID, so one visitor's choices are not offered to another.
function makeId() {
  try {
    const saved = localStorage.getItem('scout-client')
    if (saved) return saved
    const id = crypto.randomUUID()
    localStorage.setItem('scout-client', id)
    return id
  } catch {
    return null // storage blocked, or an insecure page: the app works, without memory
  }
}

export const clientId = makeId()

// The same matching the server uses for a role.
export const roleKey = (role) => (role.toLowerCase().match(/[a-z0-9]+/g) || []).join(' ')

// What was chosen before. Reloads whenever `when` changes.
export function useMemory(when) {
  const [memory, setMemory] = useState({ settings: {}, company: {}, roles: {} })
  const [forgotten, setForgotten] = useState(0)

  useEffect(() => {
    if (clientId) getJson(`/api/memory/${clientId}`).then(setMemory).catch(() => {})
  }, [when, forgotten])

  async function forget(key) {
    await deleteJson(`/api/memory/${clientId}/${encodeURIComponent(key)}`).catch(() => {})
    setForgotten((n) => n + 1)
  }

  return [memory, forget]
}
