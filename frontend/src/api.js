export function csrfToken() {
  return decodeURIComponent(
    document.cookie.split('; ').find((cookie) => cookie.startsWith('csrftoken='))?.slice(10) || '',
  )
}

export async function api(path, { method = 'GET', body, ...options } = {}) {
  if (method !== 'GET' && !csrfToken()) {
    await fetch('/api/auth/csrf/', { credentials: 'same-origin' })
  }
  const isForm = body instanceof FormData
  const response = await fetch(`/api${path}`, {
    method,
    credentials: 'same-origin',
    headers: {
      ...(!isForm && body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(method !== 'GET' ? { 'X-CSRFToken': csrfToken() } : {}),
    },
    ...(body === undefined ? {} : { body: isForm ? body : JSON.stringify(body) }),
    ...options,
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const msg = data.error?.message || 'Something went wrong. Please try again.'
    const err = new Error(msg)
    err.status = response.status
    if (data.error?.code) err.code = data.error.code
    if (data.error?.details) err.details = data.error.details
    if (data.error?.kind) err.kind = data.error.kind
    if (data.error?.retry_after != null) err.retryAfter = data.error.retry_after
    throw err
  }
  return data
}

export async function downloadReport(type, courseId) {
  const params = new URLSearchParams({ type })
  if (courseId) params.set('course_id', courseId)
  const response = await fetch(`/api/export/?${params}`, { credentials: 'same-origin' })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(data.error?.message || 'Unable to download this report.')
  }
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `studypilot-${type}.pdf`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}
