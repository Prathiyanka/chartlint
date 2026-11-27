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
`Rule(id, title, rationale, check, fix=None)`, defined as a module-level `RULE` in its own module under `chartlint/rules/`. `discover_rules()` scans that package with `pkgutil`. It's a pure scan with no global registry, so adding a rule means adding a file.

- `check(spec) -> Iterable[Issue]` is a pure function of the spec.
- `fix(editor, issue) -> str | None` receives a `SpecEditor`, not a spec it could return. The editor's only write method is `editor.set(pointer, value)`, which calls `replace_at`. So every fix is re-validated, provenance-aware and recorded as `Change`s, and the fixer returns a human-readable description.

### Pipeline and fixing
`run_pipeline` first analyzes, then fixes **one issue per round**. Each round re-analyzes the current spec and fixes the strongest remaining original issue. Fixers always see fresh evidence, and an issue that an earlier fix already resolved disappears instead of being fixed twice. Every fix is tested with *fix, re-analyze, assert the issue is gone*.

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

The matplotlib adapter reads code with Python's `ast` module and **never executes it**. Arbitrary user code could do anything, so parsing statically is what makes it safe to host the API publicly. The tradeoff is coverage: only a documented, tested subset of matplotlib is supported, and anything else produces an explicit warning.
