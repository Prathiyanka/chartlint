import { describe, expect, it } from 'vitest'

import { NO_EDITS, applyEdits, describeSpec, hasEdits, niceStep } from './what-if'

const bars = {
  data: {
    values: [
      { q: 'Q1', r: 102 },
      { q: 'Q2', r: 109 },
    ],
  },
  layer: [
    {
      mark: { type: 'bar', cornerRadius: 2 },
      encoding: {
        x: { field: 'q', type: 'ordinal' },
        y: { field: 'r', type: 'quantitative', scale: { domain: [100, 110] } },
      },
    },
  ],
}

describe('describeSpec', () => {
  it('reads the mark, the y data range and the current y start', () => {
    expect(describeSpec(bars)).toEqual({
      mark: 'bar',
      cartesian: true,
      y: { min: 102, max: 109, start: 100 },
    })
  })

  it('infers the start from zero and domainMin', () => {
    const layer = (scale: object) => ({
      ...bars,
      layer: [{ mark: 'line', encoding: { y: { field: 'r', type: 'quantitative', scale } } }],
    })
    expect(describeSpec(layer({})).y?.start).toBe(0)
    expect(describeSpec(layer({ zero: false })).y?.start).toBe(102)
    expect(describeSpec(layer({ domainMin: 90 })).y?.start).toBe(90)
  })

  it('treats pies as non-cartesian', () => {
    const pie = { data: { values: [] }, layer: [{ mark: 'arc', encoding: {} }] }
    expect(describeSpec(pie)).toEqual({ mark: 'arc', cartesian: false, y: null })
  })

  it('reports mixed marks as null', () => {
    const mixed = { ...bars, layer: [...bars.layer, { mark: 'line', encoding: {} }] }
    expect(describeSpec(mixed).mark).toBeNull()
  })
})

describe('applyEdits', () => {
  it('moves the y start and keeps the far end', () => {
    const edited = applyEdits(bars, { yStart: 0, mark: null })
    expect(edited.layer).toMatchObject([
      { encoding: { y: { scale: { domain: [0, 110], zero: false } } } },
    ])
    expect(bars.layer[0]?.encoding.y.scale.domain).toEqual([100, 110]) // input untouched
  })

  it('keeps a reversed domain reversed', () => {
    const [layer] = bars.layer
    const reversed = {
      ...bars,
      layer: [
        { ...layer, encoding: { y: { ...layer?.encoding.y, scale: { domain: [110, 100] } } } },
      ],
    }
    const edited = applyEdits(reversed, { yStart: 0, mark: null })
    expect(edited.layer).toMatchObject([{ encoding: { y: { scale: { domain: [110, 0] } } } }])
  })

  it('uses domainMin when there is no explicit domain', () => {
    const spec = { mark: 'bar', encoding: { y: { field: 'r', type: 'quantitative' } } }
    expect(applyEdits(spec, { yStart: 50, mark: null })).toMatchObject({
      encoding: { y: { scale: { domainMin: 50, zero: false } } },
    })
  })

  it('swaps the mark and keeps its other properties', () => {
    const edited = applyEdits(bars, { yStart: null, mark: 'line' })
    expect(edited.layer).toMatchObject([{ mark: { type: 'line', cornerRadius: 2 } }])
    expect(applyEdits({ mark: 'bar' }, { yStart: null, mark: 'area' })).toEqual({ mark: 'area' })
  })

  it('is a no-op without edits', () => {
    expect(applyEdits(bars, NO_EDITS)).toEqual(bars)
    expect(hasEdits(NO_EDITS)).toBe(false)
  })
})

describe('niceStep', () => {
  it.each([
    [10, 0.1],
    [110, 2],
    [1, 0.01],
    [0.3, 0.005],
    [0, 1],
  ])('span %d → %d', (span, step) => {
    expect(niceStep(span)).toBe(step)
  })
})
