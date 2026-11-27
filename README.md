# ChartLint

[![CI](https://github.com/Prathiyanka/chartlint/actions/workflows/ci.yml/badge.svg)](https://github.com/Prathiyanka/chartlint/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**A linter for charts.** ChartLint detects misleading charts, explains *why* they mislead, and generates a corrected version you can compare side by side.

> **Status: early development (Stage 1).** The monorepo, tooling, CI and the [ChartSpec and Issue schemas](docs/proposals/0001-chartspec-and-issue.md) are done. The rules, fixer, adapters and UI come next. See the [roadmap](#roadmap).

## What it will catch
| Rule | Why it misleads |
|---|---|
| Truncated y-axis on bar/area charts | Bar length encodes magnitude, so a non-zero baseline exaggerates differences |
| Dual y-axes with mismatched scales | Two arbitrary scales can make any two series look correlated |
| Uneven or non-monotonic time intervals | Equal spacing for unequal gaps distorts the rate of change |
| Inverted axis | Flips the reader's sense of "up = more" |
| Pie with too many slices, or not summing to 100% | People compare angles poorly, and parts that don't make a whole aren't a pie |
| 3D effects / area-encoded values | Perspective and area scaling distort magnitude |
| Extreme aspect ratio | Stretching or squashing exaggerates or flattens trends |
| Missing axis labels or zero baseline | The reader can't tell what is being measured |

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

This works today:

```bash
$ curl http://127.0.0.1:8000/health
{"status":"ok","version":"0.1.0"}
```

This is the target for the end of Stage 1, *not implemented yet*:

```bash
$ curl -X POST http://127.0.0.1:8000/analyze -H "Content-Type: application/json" \
    -d '{"vega_lite": {"mark": "bar", "encoding": {"y": {"field": "sales", "scale": {"domain": [95, 100]}}}, ...}}'
{
  "issues": [{
    "rule": "truncated-y-axis", "severity": "high",
    "explanation": "Bars start at 95, not 0, so a 2% difference looks like 40%."
  }],
  "corrected_spec": { ... "scale": {"zero": true} ... },
  "score": 0.72
}
```

## Roadmap
**Stage 1:**
1. Scaffold ✅
2. Schemas ✅
3. Rule engine and rules
4. Fixer
5. Vega-Lite and matplotlib adapters
6. API
7. Web UI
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
  - **Provenance can't dangle.** Every spec edit goes through one function, which re-validates the spec and rewrites provenance for the changed path. A validator rejects provenance that points at nothing.
- *(More to come as the project grows.)*

## License
[MIT](LICENSE)
