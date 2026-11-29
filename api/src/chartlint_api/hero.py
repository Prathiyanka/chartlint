"""Build the landing page's "as published" vs "corrected" pair from the real pipeline.

    python -m chartlint_api.hero web/src/examples/hero.json

It runs the first gallery example through exactly what ``POST /analyze`` runs (the
Vega-Lite adapter, every rule, the fix loop, the compiler) and writes the two charts plus
the first note's regions for the page to render. Nothing in it is drawn by hand. The file
is committed so the web build needs no Python, and ``api/tests/test_hero.py`` fails when it
no longer matches what the pipeline produces.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from chartlint.adapters import parse_vega_lite, to_vega_lite
from chartlint.analysis import RuleEngine, run_pipeline

GALLERY = Path(__file__).resolve().parents[3] / "web" / "src" / "examples" / "gallery.json"

#: Thumbnail plot size. Only the drawing is scaled; the aspect ratio matches the example.
THUMB_WIDTH = 160


def _thumbnail(spec: dict[str, Any], width: float, height: float) -> dict[str, Any]:
    scale = THUMB_WIDTH / width
    return {**spec, "width": THUMB_WIDTH, "height": round(height * scale)}


def build_hero(gallery: Path = GALLERY) -> dict[str, Any]:
    example = json.loads(gallery.read_text(encoding="utf-8"))[0]
    parsed = parse_vega_lite(example["spec"])
    report = run_pipeline(parsed.spec, engine=RuleEngine(), notices=parsed.notices)
    if report.corrected is None or not report.issues:
        raise ValueError(f"gallery example {example['id']!r} has nothing to correct")
    size = parsed.spec.size
    first = report.issues[0]
    return {
        "example_id": example["id"],
        "title": parsed.spec.title,
        "verdict_score": round(report.score.score, 4),
        "note": {
            "number": 1,
            "title": first.title,
            "regions": [r.model_dump(mode="json") for r in first.regions],
        },
        "original": _thumbnail(to_vega_lite(parsed.spec), size.width, size.height),
        "corrected": _thumbnail(to_vega_lite(report.corrected), size.width, size.height),
    }


def render(hero: dict[str, Any]) -> str:
    return json.dumps(hero, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m chartlint_api.hero OUTPUT.json", file=sys.stderr)
        return 2
    out = Path(argv[0])
    out.write_text(render(build_hero()), encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
