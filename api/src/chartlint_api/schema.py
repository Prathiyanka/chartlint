"""Export JSON Schemas for the HTTP contract (used to generate the web app's types).

Regenerate with: ``uv run python -m chartlint_api.schema schemas``
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from chartlint_api.models import AnalyzeRequest, AnalyzeResponse, ErrorResponse, RuleSummary

_SCHEMAS: dict[str, tuple[type[BaseModel], Literal["validation", "serialization"]]] = {
    "analyze-request.schema.json": (AnalyzeRequest, "validation"),
    "analyze-response.schema.json": (AnalyzeResponse, "serialization"),
    "error-response.schema.json": (ErrorResponse, "serialization"),
    "rule-summary.schema.json": (RuleSummary, "serialization"),
}


def build_json_schemas() -> dict[str, str]:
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
