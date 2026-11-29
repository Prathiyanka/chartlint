import type { Issue, ScoreBreakdown } from '@/generated/analyze-response'
import { cn } from '@/lib/utils'
import { verdictFor } from '@/lib/verdict'

interface ScoreSummaryProps {
  score: ScoreBreakdown
  issues: Issue[]
  /** The score before what-if edits, to show how far they moved it. */
  baseline?: number
}

const TICKS = [0, 25, 50, 75, 100]

/** The verdict, the 0–100 score on a ruler, and each numbered note's share of it. */
export function ScoreSummary({ score, issues, baseline }: ScoreSummaryProps) {
  const points = Math.round(score.score * 100)
  const verdict = verdictFor(score.score, issues.length)
  const numbers = new Map(issues.map((issue, i) => [issue.id, i + 1]))
  const titles = new Map(issues.map((issue) => [issue.id, issue.title]))
  const contributing = score.contributions.filter((c) => c.share > 0)
  const before = baseline === undefined ? null : Math.round(baseline * 100)
  const red = verdict.kind !== 'no-issues'

  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <p className="kicker text-ink-2">Verdict</p>
        <p
          className={cn(
            'font-serif text-[1.75rem] leading-tight font-semibold tracking-tight',
            red ? 'text-issue' : 'text-ink',
          )}
          aria-live="polite"
        >
          {verdict.text}
        </p>
        <p className="figures text-sm text-ink-2">
          <span aria-label={`Misleadingness score ${String(points)} out of 100`}>
            Misleadingness {points}/100
          </span>
          {before !== null && before !== points && (
            <span className="ml-2 text-ink">
              Score {points} (was {before})
            </span>
          )}
        </p>
      </div>

      <div aria-hidden className="relative pt-1 pb-5">
        <div className="h-px bg-ink" />
        {TICKS.map((tick) => (
          <span
            key={tick}
            className="figures absolute top-1 -translate-x-1/2 text-[0.7rem] text-ink-3"
            style={{ left: `${String(tick)}%` }}
          >
            <span className="mx-auto mb-0.5 block h-1.5 w-px bg-ink" />
            {tick}
          </span>
        ))}
        <span
          className={cn(
            'absolute top-0 size-3 -translate-x-1/2 -translate-y-1/2 rotate-45 border-2 transition-[left] duration-300 ease-out',
            red ? 'border-issue bg-issue' : 'border-ink bg-paper',
          )}
          style={{ left: `${String(points)}%` }}
        />
      </div>

      {contributing.length > 0 && (
        <ul className="space-y-1 text-sm text-ink-2" aria-label="Score breakdown">
          {contributing.map((c) => (
            <li key={c.issue_id} className="flex items-baseline gap-2">
              <span className="figures font-serif font-semibold text-issue">
                {numbers.get(c.issue_id)}
              </span>
              <span className="min-w-0 flex-1 truncate">
                {titles.get(c.issue_id) ?? c.issue_id}
              </span>
              <span className="figures">{Math.round(c.share * 100)} pts</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
