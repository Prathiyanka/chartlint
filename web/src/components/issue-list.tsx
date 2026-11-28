import { ArrowRight, CircleAlert, CircleCheck, Crosshair, Wrench } from 'lucide-react'

import type {
  AppliedFix,
  Change,
  Issue,
  Severity,
  UnfixedIssue,
} from '@/generated/analyze-response'
import { changeLabel, formatValue } from '@/lib/format'
import { cn } from '@/lib/utils'

const SEVERITY_STYLES: Record<Severity, string> = {
  high: 'bg-red-500/10 text-red-700 ring-red-500/25 dark:text-red-300',
  medium: 'bg-amber-500/10 text-amber-700 ring-amber-500/25 dark:text-amber-300',
  low: 'bg-sky-500/10 text-sky-700 ring-sky-500/25 dark:text-sky-300',
  info: 'bg-muted text-muted-foreground ring-border',
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span
      className={cn(
        'inline-flex h-5 items-center rounded-full px-2 text-xs font-medium capitalize ring-1 ring-inset',
        SEVERITY_STYLES[severity],
      )}
    >
      {severity}
    </span>
  )
}

function ChangeRow({ change }: { change: Change }) {
  return (
    <li className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
      <span className="text-foreground">{changeLabel(change.path)}</span>
      <span className="font-mono">{formatValue(change.before)}</span>
      <ArrowRight className="size-3" aria-label="changed to" />
      <span className="font-mono text-foreground">{formatValue(change.after)}</span>
    </li>
  )
}

interface IssueListProps {
  issues: Issue[]
  fixes: AppliedFix[]
  unfixed?: UnfixedIssue[]
  /** The issue whose regions are highlighted on the charts, if any. */
  selectedId?: string | null
  onSelect?: (issueId: string | null) => void
}

export function IssueList({
  issues,
  fixes,
  unfixed = [],
  selectedId = null,
  onSelect,
}: IssueListProps) {
  if (issues.length === 0) {
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <CircleCheck className="size-4 text-emerald-600 dark:text-emerald-400" />
        No issues found. This chart represents its data honestly.
      </div>
    )
  }
  const fixFor = new Map(fixes.map((fix) => [fix.issue_id, fix]))
  const unfixedFor = new Map(unfixed.map((entry) => [entry.issue_id, entry]))
  return (
    <ul className="divide-y" aria-label="Issues">
      {issues.map((issue) => {
        const fix = fixFor.get(issue.id)
        const notFixed = unfixedFor.get(issue.id)
        const selected = issue.id === selectedId
        return (
          <li
            key={issue.id}
            data-selected={selected || undefined}
            className="relative space-y-2 py-4 first:pt-0 last:pb-0 data-selected:before:absolute data-selected:before:inset-y-3 data-selected:before:-left-3 data-selected:before:w-0.5 data-selected:before:rounded-full data-selected:before:bg-highlight first:data-selected:before:top-0 last:data-selected:before:bottom-0"
          >
            <div className="flex items-start justify-between gap-3">
              <h3 className="text-sm font-medium">
                {onSelect ? (
                  <button
                    type="button"
                    aria-pressed={selected}
                    title={selected ? 'Hide on chart' : 'Show on chart'}
                    className="group -mx-1 inline-flex items-start gap-1.5 rounded-md px-1 text-left outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50"
                    onClick={() => {
                      onSelect(selected ? null : issue.id)
                    }}
                  >
                    <Crosshair
                      aria-hidden
                      className={cn(
                        'mt-0.5 size-3.5 shrink-0 transition-colors',
                        selected
                          ? 'text-highlight'
                          : 'text-muted-foreground/60 group-hover:text-foreground',
                      )}
                    />
                    <span className="underline-offset-4 group-hover:underline">{issue.title}</span>
                  </button>
                ) : (
                  issue.title
                )}
              </h3>
              <SeverityBadge severity={issue.severity} />
            </div>
            <p className="text-sm text-pretty text-muted-foreground">{issue.explanation}</p>
            {issue.confidence < 1 && (
              <p className="text-xs text-muted-foreground">
                Confidence {Math.round(issue.confidence * 100)}%
              </p>
            )}
            {fix && (
              <div className="rounded-md bg-muted/60 p-3">
                <p className="flex items-center gap-1.5 text-xs font-medium">
                  <Wrench className="size-3.5" />
                  Fixed: {fix.description}
                </p>
                <ul className="mt-1.5 space-y-1">
                  {fix.changes.map((change) => (
                    <ChangeRow key={change.path} change={change} />
                  ))}
                </ul>
              </div>
            )}
            {notFixed && (
              <p className="flex items-start gap-1.5 rounded-md bg-muted/60 p-3 text-xs text-muted-foreground">
                <CircleAlert className="mt-px size-3.5 shrink-0" />
                <span>
                  <span className="font-medium text-foreground">Not fixed automatically.</span>{' '}
                  {notFixed.message}
                </span>
              </p>
            )}
          </li>
        )
      })}
    </ul>
  )
}
