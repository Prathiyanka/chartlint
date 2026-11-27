/* Generated from schemas/analyze-request.schema.json by scripts/gen-types.mjs. Do not edit. */

export type JsonValue = unknown

export interface AnalyzeRequest {
  /**
   * A Vega-Lite spec with inline data.
   */
  vega_lite: {
    [k: string]: JsonValue
  }
  /**
   * Row cap for rendering. Analysis always uses the full data.
   */
  max_rows?: number
}
