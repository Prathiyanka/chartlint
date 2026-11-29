import { ChartArea, ChartBar, ChartColumn, ChartLine, ChartPie, ChartScatter } from 'lucide-react'

import { type Example, type MatplotlibExample, exampleKind, ruleLabel } from '@/examples'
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
  matplotlibExamples?: MatplotlibExample[]
  activeId: string | null
  onLoad: (example: Example) => void
  onLoadMatplotlib?: (example: MatplotlibExample) => void
}

interface EntryProps {
  id: string
  title: string
  blurb: string
  rules: string[]
  icon?: (typeof ICONS)[keyof typeof ICONS]
  active: boolean
  onClick: () => void
}

/** Text with `backticks` around code, rendered with the code in the monospace face. */
function Inline({ text }: { text: string }) {
  return (
    <>
      {text.split(/(`[^`]+`)/).map((part, i) =>
        part.startsWith('`') && part.endsWith('`') ? (
          <code key={i} className="font-mono text-[0.88em] tracking-tight">
            {part.slice(1, -1)}
          </code>
        ) : (
          part
        ),
      )}
    </>
  )
}

/** "Truncated y-axis and missing axis labels": the rules as one readable phrase. */
function rulePhrase(rules: string[]): string {
  const labels = rules.map((rule, i) => {
    const label = ruleLabel(rule)
    return i === 0 ? label : label.charAt(0).toLowerCase() + label.slice(1)
  })
  return new Intl.ListFormat('en', { type: 'conjunction' }).format(labels)
}

function Entry({ id, title, blurb, rules, icon: Icon, active, onClick }: EntryProps) {
  return (
    <li className="border-t border-rule">
      <button
        type="button"
        aria-pressed={active}
        aria-describedby={`example-${id}`}
        className={cn(
          'group flex h-full w-full flex-col gap-1.5 py-4 pr-2 text-left transition-colors',
          active && 'shadow-[inset_0_3px_0_var(--issue)]',
        )}
        onClick={onClick}
      >
        <span className="font-serif text-lg leading-snug font-semibold text-ink underline decoration-transparent decoration-1 underline-offset-4 transition-colors group-hover:decoration-ink">
          <Inline text={title} />
        </span>
        <span id={`example-${id}`} className="text-sm text-pretty text-ink-2">
          <Inline text={blurb} />
        </span>
        <span className="mt-auto flex items-center gap-1.5 pt-1 text-[0.8125rem] text-ink-3">
          {Icon && <Icon aria-hidden className="size-3.5 shrink-0 stroke-[1.5]" />}
          {rulePhrase(rules)}
        </span>
      </button>
    </li>
  )
}

/** An index of misleading charts. Each entry loads its chart and analyzes it. */
export function ExampleGallery({
  examples,
  matplotlibExamples = [],
  activeId,
  onLoad,
  onLoadMatplotlib,
}: ExampleGalleryProps) {
  const grid = 'grid gap-x-8 sm:grid-cols-2 lg:grid-cols-4'
  return (
    <section aria-labelledby="gallery-heading" className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 border-b-2 border-ink pb-2">
        <h2 id="gallery-heading" className="font-serif text-[1.75rem] font-semibold tracking-tight">
          Misleading charts to check
        </h2>
        <p className="text-sm text-ink-2">
          One per distortion, plus a few with several. Click to check.
        </p>
      </div>
      <ul aria-label="Example gallery" className={grid}>
        {examples.map((example) => (
          <Entry
            key={example.id}
            id={example.id}
            title={example.title}
            blurb={example.blurb}
            rules={example.rules}
            icon={ICONS[exampleKind(example)]}
            active={example.id === activeId}
            onClick={() => {
              onLoad(example)
            }}
          />
        ))}
      </ul>
      {matplotlibExamples.length > 0 && onLoadMatplotlib && (
        <div className="space-y-3 pt-2">
          <h3 className="font-serif text-xl font-semibold">
            From matplotlib code{' '}
            <span className="font-sans text-base font-normal text-ink-2">
              (read without running it)
            </span>
          </h3>
          <ul aria-label="matplotlib examples" className={grid}>
            {matplotlibExamples.map((example) => (
              <Entry
                key={example.id}
                id={example.id}
                title={example.title}
                blurb={example.blurb}
                rules={example.rules}
                active={example.id === activeId}
                onClick={() => {
                  onLoadMatplotlib(example)
                }}
              />
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
