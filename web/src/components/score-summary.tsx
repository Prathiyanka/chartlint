import type { Issue, ScoreBreakdown } from '@/generated/analyze-response'
import { cn } from '@/lib/utils'
import { verdictFor } from '@/lib/verdict'

interface ScoreSummaryProps {
  score: ScoreBreakdown
  issues: Issue[]
  /** The score before what-if edits, to show how far they moved it. */
  baseline?: number
}

const TICKS = [0, 100]

/** The verdict and the 0–100 score on a ruler. Each note shows its own share of it. */
export function ScoreSummary({ score, issues, baseline }: ScoreSummaryProps) {
  const points = Math.round(score.score * 100)
  const verdict = verdictFor(score.score, issues.length)
  const before = baseline === undefined ? null : Math.round(baseline * 100)
  const red = verdict.kind !== 'no-issues'

  return (
    <div className="space-y-4">
      <div className="space-y-1">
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
    </div>
  )
}
