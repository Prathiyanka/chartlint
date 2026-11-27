const CHANGE_LABELS: [RegExp, (channel: string) => string][] = [
  [/\/encoding\/(\w+)\/scale\/domain$/, (channel) => `${channel}-axis range`],
  [/\/encoding\/(\w+)\/scale\/zero$/, (channel) => `${channel}-axis includes zero`],
]

/** A readable label for a JSON Pointer, e.g. "/layers/0/encoding/y/scale/domain" → "y-axis range". */
export function changeLabel(path: string): string {
  for (const [pattern, label] of CHANGE_LABELS) {
    const channel = pattern.exec(path)?.[1]
    if (channel) return label(channel)
  }
  return path
}

/** A compact rendering of a JSON value from a fix's before/after record. */
export function formatValue(value: unknown): string {
  if (value === null || value === undefined) return 'unset'
  if (Array.isArray(value)) return value.map((v) => formatValue(v)).join(' – ')
  if (typeof value === 'object') return JSON.stringify(value)
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return typeof value === 'bigint' ? value.toString() : ''
}
