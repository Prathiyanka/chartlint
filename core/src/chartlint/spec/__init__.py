"""ChartSpec and Issue schemas: the single typed contract shared by every component.

See ``docs/proposals/0001-chartspec-and-issue.md`` for the design and its tradeoffs.
"""

from chartlint.spec.chart import (
    SPEC_VERSION,
    Axis,
    ChartSpec,
    Effects,
    Encoding,
    FieldEncoding,
    FieldType,
    Layer,
    Mark,
    MarkType,
    Resolve,
    Scale,
    ScaleType,
    Size,
    SizeEncoding,
    SourceKind,
    SpecMeta,
)
from chartlint.spec.data import (
    DEFAULT_MAX_ROWS,
    ColumnStats,
    DataSample,
    Dataset,
    Monotonic,
    NumericStats,
    Scalar,
    TemporalStats,
)
from chartlint.spec.edit import Change, replace_at
from chartlint.spec.issue import (
    SEVERITY_THRESHOLDS,
    AxisRegion,
    ChartPartRegion,
    DataRangeRegion,
    ImageBoxRegion,
    Issue,
    MarksRegion,
    Region,
    Severity,
    severity_for,
)
from chartlint.spec.notice import Notice
from chartlint.spec.pointer import JsonPointer, PointerError
from chartlint.spec.provenance import EXPLICIT_PROVENANCE, FieldProvenance, ValueSource
from chartlint.spec.report import AnalysisReport, AppliedFix
from chartlint.spec.score import ScoreBreakdown, ScoreContribution, score_issues

__all__ = [
    "DEFAULT_MAX_ROWS",
    "EXPLICIT_PROVENANCE",
    "SEVERITY_THRESHOLDS",
    "SPEC_VERSION",
    "AnalysisReport",
    "AppliedFix",
    "Axis",
    "AxisRegion",
    "Change",
    "ChartPartRegion",
    "ChartSpec",
    "ColumnStats",
    "DataRangeRegion",
    "DataSample",
    "Dataset",
    "Effects",
    "Encoding",
    "FieldEncoding",
    "FieldProvenance",
    "FieldType",
    "ImageBoxRegion",
    "Issue",
    "JsonPointer",
    "Layer",
    "Mark",
    "MarkType",
    "MarksRegion",
    "Monotonic",
    "Notice",
    "NumericStats",
    "PointerError",
    "Region",
    "Resolve",
    "Scalar",
    "Scale",
    "ScaleType",
    "ScoreBreakdown",
    "ScoreContribution",
    "Severity",
    "Size",
    "SizeEncoding",
    "SourceKind",
    "SpecMeta",
    "TemporalStats",
    "ValueSource",
    "replace_at",
    "score_issues",
    "severity_for",
]
