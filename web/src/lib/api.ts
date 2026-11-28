import type { AnalyzeRequest } from '@/generated/analyze-request'
import type { AnalyzeResponse } from '@/generated/analyze-response'
import type { ErrorResponse } from '@/generated/error-response'
import type { RuleSummary, SettingInfo } from '@/generated/rule-summary'

export type { AnalyzeResponse, RuleSummary, SettingInfo }

/** Per-rule setting overrides: `{ ruleId: { settingName: value } }`. */
export type SettingOverrides = NonNullable<AnalyzeRequest['settings']>

/**
 * Where the API lives: `VITE_API_URL` in production builds, else the dev server's `/api`
 * proxy. The value is fixed at build time.
 */
export const API_BASE = (import.meta.env.VITE_API_URL ?? '/api').replace(/\/+$/, '')

/** True when the API is a separate (possibly sleeping) server rather than the dev proxy. */
export const REMOTE_API = API_BASE !== '/api'

/** An error with a machine-readable code, from the API or from the network. */
export class ApiError extends Error {
  readonly code: string
  readonly path: string

  constructor(message: string, code: string, path = '') {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.path = path
  }
}

function isErrorResponse(body: unknown): body is ErrorResponse {
  if (typeof body !== 'object' || body === null || !('detail' in body)) return false
  const { detail } = body
  return typeof detail === 'object' && detail !== null && 'message' in detail
}

async function request(path: string, init: RequestInit): Promise<unknown> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(
      REMOTE_API
        ? "Couldn't reach the ChartLint server. It may still be starting up; try again in a moment."
        : 'Could not reach the ChartLint API. Start it with: uv run uvicorn chartlint_api.main:app',
      'network',
    )
  }

  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null)
    if (isErrorResponse(body)) {
      throw new ApiError(body.detail.message, body.detail.code, body.detail.path)
    }
    throw new ApiError(`Request failed (${String(response.status)})`, 'http')
  }
  return response.json()
}

/** What to analyze: a Vega-Lite spec, or matplotlib code (read, never run, by the API). */
export type ChartInput =
  { vega_lite: NonNullable<AnalyzeRequest['vega_lite']> } | { matplotlib: string }

export async function analyze(
  input: ChartInput,
  signal?: AbortSignal,
  settings: SettingOverrides = {},
): Promise<AnalyzeResponse> {
  const body: AnalyzeRequest = { ...input, max_rows: 5000, settings }
  return (await request('/analyze', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })) as AnalyzeResponse
}

/**
 * Nudge a sleeping server awake as soon as the page loads, so it's likely up by the time
 * someone clicks Analyze. Failures are ignored: this is only a head start.
 */
export function warmUp(): void {
  if (!REMOTE_API) return
  fetch(`${API_BASE}/health`).catch(() => undefined)
}

/** Every rule with its settings (kind, default, bounds), for generating controls. */
export async function fetchRules(signal?: AbortSignal): Promise<RuleSummary[]> {
  const body = await request('/rules', { signal })
  if (!Array.isArray(body)) throw new ApiError('Unexpected response from /rules', 'http')
  return body as RuleSummary[]
}
