import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { VisualizationSpec } from 'vega-embed'

import { useIsDark } from '@/hooks/use-is-dark'
import { type ChartView, type HighlightBox, type Region, highlightBoxes } from '@/lib/regions'
import { cn } from '@/lib/utils'
import { vegaConfig } from '@/lib/vega-theme'

/** A numbered margin note pinned to the chart at the first region its issue names. */
export interface ChartMarker {
  number: number
  regions: readonly Region[]
  active: boolean
}

interface VegaChartProps {
  spec: Record<string, unknown>
  label: string
  /** Regions to outline on the chart, e.g. the selected issue's axis and hidden range. */
  highlight?: readonly Region[]
  /** Note numbers to pin on the chart, one per issue. */
  markers?: readonly ChartMarker[]
  /** Leave out the spec's own title, when the page shows it above the chart instead. */
  hideTitle?: boolean
  /**
   * Re-render at the container's width (Vega-Lite `width: "container"`, `autosize: fit`)
   * with this total height, instead of the spec's own size. Used when the chart is wider
   * than the screen: Vega redraws it, so text stays sharp and the scales (and with them
   * the highlights) stay exact, unlike a CSS transform.
   */
  fit?: { height: number }
}

const NO_REGIONS: readonly Region[] = []
const NO_MARKERS: readonly ChartMarker[] = []

interface PlacedMarker {
  number: number
  active: boolean
  left: number
  top: number
}

/**
 * Renders a Vega-Lite spec with the page's chart theme. vega-embed is imported lazily, so
 * the ~1 MB Vega runtime loads only when the first chart is shown. Highlights and note
 * markers are HTML laid over the SVG and placed with the chart's own scales, so they line
 * up with data values exactly.
 */
export function VegaChart({
  spec,
  label,
  highlight = NO_REGIONS,
  markers = NO_MARKERS,
  hideTitle = false,
  fit,
}: VegaChartProps) {
  const wrapper = useRef<HTMLDivElement>(null)
  const container = useRef<HTMLDivElement>(null)
  const dark = useIsDark()
  const [error, setError] = useState<string | null>(null)
  const [view, setView] = useState<ChartView | null>(null)
  const [boxes, setBoxes] = useState<HighlightBox[]>([])
  const [placed, setPlaced] = useState<PlacedMarker[]>([])

  const fitHeight = fit?.height
  const shown = useMemo(() => {
    const base =
      hideTitle && 'title' in spec
        ? Object.fromEntries(Object.entries(spec).filter(([key]) => key !== 'title'))
        : spec
    if (fitHeight === undefined) return base
    return {
      ...base,
      width: 'container',
      height: fitHeight,
      autosize: { type: 'fit', contains: 'padding', resize: true },
    }
  }, [spec, hideTitle, fitHeight])

  useEffect(() => {
    const element = container.current
    if (!element) return
    // Read through a function: TypeScript would otherwise keep `cancelled` narrowed across awaits.
    const run: { cancelled: boolean; finalize?: () => void } = { cancelled: false }
    const isCancelled = (): boolean => run.cancelled
    const vegaSpec: VisualizationSpec = shown

    void (async () => {
      try {
        const { default: embed } = await import('vega-embed')
        if (isCancelled()) return
        const result = await embed(element, vegaSpec, {
          actions: false,
          renderer: 'svg',
          config: vegaConfig(dark),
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
  }, [shown, dark])

  useLayoutEffect(() => {
    const root = container.current
    const outer = wrapper.current
    if (!view || !root || !outer) return
    const measure = (): void => {
      // Clamp to the chart: an axis box can start a pixel left of it, where it's clipped.
      const bounds = outer.getBoundingClientRect()
      const clamp = (box: HighlightBox): HighlightBox => {
        const left = Math.max(0, box.left)
        const top = Math.max(0, box.top)
        const right = Math.min(bounds.width || Infinity, box.left + box.width)
        const bottom = Math.min(bounds.height || Infinity, box.top + box.height)
        return { ...box, left, top, width: right - left, height: bottom - top }
      }
      setBoxes(highlight.length > 0 ? highlightBoxes(view, root, outer, highlight).map(clamp) : [])
      const pins: PlacedMarker[] = []
      for (const marker of markers) {
        const [first] = highlightBoxes(view, root, outer, marker.regions)
        if (!first) continue
        // Markers are 20px circles centered on their point: keep them inside the chart.
        const left = Math.max(11, first.left)
        const top = Math.max(11, first.top)
        // Notes on the same spot sit side by side instead of on top of each other.
        const clashes = pins.filter((p) => Math.abs(p.top - top) < 18 && p.left >= left - 18).length
        pins.push({ number: marker.number, active: marker.active, left: left + clashes * 22, top })
      }
      setPlaced(pins)
    }
    measure()
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure)
    observer?.observe(outer)
    return () => {
      observer?.disconnect()
    }
  }, [view, highlight, markers])

  // A stale view or an emptied selection just hides the last measurement.
  const visible = view && highlight.length > 0 ? boxes : []
  const pins = view && markers.length > 0 ? placed : []

  return (
    <div className="min-h-40 overflow-x-auto">
      {/* The role sits on this wrapper: vega-embed rewrites the container's own role. */}
      <div
        ref={wrapper}
        role="img"
        aria-label={label}
        className={cn('relative', fitHeight === undefined ? 'w-fit' : 'w-full')}
      >
        <div ref={container} className={fitHeight === undefined ? undefined : 'w-full'} />
        {visible.map((box) => (
          <div
            key={box.key}
            data-testid="highlight"
            data-kind={box.kind}
            aria-hidden
            className={cn(
              'pointer-events-none absolute animate-draw-in',
              box.kind === 'outline'
                ? 'rounded-sm ring-2 ring-issue ring-inset'
                : 'border-y-2 border-dashed border-issue bg-issue/8',
            )}
            style={{ left: box.left, top: box.top, width: box.width, height: box.height }}
          >
            {box.label && (
              <span className="figures absolute top-1 left-1 rounded-sm bg-issue px-1.5 py-0.5 text-[0.7rem] font-semibold text-paper">
                {box.label}
              </span>
            )}
          </div>
        ))}
        {pins.map((pin) => (
          <span
            key={pin.number}
            data-testid="note-marker"
            aria-hidden
            className={cn(
              'figures pointer-events-none absolute flex size-5 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full font-serif text-[0.75rem] font-semibold transition-colors',
              pin.active ? 'bg-issue text-paper' : 'border border-issue bg-paper text-issue',
            )}
            style={{ left: pin.left, top: pin.top }}
          >
            {pin.number}
          </span>
        ))}
      </div>
      {error && <p className="text-sm text-issue">Could not render chart: {error}</p>}
    </div>
  )
}
