"""Where each value in a ChartSpec came from, and how much to trust it."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from chartlint.spec._base import StrictModel


class ValueSource(StrEnum):
    EXPLICIT = "explicit"  # the author wrote it (set_ylim, scale.domain)
    DEFAULT = "default"  # resolved from the source library's default behavior
    INFERRED = "inferred"  # computed by the adapter, e.g. matplotlib autoscale margins
    ESTIMATED = "estimated"  # read from pixels (Stage 2 image adapter)
    FIXED = "fixed"  # written by the Fixer


class FieldProvenance(StrictModel):
    source: ValueSource
    confidence: float = Field(default=1.0, ge=0, le=1)


#: What a field with no provenance entry is assumed to be.
EXPLICIT_PROVENANCE = FieldProvenance(source=ValueSource.EXPLICIT, confidence=1.0)
