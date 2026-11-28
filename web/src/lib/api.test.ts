import { afterEach, describe, expect, it, vi } from 'vitest'

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  vi.resetModules()
})

async function load(url?: string) {
  if (url !== undefined) vi.stubEnv('VITE_API_URL', url)
  return import('./api')
}

describe('API base URL', () => {
  it('uses the dev proxy by default and never pings it', async () => {
    const fetchMock = vi.fn(() => Promise.resolve(new Response('{}')))
    vi.stubGlobal('fetch', fetchMock)
    const api = await load()
    expect(api.API_BASE).toBe('/api')
    api.warmUp()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('uses VITE_API_URL from the build, and wakes it on load', async () => {
    const fetchMock = vi.fn(() => Promise.resolve(new Response('[]')))
    vi.stubGlobal('fetch', fetchMock)
    const api = await load('https://chartlint-api.onrender.com/')
    expect(api.API_BASE).toBe('https://chartlint-api.onrender.com')
    api.warmUp()
    expect(fetchMock).toHaveBeenCalledWith('https://chartlint-api.onrender.com/health')
    await api.fetchRules()
    expect(fetchMock).toHaveBeenLastCalledWith('https://chartlint-api.onrender.com/rules', {
      signal: undefined,
    })
  })

  it('explains an unreachable remote server without dev instructions', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))),
    )
    const api = await load('https://chartlint-api.onrender.com')
    await expect(api.fetchRules()).rejects.toThrow(/may still be starting up/)
  })
})
