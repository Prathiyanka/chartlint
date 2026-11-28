import { ChevronRight, LoaderCircle, RotateCcw } from 'lucide-react'
import { useId } from 'react'

import { Button } from '@/components/ui/button'
import type { RuleSummary, SettingInfo, SettingOverrides } from '@/lib/api'
import { cn } from '@/lib/utils'
import {
  CARTESIAN_MARKS,
  type CartesianMark,
  type SpecEdits,
  type SpecFacts,
  niceStep,
} from '@/lib/what-if'

type JsonValue = SettingOverrides[string][string]

interface WhatIfPanelProps {
  facts: SpecFacts
  edits: SpecEdits
  onEditsChange: (edits: SpecEdits) => void
  rules: RuleSummary[] | null
  rulesError: string | null
  settings: SettingOverrides
  onSettingsChange: (settings: SettingOverrides) => void
  updating: boolean
  error: string | null
  onReset: () => void
}

const MARK_LABELS: Record<CartesianMark, string> = {
  bar: 'Bar',
  line: 'Line',
  area: 'Area',
  point: 'Dots',
}

const fieldClass =
  'h-8 rounded-md border border-input bg-transparent px-2 text-sm tabular-nums shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30'
const rangeClass = 'h-1.5 w-full cursor-pointer accent-primary'

/** Spec edits and rule thresholds that re-run the analysis live. */
export function WhatIfPanel({
  facts,
  edits,
  onEditsChange,
  rules,
  rulesError,
  settings,
  onSettingsChange,
  updating,
  error,
  onReset,
}: WhatIfPanelProps) {
  const changed = edits.yStart !== null || edits.mark !== null || Object.keys(settings).length > 0
  const tunable = rules?.filter((rule) => rule.settings.length > 0) ?? []

  return (
    <div className="space-y-6">
      <div className="flex min-h-7 items-center justify-between gap-3">
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground" aria-live="polite">
          {updating ? (
            <>
              <LoaderCircle className="size-3.5 animate-spin" />
              Re-analyzing…
            </>
          ) : changed ? (
            'Showing the edited chart.'
          ) : (
            'Change anything below to re-analyze live.'
          )}
        </p>
        <Button variant="ghost" size="xs" disabled={!changed} onClick={onReset}>
          <RotateCcw />
          Reset
        </Button>
      </div>

      {error && (
        <p role="alert" className="rounded-md bg-destructive/10 p-2.5 text-xs text-destructive">
          {error}
        </p>
      )}

      <section className="space-y-4" aria-labelledby="what-if-chart">
        <h3 id="what-if-chart" className="text-xs font-medium text-muted-foreground uppercase">
          Chart
        </h3>
        {facts.y ? (
          <YStartControl
            y={facts.y}
            value={edits.yStart}
            onChange={(yStart) => {
              onEditsChange({ ...edits, yStart })
            }}
          />
        ) : (
          <p className="text-sm text-muted-foreground">This chart has no quantitative y-axis.</p>
        )}
        <MarkControl
          facts={facts}
          value={edits.mark}
          onChange={(mark) => {
            onEditsChange({ ...edits, mark })
          }}
        />
      </section>

      <section className="space-y-2" aria-labelledby="what-if-rules">
        <h3 id="what-if-rules" className="text-xs font-medium text-muted-foreground uppercase">
          Rule thresholds
        </h3>
        {rulesError && <p className="text-sm text-muted-foreground">{rulesError}</p>}
        {!rules && !rulesError && <p className="text-sm text-muted-foreground">Loading rules…</p>}
        <div className="divide-y rounded-lg border">
          {tunable.map((rule) => (
            <RuleSettings
              key={rule.id}
              rule={rule}
              overrides={settings[rule.id] ?? {}}
              onChange={(overrides) => {
                const rest = Object.fromEntries(
                  Object.entries(settings).filter(([id]) => id !== rule.id),
                )
                onSettingsChange(
                  Object.keys(overrides).length > 0 ? { ...rest, [rule.id]: overrides } : rest,
                )
              }}
            />
          ))}
        </div>
      </section>
    </div>
  )
}

function YStartControl({
  y,
  value,
  onChange,
}: {
  y: NonNullable<SpecFacts['y']>
  value: number | null
  onChange: (value: number | null) => void
}) {
  const id = useId()
  const lo = Math.min(0, y.min, y.start)
  const hi = Math.max(y.max, y.start)
  const step = niceStep(hi - lo)
  const current = value ?? y.start
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-3">
        <label htmlFor={id} className="text-sm font-medium">
          Y-axis starts at{' '}
          <span className="font-normal text-muted-foreground">(originally {y.start})</span>
        </label>
        <div className="flex items-center gap-1.5">
          {value !== null && (
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="Use the original y-axis start"
              onClick={() => {
                onChange(null)
              }}
            >
              <RotateCcw />
            </Button>
          )}
          <input
            type="number"
            aria-label="Y-axis start value"
            className={cn(fieldClass, 'w-24 text-right')}
            step={step}
            value={current}
            onChange={(event) => {
              const next = event.target.valueAsNumber
              if (Number.isFinite(next)) onChange(next)
            }}
          />
        </div>
      </div>
      <input
        id={id}
        type="range"
        className={rangeClass}
        min={lo}
        max={hi}
        step={step}
        value={current}
        onChange={(event) => {
          onChange(event.target.valueAsNumber)
        }}
      />
      <div className="flex justify-between text-[0.7rem] text-muted-foreground tabular-nums">
        <span>{lo}</span>
        <span>{hi}</span>
      </div>
    </div>
  )
}

function MarkControl({
  facts,
  value,
  onChange,
}: {
  facts: SpecFacts
  value: CartesianMark | null
  onChange: (value: CartesianMark | null) => void
}) {
  const id = useId()
  return (
    <div className="flex items-center justify-between gap-3">
      <label htmlFor={id} className="text-sm font-medium">
        Chart type
      </label>
      <select
        id={id}
        className={cn(fieldClass, 'w-40')}
        disabled={!facts.cartesian}
        value={value ?? ''}
        onChange={(event) => {
          const next = event.target.value
          onChange(next === '' ? null : (next as CartesianMark))
        }}
      >
        <option value="">
          {facts.cartesian ? `Original (${facts.mark ?? 'mixed'})` : 'Pie (fixed)'}
        </option>
        {CARTESIAN_MARKS.filter((mark) => mark !== facts.mark).map((mark) => (
          <option key={mark} value={mark}>
            {MARK_LABELS[mark]}
          </option>
        ))}
      </select>
    </div>
  )
}

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

function RuleSettings({
  rule,
  overrides,
  onChange,
}: {
  rule: RuleSummary
  overrides: Record<string, JsonValue>
  onChange: (overrides: Record<string, JsonValue>) => void
}) {
  const count = Object.keys(overrides).length
  return (
    <details className="group/rule">
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-lg px-3 py-2.5 text-sm outline-none select-none hover:bg-muted/50 focus-visible:ring-3 focus-visible:ring-ring/50 [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-3.5 text-muted-foreground transition-transform group-open/rule:rotate-90" />
        <span className="font-medium">{rule.title}</span>
        {count > 0 && (
          <span className="ml-auto rounded-full bg-highlight/15 px-1.5 text-[0.7rem] font-medium text-highlight tabular-nums">
            {count} changed
          </span>
        )}
      </summary>
      <div className="space-y-4 px-3 pt-1 pb-4">
        {rule.settings.map((info) => (
          <SettingControl
            key={info.name}
            info={info}
            value={info.name in overrides ? overrides[info.name] : info.default}
            onChange={(value) => {
              const rest = Object.fromEntries(
                Object.entries(overrides).filter(([name]) => name !== info.name),
              )
              onChange(same(value, info.default) ? rest : { ...rest, [info.name]: value })
            }}
          />
        ))}
      </div>
    </details>
  )
}

function SettingControl({
  info,
  value,
  onChange,
}: {
  info: SettingInfo
  value: JsonValue
  onChange: (value: JsonValue) => void
}) {
  const id = useId()
  const label = (
    <label htmlFor={id} className="text-sm">
      {info.label}
    </label>
  )
  const help = <p className="text-xs text-pretty text-muted-foreground">{info.description}</p>

  if (info.kind === 'boolean') {
    return (
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <input
            id={id}
            type="checkbox"
            className="size-4 accent-primary"
            checked={value === true}
            onChange={(event) => {
              onChange(event.target.checked)
            }}
          />
          {label}
        </div>
        {help}
      </div>
    )
  }

  if (info.kind === 'string-list') {
    const words = Array.isArray(value) ? value.map(String) : []
    return (
      <div className="space-y-1.5">
        {label}
        <input
          id={id}
          type="text"
          className={cn(fieldClass, 'w-full')}
          defaultValue={words.join(', ')}
          key={words.join(',')}
          onBlur={(event) => {
            onChange(
              event.target.value
                .split(',')
                .map((word) => word.trim())
                .filter(Boolean),
            )
          }}
          onKeyDown={(event) => {
            if (event.key === 'Enter') event.currentTarget.blur()
          }}
        />
        {help}
      </div>
    )
  }

  const min = info.minimum ?? 0
  const max = info.maximum ?? Math.max(1, Number(info.default) * 2)
  const step = info.kind === 'integer' ? 1 : niceStep(max - min)
  const lo = info.exclusive_minimum ? min + step : min
  const hi = info.exclusive_maximum ? max - step : max
  const number = typeof value === 'number' ? value : Number(info.default)
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-3">
        {label}
        <input
          type="number"
          aria-label={`${info.label} value`}
          className={cn(fieldClass, 'w-20 text-right')}
          min={lo}
          max={hi}
          step={step}
          value={number}
          onChange={(event) => {
            const next = event.target.valueAsNumber
            if (Number.isFinite(next)) onChange(next)
          }}
        />
      </div>
      <input
        id={id}
        type="range"
        className={rangeClass}
        min={lo}
        max={hi}
        step={step}
        value={number}
        onChange={(event) => {
          onChange(event.target.valueAsNumber)
        }}
      />
      {help}
    </div>
  )
}
