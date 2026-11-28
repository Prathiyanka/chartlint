import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { VisualizationSpec } from 'vega-embed'

import { useIsDark } from '@/hooks/use-is-dark'
import { type ChartView, type HighlightBox, type Region, highlightBoxes } from '@/lib/regions'
import { cn } from '@/lib/utils'

interface VegaChartProps {
  spec: Record<string, unknown>
  label: string
  /** Regions to outline on the chart, e.g. the selected issue's axis and hidden range. */
  highlight?: readonly Region[]
}

const NO_REGIONS: readonly Region[] = []

/**
 * Renders a Vega-Lite spec. vega-embed is imported lazily, so the ~1 MB Vega runtime
 * loads only when the first chart is shown. Highlights are HTML boxes laid over the SVG,
 * placed with the chart's own scales, so they line up with data values exactly.
 */
export function VegaChart({ spec, label, highlight = NO_REGIONS }: VegaChartProps) {
  const wrapper = useRef<HTMLDivElement>(null)
  const container = useRef<HTMLDivElement>(null)
  const dark = useIsDark()
  const [error, setError] = useState<string | null>(null)
  const [view, setView] = useState<ChartView | null>(null)
  const [boxes, setBoxes] = useState<HighlightBox[]>([])

  useEffect(() => {
    const element = container.current
    if (!element) return
    // Read through a function: TypeScript would otherwise keep `cancelled` narrowed across awaits.
    const run: { cancelled: boolean; finalize?: () => void } = { cancelled: false }
    const isCancelled = (): boolean => run.cancelled
    const vegaSpec: VisualizationSpec = spec

    void (async () => {
      try {
        const { default: embed } = await import('vega-embed')
        if (isCancelled()) return
        const result = await embed(element, vegaSpec, {
          actions: false,
          renderer: 'svg',
          ...(dark ? { theme: 'dark' as const } : {}),
          config: { background: 'transparent' },
        })
        if (isCancelled()) {
          result.finalize()
          return
        }
        run.finalize = () => {
          result.finalize()
        }
        setView((result as { view?: ChartView }).view ?? null)
        setError(null)
      } catch (err) {
        if (!isCancelled()) setError(err instanceof Error ? err.message : String(err))
      }
    })()

    return () => {
      run.cancelled = true
      run.finalize?.()
    }
  }, [spec, dark])

  useLayoutEffect(() => {
    const root = container.current
    const outer = wrapper.current
    if (!view || !root || !outer || highlight.length === 0) return
    const measure = (): void => {
      setBoxes(highlightBoxes(view, root, outer, highlight))
    }
    measure()
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure)
    observer?.observe(outer)
    return () => {
      observer?.disconnect()
    }
  }, [view, highlight])

  // A stale view or an emptied selection just hides the last measurement.
  const visible = view && highlight.length > 0 ? boxes : []

  return (
    <div className="min-h-40 overflow-x-auto">
      <div ref={wrapper} className="relative w-fit">
        <div ref={container} role="img" aria-label={label} />
        {visible.map((box) => (
          <div
            key={box.key}
            data-testid="highlight"
            data-kind={box.kind}
            aria-hidden
            className={cn(
              'pointer-events-none absolute animate-in duration-300 fade-in',
              box.kind === 'outline'
                ? 'rounded-md bg-highlight/10 ring-2 ring-highlight'
                : 'border-y-2 border-dashed border-highlight bg-highlight/20',
            )}
            style={{ left: box.left, top: box.top, width: box.width, height: box.height }}
          >
            {box.label && (
              <span className="absolute top-1 left-1 rounded bg-highlight px-1.5 py-0.5 text-[0.65rem] font-medium text-highlight-foreground tabular-nums">
                {box.label}
              </span>
            )}
          </div>
        ))}
      </div>
      {error && <p className="text-sm text-destructive">Could not render chart: {error}</p>}
    </div>
  )
}
