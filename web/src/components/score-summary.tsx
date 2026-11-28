import type { Issue, ScoreBreakdown } from '@/generated/analyze-response'
import { cn } from '@/lib/utils'

interface ScoreSummaryProps {
  score: ScoreBreakdown
  issues: Issue[]
  /** The score before what-if edits, to show how far they moved it. */
  baseline?: number
}

function tone(points: number): string {
  if (points >= 70) return 'text-red-600 dark:text-red-400'
  if (points >= 45) return 'text-amber-600 dark:text-amber-400'
  if (points >= 20) return 'text-sky-600 dark:text-sky-400'
  return 'text-emerald-600 dark:text-emerald-400'
}

/** The 0–100 misleadingness score, with each issue's share of it. */
export function ScoreSummary({ score, issues, baseline }: ScoreSummaryProps) {
  const points = Math.round(score.score * 100)
  const titles = new Map(issues.map((issue) => [issue.id, issue.title]))
  const contributing = score.contributions.filter((c) => c.share > 0)
  const before = baseline === undefined ? null : Math.round(baseline * 100)
  const delta = before === null ? 0 : points - before
  return (
    <div className="space-y-3">
      <div className="flex items-baseline gap-2">
        <span
          className={cn('text-4xl font-semibold tracking-tight tabular-nums', tone(points))}
          aria-label={`Misleadingness score ${String(points)} out of 100`}
        >
          {points}
        </span>
        <span className="text-sm text-muted-foreground">/ 100 misleadingness</span>
        {before !== null && delta !== 0 && (
          <span
            className={cn(
              'ml-auto rounded-full px-2 py-0.5 text-xs font-medium tabular-nums',
              delta > 0
                ? 'bg-red-500/10 text-red-700 dark:text-red-300'
                : 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
            )}
          >
            {delta > 0 ? '+' : '−'}
            {Math.abs(delta)} vs. original {before}
          </span>
        )}
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
        <div
          className={cn('h-full rounded-full bg-current transition-[width]', tone(points))}
          style={{ width: `${String(points)}%` }}
        />
      </div>
      {contributing.length > 0 && (
        <ul className="space-y-1 text-xs text-muted-foreground">
          {contributing.map((c) => (
            <li key={c.issue_id} className="flex justify-between gap-4">
              <span className="truncate">{titles.get(c.issue_id) ?? c.issue_id}</span>
              <span className="tabular-nums">{Math.round(c.share * 100)} pts</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
