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

These interfaces are fixed now, so the Stage 2 components can plug in without refactoring. Exact signatures are in the schema proposal.

### `InputAdapter`
`parse(source) -> AdapterResult`, where `AdapterResult` holds the `spec`, a list of `warnings`, and `provenance`.

- **Warnings** report what couldn't be represented, for example "`ax.annotate` ignored". An adapter never fails silently.
- **Provenance** records where each field came from and how confident the adapter is. Code adapters are always fully confident. The Stage 2 image adapter will report lower confidence for, say, an axis domain read off pixels, and analyzers can lower an issue's severity when its evidence is uncertain.

### `Analyzer`
`analyze(spec) -> list[Issue]`.

- `RuleEngine` is an Analyzer that runs every registered `Rule`.
- The Stage 2 ML classifier will be another Analyzer. A `Pipeline` runs all analyzers and merges or deduplicates their Issues.

### `Rule`
Each rule lives in its own module under `chartlint/rules/` and registers itself with a decorator. The registry discovers rules with `pkgutil`, so adding a rule means adding a file and nothing else. Each rule exposes:

- `id`, `title`, `default_severity`
- `check(spec) -> list[Issue]`
- optionally `fix(spec, issue) -> ChartSpec | None`

### `Fixer`
For each issue, the Fixer applies the matching rule's `fix`. Fixes are **pure**: they return a new spec and never mutate the input. Every fix is tested with *fix, re-analyze, assert the issue is gone*, and the honest fixtures must stay unchanged.

### `Recommender` (Stage 2)
`recommend(table, goal) -> list[ChartSpec]`. Because its output is an ordinary ChartSpec, recommendations go through the same lint pipeline, so ChartLint never recommends a misleading chart.

## Package boundaries

| Package | May depend on | Must not depend on |
|---|---|---|
| `core` (`chartlint`) | pydantic, stdlib | FastAPI, anything web |
| `api` (`chartlint_api`) | `core`, FastAPI | n/a. Business logic belongs in `core`. |
| `web` | the API over HTTP, and generated TS types | Python code directly |

The web app will get its TypeScript types by generating them from ChartSpec's JSON Schema, which Pydantic exports. That way the frontend and backend share one source of truth.

## Security note

The matplotlib adapter reads code with Python's `ast` module and **never executes it**. Arbitrary user code could do anything, so parsing statically is what makes it safe to host the API publicly. The tradeoff is coverage: only a documented, tested subset of matplotlib is supported, and anything else produces an explicit warning.
