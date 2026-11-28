"""Production settings: environment config, CORS, the body size limit, and docs."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from chartlint_api.config import DEFAULT_MAX_BODY_BYTES, DEV_ORIGIN, ApiConfig
from chartlint_api.main import create_app

SPEC = {
    "data": {"values": [{"a": f"c{i}", "b": i} for i in range(60)]},
    "mark": "bar",
    "encoding": {
        "x": {"field": "a", "type": "nominal"},
        "y": {"field": "b", "type": "quantitative"},
    },
}


def test_defaults_suit_local_development() -> None:
    assert ApiConfig.from_env({}) == ApiConfig(
        cors_origins=(DEV_ORIGIN,), max_body_bytes=DEFAULT_MAX_BODY_BYTES, docs=True
    )


def test_config_reads_the_environment() -> None:
    config = ApiConfig.from_env(
        {
            "CHARTLINT_CORS_ORIGINS": "https://chartlint.vercel.app/, https://preview.example.com",
            "CHARTLINT_MAX_BODY_BYTES": "2048",
            "CHARTLINT_DOCS": "false",
        }
    )
    assert config.cors_origins == ("https://chartlint.vercel.app", "https://preview.example.com")
    assert (config.max_body_bytes, config.docs) == (2048, False)


@pytest.mark.parametrize(
    "env",
    [
        {"CHARTLINT_CORS_ORIGINS": "*"},
        {"CHARTLINT_CORS_ORIGINS": "chartlint.vercel.app"},
        {"CHARTLINT_MAX_BODY_BYTES": "5MB"},
        {"CHARTLINT_MAX_BODY_BYTES": "10"},
        {"CHARTLINT_DOCS": "maybe"},
    ],
)
def test_bad_config_fails_at_startup(env: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="CHARTLINT_"):
        ApiConfig.from_env(env)


def _client(**config: object) -> TestClient:
    return TestClient(create_app(config=ApiConfig(**config)))  # type: ignore[arg-type]


def test_cors_allows_only_the_configured_origin() -> None:
    client = _client(cors_origins=("https://chartlint.vercel.app",))
    allowed = client.options(
        "/analyze",
        headers={"Origin": "https://chartlint.vercel.app", "Access-Control-Request-Method": "POST"},
    )
    assert allowed.headers["access-control-allow-origin"] == "https://chartlint.vercel.app"
    denied = client.get("/health", headers={"Origin": "https://evil.example.com"})
    assert "access-control-allow-origin" not in denied.headers


def test_oversized_bodies_are_rejected_before_parsing() -> None:
    client = _client(max_body_bytes=8192)
    big = {"vega_lite": {**SPEC, "description": "x" * 10_000}}
    response = client.post("/analyze", json=big)
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "too-large"
    assert client.post("/analyze", json={"vega_lite": SPEC}).status_code == 200


def test_bodies_without_a_length_header_are_counted_too() -> None:
    client = _client(max_body_bytes=8192)

    def chunks() -> Iterator[bytes]:
        yield b'{"vega_lite": {"description": "'
        yield b"x" * 10_000
        yield b'"}}'

    response = client.post(
        "/analyze", content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413


def test_docs_can_be_hidden() -> None:
    assert _client(docs=False).get("/docs").status_code == 404
    assert _client(docs=True).get("/docs").status_code == 200


def test_large_responses_are_compressed() -> None:
    response = _client().post(
        "/analyze", json={"vega_lite": SPEC}, headers={"Accept-Encoding": "gzip"}
    )
    assert response.headers.get("content-encoding") == "gzip"
