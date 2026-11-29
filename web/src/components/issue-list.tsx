import type {
  AppliedFix,
  Issue,
  ScoreContribution,
  Severity,
  UnfixedIssue,
} from '@/generated/analyze-response'
import { type ChangeRow as Row, changeRows } from '@/lib/format'
import { cn } from '@/lib/utils'

/** Severity as a word and a weight, not a colored badge. */
const SEVERITY: Record<Severity, { word: string; filled: number }> = {
  high: { word: 'Serious', filled: 3 },
  medium: { word: 'Moderate', filled: 2 },
  low: { word: 'Minor', filled: 1 },
  info: { word: 'Note', filled: 0 },
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const { word, filled } = SEVERITY[severity]
  return (
    <span className="kicker inline-flex shrink-0 items-center gap-1.5 text-ink-2">
      <span aria-hidden className="flex gap-0.5">
        {[0, 1, 2].map((i) => (
          <span
            key={i}
            className={cn(
              'size-1.5 rounded-full',
              i < filled ? 'bg-issue' : 'border border-ink-3 bg-transparent',
            )}
          />
        ))}
      </span>
      {word}
    </span>
  )
}

function ChangeRow({ row }: { row: Row }) {
  return (
    <li className="flex flex-wrap items-baseline gap-x-2 text-sm text-ink-2">
      <span className="text-ink" title={row.path}>
        {row.label}
      </span>
      <span className="font-mono text-[0.8rem] line-through decoration-ink-3">{row.before}</span>
      <span aria-label="changed to">→</span>
      <span className="font-mono text-[0.8rem] text-ink">{row.after}</span>
    </li>
  )
}

interface IssueListProps {
  issues: Issue[]
  fixes: AppliedFix[]
  unfixed?: UnfixedIssue[]
  /** Each issue's share of the score, shown in its note's header. */
  contributions?: ScoreContribution[]
  /** The issue whose regions are highlighted on the charts, if any. */
  selectedId?: string | null
  onSelect?: (issueId: string | null) => void
}

/**
 * The editor's notes: one numbered note per issue, matching the numbers pinned on the
 * chart. A note's title selects it, which outlines its region on both charts.
 */
export function IssueList({
  issues,
  fixes,
  unfixed = [],
  contributions = [],
  selectedId = null,
  onSelect,
}: IssueListProps) {
  if (issues.length === 0) {
    return (
      <p className="text-ink-2">
        No issues found. ChartLint checks how the data is drawn, not whether the data itself is
        right.
      </p>
    )
  }
  const fixFor = new Map(fixes.map((fix) => [fix.issue_id, fix]))
  const unfixedFor = new Map(unfixed.map((entry) => [entry.issue_id, entry]))
  const pointsFor = new Map(contributions.map((c) => [c.issue_id, Math.round(c.share * 100)]))
  return (
    <ol className="divide-y divide-rule border-y border-rule" aria-label="Issues">
      {issues.map((issue, index) => {
        const number = index + 1
        const fix = fixFor.get(issue.id)
        const notFixed = unfixedFor.get(issue.id)
        const selected = issue.id === selectedId
        const rows = fix ? fix.changes.flatMap(changeRows) : []
        return (
          <li
            key={issue.id}
            data-selected={selected || undefined}
            className="relative grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-3 py-5 before:absolute before:inset-y-5 before:-left-3 before:w-0.5 before:rounded-full before:bg-transparent before:transition-colors data-selected:before:bg-issue"
          >
            <span
              aria-hidden
              className={cn(
                'figures mt-0.5 flex size-6 items-center justify-center rounded-full font-serif text-sm font-semibold transition-colors',
                selected ? 'bg-issue text-paper' : 'border border-issue text-issue',
              )}
            >
              {number}
            </span>
            <div className="min-w-0 space-y-2">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                <h3 className="font-serif text-lg leading-snug font-semibold text-ink">
                  <span className="sr-only">Note {number}: </span>
                  {onSelect ? (
                    <button
                      type="button"
                      aria-pressed={selected}
                      title={selected ? 'Hide on chart' : 'Show on chart'}
                      // Focus is the ink outline (index.css); selection is the red margin
                      // rule and number, so the two never look alike.
                      className="-mx-1 rounded-sm px-1 text-left underline decoration-rule decoration-1 underline-offset-4 transition-colors hover:decoration-issue focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus)] aria-pressed:decoration-issue"
                      onClick={() => {
                        onSelect(selected ? null : issue.id)
                      }}
                    >
                      {issue.title}
                    </button>
                  ) : (
                    issue.title
                  )}
                </h3>
                <span className="flex shrink-0 items-baseline gap-3">
                  <SeverityBadge severity={issue.severity} />
                  {pointsFor.has(issue.id) && (
                    <span className="figures text-sm text-ink-2">
                      {pointsFor.get(issue.id)} pts
                      <span className="sr-only"> of the score</span>
                    </span>
                  )}
                </span>
              </div>
              <p className="text-pretty text-ink-2">{issue.explanation}</p>
              {issue.confidence < 1 && (
                <p className="text-sm text-ink-3">
                  Confidence {Math.round(issue.confidence * 100)}%
                </p>
              )}
              {fix && (
                <div className="space-y-1">
                  <p className="font-serif text-ink italic">Fixed: {fix.description}</p>
                  {rows.length > 0 && (
                    <details className="group text-sm">
                      <summary className="cursor-pointer text-ink-2 underline decoration-rule underline-offset-4 select-none hover:text-ink">
                        Show the change
                      </summary>
                      <ul className="mt-2 space-y-1 border-l-2 border-rule pl-3">
                        {rows.map((row) => (
                          <ChangeRow key={row.path} row={row} />
                        ))}
                      </ul>
                    </details>
                  )}
                </div>
              )}
              {notFixed && (
                <p className="font-serif text-ink-2 italic">
                  <span className="text-ink">Not fixed automatically.</span> {notFixed.message}
                </p>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
