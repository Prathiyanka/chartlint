import type { AnalyzeResponse, Issue } from '@/generated/analyze-response'

export const truncatedIssue: Issue = {
  id: 'truncated-y-axis:0:y',
  rule_id: 'truncated-y-axis',
  analyzer: 'rules',
  strength: 100 / 109,
  confidence: 1,
  severity: 'high',
  title: "Bar chart y-axis doesn't start at zero",
  explanation: 'The y-axis starts at 100 instead of 0.',
  evidence: { layer: 0, baseline: 100 },
  regions: [{ kind: 'axis', layer: 0, channel: 'y' }],
  fixable: true,
}

const vegaLite = { mark: 'bar', data: { values: [] } }

export const misleadingResponse: AnalyzeResponse = {
  report: {
    spec_version: '0.1',
    issues: [truncatedIssue],
    corrected: null,
    fixes: [
      {
        issue_id: truncatedIssue.id,
        rule_id: 'truncated-y-axis',
        description: 'Start the y-axis at 0',
        changes: [
          { path: '/layers/0/encoding/y/scale/domain', before: [100, 110], after: [0, 110] },
        ],
      },
    ],
    unfixed: [],
    notices: [],
    score: {
      score: 100 / 109,
      contributions: [{ issue_id: truncatedIssue.id, weight: 100 / 109, share: 100 / 109 }],
    },
  },
  original_vega_lite: vegaLite,
  corrected_vega_lite: vegaLite,
}

export const honestResponse: AnalyzeResponse = {
  report: {
    spec_version: '0.1',
    issues: [],
    corrected: null,
    fixes: [],
    unfixed: [],
    notices: [],
    score: { score: 0, contributions: [] },
  },
  original_vega_lite: vegaLite,
  corrected_vega_lite: null,
}
