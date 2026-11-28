import type { Issue } from '@/generated/analyze-response'

/** Where an issue lives on the chart: an axis, a band of data values, a chart part, ... */
export type Region = Issue['regions'][number]

/** A highlight rectangle in pixels, relative to the chart's wrapper element. */
export interface HighlightBox {
  key: string
  kind: 'outline' | 'band'
  left: number
  top: number
  width: number
  height: number
  label?: string
}

type Scale = (value: unknown) => unknown

/** The slice of the Vega `View` API the highlighter uses (easy to fake in tests). */
export interface ChartView {
  origin(): [number, number]
  width(): number
  height(): number
  scale(name: string): Scale | undefined
}

interface Rect {
  left: number
  top: number
  width: number
  height: number
}

function relative(element: Element, to: DOMRect): Rect {
  const r = element.getBoundingClientRect()
  return { left: r.left - to.left, top: r.top - to.top, width: r.width, height: r.height }
}

function scaleFor(view: ChartView, layer: number, channel: 'x' | 'y'): Scale | undefined {
  // Vega-Lite names a shared scale "y", and independent ones "layer_<i>_y".
  for (const name of [`layer_${String(layer)}_${channel}`, channel]) {
    try {
      const scale = view.scale(name)
      if (typeof scale === 'function') return scale
    } catch {
      // Vega throws for unknown scale names; try the next candidate.
    }
  }
  return undefined
}

function axisElements(root: Element, channel: 'x' | 'y', plot: Rect, wrap: DOMRect): Element[] {
  const axes = [...root.querySelectorAll('g.role-axis')].filter(
    (axis) => axis.getAttribute('aria-hidden') !== 'true',
  )
  const labelled = axes.filter((axis) =>
    (axis.getAttribute('aria-label') ?? '').startsWith(`${channel.toUpperCase()}-axis`),
  )
  if (labelled.length > 0) return labelled
  // No ARIA labels: tell axes apart by where they sit relative to the plot.
  return axes.filter((axis) => {
    const r = relative(axis, wrap)
    const beside = r.left + r.width <= plot.left + 1 || r.left >= plot.left + plot.width - 1
    return channel === 'y' ? beside : !beside
  })
}

function format(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toPrecision(3)
}

/**
 * Pixel boxes for ``regions`` on a rendered chart. Regions that don't appear on this chart
 * (e.g. the hidden 0 to 95 band, which the truncated original doesn't draw) are skipped,
 * so the same regions can be passed to the original and the corrected chart.
 */
export function highlightBoxes(
  view: ChartView,
  root: Element,
  wrapper: Element,
  regions: readonly Region[],
): HighlightBox[] {
  const svg = root.querySelector('svg')
  if (!svg) return []
  const wrap = wrapper.getBoundingClientRect()
  const canvas = relative(svg, wrap)
  const [ox, oy] = view.origin()
  const plot: Rect = {
    left: canvas.left + ox,
    top: canvas.top + oy,
    width: view.width(),
    height: view.height(),
  }

  const boxes: HighlightBox[] = []
  const seen = new Set<string>()
  const add = (box: HighlightBox): void => {
    if (box.width < 1 || box.height < 1 || seen.has(box.key)) return
    seen.add(box.key)
    boxes.push(box)
  }
  const outline = (key: string, rect: Rect): void => {
    add({ key, kind: 'outline', ...rect })
  }
  const pad = 4

  regions.forEach((region) => {
    switch (region.kind) {
      case 'axis': {
        const axes = axisElements(root, region.channel, plot, wrap)
        const axis = axes[Math.min(region.layer, axes.length - 1)]
        const key = `axis-${region.channel}-${String(axes.indexOf(axis ?? root))}`
        if (axis) {
          const r = relative(axis, wrap)
          outline(key, {
            left: r.left - pad,
            top: r.top - pad,
            width: r.width + 2 * pad,
            height: r.height + 2 * pad,
          })
        } else if (region.channel === 'y') {
          outline(key, { left: plot.left - 8, top: plot.top, width: 16, height: plot.height })
        } else {
          outline(key, {
            left: plot.left,
            top: plot.top + plot.height - 8,
            width: plot.width,
            height: 16,
          })
        }
        break
      }
      case 'data_range': {
        const scale = scaleFor(view, region.layer, region.channel)
        const a = Number(scale?.(region.start))
        const b = Number(scale?.(region.end))
        if (!Number.isFinite(a) || !Number.isFinite(b)) break
        const label = `${format(region.start)} – ${format(region.end)}`
        const key = `range-${region.channel}-${String(region.layer)}-${label}`
        if (region.channel === 'y') {
          const top = Math.max(0, Math.min(a, b))
          const bottom = Math.min(plot.height, Math.max(a, b))
          add({
            key,
            kind: 'band',
            label,
            left: plot.left,
            top: plot.top + top,
            width: plot.width,
            height: bottom - top,
          })
        } else {
          const left = Math.max(0, Math.min(a, b))
          const right = Math.min(plot.width, Math.max(a, b))
          add({
            key,
            kind: 'band',
            label,
            left: plot.left + left,
            top: plot.top,
            width: right - left,
            height: plot.height,
          })
        }
        break
      }
      case 'chart': {
        const selector = { title: 'g.role-title', legend: 'g.role-legend' }[
          region.part as 'title' | 'legend'
        ] as string | undefined
        const element = selector ? root.querySelector(selector) : null
        if (element) {
          const r = relative(element, wrap)
          outline(`chart-${region.part}`, {
            left: r.left - pad,
            top: r.top - pad,
            width: r.width + 2 * pad,
            height: r.height + 2 * pad,
          })
        } else if (region.part === 'plot') {
          outline('chart-plot', plot)
        } else {
          outline('chart-whole', canvas)
        }
        break
      }
      case 'marks':
        outline('chart-plot', plot)
        break
      case 'image_box':
        break // Stage 2 image input only
    }
  })
  return boxes
}
