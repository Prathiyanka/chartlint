"""HTTP request and response models. The domain types come from :mod:`chartlint.spec`."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from chartlint.analysis import SettingInfo
from chartlint.spec import DEFAULT_MAX_ROWS, AnalysisReport

MAX_ROWS_LIMIT = 50_000


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vega_lite: dict[str, JsonValue] = Field(description="A Vega-Lite spec with inline data.")
    max_rows: int = Field(
        default=DEFAULT_MAX_ROWS,
        ge=2,
        le=MAX_ROWS_LIMIT,
        description="Row cap for rendering. Analysis always uses the full data.",
    )
    settings: dict[str, dict[str, JsonValue]] = Field(
        default_factory=dict,
        description=(
            "Per-rule setting overrides, keyed by rule id, then setting name (see GET "
            "/rules). Unknown rules or settings, or invalid values, are rejected."
        ),
    )


class _Response(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class AnalyzeResponse(_Response):
    report: AnalysisReport
    original_vega_lite: dict[str, JsonValue] = Field(
        description="The parsed chart, compiled back to Vega-Lite for side-by-side rendering."
    )
    corrected_vega_lite: dict[str, JsonValue] | None = Field(
        description="The corrected chart, or null when nothing needed fixing."
    )


class RuleSummary(_Response):
    id: str
    title: str
    rationale: str
    fixable: bool
    settings: list[SettingInfo] = Field(
        description="The rule's thresholds, with defaults and bounds, for generating controls."
    )


class ErrorDetail(_Response):
    code: Literal["unsupported", "invalid", "rule-error", "too-large"]
    message: str
    path: str = ""


class ErrorResponse(_Response):
    detail: ErrorDetail
