import type { Config } from 'vega-embed'

/**
 * A Vega-Lite config that makes charts look like part of the page: the page's fonts, ink
 * axes, hairline grids and slate marks, transparent background. Colors come from the CSS
 * custom properties in index.css, so light and dark stay in sync with the stylesheet;
 * the fallbacks only matter where styles aren't computed (tests).
 */
const FALLBACK = {
  light: {
    ink: '#1b1a18',
    'ink-2': '#5d5953',
    rule: '#ddd8cd',
    paper: '#faf8f3',
    mark: '#3e5468',
    'mark-2': '#a8762c',
    'mark-3': '#3f7a73',
    'mark-4': '#7a5a7f',
  },
  dark: {
    ink: '#ece8e0',
    'ink-2': '#a8a298',
    rule: '#34302b',
    paper: '#141312',
    mark: '#7f97ab',
    'mark-2': '#d8a95c',
    'mark-3': '#7fb8af',
    'mark-4': '#bf9bc3',
  },
}

type Token = keyof (typeof FALLBACK)['light']

function token(name: Token, dark: boolean): string {
  const value =
    typeof window === 'undefined'
      ? ''
      : getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim()
  return value || FALLBACK[dark ? 'dark' : 'light'][name]
}

/** Reserved y-axis width; fits 5-digit labels ("45,000") plus the axis title. */
export const PLOT_ALIGN_PX = 68

const SANS = "'Source Sans 3 Variable', 'Segoe UI', system-ui, sans-serif"

export function vegaConfig(dark: boolean): Config {
  const ink = token('ink', dark)
  const ink2 = token('ink-2', dark)
  const rule = token('rule', dark)
  const mark = token('mark', dark)
  const axis = {
    labelFont: SANS,
    titleFont: SANS,
    labelFontSize: 12,
    titleFontSize: 12,
    titleFontWeight: 600 as const,
    labelColor: ink2,
    titleColor: ink2,
    domainColor: ink,
    tickColor: rule,
    gridColor: rule,
    gridWidth: 1,
    labelPadding: 4,
    titlePadding: 8,
  }
  return {
    background: 'transparent',
    font: SANS,
    view: { stroke: null },
    axis,
    // A fixed minimum width for y-axis labels and title, so the chart as published and the
    // corrected chart start their plots at the same x even when their labels differ
    // (hidden vs shown, "95" vs "45,000"). The slider then compares aligned plots.
    axisY: { minExtent: PLOT_ALIGN_PX },
    legend: {
      labelFont: SANS,
      titleFont: SANS,
      labelColor: ink2,
      titleColor: ink2,
      labelFontSize: 12,
      titleFontSize: 12,
      titleFontWeight: 600 as const,
      symbolStrokeWidth: 0,
    },
    title: {
      font: SANS,
      color: ink,
      fontSize: 14,
      fontWeight: 600 as const,
      anchor: 'start' as const,
    },
    range: {
      category: [mark, token('mark-2', dark), token('mark-3', dark), token('mark-4', dark), ink2],
    },
    mark: { color: mark },
    bar: { color: mark },
    line: { color: mark, strokeWidth: 2 },
    point: { color: mark, filled: true },
    area: { color: mark, opacity: 0.85 },
    arc: { stroke: token('paper', dark), strokeWidth: 1 },
  }
}
