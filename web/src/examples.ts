/** Built-in Vega-Lite examples for the input panel. */
export interface Example {
  id: string
  label: string
  spec: Record<string, unknown>
}

const quarters = [
  { quarter: 'Q1', revenue: 102 },
  { quarter: 'Q2', revenue: 104 },
  { quarter: 'Q3', revenue: 107 },
  { quarter: 'Q4', revenue: 109 },
]

export const EXAMPLES: Example[] = [
  {
    id: 'truncated',
    label: 'Truncated bars',
    spec: {
      title: 'Revenue grew 7% this year',
      data: { values: quarters },
      mark: 'bar',
      encoding: {
        x: { field: 'quarter', type: 'ordinal', title: 'Quarter' },
        y: {
          field: 'revenue',
          type: 'quantitative',
          title: 'Revenue ($M)',
          scale: { domain: [100, 110] },
        },
      },
    },
  },
  {
    id: 'honest',
    label: 'Honest bars',
    spec: {
      title: 'Revenue grew 7% this year',
      data: { values: quarters },
      mark: 'bar',
      encoding: {
        x: { field: 'quarter', type: 'ordinal', title: 'Quarter' },
        y: { field: 'revenue', type: 'quantitative', title: 'Revenue ($M)' },
      },
    },
  },
  {
    id: 'aggregated',
    label: 'Aggregated, zero: false',
    spec: {
      title: 'Sales by region',
      data: {
        values: [
          { region: 'North', sales: 41 },
          { region: 'North', sales: 39 },
          { region: 'South', sales: 37 },
          { region: 'South', sales: 38 },
          { region: 'East', sales: 42 },
          { region: 'East', sales: 40 },
        ],
      },
      mark: { type: 'bar', cornerRadiusTopLeft: 3, cornerRadiusTopRight: 3 },
      encoding: {
        x: { field: 'region', type: 'nominal' },
        y: { aggregate: 'sum', field: 'sales', scale: { zero: false } },
      },
    },
  },
]

export function exampleText(example: Example): string {
  return JSON.stringify(example.spec, null, 2)
}
