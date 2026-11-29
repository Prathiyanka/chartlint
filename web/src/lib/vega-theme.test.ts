import * as vega from 'vega'
import * as vl from 'vega-lite'
import { describe, expect, it } from 'vitest'

import { vegaConfig } from './vega-theme'

const values = [
  { r: 'EU', u: 99.2 },
  { r: 'US', u: 97.8 },
  { r: 'APAC', u: 96.1 },
]

async function plotLeft(domain: [number, number], labels: boolean): Promise<number> {
  const spec: vl.TopLevelSpec = {
    width: 480,
    height: 280,
    data: { values },
    mark: 'bar',
    encoding: {
      x: { field: 'r', type: 'nominal', title: 'Region' },
      y: {
        field: 'u',
        type: 'quantitative',
        title: 'Uptime (%)',
        scale: { domain },
        axis: { labels },
      },
    },
  }
  const view = new vega.View(
    vega.parse(vl.compile(spec, { config: vegaConfig(false) as vl.Config }).spec),
    { renderer: 'none' },
  )
  await view.runAsync()
  return view.origin()[0]
}

describe('vegaConfig', () => {
  it('starts both charts of a pair at the same x, whatever their y labels', async () => {
    const asPublished = await plotLeft([95, 100], false) // labels hidden
    const corrected = await plotLeft([0, 100], true)
    const wide = await plotLeft([0, 45000], true)
    expect(corrected).toBe(asPublished)
    expect(wide).toBe(asPublished)
  })
})

describe('mark colors', () => {
  it.each([false, true])('uses one mark color for every mark type (dark: %s)', (dark) => {
    const config = vegaConfig(dark) as Record<string, { color?: string } | undefined>
    const color = config.mark?.color
    expect(color).toBeTruthy()
    for (const key of ['bar', 'line', 'point', 'area']) {
      expect(config[key]?.color).toBe(color)
    }
  })

  it('uses the calmer dark slate', () => {
    expect((vegaConfig(true).mark as { color: string }).color).toBe('#7f97ab')
  })
})
