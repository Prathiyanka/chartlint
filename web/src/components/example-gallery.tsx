import {
  ChartArea,
  ChartBar,
  ChartColumn,
  ChartLine,
  ChartPie,
  ChartScatter,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react'
import { useRef } from 'react'

import { Button } from '@/components/ui/button'

import { type Example, exampleKind, ruleLabel } from '@/examples'
import { cn } from '@/lib/utils'

const ICONS = {
  bar: ChartColumn,
  hbar: ChartBar,
  line: ChartLine,
  pie: ChartPie,
  point: ChartScatter,
  area: ChartArea,
}

interface ExampleGalleryProps {
  examples: Example[]
  activeId: string | null
  onLoad: (example: Example) => void
}

/** One-click misleading charts: each card loads its spec and analyzes it. */
export function ExampleGallery({ examples, activeId, onLoad }: ExampleGalleryProps) {
  const list = useRef<HTMLUListElement>(null)
  const page = (direction: 1 | -1): void => {
    const element = list.current
    if (!element) return
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    element.scrollBy({
      left: direction * element.clientWidth * 0.8,
      behavior: reduce ? 'auto' : 'smooth',
    })
  }
  return (
    <section aria-labelledby="gallery-heading" className="space-y-3">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 id="gallery-heading" className="text-sm font-medium">
            Try a misleading chart
          </h2>
          <p className="text-xs text-muted-foreground">One click loads and analyzes it.</p>
        </div>
        <div className="flex gap-1">
          <Button
            variant="outline"
            size="icon-sm"
            aria-label="Scroll examples left"
            onClick={() => {
              page(-1)
            }}
          >
            <ChevronLeft />
          </Button>
          <Button
            variant="outline"
            size="icon-sm"
            aria-label="Scroll examples right"
            onClick={() => {
              page(1)
            }}
          >
            <ChevronRight />
          </Button>
        </div>
      </div>
      <ul
        ref={list}
        aria-label="Example gallery"
        className="-mx-4 flex snap-x snap-mandatory scroll-px-4 [scrollbar-width:thin] gap-3 overflow-x-auto px-4 pb-3"
      >
        {examples.map((example) => {
          const Icon = ICONS[exampleKind(example)]
          const active = example.id === activeId
          return (
            <li key={example.id} className="w-60 shrink-0 snap-start">
              <button
                type="button"
                aria-pressed={active}
                aria-describedby={`example-${example.id}`}
                className={cn(
                  'flex h-full w-full flex-col gap-2 rounded-xl border bg-card p-3.5 text-left transition-colors outline-none hover:border-foreground/20 hover:bg-muted/40 focus-visible:ring-3 focus-visible:ring-ring/50',
                  active && 'border-highlight/60 bg-highlight/5 hover:border-highlight/60',
                )}
                onClick={() => {
                  onLoad(example)
                }}
              >
                <span className="flex items-center gap-2">
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground">
                    <Icon className="size-4" aria-hidden />
                  </span>
                  <span className="text-sm leading-tight font-medium">{example.title}</span>
                </span>
                <span
                  id={`example-${example.id}`}
                  className="text-xs text-pretty text-muted-foreground"
                >
                  {example.blurb}
                </span>
                <span className="mt-auto flex flex-wrap gap-1 pt-1">
                  {example.rules.map((rule) => (
                    <span
                      key={rule}
                      className="rounded-full bg-muted px-1.5 py-0.5 text-[0.65rem] text-muted-foreground"
                    >
                      {ruleLabel(rule)}
                    </span>
                  ))}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
