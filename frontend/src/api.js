const BASE = import.meta.env.VITE_API_URL || ''

export async function getJson(path) {
  const response = await fetch(`${BASE}${path}`)
  if (!response.ok) throw new Error(`Request failed (${response.status}).`)
  return response.json()
}

async function fail(response) {
  const error = await response.json().catch(() => ({}))
  throw new Error(typeof error.detail === 'string' ? error.detail : `Request failed (${response.status}).`)
}

export async function deleteJson(path) {
  const response = await fetch(`${BASE}${path}`, { method: 'DELETE' })
  if (!response.ok) await fail(response)
  return response.json()
}

export async function postJson(path, body) {
  const response = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) await fail(response)
  return response.json()
}

// Sends a request and calls onEvent(type, data) for each server-sent event.
// EventSource cannot POST, so the stream is read by hand.
export async function streamRun(path, body, onEvent, signal) {
  const response = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
  if (!response.ok) await fail(response)

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let finished = false
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop()
    for (const block of blocks) {
      const type = block.match(/^event: (.*)$/m)?.[1]
      const data = block.match(/^data: (.*)$/m)?.[1]
      if (!type || !data) continue
      if (['brief', 'error', 'interrupt'].includes(type)) finished = true
      onEvent(type, JSON.parse(data))
    }
  }
  if (!finished) throw new Error('The connection closed before the run finished.')
}
