import { useEffect, useRef, useState } from 'react'
import type { VisualizationSpec } from 'vega-embed'

import { useIsDark } from '@/hooks/use-is-dark'

interface VegaChartProps {
  spec: Record<string, unknown>
  label: string
}

/**
 * Renders a Vega-Lite spec. vega-embed is imported lazily, so the ~1 MB Vega runtime
 * loads only when the first chart is shown.
 */
export function VegaChart({ spec, label }: VegaChartProps) {
  const container = useRef<HTMLDivElement>(null)
  const dark = useIsDark()
  const [error, setError] = useState<string | null>(null)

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

  return (
    <div className="min-h-40 overflow-x-auto">
      <div ref={container} role="img" aria-label={label} />
      {error && <p className="text-sm text-destructive">Could not render chart: {error}</p>}
    </div>
  )
}
