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
| `InputAdapter` (`chartlint.adapters`) | `parse(source, *, max_rows) -> AdapterResult(spec, notices)`; raises `AdapterError(code, message, path)` | `VegaLiteAdapter` (S1, minimal subset), `MatplotlibStaticAdapter` / `parse_matplotlib` (S1, `ast` only, the API's), `matplotlib_figure.inspect_figure(fig) -> list[AdapterResult]` (S1, live figures, CLI and library only), image/vision (S2) |
| `Analyzer` (`chartlint.analysis`) | `name`, `analyze(spec) -> list[Issue]` | `RuleEngine` (S1), ML classifier (S2) |
| `Rule` (`chartlint.analysis`) | `Rule(id, title, rationale, check, fix=None, defaults=NoSettings())`. `check(spec, settings) -> Iterable[Issue]` is pure. `fix(editor: SpecEditor, issue, settings) -> str \| NotFixable` returns a description, or declines with a reason. `defaults` is the rule's `RuleSettings` (its thresholds). | one module per rule, discovered automatically |
| `Recommender` | `recommend(table, goal) -> list[ChartSpec]` | S2 (not yet defined in code) |

**These interfaces were approved by the user on 2026-11-27**, with the settings, decline, and loop-termination amendments below. Keep them stable.

Provenance records per-field confidence, so the image adapter's uncertainty fits without changing the schema. `run_pipeline(spec, engine=, extra_analyzers=, notices=, max_rounds=20)` analyzes, then fixes one issue per round with re-analysis, then returns an `AnalysisReport`. Fix order is strength descending, then rule id, then issue id. A fix that leaves its own issue in place (`ineffective`) or brings back an already-fixed issue (`conflict`, which also stops the loop) is undone. Fixable issues that don't get fixed are listed in `report.unfixed` with a reason. `RuleEngine(rules, settings={"rule-id": {...}})` overrides thresholds, and unknown ids or fields are errors.

### Adding a rule (the whole recipe)
1. Create `core/src/chartlint/rules/<snake_name>.py` with `check` and optional `fix` functions, and a module-level `RULE = Rule(...)`. That's it: `discover_rules()` picks it up. `_`-prefixed modules are helpers and are skipped.
   - **Thresholds never get hard-coded.** Put them in a `class <Name>Settings(RuleSettings)` in the same module and pass `defaults=<Name>Settings()`. Rules with no thresholds use `NoSettings`. Every field needs `Field(description=...)`, and numeric fields need both bounds (`ge`/`gt` and `le`/`lt`), because `GET /rules` turns them into UI controls.
2. Issue ids use `issue_id(rule_id, layer, channel)`. Set `strength` (0 to 1, continuous) and `confidence` (from `spec.confidence_of`). Put structured numbers in `evidence`, including `"layer"` so the fixer can find its target.
3. The fixer recomputes from `editor.spec` (don't trust stale evidence numbers) and writes only via `editor.set(pointer, value)` (or `editor.set_many({...})` when edits are only valid together). When it can't fix an instance, it returns `NotFixable("reason the user will read")`. It never returns `None`.
4. Tests go in `core/tests/rules/test_<snake_name>.py` and cover misleading cases, honest cases, edge cases, strength behavior, settings overrides, purity, and a fix-then-reanalyze round-trip (`chartlint.testing.assert_round_trip`). `core/src/chartlint/rules/truncated_y_axis.py` is the reference.

## Repo layout
- `core/`: Python package `chartlint`. It holds the schema, analyzers, rules, fixer and adapters, and it is pure library code with **no web or framework dependencies**.
- `api/`: Python package `chartlint_api`. It is a thin FastAPI layer over `core`, and business logic never lives here.
- `web/`: React, TypeScript, Vite, Tailwind v4, shadcn/ui and vega-embed.
- `docs/`: `architecture.md` and `proposals/`, which hold design docs that must be reviewed before being built on. `github-action.md` documents the action.
- `action.yml` (repo root, so users write `uses: Prathiyanka/chartlint@v1`) and `action/`: the composite GitHub Action, its comment script, pinned requirements, fixtures and self-test. The logic lives in core: `chartlint.discover` (file selection and limits) and `chartlint.github` (comment Markdown and annotations).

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
- **Fixers can't return specs.** They get a `SpecEditor`, whose `set()` calls `replace_at` and `set_many()` calls `replace_many` (one validation for several non-overlapping edits).
- **The compiler (`to_vega_lite`) emits only authored values** (explicit or fixed provenance). Computed values (default or inferred) are left out, so Vega-Lite recomputes them exactly as it did for the original.
- **Every rule and fixer has tests**, run against a *misleading* fixture and an *honest* fixture. Every fix also gets a fix-then-reanalyze test that asserts the issue is gone.
- **matplotlib:** the API only ever uses the static parser (`matplotlib_static.py`): `ast` plus `ast.literal_eval`, **never execute user code**, reject anything outside the documented subset with its line and a CLI hint. Its source must not call exec/eval/compile/open/setattr or import os/subprocess/etc. (a test scans it), and it must not import matplotlib (the API image doesn't install it). Figure inspection (`matplotlib_figure.py`) is for the CLI and library use on the user's own machine. Both adapters fill `_matplotlib_model.MplChart` and share `build_spec`; a change to how charts are interpreted goes there, and the equivalence tests in `core/tests/adapters/test_matplotlib_figure.py` must keep passing. matplotlib is an optional extra (`chartlint[matplotlib]`) and a dev dependency.
- **Web design:** a fact-check page (Newsreader headings, Source Sans 3 UI, ink/paper with one red `--issue` accent used only for problems). Colors are tokens in `web/src/index.css`; `web/src/test/contrast.test.ts` checks every text pair for WCAG AA in both themes, so add new pairs there. Verdict wording lives in `web/src/lib/verdict.ts` and must never claim a chart is honest or true. Motion stays small and is disabled under `prefers-reduced-motion`.
- **TypeScript:** strict mode, eslint (strict type-checked) and prettier. API types are **generated** into `web/src/generated/` from `schemas/*.json` with json-schema-to-typescript. Never hand-write or edit them, and CI fails if they're stale.
- **Background servers:** never kill processes by name pattern, because another session may be running its own dev servers. Start servers as tracked background tasks on non-default ports and stop them by task id.
- **Git:** small commits with imperative messages ("Add truncated-axis rule"). Run lint and tests before every commit, and push to `main` after each batch. Never commit secrets, `.env` files or large data.
- **GitHub Action security:** treat everything from a pull request (file names, titles, field names, code quoted in errors) as hostile. Never put `${{ }}` in a `run:` script; pass values through `env:` (`core/tests/test_github_action.py` enforces it). Run Python with `-P`/`PYTHONSAFEPATH=1`. Pin third-party actions to commit SHAs. Text going into the comment goes through `escape_text` or `code_span`, and annotation text through `annotation()`. Keep invisible Unicode out of source: spell it as escapes (a test checks). The action only ever uses `--static`. Regenerate `action/requirements.txt` with the `uv export` command in `docs/github-action.md` after changing core's dependencies; CI checks it.
- **Deployment:** web on Vercel (`web/vercel.json`, `VITE_API_URL` baked in at build time), API on Render (`render.yaml`, `api/Dockerfile`). API settings come from `CHARTLINT_CORS_ORIGINS`, `CHARTLINT_MAX_BODY_BYTES` and `CHARTLINT_DOCS` (`chartlint_api/config.py`). Never create hosting accounts or deploy: the user does that.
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

# Landing-page hero: regenerate after changing the first gallery example or anything that
# changes its analysis output (api/tests/test_hero.py fails when hero.json has drifted)
uv run python -m chartlint_api.hero web/src/examples/hero.json
npx -w @chartlint/web prettier --write src/examples/hero.json   # the committed copy is prettier-formatted

# README screenshots: start the API and the web dev server first (tracked background tasks,
# non-default ports), then write docs/images/{gallery,slider-highlight,what-if-dark,phone}.jpg
# at fixed viewports (1440x900 light and dark, 390x844 phone). The demo GIF is recorded by hand.
uv run uvicorn chartlint_api.main:app --port 8123
$env:CHARTLINT_API_URL = 'http://127.0.0.1:8123'; npm run dev -w @chartlint/web -- --port 5199 --strictPort
node scripts/screenshots.mjs --url http://127.0.0.1:5199

# API image (build context is the repo root); deploy steps are in docs/DEPLOY.md
docker build -f api/Dockerfile -t chartlint-api .

# Everything (what CI runs)
npm run check
```

## Stage roadmap
**Stage 1** (current):
1. ✅ Monorepo scaffold, tooling, CI, README.
2. ✅ ChartSpec and Issue schemas in `core/src/chartlint/spec/`. The design and decision log are in `docs/proposals/0001-chartspec-and-issue.md`, and the JSON Schemas are in `schemas/`.
3. ✅ Rule engine: the interfaces (approved 2026-11-27), discovery, engine, per-rule settings and the bounded, conflict-checked pipeline, plus 9 rules: `truncated-y-axis`, `truncated-x-axis`, `inverted-axis`, `missing-axis-labels`, `extreme-aspect-ratio`, `pie-chart`, `uneven-time-intervals`, `dual-axis-mismatch`, `area-encoding`. Shared truncation logic is in `rules/_truncation.py`. **3D effects are deferred to the image adapter (Stage 2)**, because Vega-Lite can't express them.
4. ✅ Fixers: every rule has one. The pie fixer declines (`NotFixable`) without a category field or when there are extra label layers.
5. ✅ Adapters: a minimal Vega-Lite subset (see the `chartlint/adapters/vega_lite.py` docstring), including pie `stack: true` and `pow`/exponent-2 size scales (read as radius mapping); matplotlib through the static parser (API) and figure inspection (the `chartlint check` CLI in `chartlint/cli.py`).
6. ✅ API: `POST /analyze` (`vega_lite` or `matplotlib` code, with per-rule `settings` overrides) and `GET /rules` (with each setting's kind, default, bounds and description) are done.
7. ✅ Web UI: an example gallery (`web/src/examples/gallery.json`, which `api/tests/test_gallery.py` checks), a comparison slider (a range input, so it's keyboard accessible), issue highlighting (`web/src/lib/regions.ts`, placed with the Vega view's scales), live what-if controls (`web/src/lib/what-if.ts` edits the API's normalized `original_vega_lite`, and rule controls are generated from `GET /rules`, debounced at 350 ms), dark mode, and phone layout.
8. Fixtures and tests, written alongside steps 3 to 5.

**Stage 2** (order approved by the user on 2026-12-05):
1. ✅ GitHub Action (`action.yml`, plan approved 2026-12-05): static-only, comments on PRs, `fail-on` defaults to `high`. Release: tag `v1.0.0` plus a moving `v1` tag, only after the user approves the demo PR comment.
2. Next: the ML classifier: a synthetic misleading-chart generator with known labels, a dataset, and a classifier for cases the rules miss, evaluated against the rules on held-out charts. **Plan it with the user first** (libraries and dataset design are their call).
3. Then the image adapter.

Not scheduled: the recommender and an npm component library.
