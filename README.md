# ChartLint

[![CI](https://github.com/Prathiyanka/chartlint/actions/workflows/ci.yml/badge.svg)](https://github.com/Prathiyanka/chartlint/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**A linter for charts.** ChartLint detects misleading charts, explains *why* they mislead, and generates a corrected version you can compare side by side.

> **Status: early development (Stage 1).** Paste Vega-Lite, then get verdicts from 9 rules, a misleadingness score, automatic fixes, and the original and corrected charts side by side. The comparison slider and issue highlighting are next. See the [roadmap](#roadmap).

## What it catches
| Rule id | Catches | Why it misleads | Automatic fix |
|---|---|---|---|
| `truncated-y-axis` | Bar or area chart whose y-axis doesn't start at 0 | Bar length encodes magnitude, so a non-zero baseline exaggerates differences | Start the axis at 0 |
| `truncated-x-axis` | The same, on horizontal bars | Same reason, rotated | Start the axis at 0 |
| `dual-axis-mismatch` | Independent y-axes zoomed by very different amounts | Two arbitrary scales can make any two series look correlated | Index both series to 100 on one shared axis (falls back to starting both axes at 0 when a series starts at 0 or crosses zero) |
| `uneven-time-intervals` | Dates (or whole-number years like 2010, 2015, 2020, 2021) drawn as evenly spaced categories, or out of order | Equal spacing for unequal gaps distorts the rate of change | Use a time scale (a continuous axis for years), or sort the dates |
| `inverted-axis` | Upside-down y-axis, or time running right to left | Flips the reader's sense of "up = more" | Point the axis the usual way |
| `pie-chart` | Too many slices, or percentages that don't sum to 100% | People compare angles poorly, and parts that don't make a whole aren't a pie | Redraw as a bar chart |
| `area-encoding` | Marker radius (not area) proportional to the value | Area grows with the square, so differences look squared | Scale area with the value |
| `extreme-aspect-ratio` | Line or area chart stretched too wide or too narrow | Stretching or squashing flattens or exaggerates trends | Resize the plot height |
| `missing-axis-labels` | Hidden tick labels (worst over a non-zero baseline), or an untitled value axis | The reader can't tell what is measured, or where the axis starts | Show labels and a title |

Every threshold, such as the maximum number of pie slices or the aspect-ratio band, is a rule setting that can be overridden per run. 3D effects aren't expressible in Vega-Lite, so they'll be checked when the image adapter arrives (Stage 2).

## Architecture

Everything revolves around one typed internal representation, **ChartSpec**, which is loosely based on [Vega-Lite](https://vega.github.io/vega-lite/) so that specs render directly in the browser.

```mermaid
flowchart LR
  subgraph Adapters
    VL[Vega-Lite JSON]
    MPL[matplotlib code<br/>static AST, never executed]
    IMG[chart image<br/><i>Stage 2</i>]
  end
  REC[CSV + goal<br/>Recommender, <i>Stage 2</i>]

  VL & MPL & IMG --> SPEC[(ChartSpec)]
  REC --> SPEC
  SPEC --> AN[Analyzers<br/>rules + ML classifier]
  AN --> ISS[Issues<br/>type · severity · explanation · region]
  ISS --> FIX[Fixer]
  FIX --> SPEC2[(Corrected ChartSpec)]
  SPEC2 --> R[Render<br/>vega-embed]
```

| Package | What it is |
|---|---|
| [`core/`](core) | `chartlint`, a pure Python library holding the schema, analyzers, rules, fixer and adapters. It has no web dependencies, so the API, a CLI and a GitHub Action can all reuse it. |
| [`api/`](api) | `chartlint_api`, a thin FastAPI layer over `core`. |
| [`web/`](web) | React + TypeScript UI with an original vs corrected comparison slider, issue highlighting and what-if controls. |

There's more detail in [docs/architecture.md](docs/architecture.md).

## Getting started

**Prerequisites:** Python 3.12+, [uv](https://docs.astral.sh/uv/), and Node 22+.

```bash
git clone https://github.com/Prathiyanka/chartlint.git
cd chartlint
uv sync          # Python: core + api + dev tools
npm install      # Web
```

Run it:

```bash
uv run uvicorn chartlint_api.main:app --reload   # API on http://127.0.0.1:8000
npm run dev                                      # UI on http://localhost:5173
```

Check everything, which is what CI runs:

```bash
npm run check    # ruff, mypy, pytest, eslint, prettier, tsc, vitest, build
```

## Example

Open http://localhost:5173, pick **Truncated bars**, and press **Analyze**. Or call the API directly:

```bash
$ curl -s -X POST http://127.0.0.1:8000/analyze -H "Content-Type: application/json" -d '{
    "vega_lite": {
      "data": {"values": [{"q": "Q1", "revenue": 102}, {"q": "Q4", "revenue": 109}]},
      "mark": "bar",
      "encoding": {
        "x": {"field": "q", "type": "ordinal"},
        "y": {"field": "revenue", "type": "quantitative", "scale": {"domain": [100, 110]}}
      }
    }
  }'
```

The response, trimmed:

```jsonc
{
  "report": {
    "issues": [{
      "id": "truncated-y-axis:0:y",
      "severity": "high",
      "strength": 0.917,          // 92% of the tallest bar is cut off below the axis start
      "explanation": "The y-axis starts at 100 instead of 0. Bars are measured from 100, so the differences between them look about 12.1× larger than they really are.",
      "evidence": {"baseline": 100, "data_max": 109, "lie_factor": 12.111, "domain_source": "explicit"},
      "regions": [{"kind": "axis", "layer": 0, "channel": "y"}, {"kind": "data_range", "start": 0, "end": 100, ...}]
    }],
    "score": {"score": 0.917, "contributions": [{"issue_id": "truncated-y-axis:0:y", "share": 0.917}]},
    "fixes": [{"description": "Start the y-axis at 0",
               "changes": [{"path": "/layers/0/encoding/y/scale/domain", "before": [100, 110], "after": [0, 110]}, ...]}]
  },
  "original_vega_lite": { ... },
  "corrected_vega_lite": { ... "scale": {"domain": [0, 110], "zero": true} ... }
}
```

## Roadmap
**Stage 1:**
1. Scaffold ✅
2. Schemas ✅
3. Rule engine ✅, with deterministic fix ordering, a bounded fix loop with conflict detection, and per-rule settings. Rules so far:
   - ✅ Truncated y-axis (vertical bars and areas)
   - ✅ Inverted axis
   - ✅ Missing axis labels, including a hidden non-zero baseline
   - ✅ Extreme aspect ratio
   - ✅ Pie with too many slices, or not summing to 100%
   - ✅ Uneven or out-of-order time intervals
   - ✅ Dual y-axes with mismatched scales
   - ✅ Area-encoded values (size mapped to radius instead of area)
   - ✅ Truncated x-axis on horizontal bars
   - ⏸ 3D effects, deferred to the image adapter (Stage 2), because Vega-Lite can't express 3D
4. Fixer ✅, for the rules that exist. A fixer can decline, and the report then says why the issue wasn't fixed
5. Vega-Lite adapter (minimal) ✅, then matplotlib
6. API ✅
7. Web UI (basic) ✅, with the slider, highlights and what-if controls to come
8. Fixtures and tests throughout

**Stage 2+:**
- Synthetic misleading-chart dataset and an ML classifier
- Chart-image adapter (vision model)
- Chart recommender (CSV + goal)
- GitHub Action
- npm component library for the comparison/annotation UI

## Tech used and what I learned
- **Python:** Pydantic v2 (schema as a typed contract), FastAPI, pytest, ruff, and strict mypy, all in a **uv workspace** monorepo.
- **Web:** React 19, TypeScript (strict), Vite, Tailwind CSS v4, shadcn/ui, Vega-Lite / vega-embed, Vitest and Testing Library.
- **Design ideas:**
  - A **single intermediate representation** lets N input formats share one analysis pipeline, the same way compilers share an IR.
  - **Rules are plugins** that register themselves.
  - **Fixers are pure functions**, which makes every fix testable as "fix, re-analyze, issue gone".
  - The matplotlib adapter **parses code statically instead of executing it**, so the API is safe to host.
  - **Analysis uses all the data even when the chart is sampled.** Over 5,000 rows, the chart renders a deterministic sample, but stats like min, max, sums and date gaps come from every row. So a spike hidden between sampled points still counts.
  - **Derived values can't contradict their source.** Severity comes from an issue's continuous strength through fixed thresholds. The misleadingness score is a noisy-OR whose per-issue shares add up exactly to the total, because noisy-OR is additive in log space.
  - **The fix loop always terminates, and it explains itself.** Fixes run in a fixed order (strength, then rule id). Each fix is re-checked: one that doesn't remove its issue, or that brings back an issue an earlier fix removed, is undone, and the loop has a round limit. Any issue left unfixed is reported with the reason.
  - **Thresholds are data, not code.** Each rule declares a typed settings model, so tests and future what-if controls can move a threshold without editing the rule.
  - **Fixers can't bypass validation.** A fixer never returns a spec. It receives an editor whose only write method goes through the validated, provenance-aware edit path.
  - **The rendered original matches what the author saw.** The Vega-Lite compiler emits only authored values, so Vega-Lite recomputes defaults like "nice" axis rounding itself. The corrected chart emits the fixed values exactly.
  - **Types are generated from the backend, not written by hand.** Pydantic exports JSON Schemas, json-schema-to-typescript turns them into the frontend's types, and CI fails on drift.
  - **Provenance can't dangle.** Every spec edit goes through one function, which re-validates the spec and rewrites provenance for the changed path. A validator rejects provenance that points at nothing.
- *(More to come as the project grows.)*

## License
[MIT](LICENSE)
