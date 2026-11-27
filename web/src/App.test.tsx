import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import App from './App'

function mockSystemTheme(dark: boolean): void {
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({
      matches: dark && query.includes('dark'),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  )
}

describe('App shell', () => {
  beforeEach(() => {
    localStorage.clear()
    document.documentElement.classList.remove('dark')
    mockSystemTheme(false)
  })

  it('renders the product headline', () => {
    render(<App />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/honest version/i)
  })

  it('cycles light → dark and persists the choice', async () => {
    localStorage.setItem('chartlint-theme', 'light')
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: /switch to dark/i }))
    expect(document.documentElement).toHaveClass('dark')
    expect(localStorage.getItem('chartlint-theme')).toBe('dark')
  })

  it('follows the OS preference in system mode', () => {
    mockSystemTheme(true)
    render(<App />)
    expect(document.documentElement).toHaveClass('dark')
  })
})
