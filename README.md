# ChartLint

[![CI](https://github.com/Prathiyanka/chartlint/actions/workflows/ci.yml/badge.svg)](https://github.com/Prathiyanka/chartlint/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**A linter for charts.** ChartLint detects misleading charts, explains *why* they mislead, and generates a corrected version you can compare side by side.

> **Status: Stage 1 complete.** Pick one of 12 gallery charts, or paste your own Vega-Lite or matplotlib code. You get verdicts from 9 rules, a misleadingness score with a per-issue breakdown, and automatic fixes. A draggable slider compares the original and corrected charts, and clicking an issue highlights it on both. What-if controls change the chart, or any rule's thresholds, and re-score live. On your own machine, `chartlint check script.py` runs a matplotlib script and checks every figure it draws. **New in Stage 2:** a [GitHub Action](#github-action) that comments on pull requests that add misleading charts. See the [roadmap](#roadmap).

## Live demo

**[chartlint.vercel.app](https://chartlint.vercel.app)** (web app on Vercel; API at [chartlint-api.onrender.com](https://chartlint-api.onrender.com/health) on Render). The API runs on a free plan that sleeps when idle, so the first analysis can take up to a minute while it wakes. The app tells you when that's happening.

![Demo: one click checks a misleading chart, the divider is dragged between the chart as published and corrected, and selecting note 1 outlines the truncated axis and the hidden 0 to 100 band](docs/images/chartlint-demo.gif)

**1. Pick a misleading chart from the index.** One click loads and checks it.

![The example index: twelve misleading charts, plus four written as matplotlib code, each labeled with the distortions it shows](docs/images/gallery.jpg)

**2. Read the verdict and the editor's notes.** Drag the divider between the chart as published and corrected, and select a note to mark it on the chart. Here, note 1 outlines the truncated axis on the original (left), and the band it hid (0 to 100) is marked on the corrected chart (right).

![A fact-check view: the chart with a divider and a numbered note marker, and a "Likely misleading" verdict with numbered notes](docs/images/slider-highlight.jpg)

**3. Ask "what if?"** Moving the y-axis start from 100 to 60 drops the score from 92 to 55 and the note from serious to moderate, and every rule's thresholds can be tuned the same way (dark mode shown).

![The same view in dark mode after a what-if change: Score 55 (was 92)](docs/images/what-if-dark.jpg)

**4. On a phone,** the chart comes first and the verdict and notes follow it.

<img src="docs/images/phone.jpg" width="320" alt="The same fact check on a 390px-wide phone: the chart with note 1 outlined on the axis, then the Likely misleading verdict and the first note">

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

To deploy your own copy (Vercel for the web app, Render for the API), follow [docs/DEPLOY.md](docs/DEPLOY.md).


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

Retake the README screenshots (with both servers running):

```bash
node scripts/screenshots.mjs --url http://localhost:5173
```

## Checking matplotlib

There are two ways in, and they read the same chart the same way:

| | **Web app and API** | **`chartlint check` CLI** |
|---|---|---|
| How | Parses the code with Python's `ast` module. **Nothing is executed.** | Runs your script on your machine (Agg backend, `plt.show()` is a no-op) and inspects each figure it leaves open |
| Reads | Literal data and a documented subset: `bar`, `barh`, `plot`, `scatter`, `pie`, limits, `invert_*axis`, log scales, labels, hidden ticks, `twinx`, `figsize` | Anything matplotlib drew: computed data, loops, pandas, every subplot |
| Anything else | Rejected with its line number and "use the CLI" | n/a |

```bash
pip install "chartlint[matplotlib] @ git+https://github.com/Prathiyanka/chartlint#subdirectory=core"

chartlint check my_chart.py              # run it locally, check every figure
chartlint check my_chart.py --static     # read it without running it, like the web app
chartlint check chart.vl.json --json     # a Vega-Lite spec; JSON output
chartlint check --static --include 'charts/**/*.vl.json' --include '**/*.py'   # find files by pattern
```

It exits with 1 when an issue reaches `--fail-on` (default `medium`), so it can gate CI. From Python, `chartlint.adapters.matplotlib_figure.inspect_figure(fig)` returns a ChartSpec for each chart on a Figure.

## GitHub Action

ChartLint can check the charts a pull request changes and comment with what's misleading and how to fix it. It never runs the pull request's code.

```yaml
# .github/workflows/chartlint.yml
name: ChartLint
on: pull_request          # never pull_request_target: it gives fork PRs a write token
permissions:
  contents: read
  pull-requests: write    # for the comment
jobs:
  chartlint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: Prathiyanka/chartlint@v1
        with:
          paths: |
            charts/**/*.vl.json
          fail-on: high   # the default; medium is stricter
```

It comments once per pull request and updates that comment on each push. It also adds annotations on the changed files and writes the report to the job summary. On fork pull requests, where the token is read-only, it uses the annotations and the summary instead of a comment. Inputs, outputs and the security model are in [docs/github-action.md](docs/github-action.md).

## Example

Open http://localhost:5173 and click **Revenue grew 7%** in the gallery. Drag the divider to compare the charts. Click the issue to see the axis outlined on the original, and the hidden 0–100 band shaded on the corrected chart. Then drag **Y-axis starts at** in *What if…* back toward 100, and watch the score climb.

Or call the API directly:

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
5. Adapters ✅: a minimal Vega-Lite subset; matplotlib through a static `ast` parser (the API) and live figure inspection (the `chartlint check` CLI), checked against each other
6. API ✅
7. Web UI ✅: an example gallery (one chart per rule, plus multi-issue charts), a comparison slider, issue highlighting, live what-if controls (y-axis start, chart type, and every rule threshold, generated from `GET /rules`), and dark mode
8. Fixtures and tests throughout

**Stage 2+:**
- Synthetic misleading-chart dataset and an ML classifier
- Chart-image adapter (vision model)
- Chart recommender (CSV + goal)
- GitHub Action ✅: comments on pull requests with each chart's verdict, notes and fixes ([docs](docs/github-action.md))
- npm component library for the comparison/annotation UI

## Tech used and what I learned
- **Python:** Pydantic v2 (schema as a typed contract), FastAPI, pytest, ruff, and strict mypy, all in a **uv workspace** monorepo.
- **Web:** React 19, TypeScript (strict), Vite, Tailwind CSS v4, Vega-Lite / vega-embed, Vitest and Testing Library. Playwright retakes the README screenshots at fixed viewports. Set in Newsreader and Source Sans 3 (self-hosted).
- **Design:** a fact-check page rather than a dashboard: ink, paper and one red pencil for issues, a graded verdict ("Likely misleading", "Some concerns", "No issues found", never "true"), and numbered editor's notes pinned on the chart. A test checks every text color pair for WCAG AA in both themes.
- **Design ideas:**
  - A **single intermediate representation** lets N input formats share one analysis pipeline, the same way compilers share an IR.
  - **Rules are plugins** that register themselves.
  - **Fixers are pure functions**, which makes every fix testable as "fix, re-analyze, issue gone".
  - **Two matplotlib adapters, one interpretation.** The public API parses code statically and never runs it, which is what makes it safe to host. The CLI runs scripts on the user's own machine and inspects the real figures. Both fill in the same small model of what's drawn, and one builder turns that into a ChartSpec. 19 tests execute each snippet *and* parse it, and require identical specs, which pins the parser's simulation of matplotlib (autoscale margins, the sticky zero under bars, inversion, twin axes) to what matplotlib really draws.
  - **"Never executes" is tested, not assumed.** Security tests run 24 hostile inputs (`__import__('os').system(...)`, f-strings, decorators, walrus, `**kwargs` tricks) under a Python audit hook and assert that no exec, import, file-open or process event fires and no file is written. Another test scans the parser's own source for dynamic execution.
  - **Analysis uses all the data even when the chart is sampled.** Over 5,000 rows, the chart renders a deterministic sample, but stats like min, max, sums and date gaps come from every row. So a spike hidden between sampled points still counts.
  - **Derived values can't contradict their source.** Severity comes from an issue's continuous strength through fixed thresholds. The misleadingness score is a noisy-OR whose per-issue shares add up exactly to the total, because noisy-OR is additive in log space.
  - **The fix loop always terminates, and it explains itself.** Fixes run in a fixed order (strength, then rule id). Each fix is re-checked: one that doesn't remove its issue, or that brings back an issue an earlier fix removed, is undone, and the loop has a round limit. Any issue left unfixed is reported with the reason.
  - **Thresholds are data, not code.** Each rule declares a typed settings model, so tests and future what-if controls can move a threshold without editing the rule.
  - **Fixers can't bypass validation.** A fixer never returns a spec. It receives an editor whose only write method goes through the validated, provenance-aware edit path.
  - **The rendered original matches what the author saw.** The Vega-Lite compiler emits only authored values, so Vega-Lite recomputes defaults like "nice" axis rounding itself. The corrected chart emits the fixed values exactly.
  - **The UI's controls come from the rules themselves.** Each threshold is a Pydantic field with bounds and a description. `GET /rules` describes them, and the what-if panel builds a slider for each one, so a new rule setting shows up in the UI with no frontend change. A test makes sure every setting can become a control.
  - **Highlights are placed with the chart's own scales.** An issue says *what* is wrong in data terms ("the 0–95 band on y"). The UI asks the rendered Vega view where that band is in pixels, so it can't drift from the drawing. A region a chart doesn't draw, like the band hidden by a truncated axis, is simply skipped. So one selection outlines the axis on the original and shades the recovered band on the corrected chart.
  - **Dual axes are fixed by indexing, not by zooming out.** Each series is divided by its first value and drawn on one shared axis, so a 1% change looks the same in both. When indexing would mislead (a first value of zero, or a series that crosses zero), the fixer falls back to starting both axes at zero and says why.
  - **The gallery is tested by the backend.** The examples live in a JSON file that the UI imports and an API test reads. Each one must trigger exactly the rules it claims, and its correction must come back clean.
  - **The GitHub Action treats every pull request as hostile.** File names and titles reach its shell scripts only through environment variables (a test fails on any `${{ }}` in a run script), Python runs in safe-path mode so the checkout can't shadow its imports, and the comment escapes everything so a chart title can't `@mention` people or inject links. A self-test workflow runs it on files named `$(touch pwned).vl.json` and the like.
  - **Types are generated from the backend, not written by hand.** Pydantic exports JSON Schemas, json-schema-to-typescript turns them into the frontend's types, and CI fails on drift.
  - **Provenance can't dangle.** Every spec edit goes through one function, which re-validates the spec and rewrites provenance for the changed path. A validator rejects provenance that points at nothing.
- *(More to come as the project grows.)*

## License
[MIT](LICENSE)
