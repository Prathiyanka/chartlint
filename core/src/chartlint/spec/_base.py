"""Shared base model for every schema type."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Self

from pydantic import BaseModel, ConfigDict


class StrictModel(BaseModel):
    """Immutable, strict, and validated on every change.

    * ``frozen``: attribute assignment raises, so specs can't be mutated in place.
    * ``extra="forbid"``: typos in input JSON fail loudly instead of being dropped.
    * ``allow_inf_nan=False``: NaN and infinity aren't valid JSON and break rules' math.
    * :meth:`model_copy` re-runs validation, so no code path can produce an invalid spec.
    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
        # Serialized output always contains defaulted fields, so output schemas mark them
        # required. Generated TypeScript types then match what the API actually sends.
        json_schema_serialization_defaults_required=True,
    )

    def model_copy(self, *, update: Mapping[str, Any] | None = None, deep: bool = False) -> Self:
        """Copy with ``update`` applied, **re-validated** (Pydantic's default skips validation)."""
        if not update:
            return super().model_copy(deep=deep)
        data = {name: getattr(self, name) for name in type(self).model_fields}
        data.update(update)
        return type(self).model_validate(data)
