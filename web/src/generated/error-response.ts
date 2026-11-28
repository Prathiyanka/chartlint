/* Generated from schemas/error-response.schema.json by scripts/gen-types.mjs. Do not edit. */

export interface ErrorResponse {
  detail: ErrorDetail
}
export interface ErrorDetail {
  code: 'unsupported' | 'invalid' | 'rule-error' | 'too-large'
  message: string
  path: string
}
