import { Columns2, GripVertical, SplitSquareHorizontal } from 'lucide-react'
import { type PointerEvent, useCallback, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { VegaChart } from '@/components/vega-chart'
import type { Region } from '@/lib/regions'
import { cn } from '@/lib/utils'

export type ComparisonMode = 'slider' | 'side-by-side'

const MODE_KEY = 'chartlint-comparison'

function readMode(): ComparisonMode {
  try {
    return localStorage.getItem(MODE_KEY) === 'side-by-side' ? 'side-by-side' : 'slider'
  } catch {
    return 'slider'
  }
}

interface ChartComparisonProps {
  original: Record<string, unknown>
  corrected: Record<string, unknown> | null
  highlight?: readonly Region[]
}

/**
 * The original and corrected charts, either stacked under a draggable divider or side by
 * side. The divider is a real range input, so it works with the keyboard (arrows,
 * Home/End, Page Up/Down) and screen readers; the pointer handlers only make dragging
 * anywhere on the chart work too.
 */
export function ChartComparison({ original, corrected, highlight }: ChartComparisonProps) {
  const [mode, setModeState] = useState<ComparisonMode>(readMode)
  const setMode = useCallback((next: ComparisonMode) => {
    try {
      localStorage.setItem(MODE_KEY, next)
    } catch {
      // Non-fatal: the choice just won't be remembered.
    }
    setModeState(next)
  }, [])

  if (!corrected) {
    return (
      <div className="space-y-3">
        <PaneLabel>Original</PaneLabel>
        <VegaChart spec={original} label="Original chart" highlight={highlight} />
        <p className="text-sm text-muted-foreground">
          Nothing to correct: the chart has no fixable issues.
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
        <p className="text-sm text-muted-foreground">
          {mode === 'slider'
            ? 'Drag the divider, or focus it and use the arrow keys.'
            : 'The original and corrected charts side by side.'}
        </p>
        <div
          role="group"
          aria-label="Comparison layout"
          className="inline-flex shrink-0 rounded-lg border p-0.5"
        >
          <Button
            variant={mode === 'slider' ? 'secondary' : 'ghost'}
            size="xs"
            aria-pressed={mode === 'slider'}
            onClick={() => {
              setMode('slider')
            }}
          >
            <SplitSquareHorizontal />
            Slider
          </Button>
          <Button
            variant={mode === 'side-by-side' ? 'secondary' : 'ghost'}
            size="xs"
            aria-pressed={mode === 'side-by-side'}
            onClick={() => {
              setMode('side-by-side')
            }}
          >
            <Columns2 />
            Side by side
          </Button>
        </div>
      </div>
      {mode === 'slider' ? (
        <SliderView original={original} corrected={corrected} highlight={highlight} />
      ) : (
        // Panes sit side by side when both charts fit, and stack when they don't.
        <div className="flex flex-wrap justify-center gap-6">
          <div className="max-w-full space-y-2">
            <PaneLabel>Original</PaneLabel>
            <VegaChart spec={original} label="Original chart" highlight={highlight} />
          </div>
          <div className="max-w-full space-y-2">
            <PaneLabel>Corrected</PaneLabel>
            <VegaChart spec={corrected} label="Corrected chart" highlight={highlight} />
          </div>
        </div>
      )}
    </div>
  )
}

function PaneLabel({ children, className }: { children: string; className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex h-5 items-center rounded-full bg-muted px-2 text-[0.7rem] font-medium tracking-wide text-muted-foreground uppercase',
        className,
      )}
    >
      {children}
    </span>
  )
}

function SliderView({
  original,
  corrected,
  highlight,
}: {
  original: Record<string, unknown>
  corrected: Record<string, unknown>
  highlight?: readonly Region[]
}) {
  const [position, setPosition] = useState(50)
  const frame = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const dragging = useRef(false)

  const moveTo = (clientX: number): void => {
    const rect = frame.current?.getBoundingClientRect()
    if (!rect || rect.width === 0) return
    const percent = ((clientX - rect.left) / rect.width) * 100
    setPosition(Math.round(Math.min(100, Math.max(0, percent))))
  }

  const onPointerDown = (event: PointerEvent<HTMLDivElement>): void => {
    if (event.button !== 0) return
    dragging.current = true
    event.currentTarget.setPointerCapture(event.pointerId)
    input.current?.focus({ preventScroll: true })
    moveTo(event.clientX)
  }
  const onPointerMove = (event: PointerEvent<HTMLDivElement>): void => {
    if (dragging.current) moveTo(event.clientX)
  }
  const stopDragging = (): void => {
    dragging.current = false
  }

  return (
    // The frame shrinks to the charts' width, so the divider's percentage is a share of
    // the chart rather than of the card (a narrow chart would otherwise hide behind 50%).
    // On narrow screens the whole frame scrolls sideways instead of clipping the chart.
    <div className="-mx-1 overflow-x-auto px-1 pb-1">
      <div className="mx-auto w-fit space-y-2">
        <div className="flex justify-between gap-6">
          <PaneLabel>Original</PaneLabel>
          <PaneLabel>Corrected</PaneLabel>
        </div>
        <div
          ref={frame}
          data-testid="comparison-frame"
          className="group relative cursor-ew-resize touch-none overflow-hidden rounded-lg select-none"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={stopDragging}
          onPointerCancel={stopDragging}
        >
          <div className="grid *:col-start-1 *:row-start-1">
            <div>
              <VegaChart spec={original} label="Original chart" highlight={highlight} />
            </div>
            <div
              className="bg-card"
              data-testid="corrected-pane"
              style={{ clipPath: `inset(0 0 0 ${String(position)}%)` }}
            >
              <VegaChart spec={corrected} label="Corrected chart" highlight={highlight} />
            </div>
          </div>
          <div
            aria-hidden
            className="pointer-events-none absolute inset-y-0 w-px -translate-x-1/2 bg-foreground/70"
            style={{ left: `${String(position)}%` }}
          >
            <span className="absolute top-1/2 left-1/2 flex h-8 w-5 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-md border bg-background text-muted-foreground shadow-sm transition-shadow group-has-[input:focus-visible]:ring-3 group-has-[input:focus-visible]:ring-ring/50">
              <GripVertical className="size-3.5" />
            </span>
          </div>
          <input
            ref={input}
            type="range"
            min={0}
            max={100}
            step={1}
            value={position}
            aria-label="Divider between the original and corrected charts"
            aria-valuetext={`${String(100 - position)}% corrected`}
            className="sr-only"
            onChange={(event) => {
              setPosition(Number(event.target.value))
            }}
          />
        </div>
      </div>
    </div>
  )
}
