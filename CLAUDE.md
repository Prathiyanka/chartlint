# ChartLint: project guide for Claude Code sessions

ChartLint detects misleading charts, explains why they mislead, and produces corrected versions. It is a portfolio project, so code quality, architecture, tests and a polished UI matter as much as features.

**Scope guardrail:** work only inside this repository folder. Do not read or modify files outside it.

## Architecture (the one idea)

Everything revolves around a single internal representation, **`ChartSpec`**: a typed Pydantic model loosely based on Vega-Lite. Adapters produce a `ChartSpec`, and one shared pipeline consumes it.

```
 input adapters                      shared pipeline
 ──────────────                      ───────────────────────────────────────────────
 Vega-Lite JSON ─┐
 matplotlib (AST)┼─► ChartSpec ─► Analyzers ─► [Issue] ─► Fixer ─► ChartSpec' ─► render
 image (Stage 2) ┘        ▲      (rules, ML)                                   (vega-embed)
                          │
 Recommender (Stage 2): CSV + goal ─► ChartSpec
```

### Extension points (keep these stable; later stages plug in here)
| Interface | Signature | Implementations |
|---|---|---|
| `InputAdapter` | `parse(source) -> AdapterResult(spec, warnings, provenance)` | Vega-Lite (S1), matplotlib AST (S1), image/vision (S2) |
| `Analyzer` | `analyze(spec) -> list[Issue]` | `RuleEngine` (S1), ML classifier (S2) |
| `Rule` | `check(spec) -> list[Issue]`, optional `fix(spec, issue) -> ChartSpec \| None` | one module per rule, auto-registered |
| `Recommender` | `recommend(table, goal) -> list[ChartSpec]` | S2 |

`provenance` records per-field confidence, so the image adapter's uncertainty fits without changing the schema.

## Repo layout
- `core/`: Python package `chartlint`. It holds the schema, analyzers, rules, fixer and adapters, and it is pure library code with **no web or framework dependencies**.
- `api/`: Python package `chartlint_api`. It is a thin FastAPI layer over `core`, and business logic never lives here.
- `web/`: React, TypeScript, Vite, Tailwind v4, shadcn/ui and vega-embed.
- `docs/`: `architecture.md` and `proposals/`, which hold design docs that must be reviewed before being built on.

## Conventions
- **Python:** 3.12+, strict mypy, ruff for lint and format, and pytest. Each package uses the `src/` layout.
- **Pure functions:** rules and fixers never mutate a spec. Models are frozen.
- **Edit specs only via `chartlint.spec.replace_at(spec, pointer, value)`.** It re-validates the whole spec, keeps provenance truthful by dropping entries at and under the path and marking it `fixed`, and returns a `Change` record. `model_copy(update=...)` is also re-validated, but it doesn't maintain provenance, so fixers must not use it on specs.
- **Rules read aggregate facts from `spec.data.stats`, never raw columns.** Those facts are min, max, sum, date range, gaps and monotonicity. On data over the 5,000-row cap, the columns are a rendering sample but `stats` covers every row.
- **Rules read trust with `spec.confidence_of(pointer)`.** It defaults to 1.0, and an Issue's `confidence` should reflect it.
- **Severity is derived from `Issue.strength`; never set it.** The score (`AnalysisReport.score`) is derived too.
- **Passthrough is for rendering only.** Rules must never read `vl_passthrough` or `vl_unmodeled_layers`.
- **One rule per module** in `core/src/chartlint/rules/`. Rules register themselves with a decorator and are discovered automatically, so nothing needs editing in a central list.
- **Every rule and fixer has tests**, run against a *misleading* fixture and an *honest* fixture. Every fix also gets a fix-then-reanalyze test that asserts the issue is gone.
- **matplotlib adapter:** static AST parsing only. **Never execute user code.** Unsupported constructs produce explicit warnings.
- **TypeScript:** strict mode, eslint and prettier. Schema types will be generated from ChartSpec's JSON Schema, not written by hand.
- **Git:** small commits with imperative messages ("Add truncated-axis rule"). Run lint and tests before every commit, and push to `main` after each batch. Never commit secrets, `.env` files or large data.
- **Asking first:** schema design, library choices and scope cuts all need the user's approval. Ask instead of guessing.

## Commands (run from repo root)
```powershell
# Python (uv workspace)
uv sync                        # install core + api + dev deps
uv run ruff check .            # lint
uv run ruff format --check .   # format check (drop --check to fix)
uv run mypy                    # type check
uv run pytest                  # tests
uv run python -m chartlint.spec.schema schemas   # regenerate JSON Schemas after model changes

# Web
npm install                    # installs web workspace
npm run lint                   # eslint
npm run format:check           # prettier
npm run typecheck              # tsc
npm test                       # vitest
npm run build                  # production build
npm run dev                    # dev server

# Everything (what CI runs)
npm run check
```

## Stage roadmap
**Stage 1** (current):
1. ✅ Monorepo scaffold, tooling, CI, README.
2. ✅ ChartSpec and Issue schemas in `core/src/chartlint/spec/`. The design and decision log are in `docs/proposals/0001-chartspec-and-issue.md`, and the JSON Schemas are in `schemas/`.
3. ⏸ **Next, waiting for the user's go-ahead:** the rule engine. Start by defining the `Rule`, `Analyzer`, `InputAdapter` and `Recommender` protocols. Then the rule engine and plugin registry and plugin registry, plus these rules: truncated y-axis (bar/area), dual-axis scale mismatch, uneven or non-monotonic time intervals, inverted axis, pie with too many slices or not summing to 100%, 3D or area-encoded distortion, extreme aspect ratio, and missing axis labels or zero baseline.
4. A fixer for each rule where a fix is possible.
5. Adapters: Vega-Lite JSON first, then the matplotlib AST subset.
6. API: `POST /analyze` takes a spec or code and returns issues, a corrected spec and a score. Also `GET /rules`.
7. Web UI: input panel, original vs corrected charts with a draggable slider, an issue list with region highlights, what-if controls with a live misleadingness score, and dark mode.
8. Fixtures and tests, written alongside steps 3 to 5.

**Stage 2+** (do NOT build yet, only keep the interfaces ready): a synthetic misleading-chart dataset with a classifier, the image adapter, the recommender, a GitHub Action, and an npm component library.
