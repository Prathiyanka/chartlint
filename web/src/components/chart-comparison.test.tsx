import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ChartComparison } from './chart-comparison'

vi.mock('vega-embed', () => ({ default: vi.fn(() => Promise.resolve({ finalize: vi.fn() })) }))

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
