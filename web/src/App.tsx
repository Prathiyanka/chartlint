import { LoaderCircle, Play } from 'lucide-react'
import { useCallback, useRef, useState } from 'react'

import { IssueList } from '@/components/issue-list'
import { ScoreSummary } from '@/components/score-summary'
import { ThemeToggle } from '@/components/theme-toggle'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import { VegaChart } from '@/components/vega-chart'
import { EXAMPLES, exampleText } from '@/examples'
import { type AnalyzeResponse, ApiError, analyze } from '@/lib/api'
import { cn } from '@/lib/utils'

type Status =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'error'; message: string; path?: string }
  | { kind: 'done'; result: AnalyzeResponse }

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

const firstExample = EXAMPLES[0]

export default function App() {
  const [text, setText] = useState(firstExample ? exampleText(firstExample) : '')
  const [status, setStatus] = useState<Status>({ kind: 'idle' })
  const inFlight = useRef<AbortController | null>(null)

  const run = useCallback(async () => {
    inFlight.current?.abort()
    const controller = new AbortController()
    inFlight.current = controller
    setStatus({ kind: 'loading' })
    try {
      const result = await analyze(parseSpec(text), controller.signal)
      setStatus({ kind: 'done', result })
    } catch (error) {
      if (controller.signal.aborted) return
      if (error instanceof ApiError) {
        setStatus({ kind: 'error', message: error.message, path: error.path || undefined })
      } else {
        setStatus({ kind: 'error', message: String(error) })
      }
    }
  }, [text])

  const result = status.kind === 'done' ? status.result : null
  const report = result?.report

  return (
    <div className="flex min-h-svh flex-col">
      <header className="border-b">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4">
          <span className="text-sm font-semibold tracking-tight">ChartLint</span>
          <ThemeToggle />
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 space-y-6 px-4 py-8">
        <div className="max-w-2xl space-y-2">
          <h1 className="text-3xl font-semibold tracking-tight text-balance">
            Find out how a chart misleads, and see the honest version.
          </h1>
          <p className="text-pretty text-muted-foreground">
            Paste a Vega-Lite spec. ChartLint explains what's misleading about it and shows a
            corrected chart side by side.
          </p>
        </div>

        <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          <Card>
            <CardHeader>
              <CardTitle>Vega-Lite spec</CardTitle>
              <CardDescription>Inline data only. Press Ctrl+Enter to analyze.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex flex-wrap gap-2" role="group" aria-label="Examples">
                {EXAMPLES.map((example) => (
                  <Button
                    key={example.id}
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setText(exampleText(example))
                    }}
                  >
                    {example.label}
                  </Button>
                ))}
              </div>
              <Textarea
                aria-label="Vega-Lite JSON"
                spellCheck={false}
                className="h-80 resize-y font-mono text-xs leading-relaxed"
                value={text}
                onChange={(event) => {
                  setText(event.target.value)
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
                    event.preventDefault()
                    void run()
                  }
                }}
              />
              <Button
                onClick={() => void run()}
                disabled={status.kind === 'loading'}
                className="w-full sm:w-auto"
              >
                {status.kind === 'loading' ? <LoaderCircle className="animate-spin" /> : <Play />}
                Analyze
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Findings</CardTitle>
              {status.kind === 'idle' && (
                <CardDescription>Run an analysis to see issues and the score.</CardDescription>
              )}
            </CardHeader>
            <CardContent className="space-y-6">
              {status.kind === 'error' && (
                <div
                  role="alert"
                  className="rounded-md border border-destructive/30 bg-destructive/5 p-3 text-sm"
                >
                  <p className="font-medium text-destructive">{status.message}</p>
                  {status.path && (
                    <p className="mt-1 font-mono text-xs text-muted-foreground">at {status.path}</p>
                  )}
                </div>
              )}
              {report && (
                <>
                  <ScoreSummary score={report.score} issues={report.issues} />
                  <IssueList issues={report.issues} fixes={report.fixes} unfixed={report.unfixed} />
                  {report.notices.length > 0 && (
                    <ul className="space-y-1 border-t pt-4 text-xs text-muted-foreground">
                      {report.notices.map((notice, i) => (
                        <li key={`${notice.code}-${String(i)}`}>{notice.message}</li>
                      ))}
                    </ul>
                  )}
                </>
              )}
            </CardContent>
          </Card>
        </div>

        {result && (
          <div className="grid gap-6 md:grid-cols-2">
            <ChartCard title="Original" description="As the author drew it.">
              <VegaChart spec={result.original_vega_lite} label="Original chart" />
            </ChartCard>
            <ChartCard
              title="Corrected"
              description={
                result.corrected_vega_lite ? 'With every fix applied.' : 'Nothing to fix.'
              }
              muted={!result.corrected_vega_lite}
            >
              {result.corrected_vega_lite ? (
                <VegaChart spec={result.corrected_vega_lite} label="Corrected chart" />
              ) : (
                <p className="text-sm text-muted-foreground">
                  The original chart has no fixable issues.
                </p>
              )}
            </ChartCard>
          </div>
        )}
      </main>
    </div>
  )
}

function ChartCard({
  title,
  description,
  muted = false,
  children,
}: {
  title: string
  description: string
  muted?: boolean
  children: React.ReactNode
}) {
  return (
    <Card className={cn(muted && 'bg-muted/30')}>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  )
}
