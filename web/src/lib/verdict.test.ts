import { describe, expect, it } from 'vitest'

import { LIKELY_MISLEADING_AT, verdictFor } from './verdict'

describe('verdictFor', () => {
  it.each([
    [0, 0, 'No issues found'],
    [0.92, 1, 'Likely misleading'],
    [LIKELY_MISLEADING_AT, 1, 'Likely misleading'],
    [0.3, 1, 'Some concerns'],
    [0, 1, 'Some concerns'], // an issue too weak to score still deserves a look
  ])('score %d with %d issues → %s', (score, count, text) => {
    expect(verdictFor(score, count).text).toBe(text)
  })

  it('never calls a chart honest or true', () => {
    const words = [0, 0.2, 0.5, 1].flatMap((score) =>
      [0, 2].map((count) => verdictFor(score, count).text.toLowerCase()),
    )
    expect(words.join(' ')).not.toMatch(/honest|true|accurate|correct/)
  })
})
