/**
 * The example gallery: one misleading chart per rule, plus a few with several issues.
 *
 * The specs live in `examples/gallery.json` so the Python test suite can check that each
 * example triggers exactly the rules it lists (`api/tests/test_gallery.py`).
 */
import gallery from './examples/gallery.json'
import matplotlibGallery from './examples/matplotlib-gallery.json'

export interface Example {
  id: string
  title: string
  blurb: string
  /** Rule ids the example demonstrates. */
  rules: string[]
  spec: Record<string, unknown>
}

export const EXAMPLES: Example[] = gallery

/** matplotlib examples: code the API reads without running (see matplotlib-gallery.json). */
export interface MatplotlibExample {
  id: string
  title: string
  blurb: string
  rules: string[]
  code: string
}

export const MATPLOTLIB_EXAMPLES: MatplotlibExample[] = matplotlibGallery

export function exampleText(example: Example): string {
  return JSON.stringify(example.spec, null, 2)
}

/** "truncated-y-axis" → "Truncated y-axis" (axis names keep their hyphen). */
export function ruleLabel(ruleId: string): string {
  const words = ruleId.replace(/-/g, ' ').replace(/\b([xy]) axis\b/g, '$1-axis')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

type MarkKind = 'bar' | 'hbar' | 'line' | 'pie' | 'point' | 'area'

/** The kind of chart an example draws, for its gallery icon. */
export function exampleKind(example: Example): MarkKind {
  const spec = example.spec
  const layers = Array.isArray(spec.layer) ? (spec.layer as Record<string, unknown>[]) : [spec]
  const mark = layers[0]?.mark
  const type = typeof mark === 'string' ? mark : (mark as { type?: string } | undefined)?.type
  const encoding = (spec.encoding ?? {}) as { x?: { type?: string } }
  if (type === 'arc') return 'pie'
  if (type === 'bar') return encoding.x?.type === 'quantitative' ? 'hbar' : 'bar'
  if (type === 'line' || type === 'point' || type === 'area') return type
  return 'bar'
}
