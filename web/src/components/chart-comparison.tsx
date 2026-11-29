import { type PointerEvent, useCallback, useLayoutEffect, useRef, useState } from 'react'

import { type ChartMarker, VegaChart } from '@/components/vega-chart'
import type { Region } from '@/lib/regions'
import { cn } from '@/lib/utils'

export type ComparisonMode = 'slider' | 'side-by-side'

const MODE_KEY = 'chartlint-comparison'
/** A divider label hides when its side is narrower than this share of the chart. */
const LABEL_ROOM = 22

/** Room around the plot for axes, labels and padding, beyond the spec's plot size. */
const AXES_X = 100
const AXES_Y = 70

/**
 * The available width, so a chart wider than the screen can be re-rendered to fit.
 * Rounded to 8px so small layout jitter doesn't redraw the charts.
 */
function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const element = ref.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.floor(entry.contentRect.width / 8) * 8)
    })
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [])
  return [ref, width]
}

/** Container-width sizing for both charts when the published size won't fit. */
function fitFor(spec: Record<string, unknown>, available: number): { height: number } | undefined {
  const width = typeof spec.width === 'number' ? spec.width : 0
  const height = typeof spec.height === 'number' ? spec.height : 0
  const natural = width + AXES_X
  if (!available || !width || !height || available >= natural) return undefined
  // Keep the published proportions: scale the whole chart, axes included.
  return { height: Math.max(180, Math.round(((height + AXES_Y) * available) / natural)) }
}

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
  /** Numbered note markers, pinned on the chart as published. */
  markers?: readonly ChartMarker[]
}

/**
 * The chart as published and corrected, either stacked under a draggable divider or side
 * by side. The divider is a real range input, so it works with the keyboard (arrows,
 * Home/End, Page Up/Down) and screen readers; the pointer handlers only make dragging
 * anywhere on the chart work too.
 */
export function ChartComparison({ original, corrected, highlight, markers }: ChartComparisonProps) {
  const [mode, setModeState] = useState<ComparisonMode>(readMode)
  const [measure, available] = useWidth()
  // Both charts share one size, taken from the original, so they stay aligned.
  const fit = fitFor(original, available)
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
      <div ref={measure} className="space-y-3">
        <PaneLabel>As published</PaneLabel>
        <VegaChart
          spec={original}
          label="Original chart"
          highlight={highlight}
          markers={markers}
          hideTitle
          fit={fit}
        />
        <p className="text-sm text-ink-2">Nothing to correct: no issue has an automatic fix.</p>
      </div>
    )
  }

  return (
    <div ref={measure} className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4">
        <p className="text-sm text-ink-2">
          {mode === 'slider'
            ? 'Drag the divider, or focus it and use the arrow keys.'
            : 'As published and corrected, side by side.'}
        </p>
        <div role="group" aria-label="Comparison layout" className="flex shrink-0 gap-4 text-sm">
          {(
            [
              ['slider', 'Slider'],
              ['side-by-side', 'Side by side'],
            ] as const
          ).map(([value, text]) => (
            <button
              key={value}
              type="button"
              aria-pressed={mode === value}
              className={cn(
                '-mb-px border-b-2 pb-0.5 transition-colors',
                mode === value
                  ? 'border-ink font-semibold text-ink'
                  : 'border-transparent text-ink-2 hover:text-ink',
              )}
              onClick={() => {
                setMode(value)
              }}
            >
              {text}
            </button>
          ))}
        </div>
      </div>
      {mode === 'slider' ? (
        <SliderView
          original={original}
          corrected={corrected}
          highlight={highlight}
          markers={markers}
          fit={fit}
        />
      ) : (
        // Panes sit side by side when both charts fit, and stack when they don't.
        <div className="flex flex-wrap justify-center gap-8">
          <div className={cn('max-w-full space-y-2', fit && 'w-full')}>
            <PaneLabel>As published</PaneLabel>
            <VegaChart
              spec={original}
              label="Original chart"
              highlight={highlight}
              markers={markers}
              hideTitle
              fit={fit}
            />
          </div>
          <div className={cn('max-w-full space-y-2', fit && 'w-full')}>
            <PaneLabel>Corrected</PaneLabel>
            <VegaChart
              spec={corrected}
              label="Corrected chart"
              highlight={highlight}
              hideTitle
              fit={fit}
            />
          </div>
        </div>
      )}
    </div>
  )
}

function PaneLabel({ children }: { children: string }) {
  return <span className="text-sm font-semibold text-ink-2">{children}</span>
}

function SliderView({
  original,
  corrected,
  highlight,
  markers,
  fit,
}: {
  original: Record<string, unknown>
  corrected: Record<string, unknown>
  highlight?: readonly Region[]
  markers?: readonly ChartMarker[]
  fit?: { height: number }
}) {
  const [position, setPosition] = useState(50)
  const [dragging, setDragging] = useState(false)
  const frame = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)

  const moveTo = (clientX: number): void => {
    const rect = frame.current?.getBoundingClientRect()
    if (!rect || rect.width === 0) return
    const percent = ((clientX - rect.left) / rect.width) * 100
    setPosition(Math.round(Math.min(100, Math.max(0, percent))))
  }

  const onPointerDown = (event: PointerEvent<HTMLDivElement>): void => {
    if (event.button !== 0) return
    setDragging(true)
    event.currentTarget.setPointerCapture(event.pointerId)
    input.current?.focus({ preventScroll: true })
    moveTo(event.clientX)
  }
  const onPointerMove = (event: PointerEvent<HTMLDivElement>): void => {
    if (dragging) moveTo(event.clientX)
  }
  const stopDragging = (): void => {
    setDragging(false)
  }
  // Keyboard steps glide; a drag follows the pointer exactly.
  const glide = dragging ? '' : 'transition-[clip-path,left] duration-150 ease-out'

  return (
    // The frame shrinks to the charts' width, so the divider's percentage is a share of
    // the chart rather than of the column. When the charts are re-rendered to fit a narrow
    // screen, the frame is the full width and nothing scrolls.
    <div className={cn('-mx-1 px-1 pb-1', !fit && 'overflow-x-auto')}>
      <div className={fit ? 'w-full' : 'mx-auto w-fit'}>
        <div
          ref={frame}
          data-testid="comparison-frame"
          className="group relative cursor-ew-resize touch-none overflow-hidden select-none"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={stopDragging}
          onPointerCancel={stopDragging}
        >
          <div className="grid grid-cols-[minmax(0,1fr)] *:col-start-1 *:row-start-1 *:min-w-0">
            <div>
              <VegaChart
                spec={original}
                label="Original chart"
                highlight={highlight}
                markers={markers}
                hideTitle
                fit={fit}
              />
            </div>
            <div
              className={cn('bg-paper', glide)}
              data-testid="corrected-pane"
              style={{ clipPath: `inset(0 0 0 ${String(position)}%)` }}
            >
              <VegaChart
                spec={corrected}
                label="Corrected chart"
                highlight={highlight}
                hideTitle
                fit={fit}
              />
            </div>
          </div>
          {/* The labels ride on the divider, so both stay in view on a narrow screen. */}
          <span
            aria-hidden
            data-testid="label-published"
            className={cn(
              'pointer-events-none absolute top-1 z-10 -translate-x-full bg-paper/85 pr-2 pl-1 text-sm font-semibold whitespace-nowrap text-ink-2',
              glide,
              position < LABEL_ROOM && 'invisible',
            )}
            style={{ left: `${String(position)}%` }}
          >
            As published
          </span>
          <span
            aria-hidden
            data-testid="label-corrected"
            className={cn(
              'pointer-events-none absolute top-1 z-10 bg-paper/85 pr-1 pl-2 text-sm font-semibold whitespace-nowrap text-ink-2',
              glide,
              position > 100 - LABEL_ROOM && 'invisible',
            )}
            style={{ left: `${String(position)}%` }}
          >
            Corrected
          </span>
          <div
            aria-hidden
            className={cn(
              'pointer-events-none absolute inset-y-0 w-px -translate-x-1/2 bg-ink',
              glide,
            )}
            style={{ left: `${String(position)}%` }}
          >
            <span className="absolute top-1/2 left-1/2 flex h-9 w-3.5 -translate-x-1/2 -translate-y-1/2 flex-col items-center justify-center gap-0.5 rounded-full border border-ink bg-paper group-has-[input:focus-visible]:outline-2 group-has-[input:focus-visible]:outline-offset-2 group-has-[input:focus-visible]:outline-[var(--focus)]">
              <span className="h-3 w-px bg-ink" />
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
