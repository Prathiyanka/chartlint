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
| `InputAdapter` (`chartlint.adapters`) | `parse(source, *, max_rows) -> AdapterResult(spec, notices)`; raises `AdapterError(code, message, path)` | `VegaLiteAdapter` (S1, minimal subset), matplotlib AST (S1), image/vision (S2) |
| `Analyzer` (`chartlint.analysis`) | `name`, `analyze(spec) -> list[Issue]` | `RuleEngine` (S1), ML classifier (S2) |
| `Rule` (`chartlint.analysis`) | `Rule(id, title, rationale, check, fix=None)`. `check(spec) -> Iterable[Issue]` is pure. `fix(editor: SpecEditor, issue) -> str \| None` returns a description. | one module per rule, discovered automatically |
| `Recommender` | `recommend(table, goal) -> list[ChartSpec]` | S2 (not yet defined in code) |

Provenance records per-field confidence, so the image adapter's uncertainty fits without changing the schema. `run_pipeline(spec, engine=, extra_analyzers=, notices=)` does analyze, then fix one issue per round with re-analysis, then returns an `AnalysisReport`.

### Adding a rule (the whole recipe)
1. Create `core/src/chartlint/rules/<snake_name>.py` with `check` and optional `fix` functions, and a module-level `RULE = Rule(...)`. That's it: `discover_rules()` picks it up. `_`-prefixed modules are helpers and are skipped.
2. Issue ids use `issue_id(rule_id, layer, channel)`. Set `strength` (0 to 1, continuous) and `confidence` (from `spec.confidence_of`). Put structured numbers in `evidence`, including `"layer"` so the fixer can find its target.
3. The fixer recomputes from `editor.spec` (don't trust stale evidence numbers) and writes only via `editor.set(pointer, value)`.
4. Tests go in `core/tests/rules/test_<snake_name>.py` and cover misleading cases, honest cases, edge cases, strength behavior, purity, and a fix-then-reanalyze round-trip. `core/src/chartlint/rules/truncated_y_axis.py` is the reference.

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
- **One rule per module** in `core/src/chartlint/rules/`, each defining `RULE`. Discovery is a pure scan with no global registry, so tests build engines from any rule list: `RuleEngine([RULE])`.
- **Rules judge drawn values.** The Vega-Lite adapter aggregates the full data before sampling, so the dataset holds one row per mark, for example `sum_sales`.
- **Fixers can't return specs.** They get a `SpecEditor`, whose `set()` calls `replace_at`.
- **The compiler (`to_vega_lite`) emits only authored values** (explicit or fixed provenance). Computed values (default or inferred) are left out, so Vega-Lite recomputes them exactly as it did for the original.
- **Every rule and fixer has tests**, run against a *misleading* fixture and an *honest* fixture. Every fix also gets a fix-then-reanalyze test that asserts the issue is gone.
- **matplotlib adapter:** static AST parsing only. **Never execute user code.** Unsupported constructs produce explicit warnings.
- **TypeScript:** strict mode, eslint (strict type-checked) and prettier. API types are **generated** into `web/src/generated/` from `schemas/*.json` with json-schema-to-typescript. Never hand-write or edit them, and CI fails if they're stale.
- **Background servers:** never kill processes by name pattern, because another session may be running its own dev servers. Start servers as tracked background tasks on non-default ports and stop them by task id.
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
uv run uvicorn chartlint_api.main:app --reload  # API on :8000

# After changing any Pydantic model: regenerate schemas, then the web types
uv run python -m chartlint.spec.schema schemas
uv run python -m chartlint_api.schema schemas
npm run gen:types -w @chartlint/web

# Web
npm install                    # installs web workspace
# dev server proxies /api to CHARTLINT_API_URL (default http://127.0.0.1:8000)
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
3. 🟡 Rule engine: the interfaces, discovery, engine and pipeline are done, and **one** rule is built end to end (`truncated-y-axis`, vertical bars and areas only). **⏸ The user is reviewing the interfaces. Don't add the other rules until approved.** Remaining rules: dual-axis scale mismatch, uneven or non-monotonic time intervals, inverted axis, pie with too many slices or not summing to 100%, 3D or area-encoded distortion, extreme aspect ratio, and missing axis labels or zero baseline. Follow-up: horizontal bars (a truncated x value axis).
4. 🟡 Fixers: the one above is done, the rest come with their rules.
5. 🟡 Adapters: a minimal Vega-Lite subset is done (see the `chartlint/adapters/vega_lite.py` docstring), so it will need extending for later rules. The matplotlib AST adapter comes after.
6. 🟡 API: `POST /analyze` (Vega-Lite only so far) and `GET /rules` are done.
7. 🟡 Web UI: the basic paste, analyze, side-by-side and issue-list flow is done. Still to come: the draggable comparison slider, region highlights, what-if controls with a live score, and the polish pass.
8. Fixtures and tests, written alongside steps 3 to 5.

**Stage 2+** (do NOT build yet, only keep the interfaces ready): a synthetic misleading-chart dataset with a classifier, the image adapter, the recommender, a GitHub Action, and an npm component library.
