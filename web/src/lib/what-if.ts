/**
 * What-if edits on a chart, applied to the API's normalized Vega-Lite (`original_vega_lite`:
 * a top-level `layer` array with inline, already-aggregated data). Working on that form
 * keeps the edits small and predictable, whatever shape the user pasted.
 */

type Json = Record<string, unknown>

export const CARTESIAN_MARKS = ['bar', 'line', 'area', 'point'] as const
export type CartesianMark = (typeof CARTESIAN_MARKS)[number]

export interface SpecEdits {
  /** Where every quantitative y-axis starts, or null to leave the axes alone. */
  yStart: number | null
  /** Draw every layer with this mark, or null to keep the original marks. */
  mark: CartesianMark | null
}

export const NO_EDITS: SpecEdits = { yStart: null, mark: null }

export interface SpecFacts {
  /** The mark every layer shares, or null when layers differ. */
  mark: string | null
  /** False for pies and other polar charts, which have no y-axis or mark swap. */
  cartesian: boolean
  y: { min: number; max: number; start: number } | null
}

function isObject(value: unknown): value is Json {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function layersOf(spec: Json): Json[] {
  return Array.isArray(spec.layer) ? spec.layer.filter(isObject) : [spec]
}

function markType(mark: unknown): string | null {
  if (typeof mark === 'string') return mark
  if (isObject(mark) && typeof mark.type === 'string') return mark.type
  return null
}

function quantitativeY(layer: Json): Json | null {
  const encoding = isObject(layer.encoding) ? layer.encoding : null
  const y = encoding && isObject(encoding.y) ? encoding.y : null
  return y?.type === 'quantitative' && typeof y.field === 'string' ? y : null
}

function numbers(spec: Json, field: string): number[] {
  const data = isObject(spec.data) ? spec.data : null
  const rows = data && Array.isArray(data.values) ? data.values : []
  return rows
    .map((row) => (isObject(row) ? row[field] : undefined))
    .filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
}

function numericDomain(scale: Json): [number, number] | null {
  const domain = scale.domain
  if (Array.isArray(domain) && domain.length === 2) {
    const [lo, hi] = domain as unknown[]
    if (typeof lo === 'number' && typeof hi === 'number') return [lo, hi]
  }
  return null
}

/** What the what-if controls need to know about a chart. */
export function describeSpec(spec: Json): SpecFacts {
  const layers = layersOf(spec)
  const marks = new Set(layers.map((layer) => markType(layer.mark)))
  const cartesian = !layers.some((layer) => markType(layer.mark) === 'arc')
  const mark = marks.size === 1 ? ([...marks][0] ?? null) : null

  let y: SpecFacts['y'] = null
  const first = layers.map(quantitativeY).find((enc) => enc !== null)
  if (cartesian && first) {
    const values = numbers(spec, first.field as string)
    if (values.length > 0) {
      const min = Math.min(...values)
      const max = Math.max(...values)
      const scale = isObject(first.scale) ? first.scale : {}
      const domain = numericDomain(scale)
      let start: number
      if (domain) start = Math.min(...domain)
      else if (typeof scale.domainMin === 'number') start = scale.domainMin
      else start = scale.zero === false ? min : Math.min(0, min)
      y = { min, max, start }
    }
  }
  return { mark, cartesian, y }
}

function withYStart(y: Json, start: number): Json {
  const scale: Json = isObject(y.scale) ? { ...y.scale } : {}
  const domain = numericDomain(scale)
  if (domain) {
    // Keep the direction: a reversed [hi, lo] domain stays reversed.
    scale.domain = domain[0] <= domain[1] ? [start, domain[1]] : [domain[0], start]
  } else {
    scale.domainMin = start
  }
  scale.zero = false
  return { ...y, scale }
}

function withMark(mark: unknown, type: CartesianMark): unknown {
  return isObject(mark) ? { ...mark, type } : type
}

/** A copy of ``spec`` with ``edits`` applied. The input is never modified. */
export function applyEdits(spec: Json, edits: SpecEdits): Json {
  const edit = (layer: Json): Json => {
    let out = layer
    if (edits.mark !== null && markType(layer.mark) !== null) {
      out = { ...out, mark: withMark(layer.mark, edits.mark) }
    }
    const y = quantitativeY(out)
    if (edits.yStart !== null && y) {
      out = { ...out, encoding: { ...(out.encoding as Json), y: withYStart(y, edits.yStart) } }
    }
    return out
  }
  if (Array.isArray(spec.layer)) {
    const layers: unknown[] = spec.layer
    return { ...spec, layer: layers.map((layer) => (isObject(layer) ? edit(layer) : layer)) }
  }
  return edit(spec)
}

export function hasEdits(edits: SpecEdits): boolean {
  return edits.yStart !== null || edits.mark !== null
}

/** A round step giving about ``steps`` positions across ``span``: 1, 2 or 5 × 10ⁿ. */
export function niceStep(span: number, steps = 100): number {
  if (!(span > 0)) return 1
  const raw = span / steps
  const power = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw
  return Number(step.toPrecision(1))
}
