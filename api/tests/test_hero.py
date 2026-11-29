"""The landing page's hero pair is the real pipeline's output, and stays current."""

import json

from chartlint_api.hero import GALLERY, THUMB_WIDTH, build_hero, render

HERO = GALLERY.parent / "hero.json"


def test_committed_hero_matches_the_pipeline() -> None:
    # Compared as data: the web formatter is free to lay the file out its own way.
    assert json.loads(HERO.read_text(encoding="utf-8")) == json.loads(render(build_hero())), (
        "web/src/examples/hero.json is stale: run "
        "python -m chartlint_api.hero web/src/examples/hero.json"
    )


def test_hero_is_the_first_gallery_example_corrected() -> None:
    hero = build_hero()
    first = json.loads(GALLERY.read_text(encoding="utf-8"))[0]
    assert hero["example_id"] == first["id"]
    assert hero["original"]["layer"][0]["encoding"]["y"]["scale"]["domain"] == [100, 110]
    assert hero["corrected"]["layer"][0]["encoding"]["y"]["scale"]["domain"] == [0, 110]
    assert hero["note"]["regions"][0] == {"kind": "axis", "layer": 0, "channel": "y"}


def test_thumbnails_keep_the_example_aspect_ratio() -> None:
    hero = build_hero()
    first = json.loads(GALLERY.read_text(encoding="utf-8"))[0]["spec"]
    assert hero["original"]["width"] == THUMB_WIDTH
    ratio = first["width"] / first["height"]
    assert abs(hero["original"]["width"] / hero["original"]["height"] - ratio) < 0.02
