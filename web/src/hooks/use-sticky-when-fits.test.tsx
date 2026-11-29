import { render, screen } from '@testing-library/react'
import { useMemo, useRef } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { STICKY_MARGIN, useStickyWhenFits } from './use-sticky-when-fits'

function Probe({ heights }: { heights: number[] }) {
  const a = useRef<HTMLDivElement>(null)
  const b = useRef<HTMLDivElement>(null)
  const refs = useMemo(() => [a, b], [])
  const sticky = useStickyWhenFits(refs)
  const size = (h: number) => (el: HTMLDivElement | null) => {
    if (el) el.getBoundingClientRect = () => ({ height: h }) as DOMRect
  }
  return (
    <div data-testid="probe" data-sticky={String(sticky)}>
      <div
        ref={(el) => {
          size(heights[0] ?? 0)(el)
          a.current = el
        }}
      />
      <div
        ref={(el) => {
          size(heights[1] ?? 0)(el)
          b.current = el
        }}
      />
    </div>
  )
}

function viewport(desktop: boolean, height: number): void {
  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => ({ matches: desktop, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
  )
  vi.stubGlobal('innerHeight', height)
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('useStickyWhenFits', () => {
  it('sticks on desktop when the chart and the verdict both fit', () => {
    viewport(true, 900)
    render(<Probe heights={[600, 200]} />)
    expect(screen.getByTestId('probe')).toHaveAttribute('data-sticky', 'true')
  })

  it('does not stick when either block is taller than the viewport', () => {
    viewport(true, 700)
    render(<Probe heights={[700 - STICKY_MARGIN + 1, 200]} />)
    expect(screen.getByTestId('probe')).toHaveAttribute('data-sticky', 'false')
  })

  it('never sticks below desktop widths', () => {
    viewport(false, 2000)
    render(<Probe heights={[300, 100]} />)
    expect(screen.getByTestId('probe')).toHaveAttribute('data-sticky', 'false')
  })
})

it('re-checks when the content changes, e.g. when a result first renders', () => {
  viewport(true, 900)
  function Late({ shown }: { shown: boolean }) {
    const block = useRef<HTMLDivElement>(null)
    const refs = useMemo(() => [block], [])
    const sticky = useStickyWhenFits(refs, shown)
    return (
      <div data-testid="late" data-sticky={String(sticky)}>
        {shown && (
          <div
            ref={(el) => {
              if (el) el.getBoundingClientRect = () => ({ height: 400 }) as DOMRect
              block.current = el
            }}
          />
        )}
      </div>
    )
  }
  const { rerender } = render(<Late shown={false} />)
  expect(screen.getByTestId('late')).toHaveAttribute('data-sticky', 'false')
  rerender(<Late shown />)
  expect(screen.getByTestId('late')).toHaveAttribute('data-sticky', 'true')
})
