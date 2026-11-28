import { describe, expect, it } from 'vitest'

import { type ChartView, highlightBoxes } from './regions'

/** A 400×300 plot at (50, 20) inside an SVG at (10, 10) of the wrapper. */
function setup(axes: { label?: string; rect: [number, number, number, number] }[] = []) {
  const wrapper = document.createElement('div')
  const root = document.createElement('div')
  wrapper.append(root)
  const rect = (left: number, top: number, width: number, height: number) => () =>
    ({ left, top, width, height, right: left + width, bottom: top + height }) as DOMRect
  wrapper.getBoundingClientRect = rect(0, 0, 600, 400)
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.getBoundingClientRect = rect(10, 10, 500, 360)
  root.append(svg)
  for (const axis of axes) {
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'g')
    g.setAttribute('class', 'mark-group role-axis')
    if (axis.label) g.setAttribute('aria-label', axis.label)
    g.getBoundingClientRect = rect(...axis.rect)
    svg.append(g)
  }
  const grid = document.createElementNS('http://www.w3.org/2000/svg', 'g')
  grid.setAttribute('class', 'mark-group role-axis')
  grid.setAttribute('aria-hidden', 'true')
  svg.append(grid)

  // y maps the domain 100..110 onto 300..0 pixels; x is a band scale (no numbers).
  const y = (v: unknown) => 300 - ((Number(v) - 100) / 10) * 300
  const view: ChartView = {
    origin: () => [40, 10],
    width: () => 400,
    height: () => 300,
    scale: (name) => {
      if (name === 'y' || name === 'layer_1_y') return y
      throw new Error(`Unrecognized scale name: ${name}`)
    },
  }
  return { view, root, wrapper }
}

describe('highlightBoxes', () => {
  it('outlines the matching axis by its ARIA label', () => {
    const { view, root, wrapper } = setup([
      { label: 'X-axis titled Quarter', rect: [50, 320, 400, 30] },
      { label: 'Y-axis titled Revenue', rect: [20, 20, 30, 300] },
    ])
    const [box] = highlightBoxes(view, root, wrapper, [{ kind: 'axis', layer: 0, channel: 'y' }])
    expect(box).toMatchObject({ kind: 'outline', left: 16, top: 16, width: 38, height: 308 })
  })

  it("picks the layer's own axis on a dual-axis chart", () => {
    const { view, root, wrapper } = setup([
      { label: 'Y-axis titled Revenue', rect: [20, 20, 30, 300] },
      { label: 'Y-axis titled Headcount', rect: [450, 20, 30, 300] },
    ])
    const boxes = highlightBoxes(view, root, wrapper, [
      { kind: 'axis', layer: 0, channel: 'y' },
      { kind: 'axis', layer: 1, channel: 'y' },
    ])
    expect(boxes.map((b) => b.left)).toEqual([16, 446])
  })

  it('falls back to axis position when there are no ARIA labels', () => {
    const { view, root, wrapper } = setup([
      { rect: [50, 320, 400, 30] },
      { rect: [20, 20, 30, 300] },
    ])
    const [box] = highlightBoxes(view, root, wrapper, [{ kind: 'axis', layer: 0, channel: 'x' }])
    expect(box?.top).toBe(316)
  })

  it('draws a band where the data range falls inside the plot', () => {
    const { view, root, wrapper } = setup()
    const [box] = highlightBoxes(view, root, wrapper, [
      { kind: 'data_range', layer: 0, channel: 'y', start: 100, end: 105 },
    ])
    expect(box).toMatchObject({ kind: 'band', label: '100 – 105', left: 50, width: 400 })
    expect(box?.top).toBe(20 + 150)
    expect(box?.height).toBe(150)
  })

  it('clips a band to the plot and skips one that is entirely off it', () => {
    const { view, root, wrapper } = setup()
    const [clipped] = highlightBoxes(view, root, wrapper, [
      { kind: 'data_range', layer: 1, channel: 'y', start: 0, end: 105 },
    ])
    expect(clipped?.height).toBe(150) // 0 is far below the visible 100
    const hidden = highlightBoxes(view, root, wrapper, [
      { kind: 'data_range', layer: 0, channel: 'y', start: 0, end: 95 },
    ])
    expect(hidden).toEqual([]) // the truncated original doesn't draw 0 to 95 at all
  })

  it('skips ranges on scales it cannot map', () => {
    const { view, root, wrapper } = setup()
    const boxes = highlightBoxes(view, root, wrapper, [
      { kind: 'data_range', layer: 0, channel: 'x', start: 0, end: 1 },
    ])
    expect(boxes).toEqual([])
  })

  it('outlines the plot or the whole chart for chart parts', () => {
    const { view, root, wrapper } = setup()
    const boxes = highlightBoxes(view, root, wrapper, [
      { kind: 'chart', part: 'plot' },
      { kind: 'chart', part: 'whole' },
      { kind: 'chart', part: 'legend' }, // no legend drawn: falls back to the whole chart
    ])
    expect(boxes.map((b) => [b.key, b.left, b.top, b.width, b.height])).toEqual([
      ['chart-plot', 50, 20, 400, 300],
      ['chart-whole', 10, 10, 500, 360],
    ])
  })

  it('returns nothing before the chart has rendered', () => {
    const { view, wrapper } = setup()
    expect(
      highlightBoxes(view, document.createElement('div'), wrapper, [
        { kind: 'chart', part: 'whole' },
      ]),
    ).toEqual([])
  })
})
