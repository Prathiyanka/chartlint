"""Export JSON Schemas for the public models.

The committed files in ``schemas/`` are the cross-language contract. TypeScript types for
``web`` will be generated from them. A test fails if they drift from the Python models.

Regenerate with: ``uv run python -m chartlint.spec.schema schemas``
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from chartlint.spec.chart import ChartSpec
from chartlint.spec.report import AnalysisReport

# Inputs are described as accepted; outputs as produced (including computed fields).
_SCHEMAS: dict[str, tuple[type[BaseModel], Literal["validation", "serialization"]]] = {
    "chartspec.schema.json": (ChartSpec, "validation"),
    "analysis-report.schema.json": (AnalysisReport, "serialization"),
}


def build_json_schemas() -> dict[str, str]:
    """Filename → schema text (stable formatting, trailing newline)."""
    out: dict[str, str] = {}
    for filename, (model, mode) in _SCHEMAS.items():
        schema: dict[str, Any] = model.model_json_schema(mode=mode)
        schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", **schema}
        out[filename] = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    return out


def write_json_schemas(directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for filename, text in build_json_schemas().items():
        path = directory / filename
        with path.open("w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        written.append(path)
    return written


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "schemas")
    for path in write_json_schemas(target):
        print(f"wrote {path}")
