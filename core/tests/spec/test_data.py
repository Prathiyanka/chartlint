import pytest
from pydantic import ValidationError

from chartlint.spec.data import (
    DEFAULT_MAX_ROWS,
    ColumnStats,
    DataSample,
    Dataset,
    Monotonic,
    compute_column_stats,
    systematic_sample_indices,
)

# --- column stats ---------------------------------------------------------------------


def test_numeric_stats() -> None:
    s = compute_column_stats([3, 1.5, None, 2])
    assert (s.count, s.nulls, s.distinct) == (3, 1, 3)
    assert s.numeric is not None
    assert (s.numeric.min, s.numeric.max, s.numeric.sum) == (1.5, 3.0, 6.5)
    assert s.numeric.monotonic is Monotonic.NONE
    assert s.temporal is None


def test_booleans_are_not_numeric_and_differ_from_ints() -> None:
    s = compute_column_stats([True, 1, False, 0])
    assert s.numeric is None
    assert s.distinct == 4


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([1, 2, 2, 3], Monotonic.INCREASING),
        ([3, 2, 1], Monotonic.DECREASING),
        ([5, 5], Monotonic.CONSTANT),
        ([1, 3, 2], Monotonic.NONE),
        ([7], Monotonic.CONSTANT),
    ],
)
def test_monotonicity(values: list[int], expected: Monotonic) -> None:
    numeric = compute_column_stats(values).numeric
    assert numeric is not None
    assert numeric.monotonic is expected


def test_numeric_gaps_between_distinct_sorted_values() -> None:
    numeric = compute_column_stats([2021, 2010, 2015, 2020, 2015]).numeric
    assert numeric is not None
    assert (numeric.min_gap, numeric.max_gap) == (1, 5)
    assert numeric.integers is True


@pytest.mark.parametrize("values", [[7], [3, 3]])
def test_numeric_gaps_need_two_distinct_values(values: list[int]) -> None:
    numeric = compute_column_stats(values).numeric
    assert numeric is not None
    assert (numeric.min_gap, numeric.max_gap) == (None, None)


def test_fractional_values_are_not_integers() -> None:
    numeric = compute_column_stats([2010, 2010.5]).numeric
    assert numeric is not None
    assert numeric.integers is False
    assert compute_column_stats([2010.0, 2011.0]).numeric.integers is True  # type: ignore[union-attr]


def test_numeric_gaps_use_all_rows_before_sampling() -> None:
    years = [2000, 2001, 2002, 2003, 2010]
    data = Dataset.from_columns({"year": years}, max_rows=2)
    assert data.columns["year"] == (2000, 2010)
    numeric = data.stats["year"].numeric
    assert numeric is not None
    assert (numeric.min_gap, numeric.max_gap) == (1, 7)


def test_temporal_stats_range_gaps_and_order() -> None:
    s = compute_column_stats(["2020-01-01", "2020-03-01", "2020-02-01", "2020-03-01"])
    t = s.temporal
    assert t is not None
    assert (t.min, t.max) == ("2020-01-01", "2020-03-01")
    day = 86_400_000
    assert t.min_gap_ms == 29 * day  # Feb 2020 (leap year)
    assert t.max_gap_ms == 31 * day  # Jan
    assert t.monotonic is Monotonic.NONE
    assert s.numeric is None


def test_non_iso_strings_are_not_temporal() -> None:
    assert compute_column_stats(["2020-01-01", "soon"]).temporal is None
    assert compute_column_stats(["Q1", "Q2"]).temporal is None


def test_single_timestamp_has_no_gaps() -> None:
    t = compute_column_stats(["2020-01-01T00:00:00+00:00"]).temporal
    assert t is not None
    assert t.min_gap_ms is None
    assert t.max_gap_ms is None


def test_all_null_column() -> None:
    s = compute_column_stats([None, None])
    assert (s.count, s.nulls, s.numeric, s.temporal) == (0, 2, None, None)


# --- sampling -------------------------------------------------------------------------


def test_sample_indices_are_ordered_and_keep_endpoints() -> None:
    idx = systematic_sample_indices(1000, 10)
    assert len(idx) == 10
    assert idx[0] == 0
    assert idx[-1] == 999
    assert idx == sorted(set(idx))


def test_sample_indices_under_cap_keep_everything() -> None:
    assert systematic_sample_indices(3, 10) == [0, 1, 2]


def test_sample_indices_reject_tiny_cap() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        systematic_sample_indices(10, 1)


def test_default_cap_is_5000() -> None:
    assert DEFAULT_MAX_ROWS == 5000


def test_under_cap_is_not_sampled() -> None:
    ds = Dataset.from_columns({"x": [1, 2, 3]})
    assert not ds.is_sampled
    assert ds.sample is None
    assert ds.sampling_notice() is None
    assert ds.n_rows == ds.original_rows == 3


def test_stats_are_computed_on_full_data_before_sampling() -> None:
    # The spike at row 5 and the late date fall *between* sampled rows.
    n = 101
    values = [10.0] * n
    values[5] = 999.0
    dates = [f"2020-01-{1 + i % 28:02d}" for i in range(n)]
    dates[7] = "2031-06-15"
    ds = Dataset.from_columns({"v": values, "d": dates}, max_rows=11)

    assert ds.is_sampled
    assert ds.n_rows == 11
    assert ds.original_rows == n
    assert 999.0 not in ds.columns["v"]  # not rendered...
    v_stats, d_stats = ds.stats["v"], ds.stats["d"]
    assert v_stats.numeric is not None
    assert d_stats.temporal is not None
    assert v_stats.numeric.max == 999.0  # ...but analysis still sees it
    assert v_stats.numeric.sum == 10.0 * (n - 1) + 999.0
    assert v_stats.count == n
    assert d_stats.temporal.max == "2031-06-15"


def test_sampled_rows_stay_aligned_across_columns() -> None:
    ds = Dataset.from_columns({"i": list(range(50)), "s": [str(i) for i in range(50)]}, max_rows=5)
    assert [str(i) for i in ds.columns["i"]] == list(ds.columns["s"])


def test_sampling_is_deterministic() -> None:
    cols = {"x": list(range(10_000))}
    assert Dataset.from_columns(cols) == Dataset.from_columns(cols)


def test_cap_is_configurable() -> None:
    assert Dataset.from_columns({"x": list(range(100))}, max_rows=20).n_rows == 20


def test_sampling_notice() -> None:
    ds = Dataset.from_columns({"x": list(range(12_000))})
    notice = ds.sampling_notice()
    assert notice is not None
    assert notice.code == "data-sampled"
    assert notice.details == {"rendered_rows": 5000, "original_rows": 12_000}
    assert "5,000 of 12,000" in notice.message


def test_sampled_dataset_round_trips_through_json() -> None:
    ds = Dataset.from_columns({"x": list(range(30))}, max_rows=4)
    again = Dataset.model_validate_json(ds.model_dump_json())
    assert again == ds
    assert again.stats["x"].count == 30


# --- validation -----------------------------------------------------------------------


def test_unequal_columns_rejected() -> None:
    with pytest.raises(ValidationError, match="unequal lengths"):
        Dataset(columns={"a": (1, 2), "b": (1,)})
    with pytest.raises(ValueError, match="unequal lengths"):
        Dataset.from_columns({"a": [1, 2], "b": [1]})


def _stats() -> ColumnStats:
    return ColumnStats(count=1, nulls=0, distinct=1)


def test_sample_stats_must_cover_columns() -> None:
    with pytest.raises(ValidationError, match="one entry per column"):
        Dataset(
            columns={"a": (1,), "b": (2,)},
            sample=DataSample(original_rows=9, stats={"a": _stats()}),
        )


def test_sample_must_be_smaller_than_original() -> None:
    with pytest.raises(ValidationError, match="must exceed"):
        Dataset(columns={"a": (1, 2)}, sample=DataSample(original_rows=2, stats={"a": _stats()}))


def test_nan_rejected() -> None:
    with pytest.raises(ValidationError):
        Dataset(columns={"a": (float("nan"),)})


def test_frozen() -> None:
    ds = Dataset(columns={"a": (1,)})
    with pytest.raises(ValidationError):
        ds.columns = {}  # type: ignore[misc]


def test_cached_stats_do_not_affect_equality() -> None:
    a, b = Dataset(columns={"a": (1, 2)}), Dataset(columns={"a": (1, 2)})
    _ = a.stats  # populate the cache on one side only
    assert a == b
    assert "stats" not in a.model_dump()
