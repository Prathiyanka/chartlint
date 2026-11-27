"""Example specs shared by the schema tests."""

from typing import Literal

import pytest

from chartlint.spec.chart import (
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
    SourceKind,
    SpecMeta,
)
from chartlint.spec.data import Dataset
from chartlint.spec.provenance import FieldProvenance, ValueSource


@pytest.fixture
def bar_spec() -> ChartSpec:
    """A truncated bar chart: y starts at 95 while values are 96 to 99."""
    return ChartSpec(
        title="Quarterly sales",
        data=Dataset(columns={"quarter": ("Q1", "Q2", "Q3"), "sales": (96.0, 97.5, 99.0)}),
        layers=(
            Layer(
                mark=Mark(type=MarkType.BAR),
                encoding=Encoding(
                    x=FieldEncoding(field="quarter", type=FieldType.ORDINAL, axis=Axis()),
                    y=FieldEncoding(
                        field="sales",
                        type=FieldType.QUANTITATIVE,
                        scale=Scale(type=ScaleType.LINEAR, domain=(95.0, 100.0), zero=False),
                        axis=Axis(title="Sales ($M)"),
                    ),
                ),
            ),
        ),
        size=Size(width=400, height=300),
        meta=SpecMeta(source=SourceKind.VEGA_LITE),
    )


def _line(field: str, domain: tuple[float, float], orient: Literal["left", "right"]) -> Layer:
    return Layer(
        mark=Mark(type=MarkType.LINE),
        encoding=Encoding(
            x=FieldEncoding(field="year", type=FieldType.TEMPORAL, axis=Axis(title="Year")),
            y=FieldEncoding(
                field=field,
                type=FieldType.QUANTITATIVE,
                scale=Scale(domain=domain),
                axis=Axis(title=field, orient=orient),
            ),
        ),
    )


@pytest.fixture
def dual_axis_spec() -> ChartSpec:
    return ChartSpec(
        data=Dataset(
            columns={
                "year": ("2020-01-01", "2021-01-01", "2022-01-01"),
                "revenue": (10.0, 12.0, 15.0),
                "headcount": (100.0, 101.0, 103.0),
            }
        ),
        layers=(_line("revenue", (0, 16), "left"), _line("headcount", (99, 104), "right")),
        resolve=Resolve(y="independent"),
        size=Size(width=600, height=300),
        meta=SpecMeta(
            source=SourceKind.MATPLOTLIB,
            provenance={
                "/layers/1/encoding/y/scale/domain": FieldProvenance(source=ValueSource.INFERRED)
            },
        ),
    )


@pytest.fixture
def pie_spec() -> ChartSpec:
    """A 3D pie read from an image, with slices summing to 115%."""
    return ChartSpec(
        data=Dataset(columns={"party": ("A", "B", "C"), "share": (45.0, 40.0, 30.0)}),
        layers=(
            Layer(
                mark=Mark(type=MarkType.ARC, effects=Effects(three_d=True, tilt_degrees=50)),
                encoding=Encoding(
                    theta=FieldEncoding(field="share", type=FieldType.QUANTITATIVE),
                    color=FieldEncoding(field="party", type=FieldType.NOMINAL),
                ),
            ),
        ),
        size=Size(width=300, height=300),
        meta=SpecMeta(
            source=SourceKind.IMAGE,
            provenance={
                "/data/columns/share": FieldProvenance(
                    source=ValueSource.ESTIMATED, confidence=0.8
                ),
                "/data/columns/share/2": FieldProvenance(
                    source=ValueSource.ESTIMATED, confidence=0.5
                ),
            },
        ),
    )


@pytest.fixture(params=["bar_spec", "dual_axis_spec", "pie_spec"])
def any_spec(request: pytest.FixtureRequest) -> ChartSpec:
    spec = request.getfixturevalue(request.param)
    assert isinstance(spec, ChartSpec)
    return spec
