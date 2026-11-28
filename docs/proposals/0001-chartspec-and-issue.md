# Proposal 0001: ChartSpec and Issue schemas

**Status:** ✅ Accepted with amendments (2026-11-27). Implemented in [`core/src/chartlint/spec/`](../../core/src/chartlint/spec).
The amendments from review are marked **[Amended]** below, and the [decision log](#decision-log) records the review answers.

## Why this matters
Every adapter writes ChartSpecs and every rule, fixer and UI component reads them. A wrong call here gets expensive later. The schema has to make the eight Stage 1 rules **easy to write**, and it has to make room for the Stage 2 components without a breaking change:

- the image adapter, which produces uncertain values
- the ML classifier, which is another source of Issues
- the recommender, which produces specs

## Decisions

### D1. A normalized internal model, not raw Vega-Lite, with passthrough **[Amended]**
ChartSpec is a normalized model that uses Vega-Lite's vocabulary (`mark`, `encoding`, `field`, `type`, `scale`, `axis`, `resolve`) and is compiled to Vega-Lite for rendering. That's the same reason compilers use an IR: N front ends × M analyses becomes N + M pieces of work instead of N × M.

**Passthrough, so rendering round-trips:**
- `ChartSpec`, `Layer`, `Mark`, `Encoding`, `FieldEncoding`, `Scale` and `Axis` each have a `vl_passthrough: dict[str, JSON]` holding the Vega-Lite properties we don't model, such as `strokeWidth`, `tooltip`, `labelAngle`, `nice` and `config`. Rules never read it. The VL compiler merges it back in.
- `ChartSpec.vl_unmodeled_layers` holds whole VL layers we don't model, for example a `text` layer. They're drawn on top as-is, and the adapter emits a notice that they weren't analyzed.

**Passthrough can't hide meaning.** Each model rejects passthrough keys that are either modeled, such as `scale.domain`, or *semantic*, meaning they change what is drawn in ways rules must see:

- `scale.domainMin`, `domainMax`, `domainMid` and `domainRaw`
- `encoding.x2` and `y2`
- the field-level `bin`, `timeUnit`, `sort` and `title`
- the layer-level `data` and `transform`

The adapter has to lower these into modeled fields or reject them, so a misleading axis range can't slip past the rules through passthrough.

### D2. Store *effective* values
Each adapter resolves its library's defaults, so `Scale.domain` is the domain that is actually drawn. Provenance (D4) records whether a value was explicit, a default, inferred, estimated or fixed. Rules see one consistent truth and can still tell "the author truncated the axis" apart from "this is the library default".

### D3. Inline, columnar data with full-data stats **[Amended]**
- Data is stored as inline columns: `{"sales": (96, 97.5, 99)}`. Temporal values are ISO-8601 strings, and continuous temporal domains are epoch ms.
- **Row cap.** `Dataset.from_columns(columns, max_rows=5000)` takes a configurable cap.
- **Stats come from the full data, before sampling.** For each column we compute the count, nulls and distinct values. Numeric columns also get min, max, sum and monotonicity. Temporal columns also get the full date range, the min and max gap, and monotonicity.
- **How sampling works.** When data is over the cap, the columns are sampled systematically. Sampling is deterministic, keeps row order, and always keeps the first and last rows. The sample is used **only for rendering**. The full-data stats are stored in `Dataset.sample.stats`.
- **Rules read `dataset.stats`, never raw columns, for aggregate facts.** On unsampled data, `stats` is computed from the columns. On sampled data, it returns the stored full-data stats.
- **Sampling is surfaced.** `Dataset.sampling_notice()` produces a `data-sampled` Notice, which the pipeline puts in `AnalysisReport.notices` for the API and UI to show.

**Aggregation [Decided 2026-11-27]:** the Dataset holds the values that are actually drawn.

- When an encoding aggregates, for example `sum(sales)` per region, the **adapter aggregates the full data before sampling**.
- It stores one row per drawn mark, in a column named after the aggregate, for example `sum_sales`. It sets that encoding's `aggregate` back to `None`, so nothing is aggregated twice, and keeps a readable axis title such as "Sum of sales".
- Rules judge drawn values. `stats["sum_sales"]` describes the bars themselves.
- Stats for the raw, pre-aggregation columns may be added later as extra context, as an optional `Dataset.source_stats`. Rules must not rely on them to judge what is drawn.

### D4. Unknown means `None`, and provenance is a separate sparse map **[Amended]**
- A `None` field means unknown. Rules that need it skip the check rather than guess.
- `meta.provenance` maps a JSON Pointer to `{source, confidence}`, for example `"/layers/0/encoding/y/scale/domain"`. An entry applies to its pointer and everything under it, and the longest matching prefix wins.
- **The helper `spec.provenance_of(ptr)` and `spec.confidence_of(ptr)`** returns explicit with confidence 1.0 when no entry matches.
- **No dangling provenance.** A ChartSpec validator rejects any entry whose pointer doesn't resolve to a non-`None` value. That makes a dangling entry impossible to construct, and tests cover it.
- **Fixers edit only through `replace_at(spec, ptr, value)`.** It works in four steps:
  1. It drops provenance entries at and under `ptr`.
  2. It records `ptr` as `fixed`, or records nothing if the new value is `None`.
  3. It re-validates the whole spec.
  4. It returns the `Change(path, before, after)`.

### D5. One `Layer` type with a `mark.type` field **[Amended]**
- **Required-field checks run on every change.** Validators check the required channels: x and y for cartesian marks, theta for `arc`. They also check forbidden channels: an arc can't have x or y, and a cartesian mark can't have theta. Every field must exist in the data, and all layers must share one coordinate system.
- **Every way of changing a spec is validated.** Models are frozen, `model_copy(update=...)` is overridden to re-validate, and `replace_at` re-validates. So a what-if switch from `bar` to `arc` without a theta channel fails right away, with a clear error.
- **Dual y-axes** are two or more layers with a `y` encoding plus `resolve.y = "independent"`, each with its own `axis.orient` (left or right). An independent y with fewer than two y layers is rejected. `spec.has_dual_y` reports whether a spec has one.

### D6. Regions are semantic, in data space, not pixels
`Region` is a union discriminated on `kind`:

- `axis`
- `data_range`, for example the hidden band from 0 to 95
- `marks`, which addresses marks by row index
- `chart`
- `image_box`, reserved for Stage 2 image input, with normalized 0–1 coordinates

The UI maps regions to pixels with Vega's scale functions. That way, highlights survive resizing and work on both the original and the corrected chart.

### D7. Strength, derived severity, and the score breakdown **[Amended]**
- **`strength` is the single source of truth.** It's in [0, 1] and continuous, defined per rule, for example a normalized lie factor.
- **`severity` is derived from strength** using fixed thresholds, so the two can't disagree. It's serialized, but input with a severity that doesn't match the strength is rejected.

  | strength | severity |
  |---|---|
  | < 0.20 | info |
  | 0.20 – 0.45 | low |
  | 0.45 – 0.70 | medium |
  | ≥ 0.70 | high |
- **`confidence`** is in [0, 1] and comes from provenance or from the ML classifier.
- **Score (noisy-OR):** `score = 1 − Π(1 − strengthᵢ·confidenceᵢ)`. It's bounded, monotonic and doesn't depend on order, and ten small issues never add up to more than 100%.
- **Per-issue breakdown.** `AnalysisReport.score` is a `ScoreBreakdown`, which holds the total and each issue's `weight` (strength × confidence) and `share` of the total.
  - The shares **add up exactly to the score**. Noisy-OR is additive in log space: `−ln(1 − score) = Σ −ln(1 − wᵢ)`. So each issue's share is proportional to its `−ln(1 − wᵢ)`.
  - The score is computed from the issues and can't be set independently. A stale score in the input is rejected.
- Issue ids are stable (`"{rule_id}:{layer}:{channel}"`), so the UI keeps an issue selected while what-if re-runs happen.

### D8. Fixes report their changes
`AppliedFix.changes` is a list of `Change(path, before, after)`. It powers UI copy like "y-axis start: 95 → 0" and makes fixes auditable in tests. The report also checks that every fix refers to an issue that exists.

### D9. Immutability and versioning
- Models are `frozen=True`, `extra="forbid"` and `allow_inf_nan=False`, and collections are tuples.
- `spec_version: "0.1"` is on ChartSpec and AnalysisReport.
- JSON Schemas are exported to `schemas/`, and a test fails if they're out of date. That keeps the planned TypeScript type generation tied to the Python models.

### D10. Room for annotations later (not built) **[Added]**
Facets and text annotations are out of scope for Stage 1. The schema leaves room for annotations in three ways:

1. Today, VL text layers round-trip through `vl_unmodeled_layers`. They render but aren't analyzed.
2. Later, an optional `ChartSpec.annotations: tuple[Annotation, ...] = ()` field is additive. It's a minor version bump, and existing specs stay valid.
3. `Region` is an open discriminated union, so an `annotation` region kind can be added without touching the existing kinds.

## Schema at a glance
```
ChartSpec
├─ spec_version, title?, description?
├─ data: Dataset { columns, sample?: { original_rows, method, stats } }   .stats → full-data stats
├─ layers: (Layer, ...)≥1
│   └─ Layer { mark: Mark{type, color?, inner_radius?, effects{three_d, tilt_degrees?}},
│              encoding: Encoding{ x?, y?, color?, size?, theta? }, name? }
│        FieldEncoding { field, type, aggregate?, scale: Scale, axis?: Axis, legend?: Legend }
│        Scale { type?, domain?, categories?, zero?, reverse, range? }
│        Axis  { title?, orient?, labels, ticks, grid }
├─ resolve: { x, y : shared | independent }
├─ size: { width, height } → aspect_ratio
├─ meta: { source, provenance: {json_pointer: {source, confidence}} }
└─ vl_unmodeled_layers                       (+ vl_passthrough on most models)

AnalysisReport { spec_version, issues, score: ScoreBreakdown (derived), corrected?, fixes, notices }
Issue { id, rule_id, analyzer, strength, severity (derived), confidence, title, explanation,
        evidence, regions, fixable }
```

## How each Stage 1 rule reads the schema
| Rule | Reads |
|---|---|
| Truncated y-axis | `mark.type ∈ {bar, area}`, `y.scale.domain[0]` vs `stats[y].numeric.min`, and provenance |
| Dual-axis mismatch | `spec.has_dual_y`, each y layer's `scale.domain`, and stats ranges |
| Uneven time intervals | `x.type == temporal` with a band or point scale, plus `stats[x].temporal.min_gap_ms` and `max_gap_ms` |
| Non-monotonic time | `stats[x].temporal.monotonic` |
| Inverted axis | `scale.reverse` |
| Pie problems | `mark.type == arc`, `stats[theta].count` and `.numeric.sum` |
| 3D or area distortion | `mark.effects`, `size.mapping` |
| Extreme aspect ratio | `size.aspect_ratio` and the data range |
| Missing labels or zero baseline | `axis.title`, `axis.labels`, `scale.zero` |

## Not included (deliberately)
- Facets, small multiples, `repeat` and `concat`.
- Data transforms. Adapters lower them before building the spec.
- Text annotations (see D10).
- Plotly. The `SourceKind` exists, but the adapter isn't in Stage 1.
- The extension-point protocols (`InputAdapter`, `Analyzer`, `Rule`, `Recommender`). They land with the rule engine and adapter steps.

## Decision log
| # | Question | Decision |
|---|---|---|
| 1 | Normalized model vs raw VL | Normalized, **plus passthrough for unmodeled VL props** |
| 2 | Row cap | 5,000, configurable. **Stats on full data before sampling.** Sampled rows are for rendering only, and sampling is surfaced as a notice. |
| 3 | Provenance shape | Separate sparse map. **Fixer updates or removes entries.** Helper defaults to 1.0, and there's a dangling-pointer check. |
| 4 | Chart-type modeling | One Layer with a type field. **Validation on every change.** Dual y supported. |
| 5 | Strength vs severity | Continuous strength 0–1, **severity derived from it by fixed thresholds**, and the **score has a per-issue breakdown** |
| 6 | Exclusions | Small multiples and annotations excluded. **Leave room for annotations** (D10). |

### Amendment (2026-11-27): legends

`FieldEncoding.legend: Legend | None` (approved by the user) models a color or size legend: `title` and `visible` (false for Vega-Lite `legend: null`), with other legend properties in passthrough. `legend` is now reserved on `FieldEncoding`, so a legend can't hide in passthrough. `Encoding` rejects an axis on color, size or theta, and a legend on x, y or theta. A hidden legend no longer counts as naming the categories in `missing-axis-labels`.
