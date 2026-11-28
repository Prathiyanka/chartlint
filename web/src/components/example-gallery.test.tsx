import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { EXAMPLES, exampleKind, ruleLabel } from '@/examples'

import { ExampleGallery } from './example-gallery'

describe('ExampleGallery', () => {
  it('labels rules readably', () => {
    expect(ruleLabel('truncated-y-axis')).toBe('Truncated y-axis')
    expect(ruleLabel('pie-chart')).toBe('Pie chart')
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

  it('pages the list with buttons', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: false }))
    render(<ExampleGallery examples={EXAMPLES} activeId={null} onLoad={vi.fn()} />)
    const list = screen.getByRole('list', { name: 'Example gallery' })
    const scrollBy = vi.fn()
    list.scrollBy = scrollBy
    await userEvent.click(screen.getByRole('button', { name: 'Scroll examples right' }))
    expect(scrollBy).toHaveBeenCalledWith(expect.objectContaining({ behavior: 'smooth' }))
    vi.unstubAllGlobals()
  })
})
