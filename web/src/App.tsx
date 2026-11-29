import { LoaderCircle } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { ChartComparison } from '@/components/chart-comparison'
import { ExampleGallery } from '@/components/example-gallery'
import { HeroPair } from '@/components/hero-pair'
import { IssueList } from '@/components/issue-list'
import { Masthead } from '@/components/masthead'
import { ScoreSummary } from '@/components/score-summary'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import type { ChartMarker } from '@/components/vega-chart'
import { WhatIfPanel } from '@/components/what-if-panel'
import {
  EXAMPLES,
  type Example,
  MATPLOTLIB_EXAMPLES,
  type MatplotlibExample,
  exampleText,
} from '@/examples'
import hero from '@/examples/hero.json'
import { useDebounced } from '@/hooks/use-debounced'
import { useStickyWhenFits } from '@/hooks/use-sticky-when-fits'
import {
  type AnalyzeResponse,
  ApiError,
  type ChartInput,
  type RuleSummary,
  type SettingOverrides,
  analyze,
  fetchRules,
  warmUp,
} from '@/lib/api'
import { cn } from '@/lib/utils'
import { NO_EDITS, type SpecEdits, applyEdits, describeSpec, hasEdits } from '@/lib/what-if'

type Language = 'vega-lite' | 'matplotlib'

type Status =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'error'; message: string; path?: string }
  | { kind: 'done'; result: AnalyzeResponse; language: Language }

interface WhatIf {
  edits: SpecEdits
  settings: SettingOverrides
}

/** The latest what-if analysis, tagged with the inputs it answers. */
interface Live {
  key: WhatIf
  result: AnalyzeResponse | null
  error: string | null
}

export const WHAT_IF_DELAY_MS = 350
/** After this long, a request is probably waiting for a sleeping server to wake. */
export const SLOW_REQUEST_MS = 4000

function parseSpec(text: string): Record<string, unknown> {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch (error) {
    throw new ApiError(`Invalid JSON: ${(error as Error).message}`, 'json')
  }
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    throw new ApiError(
      'Expected a Vega-Lite spec object, like { "mark": ..., "data": ... }',
      'json',
    )
  }
  return parsed as Record<string, unknown>
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiError && error.path) return `${error.message} (at ${error.path})`
  return error instanceof Error ? error.message : String(error)
}

const firstExample = EXAMPLES[0]
const firstMatplotlib = MATPLOTLIB_EXAMPLES[0]

function toInput(language: Language, text: string): ChartInput {
  return language === 'matplotlib' ? { matplotlib: text } : { vega_lite: parseSpec(text) }
}

export default function App() {
  const [language, setLanguage] = useState<Language>('vega-lite')
  const [vlText, setVlText] = useState(firstExample ? exampleText(firstExample) : '')
  const [mplText, setMplText] = useState(firstMatplotlib?.code ?? '')
  const text = language === 'matplotlib' ? mplText : vlText
  const setText = language === 'matplotlib' ? setMplText : setVlText
  const [activeExample, setActiveExample] = useState<string | null>(null)
  const results = useRef<HTMLDivElement>(null)
  const figureRef = useRef<HTMLElement>(null)
  const verdictRef = useRef<HTMLDivElement>(null)
  const stickyBlocks = useMemo(() => [figureRef, verdictRef], [])
  const scrollToResults = useRef(false)
  const [status, setStatus] = useState<Status>({ kind: 'idle' })
  const [selectedIssue, setSelectedIssue] = useState<string | null>(null)
  const [edits, setEdits] = useState<SpecEdits>(NO_EDITS)
  const [settings, setSettings] = useState<SettingOverrides>({})
  const [live, setLive] = useState<Live | null>(null)
  const [rules, setRules] = useState<RuleSummary[] | null>(null)
  const [rulesError, setRulesError] = useState<string | null>(null)
  const inFlight = useRef<AbortController | null>(null)

  const [slow, setSlow] = useState(false)
  const base = status.kind === 'done' ? status.result : null

  useEffect(() => {
    warmUp()
  }, [])

  useEffect(() => {
    if (status.kind !== 'loading') return
    const timer = setTimeout(() => {
      setSlow(true)
    }, SLOW_REQUEST_MS)
    return () => {
      clearTimeout(timer)
      setSlow(false)
    }
  }, [status.kind])
  const whatIf = useMemo<WhatIf>(() => ({ edits, settings }), [edits, settings])
  const debounced = useDebounced(whatIf, WHAT_IF_DELAY_MS)
  const active = hasEdits(edits) || Object.keys(settings).length > 0

  const run = useCallback(async (input: () => ChartInput, language: Language) => {
    inFlight.current?.abort()
    const controller = new AbortController()
    inFlight.current = controller
    setStatus({ kind: 'loading' })
    try {
      const result = await analyze(input(), controller.signal)
      setSelectedIssue(null)
      setEdits(NO_EDITS)
      setSettings({})
      setLive(null)
      setStatus({ kind: 'done', result, language })
    } catch (error) {
      if (controller.signal.aborted) return
      if (error instanceof ApiError) {
        setStatus({ kind: 'error', message: error.message, path: error.path || undefined })
      } else {
        setStatus({ kind: 'error', message: String(error) })
      }
    }
  }, [])

  // Live what-if: re-analyze the edited chart once the controls settle.
  useEffect(() => {
    if (!base) return
    if (!hasEdits(debounced.edits) && Object.keys(debounced.settings).length === 0) return
    const controller = new AbortController()
    const edited = applyEdits(base.original_vega_lite, debounced.edits)
    analyze({ vega_lite: edited }, controller.signal, debounced.settings).then(
      (result) => {
        setLive({ key: debounced, result, error: null })
      },
      (error: unknown) => {
        if (controller.signal.aborted) return
        setLive((prev) => ({
          key: debounced,
          result: prev?.result ?? null,
          error: errorMessage(error),
        }))
      },
    )
    return () => {
      controller.abort()
    }
  }, [base, debounced])

  // Rules give the landing page its count and the what-if panel its settings.
  useEffect(() => {
    if (rules || rulesError) return
    const controller = new AbortController()
    fetchRules(controller.signal).then(setRules, (error: unknown) => {
      if (!controller.signal.aborted) {
        setRulesError(`Couldn't load rule settings: ${errorMessage(error)}`)
      }
    })
    return () => {
      controller.abort()
    }
  }, [rules, rulesError])

  useEffect(() => {
    if (status.kind !== 'done' || !scrollToResults.current) return
    scrollToResults.current = false
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    results.current?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' })
  }, [status])

  const loadExample = useCallback(
    (example: Example) => {
      const spec = exampleText(example)
      setLanguage('vega-lite')
      setVlText(spec)
      setActiveExample(example.id)
      scrollToResults.current = true
      void run(() => toInput('vega-lite', spec), 'vega-lite')
    },
    [run],
  )

  const loadMatplotlib = useCallback(
    (example: MatplotlibExample) => {
      setLanguage('matplotlib')
      setMplText(example.code)
      setActiveExample(example.id)
      scrollToResults.current = true
      void run(() => toInput('matplotlib', example.code), 'matplotlib')
    },
    [run],
  )

  useEffect(() => {
    if (!selectedIssue) return
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') setSelectedIssue(null)
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
    }
  }, [selectedIssue])

  const shown = active ? (live?.result ?? base) : base
  // On desktop, the chart and the verdict stay in view while the notes and controls scroll.
  const sticky = useStickyWhenFits(stickyBlocks, shown)
  const report = shown?.report
  const updating = active && live?.key !== whatIf
  const highlight = report?.issues.find((issue) => issue.id === selectedIssue)?.regions
  const facts = useMemo(() => (base ? describeSpec(base.original_vega_lite) : null), [base])
  const markers = useMemo<ChartMarker[]>(
    () =>
      (report?.issues ?? []).map((issue, i) => ({
        number: i + 1,
        regions: issue.regions,
        active: issue.id === selectedIssue,
      })),
    [report, selectedIssue],
  )
  const ruleCount = rules?.length
  const chartTitle = shown ? titleOf(shown.original_vega_lite) : null
  const rows = shown ? rowCount(shown.original_vega_lite) : 0
  const inputLabel =
    status.kind === 'done' && status.language === 'matplotlib'
      ? 'matplotlib code, read without running it'
      : 'Vega-Lite spec'
  const startHere = firstExample
  const heroExample = EXAMPLES.find((example) => example.id === hero.example_id)

  return (
    <div className="flex min-h-svh flex-col bg-paper text-ink">
      <a
        href="#main"
        className="sr-only z-50 bg-paper px-3 py-2 text-sm focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <Masthead />

      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 sm:px-6">
        <section
          className="grid items-center gap-x-12 gap-y-12 py-16 lg:grid-cols-[minmax(0,1fr)_auto]"
          aria-labelledby="headline"
        >
          <div className="max-w-2xl space-y-6">
            <p className="kicker text-issue">Fact check your charts</p>
            <h1
              id="headline"
              className="font-serif text-[2.25rem] leading-[1.08] font-semibold tracking-tight text-balance sm:text-[2.75rem]"
            >
              Does this chart show what the data says?
            </h1>
            <p className="max-w-2xl text-lg text-pretty text-ink-2">
              ChartLint checks a chart for{' '}
              {ruleCount !== undefined
                ? `${String(ruleCount)} common distortions`
                : 'common distortions'}
              , explains each one, and draws a corrected version you can compare with the original.
            </p>
            {startHere && (
              <Button
                size="lg"
                className="h-11 gap-2 rounded-sm px-5 text-base"
                onClick={() => {
                  loadExample(startHere)
                }}
              >
                Check a misleading chart
              </Button>
            )}
          </div>
          {heroExample && (
            <HeroPair
              onOpen={() => {
                loadExample(heroExample)
              }}
            />
          )}
        </section>

        <ExampleGallery
          examples={EXAMPLES}
          matplotlibExamples={MATPLOTLIB_EXAMPLES}
          activeId={activeExample}
          onLoad={loadExample}
          onLoadMatplotlib={loadMatplotlib}
        />

        {status.kind === 'loading' && slow && (
          <div
            role="status"
            className="mt-12 flex items-start gap-3 border-l-2 border-ink py-1 pl-4"
          >
            <LoaderCircle aria-hidden className="mt-1 size-4 shrink-0 animate-spin text-ink-2" />
            <p>
              <span className="font-semibold">Waking up the server…</span>{' '}
              <span className="text-ink-2">
                The free server sleeps when nobody's using it. The first analysis can take up to a
                minute; after that it's quick.
              </span>
            </p>
          </div>
        )}

        {shown && report && (
          <article
            ref={results}
            aria-label="Fact check"
            className="mt-16 scroll-mt-6 border-t-2 border-ink pt-12"
          >
            <div className="grid items-start gap-x-12 gap-y-12 lg:grid-cols-[minmax(0,62fr)_minmax(0,38fr)]">
              <figure
                ref={figureRef}
                data-sticky={sticky || undefined}
                className={cn('min-w-0 space-y-6', sticky && 'sticky top-6')}
              >
                <div>
                  <h2 className="font-serif text-[1.75rem] leading-tight font-semibold tracking-tight text-balance">
                    {chartTitle ?? 'Untitled chart'}
                  </h2>
                </div>
                <ChartComparison
                  original={shown.original_vega_lite}
                  corrected={shown.corrected_vega_lite ?? null}
                  highlight={highlight}
                  markers={markers}
                />
                <figcaption className="border-t border-rule pt-3 text-sm text-ink-3">
                  Drawn from a {inputLabel} with {rows} {rows === 1 ? 'row' : 'rows'} of data.
                  {report.notices.map((notice, i) => (
                    <span key={`${notice.code}-${String(i)}`} className="block">
                      {notice.message}
                    </span>
                  ))}
                </figcaption>
              </figure>

              <aside className="min-w-0 space-y-6" aria-label="Editor's notes">
                <div
                  ref={verdictRef}
                  data-sticky={sticky || undefined}
                  className={cn(
                    sticky && 'sticky top-0 z-10 border-b border-rule bg-paper pt-6 pb-4',
                  )}
                >
                  <ScoreSummary
                    score={report.score}
                    issues={report.issues}
                    baseline={active && base ? base.report.score.score : undefined}
                  />
                </div>
                <div className="space-y-3">
                  <div>
                    <h2 className="font-serif text-xl font-semibold">Editor's notes</h2>
                    {report.issues.length > 0 && (
                      <p className="text-sm text-ink-2">Select a note to mark it on the chart.</p>
                    )}
                  </div>
                  <IssueList
                    issues={report.issues}
                    fixes={report.fixes}
                    unfixed={report.unfixed}
                    contributions={report.score.contributions}
                    selectedId={selectedIssue}
                    onSelect={setSelectedIssue}
                  />
                </div>
                <section className="space-y-3 border-t border-rule pt-6" aria-labelledby="adjust">
                  <h2 id="adjust" className="font-serif text-xl font-semibold">
                    Adjust the chart
                  </h2>
                  {facts && (
                    <WhatIfPanel
                      facts={facts}
                      edits={edits}
                      onEditsChange={setEdits}
                      rules={rules}
                      rulesError={rulesError}
                      settings={settings}
                      onSettingsChange={setSettings}
                      updating={updating}
                      error={active ? (live?.error ?? null) : null}
                      onReset={() => {
                        setEdits(NO_EDITS)
                        setSettings({})
                      }}
                    />
                  )}
                </section>
              </aside>
            </div>
          </article>
        )}

        <section aria-labelledby="own-chart" className="mt-16 mb-16 border-t-2 border-ink pt-12">
          <h2 id="own-chart" className="font-serif text-[1.75rem] font-semibold tracking-tight">
            Check your own chart
          </h2>
          <p className="mt-1 text-ink-2">
            Paste a Vega-Lite spec or matplotlib code. The verdict, notes and chart controls appear
            above, next to the chart.
          </p>
          <div className="mt-6 max-w-3xl">
            <div className="min-w-0 space-y-4">
              <div
                role="group"
                aria-label="Input format"
                className="flex gap-5 border-b border-rule"
              >
                {(['vega-lite', 'matplotlib'] as const).map((value) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={language === value}
                    className={cn(
                      '-mb-px border-b-2 pb-2 text-sm transition-colors',
                      language === value
                        ? 'border-ink font-semibold text-ink'
                        : 'border-transparent text-ink-2 hover:text-ink',
                    )}
                    onClick={() => {
                      setLanguage(value)
                    }}
                  >
                    {value === 'vega-lite' ? 'Vega-Lite' : 'matplotlib'}
                  </button>
                ))}
              </div>
              <p className="text-sm text-ink-2">
                {language === 'matplotlib'
                  ? 'matplotlib code is read without running it, so only literal data and common calls work.'
                  : 'A Vega-Lite spec with inline data.'}{' '}
                Press Ctrl+Enter to check.
              </p>
              <Textarea
                aria-label={language === 'matplotlib' ? 'matplotlib code' : 'Vega-Lite JSON'}
                spellCheck={false}
                className="h-80 resize-y rounded-sm border-rule bg-surface font-mono text-[0.8rem] leading-relaxed"
                value={text}
                onChange={(event) => {
                  setText(event.target.value)
                  setActiveExample(null)
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
                    event.preventDefault()
                    void run(() => toInput(language, text), language)
                  }
                }}
              />
              {language === 'matplotlib' && (
                <p className="text-sm text-ink-2">
                  Computed data, loops or other libraries? Run{' '}
                  <code className="bg-surface px-1 py-0.5 font-mono text-[0.8rem]">
                    chartlint check script.py
                  </code>{' '}
                  on your machine instead. It runs the script and inspects the real figures.
                </p>
              )}
              {status.kind === 'error' && (
                <div role="alert" className="border-l-2 border-issue py-1 pl-4">
                  <p className="font-semibold text-issue">{status.message}</p>
                  {status.path && (
                    <p className="mt-1 font-mono text-[0.8rem] text-ink-2">at {status.path}</p>
                  )}
                </div>
              )}
              <Button
                onClick={() => void run(() => toInput(language, text), language)}
                disabled={status.kind === 'loading'}
                className="h-10 rounded-sm px-5"
              >
                {status.kind === 'loading' && <LoaderCircle aria-hidden className="animate-spin" />}
                Analyze
              </Button>
            </div>
          </div>
        </section>
      </main>

      <footer id="how" className="border-t-2 border-ink">
        <div className="mx-auto grid max-w-6xl gap-6 px-4 py-12 text-sm text-ink-2 sm:grid-cols-3 sm:px-6">
          <div className="space-y-1">
            <h2 className="font-semibold text-ink">How it works</h2>
            <p>
              Each chart is read into one typed description. Rules check it for distortions, each
              fix is re-checked, and the corrected chart is drawn from the fixed description.
            </p>
          </div>
          <div className="space-y-1">
            <h2 className="font-semibold text-ink">What it doesn't do</h2>
            <p>
              ChartLint checks how data is drawn. It can't tell whether the data itself is right, so
              "no issues found" never means "true".
            </p>
          </div>
          <div className="space-y-1">
            <h2 className="font-semibold text-ink">Colophon</h2>
            <p>
              Nothing you paste is stored. Built with FastAPI, Pydantic, React and Vega-Lite. Set in
              Newsreader and Source Sans 3. MIT licensed.
            </p>
          </div>
        </div>
      </footer>
    </div>
  )
}

function titleOf(spec: Record<string, unknown>): string | null {
  const title = spec.title
  if (typeof title === 'string') return title
  if (typeof title === 'object' && title !== null && 'text' in title) {
    const text = title.text
    return typeof text === 'string' ? text : null
  }
  return null
}

function rowCount(spec: Record<string, unknown>): number {
  const data = spec.data
  if (typeof data !== 'object' || data === null || !('values' in data)) return 0
  const values = data.values
  return Array.isArray(values) ? values.length : 0
}
