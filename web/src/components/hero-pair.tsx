import { VegaChart } from '@/components/vega-chart'
import hero from '@/examples/hero.json'
import type { Region } from '@/lib/regions'

/**
 * The first gallery example, as published and corrected, straight from the pipeline
 * (web/src/examples/hero.json, built by `python -m chartlint_api.hero`). The whole pair
 * is one button that opens that example.
 */
export function HeroPair({ onOpen }: { onOpen: () => void }) {
  const regions = hero.note.regions as Region[]
  const markers = [{ number: hero.note.number, regions, active: true }]
  return (
    <button
      type="button"
      aria-label={`Open this example: ${hero.title}`}
      className="group block w-full text-left"
      onClick={onOpen}
    >
      <span className="flex flex-col gap-6 sm:flex-row sm:gap-4">
        <span className="space-y-1">
          <span className="block text-sm font-semibold text-ink-2">As published</span>
          <VegaChart
            spec={hero.original}
            label="Example as published"
            markers={markers}
            hideTitle
          />
        </span>
        <span className="space-y-1">
          <span className="block text-sm font-semibold text-ink-2">Corrected</span>
          <VegaChart spec={hero.corrected} label="Example corrected" hideTitle />
        </span>
      </span>
      <span className="mt-3 block text-sm text-ink-2">
        <span className="font-serif text-base font-semibold text-issue">{hero.note.number}</span>{' '}
        {hero.note.title}.{' '}
        <span className="text-ink underline decoration-rule underline-offset-4 group-hover:decoration-ink">
          Open this example
        </span>
      </span>
    </button>
  )
}
