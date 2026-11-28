/* Generated from schemas/analyze-request.schema.json by scripts/gen-types.mjs. Do not edit. */

export type JsonValue = unknown

export interface AnalyzeRequest {
  /**
   * A Vega-Lite spec with inline data.
   */
  vega_lite?: {
    [k: string]: JsonValue
  } | null
  /**
   * matplotlib code, read without running it (a documented subset; see chartlint.adapters.matplotlib_static). Give either this or vega_lite.
   */
  matplotlib?: string | null
  /**
   * Row cap for rendering. Analysis always uses the full data.
   */
  max_rows?: number
  /**
   * Per-rule setting overrides, keyed by rule id, then setting name (see GET /rules). Unknown rules or settings, or invalid values, are rejected.
   */
  settings?: {
    [k: string]: {
      [k: string]: JsonValue
    }
  }
}
