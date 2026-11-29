import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { EXAMPLES, MATPLOTLIB_EXAMPLES, exampleKind, ruleLabel } from '@/examples'

import { ExampleGallery } from './example-gallery'

describe('ExampleGallery', () => {
  it('labels rules readably', () => {
    expect(ruleLabel('truncated-y-axis')).toBe('Truncated y-axis')
    expect(ruleLabel('pie-chart')).toBe('Pie chart')
  })

  it('leads with the title and names the distortions in plain words', () => {
    render(<ExampleGallery examples={EXAMPLES} activeId={null} onLoad={vi.fn()} />)
    const entry = screen.getByRole('button', { name: /Truncated and unlabeled/ })
    expect(entry.textContent).toMatch(/^Truncated and unlabeled/)
    expect(entry).toHaveTextContent('Truncated y-axis and missing axis labels')
  })

  it('sets code in blurbs and titles as code', () => {
    render(
      <ExampleGallery
        examples={[]}
        matplotlibExamples={MATPLOTLIB_EXAMPLES}
        activeId={null}
        onLoad={vi.fn()}
        onLoadMatplotlib={vi.fn()}
      />,
    )
    const codes = [...document.querySelectorAll('code')].map((c) => c.textContent)
    expect(codes).toContain('set_ylim(100, 110)')
    expect(codes).toContain('twinx')
    expect(document.body.textContent).not.toContain('`')
  })

  it('picks an icon kind per chart', () => {
    const kinds = Object.fromEntries(EXAMPLES.map((e) => [e.id, exampleKind(e)]))
    expect(kinds).toMatchObject({ 'truncated-hbars': 'hbar', pie: 'pie', bubbles: 'point' })
  })

  it('loads an example on click and marks it active', async () => {
    const onLoad = vi.fn()
    render(<ExampleGallery examples={EXAMPLES} activeId="pie" onLoad={onLoad} />)
    const list = screen.getByRole('list', { name: 'Example gallery' })
    expect(within(list).getByRole('button', { name: /Nine-slice pie/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    await userEvent.click(within(list).getByRole('button', { name: /Dual axes/ }))
    expect(onLoad).toHaveBeenCalledWith(expect.objectContaining({ id: 'dual-axis' }))
  })

  it('lists matplotlib examples separately and loads them', async () => {
    const onLoadMatplotlib = vi.fn()
    render(
      <ExampleGallery
        examples={EXAMPLES}
        matplotlibExamples={MATPLOTLIB_EXAMPLES}
        activeId={null}
        onLoad={vi.fn()}
        onLoadMatplotlib={onLoadMatplotlib}
      />,
    )
    const list = screen.getByRole('list', { name: 'matplotlib examples' })
    await userEvent.click(within(list).getByRole('button', { name: /Years as text/ }))
    expect(onLoadMatplotlib).toHaveBeenCalledWith(expect.objectContaining({ id: 'mpl-years' }))
  })

  it('shows every example at once, with no carousel', () => {
    render(<ExampleGallery examples={EXAMPLES} activeId={null} onLoad={vi.fn()} />)
    const list = screen.getByRole('list', { name: 'Example gallery' })
    expect(within(list).getAllByRole('button')).toHaveLength(EXAMPLES.length)
    expect(screen.queryByRole('button', { name: /Scroll examples/ })).not.toBeInTheDocument()
  })
})
