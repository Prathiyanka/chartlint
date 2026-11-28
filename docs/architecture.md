# Architecture

## The core idea: one intermediate representation

ChartLint is structured like a compiler. Several front ends (input adapters) all lower into a single intermediate representation, the **ChartSpec**. Every analysis and transformation then operates on that IR. Adding a new input format means writing one adapter, and adding a new check means writing one rule. Neither change touches the other.

```
          front ends                         middle                            back end
 ┌───────────────────────┐
 │ Vega-Lite adapter     │──┐
 │ matplotlib adapter    │──┼──► ChartSpec ──► Analyzers ──► Issues ──► Fixer ──► ChartSpec' ──► vega-embed
 │ image adapter (S2)    │──┘        ▲
 └───────────────────────┘           │
       Recommender (S2) ─────────────┘
```

## Extension points

These interfaces are fixed now, so the Stage 2 components can plug in without refactoring. Schema details are in [proposal 0001](proposals/0001-chartspec-and-issue.md).

### `InputAdapter` (`chartlint.adapters`)
`parse(source, *, max_rows) -> AdapterResult(spec, notices)`.

- **Unsupported input raises** `AdapterError(code, message, path)`. An adapter never silently misreads a chart. Things that are only *rendered*, like a text layer, become **notices**.
- **Provenance** records where each field came from and how confident the adapter is. The Vega-Lite adapter marks computed domains as `default` or `inferred`. The Stage 2 image adapter will report lower confidence, and rules scale issue confidence by it.
- `to_vega_lite(spec)` compiles back for rendering. It emits only authored and fixed values, so the original renders as its author saw it.

### `Analyzer` (`chartlint.analysis`)
`name` and `analyze(spec) -> list[Issue]`.

- `RuleEngine` is the Analyzer that runs rules. A misbehaving rule raises `RuleError` instead of producing bad output.
- The Stage 2 ML classifier will be another Analyzer, passed to `run_pipeline(..., extra_analyzers=[...])`.

### `Rule`
`Rule(id, title, rationale, check, fix=None, defaults=NoSettings())`, defined as a module-level `RULE` in its own module under `chartlint/rules/`. `discover_rules()` scans that package with `pkgutil`. It's a pure scan with no global registry, so adding a rule means adding a file.

- `check(spec, settings) -> Iterable[Issue]` is a pure function of its inputs.
- `fix(editor, issue, settings) -> str | NotFixable` receives a `SpecEditor`, not a spec it could return. The editor's only write methods are `editor.set(pointer, value)`, which calls `replace_at`, and `editor.set_many({pointer: value})`, which calls `replace_many` for edits that are only valid together (the dual-axis fix replaces the data and the layers that reference it in one step). So every fix is re-validated, provenance-aware and recorded as `Change`s. The fixer returns a human-readable description, or `NotFixable(reason)` to decline (for example, a pie with no category field can't become a bar chart). A declined issue stays in the report, listed in `report.unfixed` with its reason.
- **Settings.** A rule's thresholds (maximum pie slices, aspect-ratio limits, ...) live in a frozen `RuleSettings` model, and `defaults` holds the rule's own values. `RuleEngine(rules, settings={"rule-id": {...}})` overrides them, validated against the rule's model, and unknown rule ids are an error. `engine.with_settings(...)` returns a new engine, which is what what-if controls will use. Because settings are per rule and declared next to the rule, adding a rule still touches only one file. Every settings field carries a `description` and, for numbers, both bounds (a test enforces it). `describe_settings(type)` turns the model into `SettingInfo` records (kind, default, bounds, description), and `GET /rules` returns them, so the UI generates its what-if controls from the same constraints the server validates. `POST /analyze` takes `settings: {rule_id: {name: value}}` and answers 422 with a `settings.<rule>.<name>` path for bad overrides.

### Pipeline and fixing
`run_pipeline` first analyzes, then fixes **one issue per round**, re-analyzing after every fix.

- **Deterministic order.** Issues are ordered by strength (strongest first), then rule id, then issue id. The same input always gives the same fixes in the same order, whatever order the rules were registered in.
- **Resolved issues drop out.** An issue that an earlier fix already resolved disappears instead of being fixed twice.
- **Every fix is checked.** If the target issue survives its own fix, the fix is *ineffective* and is undone. If a fix brings back an issue that an earlier round fixed, two fixes are undoing each other. That's a *conflict*: the fix is undone and the loop stops, because continuing would only cycle.
- **Bounded.** At most `max_rounds` (default 20) fixes are attempted. Anything still live after that is reported as unfixed with reason `round-limit`.

Every fixable issue ends in exactly one state: fixed (`report.fixes`), unfixed with a reason (`declined`, `ineffective`, `conflict`, `round-limit` or `stopped`, in `report.unfixed`), or resolved by an earlier fix. Every rule's fix is tested with *fix, re-analyze, assert the issue is gone* (`chartlint.testing.assert_round_trip`).

### `Recommender` (Stage 2)
`recommend(table, goal) -> list[ChartSpec]`. Because its output is an ordinary ChartSpec, recommendations go through the same lint pipeline, so ChartLint never recommends a misleading chart.

## Package boundaries

| Package | May depend on | Must not depend on |
|---|---|---|
| `core` (`chartlint`) | pydantic, stdlib | FastAPI, anything web |
| `api` (`chartlint_api`) | `core`, FastAPI | n/a. Business logic belongs in `core`. |
| `web` | the API over HTTP, and generated TS types | Python code directly |

The web app's TypeScript types are **generated**. Pydantic exports JSON Schemas to `schemas/`, and json-schema-to-typescript turns them into `web/src/generated/`. CI fails if either is stale, so the frontend and backend share one source of truth.

## Security note

The API's matplotlib adapter (`chartlint.adapters.matplotlib_static`) reads code with Python's `ast` module and **never executes it**: data comes only from literals via `ast.literal_eval`, and any statement outside the documented subset is rejected with its line number. Arbitrary user code could do anything, so parsing statically is what makes it safe to host the API publicly. The tradeoff is coverage, which the CLI covers instead: `chartlint check script.py` runs the script on the user's own machine and inspects the live figures (`chartlint.adapters.matplotlib_figure`, which needs the optional `chartlint[matplotlib]` extra and is never imported by the API; the API's Docker image doesn't even install matplotlib).

Both matplotlib adapters fill the same model of what's drawn (`adapters/_matplotlib_model.py`), and one builder turns it into a ChartSpec, so they can't interpret a chart differently. Tests execute snippets *and* parse them and require identical specs. Security tests run hostile inputs under a Python audit hook (PEP 578) and assert no exec, import, open or process events fire during parsing.
