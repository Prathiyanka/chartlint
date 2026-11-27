"""HTTP request and response models. The domain types come from :mod:`chartlint.spec`."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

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


class AnalyzeResponse(BaseModel):
    report: AnalysisReport
    original_vega_lite: dict[str, JsonValue] = Field(
        description="The parsed chart, compiled back to Vega-Lite for side-by-side rendering."
    )
    corrected_vega_lite: dict[str, JsonValue] | None = Field(
        description="The corrected chart, or null when nothing needed fixing."
    )


class RuleSummary(BaseModel):
    id: str
    title: str
    rationale: str
    fixable: bool


class ErrorDetail(BaseModel):
    code: Literal["unsupported", "invalid", "rule-error"]
    message: str
    path: str = ""


class ErrorResponse(BaseModel):
    detail: ErrorDetail
