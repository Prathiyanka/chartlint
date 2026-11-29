/** Matches the API's "medium" severity bound, so the wording agrees with the notes. */
export const LIKELY_MISLEADING_AT = 0.45

export type VerdictKind = 'likely-misleading' | 'some-concerns' | 'no-issues'

/**
 * Graded verdict wording. ChartLint judges how data is *drawn*, not whether the data is
 * true, so it never says "honest" or "true", only that it found no issues.
 */
export function verdictFor(score: number, issueCount: number): { kind: VerdictKind; text: string } {
  if (issueCount === 0) return { kind: 'no-issues', text: 'No issues found' }
  if (score >= LIKELY_MISLEADING_AT) return { kind: 'likely-misleading', text: 'Likely misleading' }
  return { kind: 'some-concerns', text: 'Some concerns' }
}
