/**
 * WCAG 2.2 AA contrast for every text/background pair the design uses, in both themes.
 * Colors are read from src/index.css itself, so this can't drift from the stylesheet.
 */
import { describe, expect, it } from 'vitest'

import css from '../index.css?raw'

function palette(selector: ':root' | '.dark'): Record<string, string> {
  const start = css.indexOf(`${selector} {`)
  const block = css.slice(start, css.indexOf('}', start))
  const out: Record<string, string> = {}
  for (const match of block.matchAll(/--([\w-]+):\s*(#[0-9a-f]{6})/gi)) {
    const [, name, hex] = match
    if (name && hex) out[name] = hex
  }
  return out
}

function luminance(hex: string): number {
  const channels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
  const [r, g, b] = channels.map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * (r ?? 0) + 0.7152 * (g ?? 0) + 0.0722 * (b ?? 0)
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return ((hi ?? 0) + 0.05) / ((lo ?? 0) + 0.05)
}

const light = palette(':root')
const dark = { ...light, ...palette('.dark') }

/** [foreground, background, minimum]: 4.5 for text, 3 for chart marks and focus rings. */
const PAIRS: [string, string, number][] = [
  ['ink', 'paper', 4.5],
  ['ink-2', 'paper', 4.5],
  ['ink-3', 'paper', 4.5],
  ['issue', 'paper', 4.5],
  ['ink', 'surface', 4.5],
  ['ink-2', 'surface', 4.5],
  ['issue', 'surface', 4.5],
  ['issue', 'issue-tint', 4.5],
  ['ink', 'issue-tint', 4.5],
  ['ink-2', 'issue-tint', 4.5], // a selected note's body text
  ['paper', 'ink', 4.5], // primary buttons
  ['paper', 'issue', 4.5], // note numbers and labels on red
  ['mark', 'paper', 3],
  ['mark-2', 'paper', 3],
  ['mark-3', 'paper', 3],
  ['mark-4', 'paper', 3],
  ['focus', 'paper', 3],
]

describe.each([
  ['light', light],
  ['dark', dark],
])('%s theme', (_, colors) => {
  it.each(PAIRS)('%s on %s meets %d:1', (fg, bg, minimum) => {
    const a = colors[fg]
    const b = colors[bg]
    expect(a, `--${fg} is defined`).toBeDefined()
    expect(b, `--${bg} is defined`).toBeDefined()
    expect(contrast(a ?? '', b ?? '')).toBeGreaterThanOrEqual(minimum)
  })
})

it('computes known ratios', () => {
  expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 5)
  expect(contrast('#777777', '#ffffff')).toBeCloseTo(4.48, 2)
})
