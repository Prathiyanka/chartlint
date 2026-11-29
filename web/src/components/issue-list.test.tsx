import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { changeLabel, changeRows, formatValue } from '@/lib/format'
import { truncatedIssue } from '@/test/fixtures'

import { IssueList } from './issue-list'

describe('changeLabel', () => {
  it.each([
    ['/layers/0/encoding/y/scale/domain', 'y-axis range'],
    ['/layers/1/encoding/x/scale/zero', 'x-axis includes zero'],
    ['/resolve/y', 'y-axes'],
    ['/layers/0/encoding/x/axis/format', 'x-axis number format'],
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
    [{ a: 1 }, '{…}'],
    [[1, 2, 3, 4, 5], '5 items'],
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

describe('changeRows', () => {
  it('expands a replaced axis into the fields that changed', () => {
    const before = { vl_passthrough: {}, title: 'Year', labels: true }
    const after = { vl_passthrough: { format: 'd' }, title: 'Year', labels: true }
    expect(changeRows({ path: '/layers/0/encoding/x/axis', before, after })).toEqual([
      {
        path: '/layers/0/encoding/x/axis/format',
        label: 'x-axis number format',
        before: 'unset',
        after: 'd',
      },
    ])
  })

  it('summarizes replaced data and layers', () => {
    const data = (rows: number) => ({ columns: { a: Array(rows).fill(1), b: Array(rows).fill(2) } })
    expect(changeRows({ path: '/data', before: data(3), after: data(6) })[0]).toMatchObject({
      label: 'data',
      before: '3 rows × 2 columns',
      after: '6 rows × 2 columns',
    })
    expect(changeRows({ path: '/layers', before: [{}, {}], after: [{}] })[0]).toMatchObject({
      before: '2 layers',
      after: '1 layer',
    })
  })

  it('keeps simple changes as one row', () => {
    expect(
      changeRows({ path: '/layers/0/encoding/size/mapping', before: 'radius', after: 'area' }),
    ).toEqual([
      {
        path: '/layers/0/encoding/size/mapping',
        label: 'marker size scales with',
        before: 'radius',
        after: 'area',
      },
    ])
  })
})

describe('selected vs focused', () => {
  it('marks selection with a margin rule, and focus with a different (ink) outline', () => {
    render(
      <IssueList
        issues={[truncatedIssue]}
        fixes={[]}
        selectedId={truncatedIssue.id}
        onSelect={() => undefined}
      />,
    )
    const note = screen.getByRole('listitem')
    expect(note).toHaveAttribute('data-selected')
    expect(note.className).toContain('data-selected:before:bg-issue') // the red margin rule
    expect(note.className).not.toMatch(/(^|\s)data-selected:bg-/) // no fill
    const title = screen.getByRole('button', { name: truncatedIssue.title })
    expect(title.className).toContain('focus-visible:outline-[var(--focus)]')
    expect(title.className).not.toMatch(/focus-visible:\S*issue/)
  })
})
