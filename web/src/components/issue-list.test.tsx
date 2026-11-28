import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { changeLabel, formatValue } from '@/lib/format'
import { truncatedIssue } from '@/test/fixtures'

import { IssueList } from './issue-list'

describe('changeLabel', () => {
  it.each([
    ['/layers/0/encoding/y/scale/domain', 'y-axis range'],
    ['/layers/1/encoding/x/scale/zero', 'x-axis includes zero'],
    ['/title', '/title'],
  ])('%s → %s', (path, label) => {
    expect(changeLabel(path)).toBe(label)
  })
})

describe('formatValue', () => {
  it.each([
    [[0, 110], '0 – 110'],
    [null, 'unset'],
    [true, 'true'],
    ['x', 'x'],
    [{ a: 1 }, '{"a":1}'],
  ])('%j → %s', (value, text) => {
    expect(formatValue(value)).toBe(text)
  })
})

describe('IssueList', () => {
  it('shows confidence only when it is below 100%', () => {
    const { rerender } = render(<IssueList issues={[truncatedIssue]} fixes={[]} />)
    expect(screen.queryByText(/Confidence/)).not.toBeInTheDocument()
    rerender(<IssueList issues={[{ ...truncatedIssue, confidence: 0.6 }]} fixes={[]} />)
    expect(screen.getByText('Confidence 60%')).toBeInTheDocument()
  })

  it('renders unfixed issues without a fix panel', () => {
    render(<IssueList issues={[truncatedIssue]} fixes={[]} />)
    expect(screen.queryByText(/Fixed:/)).not.toBeInTheDocument()
  })

  it('explains why a fixable issue was not fixed', () => {
    render(
      <IssueList
        issues={[truncatedIssue]}
        fixes={[]}
        unfixed={[
          {
            issue_id: truncatedIssue.id,
            rule_id: truncatedIssue.rule_id,
            reason: 'declined',
            message: 'The slices have no category field to plot.',
          },
        ]}
      />,
    )
    expect(screen.getByText('Not fixed automatically.')).toBeInTheDocument()
    expect(screen.getByText(/no category field/)).toBeInTheDocument()
  })
})

describe('IssueList selection', () => {
  it('toggles the selected issue from its title', async () => {
    const selections: (string | null)[] = []
    const { rerender } = render(
      <IssueList issues={[truncatedIssue]} fixes={[]} onSelect={(id) => selections.push(id)} />,
    )
    const button = screen.getByRole('button', { name: truncatedIssue.title })
    expect(button).toHaveAttribute('aria-pressed', 'false')
    await userEvent.click(button)
    rerender(
      <IssueList
        issues={[truncatedIssue]}
        fixes={[]}
        selectedId={truncatedIssue.id}
        onSelect={(id) => selections.push(id)}
      />,
    )
    expect(button).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(button)
    expect(selections).toEqual([truncatedIssue.id, null])
  })

  it('renders plain titles when selection is off', () => {
    render(<IssueList issues={[truncatedIssue]} fixes={[]} />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
