# Proposal 0001: ChartSpec and Issue schemas

**Status:** 🟡 Draft, awaiting review. Nothing is built on these schemas until they're approved.
**Code sketch:** [`chartspec_sketch.py`](chartspec_sketch.py). It is type-checked and linted, and running it validates three example specs and a report.

## Why this matters
Every adapter writes ChartSpecs and every rule, fixer and UI component reads them. A wrong call here gets expensive later. The schema has to make the eight Stage 1 rules **easy to write**, and it has to make room for the Stage 2 components without a breaking change:

- the image adapter, which produces uncertain values
- the ML classifier, which is another source of Issues
- the recommender, which produces specs

## Decisions, with tradeoffs

### D1. A normalized internal model, *not* raw Vega-Lite
| Option | Pros | Cons |
|---|---|---|
| A. Store Vega-Lite JSON as-is | No converter needed, and it renders directly | VL has many ways to say one thing: shorthand, `layer`, `repeat`, `transform` and config defaults. Every rule would need to handle all of them. VL also can't express 3D effects, provenance or "unknown". |
| **B. Normalized model, VL-flavored names, compiled to VL for rendering** ✅ | One canonical form, so rules stay short. The model carries what VL can't. It is strongly typed end to end. | We have to write `to_vega_lite()`, and the VL adapter becomes a real parser. VL features we don't model are lost, but we report them as adapter warnings. |

**Recommendation: B.** It's the same reason compilers use an IR: N front ends × M analyses becomes N + M pieces of work instead of N × M. Vocabulary stays close to VL (`mark`, `encoding`, `field`, `type`, `scale`, `axis`, `resolve`), so the compiler step is thin.

### D2. Store *effective* values, not just what the author wrote
Libraries have different defaults. Vega-Lite bar charts include zero by default, while matplotlib autoscales with 5% margins. If the spec stored only what the author typed, every rule would have to re-implement every library's defaults.

**Recommendation:** each adapter resolves defaults, so for example `Scale.domain` is the domain that will actually be drawn. **Provenance** then records *where each value came from* (see D4). Rules see one consistent truth and can still tell "the author truncated the axis on purpose" apart from "this is the library default".

### D3. Inline, columnar data
| Option | Pros | Cons |
|---|---|---|
| **Inline columns** `{"sales": (96, 97.5, 99)}` ✅ | Rules need real values: pie sums, time gaps, data min vs axis min. Columnar form makes column statistics trivial, and equal lengths are validated once. | Large datasets bloat the payload, so the API caps row count. |
| Inline rows (VL `values`) | Matches VL | Every rule has to scan dicts, and keys can be inconsistent |
| URL or reference | Small payload | The server would have to fetch user-supplied URLs, which is an SSRF risk. It isn't needed for Stage 1. |

**Recommendation:** inline columnar. Converting to VL rows happens in `to_vega_lite()`. Temporal values are ISO strings and continuous temporal domains are epoch ms. A `DataRef` variant can be added later as a union member without breaking anything.

### D4. Represent "unknown" explicitly, and record provenance
The image adapter will read an axis range off pixels with some uncertainty, or fail to read it at all.

- A **`None` field means unknown.** Rules that need it skip the check rather than guess.
- **`meta.provenance`** is a sparse map from JSON Pointer to `{source, confidence}`. `source` is one of `explicit`, `default`, `inferred`, `estimated` or `fixed`. A missing path means explicit with confidence 1.0, so code adapters write almost nothing.
- Rules multiply their Issue's `confidence` by the confidence of the evidence they relied on.

*Alternative considered:* wrapping every field as `Uncertain[T] = {value, confidence}`. That's more precise, but it makes every rule and every fixer unwrap values, and it doubles the size of the generated TypeScript types. A sparse side map keeps the common case, code input, clean.

### D5. Chart type: one `Layer` model with a `mark` enum and a validator
| Option | Pros | Cons |
|---|---|---|
| **One `Layer` with `mark.type` plus a validator for required channels** ✅ | Close to VL. Switching chart type in the what-if controls is a one-field change. Few models. | The type system won't stop a pie from having an `x`. The validator catches it at runtime. |
| Discriminated union `BarLayer \| PieLayer \| ...` | Impossible states can't be represented, and you get exhaustive `match` | Switching chart type means converting between models. 6+ models duplicate x/y. |

**Recommendation:** one Layer plus a validator. What-if chart-type switching is a headline UI feature, and the validator gives the same guarantees at the boundary.

**Multi-layer specs** cover dual axes: two layers with `resolve.y = "independent"` and axes oriented left and right, the same as VL. **Pie** is `arc` with a `theta` channel, as in VL, and a donut adds `inner_radius`. **3D and tilt** live in `mark.effects`, which VL can't render. The renderer draws the flat version and the UI shows a "rendered without 3D" badge. **Size encoding** records `mapping: area | radius | length`, because mapping a value to radius is a classic distortion.

### D6. Issue regions are semantic, in data space, not pixels
| Option | Pros | Cons |
|---|---|---|
| **Data-space regions** (axis, data range, marks by row, chart part) ✅ | Renderer-independent. They survive resizing. The *same* region can be highlighted on both the original and the corrected chart. Testable without rendering. | The UI has to map them to pixels. That's easy with Vega's `view.scale(...)` API. |
| Pixel boxes | Trivial to draw | Tied to one rendering size, and meaningless for code input |

**Recommendation:** a discriminated union on `kind`: `axis`, `data_range`, `marks`, `chart`, and a reserved `image_box` with normalized 0–1 coordinates for Stage 2 image input.

### D7. Severity, magnitude, and the misleadingness score
Each Issue carries three numbers:

- **`severity`** is `info`, `low`, `medium` or `high`. It's a coarse label for people and drives icons and sorting.
- **`magnitude`** is in [0, 1] and continuous, defined per rule. For truncation, for example, it's a normalized [Tufte lie factor](https://en.wikipedia.org/wiki/Lie_factor). It makes the **what-if score move smoothly** as you drag the y-axis start, instead of jumping between severity buckets.
- **`confidence`** is in [0, 1] and comes from provenance or from the ML classifier.

**Score = noisy-OR:** `1 − Π(1 − w(severity) · magnitude · confidence)`.

- It's bounded in [0, 1].
- It's monotonic, so adding an issue never lowers the score.
- Ten small issues don't add up to more than 100%.
- It doesn't depend on order.

The UI shows it as 0–100. *Alternatives:* a plain sum, which is unbounded and needs clipping, or a max, which ignores multiple issues.

**Issue ids are stable** (`"{rule_id}:{layer}:{channel}"`), so the UI keeps an issue selected while what-if controls re-run the analysis. `evidence` is a structured dict, such as `{"baseline": 95, "data_min": 96}`, so the UI can show numbers and tests can assert on them without parsing prose.

### D8. Fixes report their changes
`Rule.fix` returns `(new_spec, AppliedFix)`, and `AppliedFix.changes` is a list of `{path, before, after}`. That powers UI copy like *"y-axis start: 95 → 0"* and makes fixes auditable in tests. Fixed fields get `provenance.source = "fixed"`.

### D9. Immutability and versioning
- Models are `frozen=True, extra="forbid"`, and collections are tuples. Fixers use `model_copy(update=...)`, with a small `replace_at(spec, pointer, value)` helper for nested edits.
- Pydantic `frozen` blocks attribute assignment but not mutation inside dicts. A test fixture will deep-compare each spec before and after every rule and fixer, to enforce "pure" for real.
- `extra="forbid"` means typos in input JSON fail loudly instead of being silently ignored.
- `spec_version: Literal["0.1"]` is on both ChartSpec and AnalysisReport. Breaking changes bump the version, and the API rejects versions it doesn't know.

## Schema at a glance
```
ChartSpec
├─ spec_version, title?, description?
├─ data: Dataset { columns: {name: (scalar, ...)} }
├─ layers: (Layer, ...)≥1
│   └─ Layer { mark: Mark{type, color?, inner_radius?, effects{three_d, tilt_degrees?}},
│              encoding: { x?, y?, color?, size?, theta? : FieldEncoding },
│              name? }
│        FieldEncoding { field, type, aggregate?, scale: Scale, axis?: Axis }
│        Scale { type?, domain?, categories?, zero?, reverse, range? }
│        Axis  { title?, orient?, labels, ticks, grid }
├─ resolve: { x, y : shared | independent }
├─ size: { width, height } → aspect_ratio
└─ meta: { source, provenance: {json_pointer: {source, confidence}} }

AnalysisReport { spec_version, issues: (Issue,...), score, corrected?: ChartSpec, fixes: (AppliedFix,...) }
Issue { id, rule_id, analyzer, severity, magnitude, confidence, title, explanation,
        evidence: {k: v}, regions: (Region,...), fixable }
Region = axis | data_range | marks | chart | image_box   (discriminated on "kind")
```

## How each Stage 1 rule reads the schema (sanity check)
| Rule | Reads |
|---|---|
| Truncated y-axis | `mark.type ∈ {bar, area}`, `y.scale.domain[0]` vs 0, `y.scale.zero`, data min, and provenance (explicit vs default) |
| Dual-axis mismatch | `resolve.y == independent`, both layers' `y.scale.domain`, and the data ranges |
| Uneven time intervals | `x.type == temporal` with a band or point scale, plus the gaps between x values |
| Inverted axis | `scale.reverse` |
| Pie problems | `mark.type == arc`, slice count, and the sum of the theta column |
| 3D or area distortion | `mark.effects.three_d`, `tilt_degrees`, `size.mapping` |
| Extreme aspect ratio | `size.aspect_ratio` and line slopes (banking to 45°) |
| Missing labels or zero baseline | `axis.title`, `axis.labels`, `scale.zero` |

Each rule maps directly onto fields in the schema, and none needs library-specific knowledge.

## Extension protocols (in the sketch)
`InputAdapter.parse(source) -> AdapterResult(spec, warnings)`, `Analyzer.analyze(spec) -> list[Issue]`, `Rule.check` and `Rule.fix`, and `Recommender.recommend(data, goal) -> list[ChartSpec]`. Because the recommender outputs ChartSpecs, its output runs through the linter like everything else.

## Not included (deliberately)
- Facets, small multiples, `repeat` and `concat`. Add them later as `ChartSpec.facet`.
- Data transforms such as filter, calculate and bin. Adapters apply them before building the spec.
- Text annotations. Could be added if a future rule needs them, for example "annotation contradicts data".
- Plotly. The `SourceKind` exists, but the adapter isn't in Stage 1.

## Questions for you
1. **D1:** do you agree with a normalized model over raw Vega-Lite?
2. **D3:** is a row cap for the API OK, for example 5,000 rows? Larger data would be sampled with a warning.
3. **D4:** a sparse provenance map, or a per-field `Uncertain[T]` wrapper?
4. **D5:** one Layer plus a validator, or a discriminated union per chart type?
5. **D7:** keep `magnitude` separate from `severity`, or use severity alone (simpler, but the score moves in steps)?
6. **Scope:** do any of the exclusions above (facets, annotations) matter for your demo examples?
