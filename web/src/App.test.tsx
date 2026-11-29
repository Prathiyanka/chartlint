import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { honestResponse, misleadingResponse } from '@/test/fixtures'

import App, { SLOW_REQUEST_MS, WHAT_IF_DELAY_MS } from './App'

// jsdom can't render Vega, so a stub records what would have been embedded.
const embed = vi.hoisted(() => vi.fn(() => Promise.resolve({ finalize: vi.fn() })))
vi.mock('vega-embed', () => ({ default: embed }))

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

function mockFetch(status: number, body: unknown): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn(() =>
    Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
    ),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** The first POST /api/analyze call (rules also load on page load). */
function analyzeCall(fetchMock: ReturnType<typeof vi.fn>): [string, RequestInit] {
  const call = (fetchMock.mock.calls as [string, RequestInit][]).find(
    ([url]) => url === '/api/analyze',
  )
  if (!call) throw new Error('no /api/analyze call')
  return call
}

function editorText(): string {
  return screen.getByLabelText<HTMLTextAreaElement>('Vega-Lite JSON').value
}

beforeEach(() => {
  localStorage.clear()
  document.documentElement.classList.remove('dark')
  mockSystemTheme(false)
  embed.mockClear()
})

afterEach(() => {
  vi.useRealTimers() // a failing fake-timer test must not leak its clock
  vi.unstubAllGlobals()
})

describe('App shell', () => {
  it('renders the product headline', () => {
    render(<App />)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      'Does this chart show what the data says?',
    )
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

describe('Analysis', () => {
  it('starts with an example spec loaded', () => {
    render(<App />)
    expect(editorText()).toContain('"title": "Revenue grew 7% this year"')
  })

  it('posts the spec and shows issues, score, fix, and both charts', async () => {
    const fetchMock = mockFetch(200, misleadingResponse)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))

    const issues = await screen.findByRole('list', { name: 'Issues' })
    expect(within(issues).getByText("Bar chart y-axis doesn't start at zero")).toBeInTheDocument()
    expect(within(issues).getByText('Serious')).toBeInTheDocument()
    expect(screen.getByText('Likely misleading')).toBeInTheDocument()
    expect(screen.getByLabelText('Misleadingness score 92 out of 100')).toBeInTheDocument()
    expect(screen.getByText('Fixed: Start the y-axis at 0')).toBeInTheDocument()
    expect(screen.getByText('y-axis range')).toBeInTheDocument()

    const [url, init] = analyzeCall(fetchMock)
    expect(url).toBe('/api/analyze')
    expect(JSON.parse(init.body as string)).toMatchObject({ vega_lite: { mark: { type: 'bar' } } })

    expect(screen.getByRole('img', { name: 'Original chart' })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Corrected chart' })).toBeInTheDocument()
    await waitFor(() => {
      expect(embed).toHaveBeenCalledTimes(4) // the hero pair, then as published and corrected
    })
  })

  it('selects an issue to highlight it, and Escape clears it', async () => {
    mockFetch(200, misleadingResponse)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    const button = await screen.findByRole('button', {
      name: "Bar chart y-axis doesn't start at zero",
    })
    await userEvent.click(button)
    expect(button).toHaveAttribute('aria-pressed', 'true')
    await userEvent.keyboard('{Escape}')
    expect(button).toHaveAttribute('aria-pressed', 'false')
  })

  it('shows an honest result with nothing to fix', async () => {
    mockFetch(200, honestResponse)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    expect(await screen.findByText('No issues found')).toBeInTheDocument()
    expect(screen.getByText(/Nothing to correct/)).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'Corrected chart' })).not.toBeInTheDocument()
  })

  it('reports invalid JSON without calling the API', async () => {
    const fetchMock = mockFetch(200, honestResponse)
    render(<App />)
    const input = screen.getByLabelText('Vega-Lite JSON')
    await userEvent.clear(input)
    await userEvent.type(input, 'not json')
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/Invalid JSON/)
    const urls = (fetchMock.mock.calls as [string][]).map(([url]) => url)
    expect(urls).not.toContain('/api/analyze')
  })

  it('shows API errors with their input path', async () => {
    mockFetch(422, {
      detail: { code: 'unsupported', message: "'bin' isn't supported yet", path: 'encoding.x.bin' },
    })
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent("'bin' isn't supported yet")
    expect(alert).toHaveTextContent('at encoding.x.bin')
  })

  it('explains when the API is unreachable', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))),
    )
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/Could not reach the ChartLint API/)
  })

  it('loads and analyzes a gallery example in one click', async () => {
    const fetchMock = mockFetch(200, misleadingResponse)
    render(<App />)
    const gallery = screen.getByRole('list', { name: 'Example gallery' })
    const card = within(gallery).getByRole('button', { name: /Dual axes/ })
    await userEvent.click(card)
    expect(card).toHaveAttribute('aria-pressed', 'true')
    expect(editorText()).toContain('"independent"')
    expect(await screen.findByRole('list', { name: 'Issues' })).toBeInTheDocument()
    const [, init] = analyzeCall(fetchMock)
    expect(JSON.parse(init.body as string)).toMatchObject({
      vega_lite: { resolve: { scale: { y: 'independent' } } },
    })
  })

  it('offers one example per rule', () => {
    render(<App />)
    const gallery = screen.getByRole('list', { name: 'Example gallery' })
    expect(within(gallery).getAllByRole('button').length).toBeGreaterThanOrEqual(12)
  })
})

describe('What-if', () => {
  const chart = {
    data: {
      values: [
        { q: 'Q1', r: 102 },
        { q: 'Q2', r: 109 },
      ],
    },
    layer: [
      {
        mark: 'bar',
        encoding: {
          x: { field: 'q', type: 'ordinal' },
          y: { field: 'r', type: 'quantitative', scale: { domain: [100, 110] } },
        },
      },
    ],
  }
  const first = { ...misleadingResponse, original_vega_lite: chart }
  const rules = [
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
          description: 'Slices.',
        },
      ],
    },
  ]

  function routeFetch(): ReturnType<typeof vi.fn> {
    let analyses = 0
    const fetchMock = vi.fn((url: string) => {
      const body = url === '/api/rules' ? rules : analyses++ === 0 ? first : honestResponse
      return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
    })
    vi.stubGlobal('fetch', fetchMock)
    return fetchMock
  }

  function analyzeBodies(fetchMock: ReturnType<typeof vi.fn>): Record<string, unknown>[] {
    return (fetchMock.mock.calls as [string, RequestInit][])
      .filter(([url]) => url === '/api/analyze')
      .map(([, init]) => JSON.parse(init.body as string) as Record<string, unknown>)
  }

  it('re-analyzes the edited chart after the controls settle', async () => {
    // Fake timers drive the debounce, so the test doesn't depend on machine speed.
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fetchMock = routeFetch()
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    const slider = await screen.findByRole('slider', { name: /^Y-axis starts at/ })
    fireEvent.change(slider, { target: { value: '50' } })
    await vi.advanceTimersByTimeAsync(WHAT_IF_DELAY_MS - 50) // still settling: nothing sent
    expect(analyzeBodies(fetchMock)).toHaveLength(1)
    fireEvent.change(slider, { target: { value: '0' } }) // only the settled value is sent
    await vi.advanceTimersByTimeAsync(WHAT_IF_DELAY_MS + 10)

    expect(await screen.findByText('No issues found')).toBeInTheDocument()
    vi.useRealTimers()
    const bodies = analyzeBodies(fetchMock)
    expect(bodies).toHaveLength(2)
    expect(bodies[1]).toMatchObject({
      vega_lite: { layer: [{ encoding: { y: { scale: { domain: [0, 110] } } } }] },
      settings: {},
    })
    expect(screen.getByText('Score 0 (was 92)')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Reset' }))
    expect(await screen.findByLabelText('Misleadingness score 92 out of 100')).toBeInTheDocument()
  })

  it('sends rule-setting overrides generated from GET /rules', async () => {
    const fetchMock = routeFetch()
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    const slices = await screen.findByRole('spinbutton', { name: 'Max slices value' })
    fireEvent.change(slices, { target: { value: '10' } })
    await waitFor(() => {
      expect(analyzeBodies(fetchMock)).toHaveLength(2)
    })
    expect(analyzeBodies(fetchMock)[1]).toMatchObject({
      settings: { 'pie-chart': { max_slices: 10 } },
    })
  })
})

describe('Slow server', () => {
  it('says the server is waking up when the first request is slow', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let respond: (r: Response) => void = () => undefined
    vi.stubGlobal(
      'fetch',
      vi.fn(
        () =>
          new Promise<Response>((resolve) => {
            respond = resolve
          }),
      ),
    )
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    expect(screen.queryByText(/Waking up the server/)).not.toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(SLOW_REQUEST_MS + 10)
    expect(screen.getByRole('status')).toHaveTextContent(/Waking up the server/)
    respond(new Response(JSON.stringify(honestResponse), { status: 200 }))
    expect(await screen.findByText('No issues found')).toBeInTheDocument()
    expect(screen.queryByText(/Waking up the server/)).not.toBeInTheDocument()
    vi.useRealTimers()
  })
})

describe('matplotlib input', () => {
  it('switches to matplotlib and posts the code, not JSON', async () => {
    const fetchMock = mockFetch(200, misleadingResponse)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'matplotlib' }))
    const editor = screen.getByLabelText<HTMLTextAreaElement>('matplotlib code')
    expect(editor.value).toContain('import matplotlib.pyplot as plt')
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    await screen.findByRole('list', { name: 'Issues' })
    const [, init] = analyzeCall(fetchMock)
    const body = JSON.parse(init.body as string) as Record<string, unknown>
    expect(body.matplotlib).toContain('ax.set_ylim(100, 110)')
    expect(body).not.toHaveProperty('vega_lite')
  })

  it('loads and analyzes a matplotlib example in one click', async () => {
    const fetchMock = mockFetch(200, misleadingResponse)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'matplotlib' }))
    const examples = screen.getByRole('list', { name: 'matplotlib examples' })
    const twinx = within(examples).getByRole('button', { name: /Two y-axes with twinx/ })
    await userEvent.click(twinx)
    expect(twinx).toHaveAttribute('aria-pressed', 'true')
    await screen.findByRole('list', { name: 'Issues' })
    const [, init] = analyzeCall(fetchMock)
    expect((JSON.parse(init.body as string) as { matplotlib: string }).matplotlib).toContain(
      'ax.twinx()',
    )
  })

  it("keeps each format's text when switching back and forth", async () => {
    render(<App />)
    const vl = editorText()
    await userEvent.click(screen.getByRole('button', { name: 'matplotlib' }))
    await userEvent.click(screen.getByRole('button', { name: 'Vega-Lite' }))
    expect(editorText()).toBe(vl)
  })

  it('shows the line of unsupported code', async () => {
    mockFetch(422, {
      detail: {
        code: 'unsupported',
        message: "Line 1: importing `numpy` isn't supported",
        path: 'line 1',
      },
    })
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'matplotlib' }))
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('at line 1')
  })
})

describe('Landing', () => {
  it('takes the rule count from GET /rules', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string) =>
        Promise.resolve(
          new Response(JSON.stringify(url === '/api/rules' ? [{}, {}, {}] : misleadingResponse)),
        ),
      ),
    )
    render(<App />)
    expect(await screen.findByText(/checks a chart for 3 common distortions/)).toBeInTheDocument()
  })

  it('reads without a number until the rules arrive', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => new Promise(() => undefined)),
    )
    render(<App />)
    expect(screen.getByText(/checks a chart for common distortions/)).toBeInTheDocument()
  })

  it('gets into a gallery chart in one click', async () => {
    const fetchMock = mockFetch(200, misleadingResponse)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: /Check a misleading chart/ }))
    expect(await screen.findByRole('list', { name: 'Issues' })).toBeInTheDocument()
    expect(JSON.parse(analyzeCall(fetchMock)[1].body as string)).toMatchObject({
      vega_lite: { title: 'Revenue grew 7% this year' },
    })
  })
})

describe('Hero pair', () => {
  it('shows the first example as published and corrected, and opens it', async () => {
    const fetchMock = mockFetch(200, misleadingResponse)
    render(<App />)
    const open = screen.getByRole('button', {
      name: 'Open this example: Revenue grew 7% this year',
    })
    expect(within(open).getByRole('img', { name: 'Example as published' })).toBeInTheDocument()
    expect(within(open).getByRole('img', { name: 'Example corrected' })).toBeInTheDocument()
    await userEvent.click(open)
    expect(await screen.findByRole('list', { name: 'Issues' })).toBeInTheDocument()
    expect(JSON.parse(analyzeCall(fetchMock)[1].body as string)).toMatchObject({
      vega_lite: { title: 'Revenue grew 7% this year' },
    })
  })

  it('has no arrow in the call to action', () => {
    render(<App />)
    const cta = screen.getByRole('button', { name: 'Check a misleading chart' })
    expect(cta.querySelector('svg')).toBeNull()
  })
})

describe('Notes', () => {
  it('numbers each note and pairs the number with its title', async () => {
    mockFetch(200, misleadingResponse)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Analyze' }))
    const issues = await screen.findByRole('list', { name: 'Issues' })
    expect(within(issues).getByRole('heading', { level: 3 })).toHaveTextContent(
      "Note 1: Bar chart y-axis doesn't start at zero",
    )
    // Each note carries its own share of the score; there's no separate breakdown list.
    expect(within(issues).getByText(/92 pts/)).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Score breakdown' })).not.toBeInTheDocument()
    const notes = screen.getByRole('complementary', { name: "Editor's notes" })
    // The what-if controls sit beside the chart, where their effect is visible.
    expect(within(notes).getByRole('heading', { name: 'Adjust the chart' })).toBeInTheDocument()
  })
})
