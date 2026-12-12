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

function dispatchFetch(listeners, method, url) {
  const event = {
    request: { method, url },
    responsePromise: null,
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

  it('network-first caches successful same-origin GET assets', async () => {
    const fetchImpl = vi.fn(onlineFetch)
    const { listeners, cache } = loadServiceWorker(fetchImpl)
    const event = dispatchFetch(listeners, 'GET', 'http://localhost/assets/index-abc.js')
    expect(event.responsePromise).not.toBeNull()
    await event.responsePromise
    expect(fetchImpl).toHaveBeenCalledTimes(1)
    expect(cache.put).toHaveBeenCalledTimes(1)
  })

  it('falls back to the cached shell for same-origin GETs when offline', async () => {
    const fetchImpl = vi.fn(async () => { throw new Error('offline') })
    const { listeners, cacheStore } = loadServiceWorker(fetchImpl)
    cacheStore.set('/index.html', { url: '/index.html', shell: true })
    const event = dispatchFetch(listeners, 'GET', 'http://localhost/assets/index-abc.js')
    const response = await event.responsePromise
    expect(response.shell).toBe(true)
  })
})
