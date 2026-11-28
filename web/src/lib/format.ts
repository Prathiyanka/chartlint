import type { Change } from '@/generated/analyze-response'

const CHANGE_LABELS: [RegExp, (channel: string) => string][] = [
  [/\/encoding\/(\w+)\/scale\/domain$/, (channel) => `${channel}-axis range`],
  [/\/encoding\/(\w+)\/scale\/zero$/, (channel) => `${channel}-axis includes zero`],
  [/\/encoding\/(\w+)\/scale\/reverse$/, (channel) => `${channel}-axis reversed`],
  [/\/encoding\/(\w+)\/scale\/categories$/, (channel) => `${channel}-axis order`],
  [/\/encoding\/(\w+)\/scale\/type$/, (channel) => `${channel} scale type`],
  [/\/encoding\/(\w+)\/type$/, (channel) => `${channel} field type`],
  [/\/encoding\/size\/mapping$/, () => 'marker size scales with'],
  [/\/encoding\/(\w+)\/axis\/labels$/, (channel) => `${channel}-axis labels`],
  [/\/encoding\/(\w+)\/axis\/ticks$/, (channel) => `${channel}-axis ticks`],
  [/\/encoding\/(\w+)\/axis\/title$/, (channel) => `${channel}-axis title`],
  [/\/encoding\/(\w+)\/axis\/format$/, (channel) => `${channel}-axis number format`],
  [/\/encoding\/(\w+)\/axis$/, (channel) => `${channel}-axis`],
  [/^\/size\/(width|height)$/, (dimension) => `chart ${dimension}`],
  [/^\/(data)$/, () => 'data'],
  [/^\/(layers)$/, () => 'layers'],
  [/^\/layers\/\d+$/, () => 'layer'],
  [/^\/(resolve)$/, () => 'axis sharing'],
  [/^\/resolve\/(x|y)$/, (channel) => `${channel}-axes`],
]

/** A readable label for a JSON Pointer, e.g. "/layers/0/encoding/y/scale/domain" → "y-axis range". */
export function changeLabel(path: string): string {
  for (const [pattern, label] of CHANGE_LABELS) {
    const match = pattern.exec(path)
    if (match) return label(match[1] ?? '')
  }
  return path
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** A compact rendering of a JSON value from a fix's before/after record. */
export function formatValue(value: unknown): string {
  if (value === null || value === undefined) return 'unset'
  if (Array.isArray(value)) {
    if (value.length > 4) return `${String(value.length)} items`
    return value.map((v) => formatValue(v)).join(' – ')
  }
  if (isPlainObject(value)) return '{…}'
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return typeof value === 'bigint' ? value.toString() : ''
}

export interface ChangeRow {
  path: string
  label: string
  before: string
  after: string
}

const MAX_ROWS = 6

function rowCount(data: unknown): string {
  if (!isPlainObject(data) || !isPlainObject(data.columns)) return formatValue(data)
  const first: unknown = Object.values(data.columns)[0]
  const rows = Array.isArray(first) ? first.length : 0
  return `${String(rows)} rows × ${String(Object.keys(data.columns).length)} columns`
}

function layerCount(layers: unknown): string {
  const n = Array.isArray(layers) ? layers.length : 0
  return `${String(n)} ${n === 1 ? 'layer' : 'layers'}`
}

/**
 * One readable row per thing a change actually altered. A change that replaces a whole
 * object (an axis, a layer) is expanded into the fields that differ, with Vega-Lite
 * passthrough properties treated as fields of their parent. Big replacements (a new
 * dataset) are summarized rather than dumped.
 */
export function changeRows(change: Change): ChangeRow[] {
  const label = changeLabel(change.path)
  if (change.path === '/data') {
    return [
      { path: change.path, label, before: rowCount(change.before), after: rowCount(change.after) },
    ]
  }
  if (change.path === '/layers') {
    return [
      {
        path: change.path,
        label,
        before: layerCount(change.before),
        after: layerCount(change.after),
      },
    ]
  }
  const rows: ChangeRow[] = []
  const walk = (path: string, before: unknown, after: unknown, depth: number): void => {
    if (JSON.stringify(before) === JSON.stringify(after)) return
    if (depth < 3 && isPlainObject(before) && isPlainObject(after)) {
      const flat = (o: Record<string, unknown>): Record<string, unknown> => {
        const { vl_passthrough: passthrough, ...rest } = o
        return isPlainObject(passthrough) ? { ...rest, ...passthrough } : rest
      }
      const a = flat(before)
      const b = flat(after)
      for (const key of new Set([...Object.keys(a), ...Object.keys(b)])) {
        walk(`${path}/${key}`, a[key], b[key], depth + 1)
      }
      return
    }
    rows.push({
      path,
      label: changeLabel(path),
      before: formatValue(before),
      after: formatValue(after),
    })
  }
  walk(change.path, change.before, change.after, 0)
  if (rows.length > MAX_ROWS) {
    return [
      {
        path: change.path,
        label,
        before: formatValue(change.before),
        after: `${String(rows.length)} fields changed`,
      },
    ]
  }
  return rows
}
