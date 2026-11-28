/* Generated from schemas/rule-summary.schema.json by scripts/gen-types.mjs. Do not edit. */

export type JsonValue = unknown

export interface RuleSummary {
  id: string
  title: string
  rationale: string
  fixable: boolean
  /**
   * The rule's thresholds, with defaults and bounds, for generating controls.
   */
  settings: SettingInfo[]
}
export interface SettingInfo {
  name: string
  label: string
  kind: 'number' | 'integer' | 'boolean' | 'string-list'
  default: JsonValue
  minimum: number | null
  maximum: number | null
  exclusive_minimum: boolean
  exclusive_maximum: boolean
  description: string
}
