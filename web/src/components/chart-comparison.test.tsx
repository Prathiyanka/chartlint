import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ChartComparison } from './chart-comparison'

const embed = vi.hoisted(() => vi.fn(() => Promise.resolve({ finalize: vi.fn() })))
vi.mock('vega-embed', () => ({ default: embed }))

const original = { mark: 'bar' }
const corrected = { mark: 'line' }

function clipOf(): string {
  return screen.getByTestId('corrected-pane').style.clipPath
}

beforeEach(() => {
  localStorage.clear()
})

describe('ChartComparison', () => {
  it('starts with the divider in the middle', () => {
    render(<ChartComparison original={original} corrected={corrected} />)
    expect(screen.getByRole('slider')).toHaveValue('50')
    expect(clipOf()).toBe('inset(0 0 0 50%)')
  })

  it('is driven by a native range input, so keyboards and screen readers work', () => {
    // Browsers map arrows, Home/End and Page Up/Down on a range input to change events;
    // jsdom doesn't, so the test sends the change event directly.
    render(<ChartComparison original={original} corrected={corrected} />)
    const slider = screen.getByRole('slider', { name: /divider/i })
    fireEvent.change(slider, { target: { value: '52' } })
    expect(clipOf()).toBe('inset(0 0 0 52%)')
    fireEvent.change(slider, { target: { value: '0' } })
    expect(clipOf()).toBe('inset(0 0 0 0%)')
    expect(slider).toHaveAttribute('aria-valuetext', '100% corrected')
  })

  it('keeps both labels on the divider, hiding one when its side is too narrow', () => {
    render(<ChartComparison original={original} corrected={corrected} />)
    const published = screen.getByTestId('label-published')
    const fixed = screen.getByTestId('label-corrected')
    expect(published.style.left).toBe('50%')
    expect(fixed.style.left).toBe('50%')
    fireEvent.change(screen.getByRole('slider'), { target: { value: '10' } })
    expect(published).toHaveClass('invisible')
    expect(fixed).not.toHaveClass('invisible')
    expect(fixed.style.left).toBe('10%')
  })

  it('follows a pointer drag', () => {
    render(<ChartComparison original={original} corrected={corrected} />)
    const frame = screen.getByTestId('comparison-frame')
    frame.getBoundingClientRect = () => ({ left: 0, width: 200 }) as DOMRect
    frame.setPointerCapture = vi.fn()
    fireEvent.pointerDown(frame, { button: 0, clientX: 50, pointerId: 1 })
    expect(clipOf()).toBe('inset(0 0 0 25%)')
    fireEvent.pointerMove(frame, { clientX: 500, pointerId: 1 })
    expect(clipOf()).toBe('inset(0 0 0 100%)') // clamped
    fireEvent.pointerUp(frame, { pointerId: 1 })
    fireEvent.pointerMove(frame, { clientX: 0, pointerId: 1 })
    expect(clipOf()).toBe('inset(0 0 0 100%)') // no longer dragging
  })

  it('switches to side by side and remembers it', async () => {
    const { unmount } = render(<ChartComparison original={original} corrected={corrected} />)
    await userEvent.click(screen.getByRole('button', { name: 'Side by side' }))
    expect(screen.queryByRole('slider')).not.toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Corrected chart' })).toBeInTheDocument()
    unmount()
    render(<ChartComparison original={original} corrected={corrected} />)
    expect(screen.getByRole('button', { name: 'Side by side' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
  })

  it('shows only the original when there is nothing to correct', () => {
    render(<ChartComparison original={original} corrected={null} />)
    expect(screen.getByRole('img', { name: 'Original chart' })).toBeInTheDocument()
    expect(screen.queryByRole('slider')).not.toBeInTheDocument()
    expect(screen.getByText(/Nothing to correct/)).toBeInTheDocument()
  })
})

describe('narrow screens', () => {
  const published = { mark: 'bar', width: 480, height: 280, title: 'Revenue' }
  const fixed = { mark: 'bar', width: 480, height: 280, title: 'Revenue' }

  /** A ResizeObserver that reports one width for every element it watches. */
  function reportWidth(width: number): void {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        callback: ResizeObserverCallback
        constructor(callback: ResizeObserverCallback) {
          this.callback = callback
        }
        observe(element: Element): void {
          this.callback(
            [{ target: element, contentRect: { width } } as unknown as ResizeObserverEntry],
            this,
          )
        }
        disconnect = vi.fn()
        unobserve = vi.fn()
      },
    )
  }

  afterEach(() => {
    vi.unstubAllGlobals()
    embed.mockClear()
  })

  function embeddedSpecs(): Record<string, unknown>[] {
    return (embed.mock.calls as unknown as [unknown, Record<string, unknown>][]).map(
      ([, spec]) => spec,
    )
  }

  it('re-renders both charts at the container width with the same height', async () => {
    reportWidth(343)
    render(<ChartComparison original={published} corrected={fixed} />)
    await waitFor(() => {
      expect(embeddedSpecs().some((s) => s.width === 'container')).toBe(true)
    })
    const fitted = embeddedSpecs().filter((s) => s.width === 'container')
    expect(fitted.length).toBeGreaterThanOrEqual(2)
    for (const spec of fitted) {
      expect(spec.autosize).toMatchObject({ type: 'fit', contains: 'padding' })
      expect(spec).not.toHaveProperty('title')
    }
    const heights = new Set(fitted.map((s) => s.height))
    expect(heights.size).toBe(1)
    // The published proportions, scaled: (280 + 70) * 336 / (480 + 100), rounded.
    expect([...heights][0]).toBe(Math.round(((280 + 70) * 336) / 580))
    expect(screen.getByTestId('comparison-frame').parentElement).toHaveClass('w-full')
  })

  it('keeps the published size when the chart fits', async () => {
    reportWidth(900)
    render(<ChartComparison original={published} corrected={fixed} />)
    await waitFor(() => {
      expect(embed).toHaveBeenCalled()
    })
    expect(embeddedSpecs().every((s) => s.width === 480)).toBe(true)
  })
})
