"""Non-issue messages surfaced to the user (sampling, ignored input, unmodeled layers)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from chartlint.spec._base import StrictModel

EvidenceValue = float | int | str | bool


class Notice(StrictModel):
    code: str  # e.g. "data-sampled", "unsupported-call"
    message: str
    level: Literal["info", "warning"] = "warning"
    details: dict[str, EvidenceValue] = Field(default_factory=dict)
