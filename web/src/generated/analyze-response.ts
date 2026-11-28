/* Generated from schemas/analyze-response.schema.json by scripts/gen-types.mjs. Do not edit. */

export type Severity = 'info' | 'low' | 'medium' | 'high'
export type JsonValue = unknown
/**
 * Order of values *as they appear in the rows* (non-null values only).
 */
export type Monotonic = 'increasing' | 'decreasing' | 'constant' | 'none'
export type MarkType = 'bar' | 'line' | 'area' | 'point' | 'arc' | 'rect'
export type FieldType = 'quantitative' | 'temporal' | 'ordinal' | 'nominal'
export type ScaleType = 'linear' | 'log' | 'sqrt' | 'time' | 'band' | 'point'
export type SourceKind = 'vega-lite' | 'matplotlib' | 'plotly' | 'image' | 'recommender' | 'manual'
export type ValueSource = 'explicit' | 'default' | 'inferred' | 'estimated' | 'fixed'
/**
 * Why a fixable issue has no fix in the report.
 */
export type UnfixedReason = 'declined' | 'ineffective' | 'conflict' | 'round-limit' | 'stopped'

export interface AnalyzeResponse {
  report: AnalysisReport
  /**
   * The parsed chart, compiled back to Vega-Lite for side-by-side rendering.
   */
  original_vega_lite: {
    [k: string]: JsonValue
  }
  /**
   * The corrected chart, or null when nothing needed fixing.
   */
  corrected_vega_lite: {
    [k: string]: JsonValue
  } | null
}
export interface AnalysisReport {
  spec_version: '0.1'
  issues: Issue[]
  corrected: ChartSpec | null
  fixes: AppliedFix[]
  unfixed: UnfixedIssue[]
  notices: Notice[]
  score: ScoreBreakdown
}
export interface Issue {
  id: string
  rule_id: string
  analyzer: string
  strength: number
  confidence: number
  title: string
  explanation: string
  evidence: {
    [k: string]: number | string | boolean
  }
  regions: (AxisRegion | DataRangeRegion | MarksRegion | ChartPartRegion | ImageBoxRegion)[]
  fixable: boolean
  severity: Severity
}
export interface AxisRegion {
  kind: 'axis'
  layer: number
  channel: 'x' | 'y'
}
/**
 * A band in data units, e.g. the hidden 0 to 95 strip below a truncated axis.
 */
export interface DataRangeRegion {
  kind: 'data_range'
  layer: number
  channel: 'x' | 'y'
  start: number
  end: number
}
/**
 * Specific marks, addressed by row index into the dataset.
 */
export interface MarksRegion {
  kind: 'marks'
  layer: number
  /**
   * @minItems 1
   */
  rows: [number, ...number[]]
}
export interface ChartPartRegion {
  kind: 'chart'
  part: 'whole' | 'plot' | 'title' | 'legend'
}
/**
 * Reserved for Stage 2 image input. Coordinates normalized to the 0 to 1 range.
 */
export interface ImageBoxRegion {
  kind: 'image_box'
  x0: number
  y0: number
  x1: number
  y1: number
}
export interface ChartSpec {
  vl_passthrough: {
    [k: string]: JsonValue
  }
  spec_version: '0.1'
  title: string | null
  description: string | null
  data: Dataset
  /**
   * @minItems 1
   */
  layers: [Layer, ...Layer[]]
  resolve: Resolve
  size: Size
  meta: SpecMeta
  vl_unmodeled_layers: {
    [k: string]: JsonValue
  }[]
}
/**
 * Inline, columnar data. All columns have the same length.
 */
export interface Dataset {
  columns: {
    [k: string]: (string | number | boolean | null)[]
  }
  sample: DataSample | null
}
/**
 * Present only when the columns are a sample. Holds the full-data facts.
 */
export interface DataSample {
  original_rows: number
  method: 'systematic'
  stats: {
    [k: string]: ColumnStats
  }
}
export interface ColumnStats {
  count: number
  nulls: number
  distinct: number
  numeric: NumericStats | null
  temporal: TemporalStats | null
}
export interface NumericStats {
  min: number
  max: number
  sum: number
  monotonic: Monotonic
  min_gap: number | null
  max_gap: number | null
  integers: boolean
}
export interface TemporalStats {
  min: string
  max: string
  min_ms: number
  max_ms: number
  min_gap_ms: number | null
  max_gap_ms: number | null
  monotonic: Monotonic
}
export interface Layer {
  vl_passthrough: {
    [k: string]: JsonValue
  }
  mark: Mark
  encoding: Encoding
  name: string | null
}
export interface Mark {
  vl_passthrough: {
    [k: string]: JsonValue
  }
  type: MarkType
  color: string | null
  inner_radius: number | null
  effects: Effects
}
/**
 * Visual effects outside Vega-Lite's vocabulary. Kept because they mislead.
 */
export interface Effects {
  three_d: boolean
  tilt_degrees: number | null
}
/**
 * Unmodeled channels (tooltip, opacity, detail, ...) go in ``vl_passthrough``.
 */
export interface Encoding {
  vl_passthrough: {
    [k: string]: JsonValue
  }
  x: FieldEncoding | null
  y: FieldEncoding | null
  color: FieldEncoding | null
  size: SizeEncoding | null
  theta: FieldEncoding | null
}
export interface FieldEncoding {
  vl_passthrough: {
    [k: string]: JsonValue
  }
  field: string
  type: FieldType
  aggregate: ('sum' | 'mean' | 'median' | 'count' | 'min' | 'max') | null
  scale: Scale
  axis: Axis | null
  legend: Legend | null
}
export interface Scale {
  vl_passthrough: {
    [k: string]: JsonValue
  }
  type: ScaleType | null
  domain: [unknown, unknown] | null
  categories: string[] | null
  zero: boolean | null
  reverse: boolean
  range: string[] | null
}
export interface Axis {
  vl_passthrough: {
    [k: string]: JsonValue
  }
  title: string | null
  orient: ('left' | 'right' | 'top' | 'bottom') | null
  labels: boolean
  ticks: boolean
  grid: boolean
}
export interface Legend {
  vl_passthrough: {
    [k: string]: JsonValue
  }
  title: string | null
  visible: boolean
}
export interface SizeEncoding {
  vl_passthrough: {
    [k: string]: JsonValue
  }
  field: string
  type: FieldType
  aggregate: ('sum' | 'mean' | 'median' | 'count' | 'min' | 'max') | null
  scale: Scale
  axis: Axis | null
  legend: Legend | null
  mapping: 'area' | 'radius' | 'length'
}
/**
 * How layers share scales. A dual y-axis is ``y="independent"``.
 */
export interface Resolve {
  x: 'shared' | 'independent'
  y: 'shared' | 'independent'
}
export interface Size {
  width: number
  height: number
}
export interface SpecMeta {
  source: SourceKind
  provenance: {
    [k: string]: FieldProvenance
  }
}
export interface FieldProvenance {
  source: ValueSource
  confidence: number
}
export interface AppliedFix {
  issue_id: string
  rule_id: string
  description: string
  /**
   * @minItems 1
   */
  changes: [Change, ...Change[]]
}
export interface Change {
  path: string
  before: JsonValue
  after: JsonValue
}
/**
 * A fixable issue that stays unfixed. It's still listed in ``issues`` as found.
 */
export interface UnfixedIssue {
  issue_id: string
  rule_id: string
  reason: UnfixedReason
  message: string
}
export interface Notice {
  code: string
  message: string
  level: 'info' | 'warning'
  details: {
    [k: string]: number | string | boolean
  }
}
/**
 * Derived from ``issues``, so it can't go stale.
 */
export interface ScoreBreakdown {
  score: number
  contributions: ScoreContribution[]
}
export interface ScoreContribution {
  issue_id: string
  weight: number
  share: number
}
