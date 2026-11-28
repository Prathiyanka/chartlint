"""Inline columnar data, with statistics computed on the *full* data before sampling.

Rules must read aggregate facts (min, max, sums, date ranges, gaps) from
:attr:`Dataset.stats`, never from the raw columns. When a dataset is over the row cap, the
columns hold only a rendering sample, while ``stats`` still describes every original row.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from enum import StrEnum
from functools import cached_property
from typing import Literal

from pydantic import Field, model_validator

from chartlint.spec._base import StrictModel
from chartlint.spec.notice import Notice

# Temporal values travel as ISO-8601 strings, and the field's type says how to read them.
Scalar = str | int | float | bool | None

DEFAULT_MAX_ROWS = 5000


class Monotonic(StrEnum):
    """Order of values *as they appear in the rows* (non-null values only)."""

    INCREASING = "increasing"  # non-decreasing, not all equal
    DECREASING = "decreasing"  # non-increasing, not all equal
    CONSTANT = "constant"
    NONE = "none"


class NumericStats(StrictModel):
    min: float
    max: float
    sum: float
    monotonic: Monotonic
    # Gaps between consecutive *distinct* sorted values. None if fewer than 2 distinct.
    # Lets rules judge spacing (e.g. years 2010, 2015, 2020, 2021) without raw columns.
    min_gap: float | None
    max_gap: float | None
    integers: bool  # every value is a whole number (e.g. could be a year)


class TemporalStats(StrictModel):
    min: str  # ISO string of the earliest value, as written
    max: str
    min_ms: float  # epoch milliseconds (naive datetimes are read as UTC)
    max_ms: float
    # Gaps between consecutive *distinct* sorted timestamps. None if fewer than 2 distinct.
    min_gap_ms: float | None
    max_gap_ms: float | None
    monotonic: Monotonic


class ColumnStats(StrictModel):
    count: int = Field(ge=0)  # non-null values
    nulls: int = Field(ge=0)
    distinct: int = Field(ge=0)
    numeric: NumericStats | None = None  # set when every non-null value is a number
    temporal: TemporalStats | None = None  # set when every non-null value is an ISO date


def _monotonic(values: Sequence[float]) -> Monotonic:
    pairs = list(itertools.pairwise(values))
    if all(a == b for a, b in pairs):
        return Monotonic.CONSTANT
    if all(a <= b for a, b in pairs):
        return Monotonic.INCREASING
    if all(a >= b for a, b in pairs):
        return Monotonic.DECREASING
    return Monotonic.NONE


def parse_iso_ms(value: str) -> float | None:
    """Epoch milliseconds for an ISO-8601 date or datetime (naive is UTC), else None."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp() * 1000.0


def _numeric_stats(values: Sequence[Scalar]) -> NumericStats | None:
    # bool is a subclass of int, but True/False aren't magnitudes.
    if not values or not all(
        isinstance(v, int | float) and not isinstance(v, bool) for v in values
    ):
        return None
    nums = [float(v) for v in values if isinstance(v, int | float)]
    gaps = [b - a for a, b in itertools.pairwise(sorted(set(nums)))]
    return NumericStats(
        min=min(nums),
        max=max(nums),
        sum=math.fsum(nums),
        monotonic=_monotonic(nums),
        min_gap=min(gaps) if gaps else None,
        max_gap=max(gaps) if gaps else None,
        integers=all(n.is_integer() for n in nums),
    )


def _temporal_stats(values: Sequence[Scalar]) -> TemporalStats | None:
    if not values or not all(isinstance(v, str) for v in values):
        return None
    parsed: list[tuple[float, str]] = []
    for v in values:
        assert isinstance(v, str)
        ms = parse_iso_ms(v)
        if ms is None:
            return None
        parsed.append((ms, v))
    in_order = [ms for ms, _ in parsed]
    distinct = sorted(set(in_order))
    gaps = [b - a for a, b in itertools.pairwise(distinct)]
    earliest = min(parsed)
    latest = max(parsed)
    return TemporalStats(
        min=earliest[1],
        max=latest[1],
        min_ms=earliest[0],
        max_ms=latest[0],
        min_gap_ms=min(gaps) if gaps else None,
        max_gap_ms=max(gaps) if gaps else None,
        monotonic=_monotonic(in_order),
    )


def compute_column_stats(values: Sequence[Scalar]) -> ColumnStats:
    present = [v for v in values if v is not None]
    # Key on type too, so True and 1 (equal and same hash in Python) count as distinct.
    distinct = {(type(v).__name__, v) for v in present}
    return ColumnStats(
        count=len(present),
        nulls=len(values) - len(present),
        distinct=len(distinct),
        numeric=_numeric_stats(present),
        temporal=_temporal_stats(present),
    )


def systematic_sample_indices(n_rows: int, max_rows: int) -> list[int]:
    """Evenly spaced, ordered, deterministic indices that always include the first and last rows."""
    if max_rows < 2:
        raise ValueError("max_rows must be at least 2")
    if n_rows <= max_rows:
        return list(range(n_rows))
    step = (n_rows - 1) / (max_rows - 1)
    return [round(i * step) for i in range(max_rows)]


class DataSample(StrictModel):
    """Present only when the columns are a sample. Holds the full-data facts."""

    original_rows: int = Field(gt=0)
    method: Literal["systematic"] = "systematic"
    stats: dict[str, ColumnStats]


class Dataset(StrictModel):
    """Inline, columnar data. All columns have the same length."""

    columns: dict[str, tuple[Scalar, ...]]
    sample: DataSample | None = None

    @model_validator(mode="after")
    def _check_shape(self) -> Dataset:
        lengths = {len(v) for v in self.columns.values()}
        if len(lengths) > 1:
            raise ValueError(f"columns have unequal lengths: {sorted(lengths)}")
        if self.sample is not None:
            if set(self.sample.stats) != set(self.columns):
                raise ValueError("sample.stats must have exactly one entry per column")
            if self.sample.original_rows <= self.n_rows:
                raise ValueError("sample.original_rows must exceed the sampled row count")
        return self

    @classmethod
    def from_columns(
        cls, columns: Mapping[str, Sequence[Scalar]], *, max_rows: int = DEFAULT_MAX_ROWS
    ) -> Dataset:
        """Build a dataset, sampling to ``max_rows`` *after* computing full-data stats."""
        full = {name: tuple(values) for name, values in columns.items()}
        lengths = {len(v) for v in full.values()}
        if len(lengths) > 1:
            raise ValueError(f"columns have unequal lengths: {sorted(lengths)}")
        n_rows = lengths.pop() if lengths else 0
        indices = systematic_sample_indices(n_rows, max_rows)
        if len(indices) == n_rows:
            return cls(columns=full)
        stats = {name: compute_column_stats(values) for name, values in full.items()}
        sampled = {name: tuple(values[i] for i in indices) for name, values in full.items()}
        return cls(columns=sampled, sample=DataSample(original_rows=n_rows, stats=stats))

    @property
    def n_rows(self) -> int:
        """Rows present in ``columns``, which is the sample size when sampled."""
        return next((len(v) for v in self.columns.values()), 0)

    @property
    def original_rows(self) -> int:
        return self.sample.original_rows if self.sample else self.n_rows

    @property
    def is_sampled(self) -> bool:
        return self.sample is not None

    @cached_property
    def stats(self) -> Mapping[str, ColumnStats]:
        """Full-data statistics per column. Use these, not raw columns, in rules."""
        if self.sample is not None:
            return self.sample.stats
        return {name: compute_column_stats(values) for name, values in self.columns.items()}

    def sampling_notice(self) -> Notice | None:
        if self.sample is None:
            return None
        return Notice(
            code="data-sampled",
            message=(
                f"Showing {self.n_rows:,} of {self.sample.original_rows:,} rows. "
                "Analysis used all rows; the chart renders an evenly spaced sample."
            ),
            details={"rendered_rows": self.n_rows, "original_rows": self.sample.original_rows},
        )
