import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it, vi } from 'vitest'

// Loads the *served* worker (frontend/public/service-worker.js, registered by
// App.jsx at '/service-worker.js') into a mocked WorkerGlobalScope and proves
// it never intercepts private API / auth traffic or non-GET requests.
// (jsdom rewrites import.meta.url to an http URL, so resolve from the
// vitest working directory — the frontend root under `npm test`.)
const SW_SOURCE = readFileSync(resolve(process.cwd(), 'public/service-worker.js'), 'utf8')

function loadServiceWorker(fetchImpl) {
  const listeners = {}
  const cacheStore = new Map()
  const cache = {
    addAll: vi.fn(async (urls) => urls.forEach((u) => cacheStore.set(u, { url: u }))),
    put: vi.fn(async (request) => { cacheStore.set(request.url, { url: request.url }) }),
    match: vi.fn(async (request) => cacheStore.get(typeof request === 'string' ? request : request.url)),
  }
  const sandbox = {
    self: {
      location: { origin: 'http://localhost' },
      addEventListener: (type, fn) => { listeners[type] = fn },
      skipWaiting: vi.fn(),
      clients: { claim: vi.fn(async () => {}) },
    },
    caches: {
      open: vi.fn(async () => cache),
      keys: vi.fn(async () => [...cacheStore.keys()]),
      delete: vi.fn(async () => true),
      match: vi.fn(async (request) => cacheStore.get(typeof request === 'string' ? request : request.url)),
    },
    fetch: fetchImpl,
    URL,
    Response,
    Promise,
    console,
  }
  sandbox.self.caches = sandbox.caches
  new Function('self', 'caches', 'fetch', 'URL', 'Response', SW_SOURCE)(
    sandbox.self, sandbox.caches, fetchImpl, URL, Response,
  )
  return { listeners, cache, cacheStore, caches: sandbox.caches }
}

function dispatchFetch(listeners, method, url, mode) {
  const event = {
    request: { method, url, mode, headers: new Headers() },
    responsePromise: null,
    waitUntil() {},
    respondWith(promise) { this.responsePromise = promise },
  }
  listeners.fetch(event)
  return event
}

const onlineFetch = vi.fn(async () => ({ ok: true, clone() { return this } }))

describe('service worker caching policy', () => {
  it('precaches only the app shell on install', async () => {
    const { listeners, cache } = loadServiceWorker(vi.fn(onlineFetch))
    let done
    listeners.install({ waitUntil(p) { done = p } })
    await done
    expect(cache.addAll).toHaveBeenCalledWith(['/', '/index.html'])
  })

  it.each([
    ['GET', 'http://localhost/api/courses/'],
    ['GET', 'http://localhost/api/dashboard/'],
    ['GET', 'http://localhost/api/auth/me/'],
    ['POST', 'http://localhost/api/quiz/generate/'],
    ['POST', 'http://localhost/assets/app.js'],
    ['PUT', 'http://localhost/api/tutor/'],
    ['DELETE', 'http://localhost/api/courses/123/'],
    ['GET', 'https://fonts.googleapis.com/css2?family=Inter'],
  ])('does not intercept %s %s', (method, url) => {
    const fetchImpl = vi.fn(onlineFetch)
    const { listeners, cache } = loadServiceWorker(fetchImpl)
    const event = dispatchFetch(listeners, method, url)
    expect(event.responsePromise).toBeNull()
    expect(fetchImpl).not.toHaveBeenCalled()
    expect(cache.put).not.toHaveBeenCalled()
  })

  it('cache-first serves hashed assets, fetching and storing on miss', async () => {
    const fetchImpl = vi.fn(onlineFetch)
    const { listeners, cache, cacheStore } = loadServiceWorker(fetchImpl)
    cacheStore.set('http://localhost/assets/index-abc.js', { url: 'http://localhost/assets/index-abc.js', cached: true })
    const hit = dispatchFetch(listeners, 'GET', 'http://localhost/assets/index-abc.js')
    const hitResponse = await hit.responsePromise
    expect(hitResponse.cached).toBe(true)
    expect(fetchImpl).not.toHaveBeenCalled()

    cacheStore.clear()
    const miss = dispatchFetch(listeners, 'GET', 'http://localhost/assets/index-abc.js')
    expect(miss.responsePromise).not.toBeNull()
    await miss.responsePromise
    expect(fetchImpl).toHaveBeenCalledTimes(1)
    expect(cache.put).toHaveBeenCalledTimes(1)
  })

  it('hashed-asset miss on a hanging network times out instead of stalling the module load', async () => {
    vi.useFakeTimers()
    try {
      const fetchImpl = vi.fn(() => new Promise(() => {}))
      const { listeners } = loadServiceWorker(fetchImpl)
      const event = dispatchFetch(listeners, 'GET', 'http://localhost/assets/index-abc.js')
      const responsePromise = event.responsePromise
      await vi.advanceTimersByTimeAsync(4001)
      const response = await responsePromise
      expect(response.shell).not.toBe(true)
      expect(response.status).toBe(0)
    } finally {
      vi.useRealTimers()
    }
  })

  it('failed hashed-asset fetch offline returns an error response, never the HTML shell', async () => {
    // Serving index.html for a JS request makes browsers fail module
    // parsing (blank app); an error response is the honest signal.
    const fetchImpl = vi.fn(async () => { throw new Error('offline') })
    const { listeners, cacheStore } = loadServiceWorker(fetchImpl)
    cacheStore.set('/index.html', { url: '/index.html', shell: true })
    const event = dispatchFetch(listeners, 'GET', 'http://localhost/assets/index-abc.js')
    const response = await event.responsePromise
    expect(response.shell).not.toBe(true)
  })

  it('navigate-mode requests are fetched by URL string, never by Request object', async () => {
    // Regression (iPhone normal browsing stuck on Connecting while Private
    // Browsing worked): passing a navigate-mode Request to fetch() stalls
    // or throws in iOS Safari's service worker, wedging the navigation
    // that would deliver recovery code. URL fetch avoids the mode trap.
    const seen = []
    const fetchImpl = vi.fn(async (arg) => { seen.push(typeof arg); return { ok: true, clone() { return this } } })
    const { listeners } = loadServiceWorker(fetchImpl)
    const event = dispatchFetch(listeners, 'GET', 'http://localhost/', 'navigate')
    await event.responsePromise
    expect(seen[0]).toBe('string')
  })

  it('navigation falls back to the cached shell when the network fails', async () => {
    const fetchImpl = vi.fn(async () => { throw new Error('offline') })
    const { listeners, cacheStore } = loadServiceWorker(fetchImpl)
    cacheStore.set('/index.html', { url: '/index.html', shell: true })
    const event = dispatchFetch(listeners, 'GET', 'http://localhost/')
    const response = await event.responsePromise
    expect(response.shell).toBe(true)
  })

  it('navigation times out to the cached shell instead of hanging on a dead network', async () => {
    // Regression (2026-12-15 iPhone blank screen): router DNS black-holing
    // made unbounded network fetches stall page load indefinitely.
    vi.useFakeTimers()
    try {
      const fetchImpl = vi.fn(() => new Promise(() => {}))
      const { listeners, cacheStore } = loadServiceWorker(fetchImpl)
      cacheStore.set('/index.html', { url: '/index.html', shell: true })
      const event = dispatchFetch(listeners, 'GET', 'http://localhost/')
      const responsePromise = event.responsePromise
      await vi.advanceTimersByTimeAsync(4001)
      const response = await responsePromise
      expect(response.shell).toBe(true)
    } finally {
      vi.useRealTimers()
    }
  })
})
