import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { RuleSummary } from '@/lib/api'
import { NO_EDITS } from '@/lib/what-if'

import { WhatIfPanel } from './what-if-panel'

const rules: RuleSummary[] = [
  { id: 'truncated-y-axis', title: 'Truncated y-axis', rationale: '', fixable: true, settings: [] },
  {
    id: 'pie-chart',
    title: 'Pie chart',
    rationale: '',
    fixable: true,
    settings: [
      {
        name: 'max_slices',
        label: 'Max slices',
        kind: 'integer',
        default: 6,
        minimum: 2,
        maximum: 50,
        exclusive_minimum: false,
        exclusive_maximum: false,
        description: 'The most slices a pie can have.',
      },
      {
        name: 'percent_terms',
        label: 'Percent terms',
        kind: 'string-list',
        default: ['percent', 'share'],
        minimum: null,
        maximum: null,
        exclusive_minimum: false,
        exclusive_maximum: false,
        description: 'Words that mean percent.',
      },
    ],
  },
]

function panel(overrides: Partial<Parameters<typeof WhatIfPanel>[0]> = {}) {
  const props = {
    facts: { mark: 'bar', cartesian: true, y: { min: 102, max: 109, start: 100 } },
    edits: NO_EDITS,
    onEditsChange: vi.fn(),
    rules,
    rulesError: null,
    settings: {},
    onSettingsChange: vi.fn(),
    updating: false,
    error: null,
    onReset: vi.fn(),
    ...overrides,
  }
  render(<WhatIfPanel {...props} />)
  return props
}

describe('WhatIfPanel', () => {
  it('edits the y-axis start', () => {
    const props = panel()
    const slider = screen.getByRole('slider', { name: /^Y-axis starts at/ })
    expect(slider).toHaveValue('100')
    expect(slider).toHaveAttribute('min', '0')
    expect(slider).toHaveAccessibleName('Y-axis starts at (originally 100)')
    fireEvent.change(slider, { target: { value: '0' } })
    expect(props.onEditsChange).toHaveBeenCalledWith({ yStart: 0, mark: null })
  })

  it('offers the other chart types', async () => {
    const props = panel()
    const select = screen.getByRole('combobox', { name: 'Chart type' })
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Original (bar)',
      'Line',
      'Area',
      'Dots',
    ])
    await userEvent.selectOptions(select, 'line')
    expect(props.onEditsChange).toHaveBeenCalledWith({ yStart: null, mark: 'line' })
  })

  it('disables chart type for pies', () => {
    panel({ facts: { mark: 'arc', cartesian: false, y: null } })
    expect(screen.getByRole('combobox', { name: 'Chart type' })).toBeDisabled()
    expect(screen.getByText(/no quantitative y-axis/)).toBeInTheDocument()
  })

  it('generates controls from rule settings, skipping rules without any', () => {
    panel()
    expect(screen.queryByText('Truncated y-axis')).not.toBeInTheDocument()
    const slices = screen.getByRole('slider', { name: 'Max slices' })
    expect(slices).toHaveAttribute('min', '2')
    expect(slices).toHaveAttribute('max', '50')
    expect(slices).toHaveAttribute('step', '1')
    expect(screen.getByText('The most slices a pie can have.')).toBeInTheDocument()
  })

  it('stores only settings that differ from the default', () => {
    const props = panel({ settings: { 'pie-chart': { max_slices: 9 } } })
    expect(screen.getByText('1 changed')).toBeInTheDocument()
    const slices = screen.getByRole('spinbutton', { name: 'Max slices value' })
    expect(slices).toHaveValue(9)
    fireEvent.change(slices, { target: { value: '6' } })
    expect(props.onSettingsChange).toHaveBeenCalledWith({})
  })

  it('edits word lists as comma-separated text', async () => {
    const props = panel()
    const words = screen.getByRole('textbox', { name: 'Percent terms' })
    expect(words).toHaveValue('percent, share')
    await userEvent.clear(words)
    await userEvent.type(words, 'pct , ratio{Enter}')
    expect(props.onSettingsChange).toHaveBeenLastCalledWith({
      'pie-chart': { percent_terms: ['pct', 'ratio'] },
    })
  })

  it('shows progress, errors and reset', async () => {
    const props = panel({
      updating: true,
      error: 'must be >= 2 (at settings.pie-chart.max_slices)',
      edits: { yStart: 0, mark: null },
    })
    expect(screen.getByText('Re-analyzing…')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('max_slices')
    await userEvent.click(screen.getByRole('button', { name: 'Reset' }))
    expect(props.onReset).toHaveBeenCalled()
  })
})
